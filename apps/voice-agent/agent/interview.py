"""What the voice worker does with speech, failures and replies (SDD 7.5).

Nothing here knows LiveKit or Gnani. agent/main.py connects them through the Voice protocol.
"""

import time
import uuid
from collections.abc import Callable
from typing import Protocol

from agent.api import ApiDown, ApiRefused
from agent.contract import InternalInterviewView, InterviewStatus, Language, TurnResponse

FAILURES = 3  # stream failures within a minute before chat is offered (VOI-08)
BUSY = {"RATE_LIMITED", "TURN_IN_PROGRESS"}


class Api(Protocol):
    async def current(self) -> InternalInterviewView: ...
    async def turn(self, client_turn_id: str, text: str, language: Language) -> TurnResponse: ...


class Voice(Protocol):
    async def say(self, text: str) -> bool:
        """Start speaking. False if no sound came out within a few seconds."""
        ...

    async def wait_until_quiet(self) -> None: ...
    def interrupt(self) -> None: ...
    def set_language(self, language: Language) -> None: ...
    def restart_listening(self) -> None:
        """Replace a failed speech-to-text stream with a new one (VOI-07)."""
        ...

    async def reachable(self) -> bool:
        """A quick check that the speech service can be reached at all."""
        ...

    async def set_status(self, status: str) -> None:
        """Publish cv_status for the web app: unavailable or ended."""
        ...

    async def leave(self) -> None: ...


class Interview:
    def __init__(self, api: Api, voice: Voice, clock: Callable[[], float] = time.monotonic) -> None:
        self.api, self.voice, self.clock = api, voice, clock
        self.language: Language | None = None
        self.last = ""  # repeated after a failure
        self.over = False
        self.failures: list[float] = []
        self.interrupted = False
        self.words_heard = False

    async def start(self) -> None:
        """Greet, or repeat the current question when the applicant comes back (VOI-06)."""
        if not await self.voice.reachable():
            return await self._finish("unavailable")
        try:
            view = await self.api.current()
        except ApiDown:
            return await self._finish("unavailable")
        except ApiRefused:
            return await self._finish("ended")
        if view.status != InterviewStatus.ACTIVE:
            return await self._finish("ended")
        self._use(view.language)
        await self._speak(view.reply_text)

    async def heard(self, text: str) -> None:
        """One finished sentence from the applicant (VOI-02)."""
        if self.over or not text.strip() or self.language is None:
            return
        turn_id = f"v-{uuid.uuid4().hex}"
        try:
            try:
                reply = await self.api.turn(turn_id, text, self.language)
            except ApiDown:
                reply = await self.api.turn(turn_id, text, self.language)
        except ApiDown:
            return await self._finish("unavailable")
        except ApiRefused as error:
            if error.code in BUSY:
                return await self._speak(self.last)
            return await self._finish("ended")
        self._use(reply.reply_language)
        await self._speak(reply.reply_text)
        if reply.done or reply.handoff or reply.reply_key == "stopped":
            await self.voice.wait_until_quiet()
            await self._finish("ended")

    def speech_started(self, *, agent_was_speaking: bool) -> None:
        """VOI-04. Gnani sends no partial text, so the start of speech is what interrupts."""
        self.words_heard = False
        self.interrupted = agent_was_speaking
        if agent_was_speaking:
            self.voice.interrupt()

    def transcript_came(self) -> None:
        """Gnani reports the words before the end of speech, and the turn completes after both."""
        self.words_heard = True

    async def speech_ended(self) -> None:
        """A noise cut the agent off, and no words followed: say it again."""
        if self.interrupted and not self.words_heard:
            await self._speak(self.last)
        self.interrupted = False

    async def listening_failed(self, *, can_retry: bool) -> None:
        now = self.clock()
        self.failures = [at for at in self.failures if now - at < 60] + [now]
        if self.over:
            return
        if not can_retry or len(self.failures) >= FAILURES or not await self.voice.reachable():
            return await self._finish("unavailable")
        self.voice.restart_listening()
        await self._speak(self.last)

    async def speaking_failed(self) -> None:
        await self._finish("unavailable")

    def _use(self, language: Language) -> None:
        if language != self.language:
            self.language = language
            self.voice.set_language(language)

    async def _speak(self, text: str) -> None:
        self.last = text
        if not self.over and text and not await self.voice.say(text):
            await self._finish("unavailable")

    async def _finish(self, status: str) -> None:
        if self.over:
            return
        self.over = True
        await self.voice.set_status(status)
        await self.voice.leave()
