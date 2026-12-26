"""The voice worker: `uv run python -m agent.main start`.

LiveKit offers it every new room (automatic dispatch). It joins interview rooms only, so there is
never an AI in an officer's KYC call.

The web app reads the agent's `cv_status` participant attribute:
  ready        the agent is in the room
  speaking     it is talking
  listening    it is waiting for an answer
  unavailable  voice doesn't work: offer chat now (VOI-08)
  ended        the interview is over: load the application again
If the agent isn't in the room 10 s after joining, the worker isn't running: offer chat too.

Captions arrive as LiveKit text streams on the topic `lk.transcription`. The sender's identity says
who spoke. Applicant captions come twice with the same `lk.segment_id`, so key them by it.
"""

import asyncio
import logging
import sys
from collections.abc import Callable, Coroutine
from functools import partial
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    AgentStateChangedEvent,
    ErrorEvent,
    JobContext,
    JobRequest,
    StopResponse,
    UserInputTranscribedEvent,
    UserStateChangedEvent,
    cli,
    llm,
    room_io,
    stt,
    tts,
)
from livekit.plugins import gnani
from livekit.plugins.gnani.stt import GNANI_STT_BASE_URL

from agent.api import ApiDown, ApiRefused, InterviewApi
from agent.contract import Language
from agent.interview import Interview
from agent.settings import SetupError, load_settings
from agent.speech import drop_private_fields, make_session, make_stt, make_tts

log = logging.getLogger("credivision.voice")
ROOM_PREFIX = "interview-"  # the rest of the room name is the interview session's ID
SOUND_SECONDS = 8  # VOI-08 allows 10 s before chat is offered
SHOWN = {"speaking": "speaking", "listening": "listening"}


class LiveKitVoice:
    """Connects agent/interview.py to a LiveKit session."""

    def __init__(
        self,
        session: AgentSession[None],
        listen: Callable[[Language], gnani.STT],
        tts: gnani.TTS,
        language: Language,
        room: rtc.Room | None = None,
        speech_url: str = GNANI_STT_BASE_URL,
    ) -> None:
        self.session, self.listen, self.tts = session, listen, tts
        self.language, self.room, self.speech_url = language, room, speech_url
        self.closing = False
        self.left = asyncio.Event()
        self.tasks: set[asyncio.Task[None]] = set()

    def spawn(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self.tasks.discard(task)
        if not task.cancelled() and (error := task.exception()):
            log.error("voice step failed", extra={"error": type(error).__name__})

    async def say(self, text: str) -> bool:
        started = asyncio.Event()

        def on_state(event: AgentStateChangedEvent) -> None:
            if event.new_state == "speaking":
                started.set()

        self.session.on("agent_state_changed", on_state)
        try:
            handle = self.session.say(text, add_to_chat_ctx=False)
            handle.add_done_callback(lambda _: started.set())  # interrupted before it began
            await asyncio.wait_for(started.wait(), SOUND_SECONDS)
        except TimeoutError:
            return False
        finally:
            self.session.off("agent_state_changed", on_state)
        return True

    async def wait_until_quiet(self) -> None:
        if speech := self.session.current_speech:
            await speech.wait_for_playout()

    def interrupt(self) -> None:
        self.session.interrupt()

    def set_language(self, language: Language) -> None:
        if language == self.language:
            return
        self.language = language
        self.tts.update_options(language=language.value)
        self.restart_listening()

    def restart_listening(self) -> None:
        """Swap in a new speech-to-text object. LiveKit opens a new stream for it at once.

        The plugin's own language change can wait 10 s for background noise to be answered.
        """
        self.session.current_agent.update_options(stt=self.listen(self.language))

    async def reachable(self) -> bool:
        """Connect to the speech server and hang up. It sends nothing and costs nothing."""
        url = urlsplit(self.speech_url)
        secure = url.scheme == "https"
        for _ in range(2):
            try:
                _, writer = await asyncio.wait_for(
                    asyncio.open_connection(
                        url.hostname, url.port or (443 if secure else 80), ssl=secure or None
                    ),
                    timeout=3,
                )
            except (OSError, TimeoutError):
                continue
            writer.close()
            return True
        return False

    async def set_status(self, status: str) -> None:
        self.closing = self.closing or status in ("unavailable", "ended")
        if self.room:
            await self.room.local_participant.set_attributes({"cv_status": status})

    async def leave(self) -> None:
        self.left.set()


class InterviewAgent(Agent):
    """Listens and speaks. It has no LLM and no instructions of its own."""

    def __init__(self) -> None:
        super().__init__(instructions="")
        self.interview: Interview | None = None

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        if self.interview:
            await self.interview.heard(new_message.text_content or "")
        raise StopResponse


def connect(session: AgentSession[None], voice: LiveKitVoice, interview: Interview) -> None:
    """Turn LiveKit events into the calls that agent/interview.py understands."""

    @session.on("user_state_changed")
    def on_user_state(event: UserStateChangedEvent) -> None:
        if event.new_state == "speaking":
            interview.speech_started(agent_was_speaking=session.agent_state == "speaking")
        elif event.old_state == "speaking":
            voice.spawn(interview.speech_ended())

    @session.on("user_input_transcribed")
    def on_words(event: UserInputTranscribedEvent) -> None:
        interview.transcript_came()

    @session.on("agent_state_changed")
    def on_agent_state(event: AgentStateChangedEvent) -> None:
        if (status := SHOWN.get(event.new_state)) and not voice.closing:
            voice.spawn(voice.set_status(status))

    @session.on("error")
    def on_error(event: ErrorEvent) -> None:
        if event.error.recoverable:
            return
        # The interview decides what happens next, not the session's own error limit.
        event.error.recoverable = True
        cause = getattr(event.error, "error", None)
        log.warning(
            "speech failed", extra={"part": event.error.type, "cause": type(cause).__name__}
        )
        if isinstance(event.source, stt.STT):
            can_retry = bool(getattr(cause, "retryable", True))
            voice.spawn(interview.listening_failed(can_retry=can_retry))
        elif isinstance(event.source, tts.TTS):
            voice.spawn(interview.speaking_failed())


async def choose_room(request: JobRequest) -> None:
    if request.room.name.startswith(ROOM_PREFIX):
        await request.accept(name="AI assistant", attributes={"cv_status": "ready"})
    else:
        await request.reject()


async def run_interview(ctx: JobContext) -> None:
    for handler in logging.getLogger().handlers:
        handler.addFilter(drop_private_fields)
    settings = load_settings()
    await ctx.connect()
    applicant = await ctx.wait_for_participant()
    agent = InterviewAgent()
    async with aiohttp.ClientSession() as http:
        api = InterviewApi(
            http,
            settings.api_internal_url,
            settings.internal_service_token.get_secret_value(),
            ctx.room.name.removeprefix(ROOM_PREFIX),
        )
        try:
            language = (await api.current()).language
        except (ApiDown, ApiRefused):
            language = Language.en_IN  # interview.start() asks again and deals with the failure
        listen, speak = partial(make_stt, settings), make_tts(settings, language)
        session = make_session(listen(language), speak)
        voice = LiveKitVoice(session, listen, speak, language, ctx.room)
        interview = agent.interview = Interview(api, voice)
        connect(session, voice, interview)

        @ctx.room.on("participant_connected")
        def on_return(participant: rtc.RemoteParticipant) -> None:
            if participant.identity == applicant.identity:  # VOI-06: the call dropped
                voice.spawn(interview.start())

        @ctx.room.on("disconnected")
        def on_closed(_: object = None) -> None:
            voice.left.set()

        await session.start(
            agent,
            room=ctx.room,
            room_options=room_io.RoomOptions(
                participant_identity=applicant.identity,
                text_input=False,
                text_output=room_io.TextOutputOptions(sync_transcription=False),
                close_on_disconnect=False,  # a dropped applicant can come back (VOI-06)
            ),
            record=False,  # the app records the call itself, with consent (VOI-09)
        )
        await interview.start()
        await voice.left.wait()
        await session.aclose()
    ctx.shutdown()


def load(server: AgentServer) -> float:
    """LiveKit offers a call only to workers below 0.7. The default is CPU use, so on a busy
    laptop the agent would never join. Counting calls allows four at a time.
    """
    return 0.2 * len(server.active_jobs)


def main() -> None:
    try:
        settings = load_settings()
    except SetupError as error:
        sys.exit(str(error))
    server = AgentServer(
        ws_url=settings.livekit_url,
        api_key=settings.livekit_api_key,
        api_secret=settings.livekit_api_secret.get_secret_value(),
        log_level="INFO",
        num_idle_processes=1,  # v1 runs on one machine (OD-06). The default keeps eight
        load_fnc=load,
        initialize_process_timeout=60,
    )
    server.rtc_session(run_interview, on_request=choose_room)
    cli.run_app(server)


if __name__ == "__main__":
    main()
