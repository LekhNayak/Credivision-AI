"""The installed LiveKit and Gnani packages behave as SDD 7.5 needs.

A real AgentSession and the real Gnani plugin talk to a stand-in speech server on this machine.
No key and no internet. It shows the wiring works, not that Gnani's live service does.
"""

import asyncio
import base64
import json
import logging
from contextlib import asynccontextmanager, suppress
from functools import partial
from types import SimpleNamespace

import pytest
import websockets
from livekit import rtc
from livekit.agents import Agent, stt
from livekit.agents.voice import io
from pydantic import SecretStr

from agent import check as live
from agent import main as worker
from agent.contract import Language
from agent.interview import Interview
from agent.main import InterviewAgent, LiveKitVoice, choose_room, connect
from agent.settings import Settings
from agent.speech import drop_private_fields, make_session, make_stt, make_tts
from tests.test_interview import FakeApi, reply, run

SETTINGS = Settings.model_construct(
    gnani_api_key=SecretStr("test"),
    gnani_stt_model="prisma-v3.0",
    gnani_tts_model="timbre-v3.0",
    gnani_tts_voice="Sunaina",
)
RATE = 16000
LOUD = (b"\x00\x40" * (RATE // 50), RATE)  # 20 ms


class SpeechServer:
    """Speaks Gnani's WebSocket protocol, as read from the plugin source."""

    def __init__(self, speech_seconds: float = 0.3) -> None:
        self.speech_seconds = speech_seconds
        self.stt_headers: list[dict[str, str]] = []
        self.tts_requests: list[dict] = []
        self.listening: list[websockets.ServerConnection] = []
        self.reject_stt = 0
        self.reject_tts = 0

    async def handle(self, ws: websockets.ServerConnection) -> None:
        if ws.request.path.endswith("/stream"):
            self.stt_headers.append({k.lower(): v for k, v in ws.request.headers.raw_items()})
            self.listening.append(ws)
            await ws.send(json.dumps({"type": "connected"}))
            with suppress(websockets.ConnectionClosed):
                async for _ in ws:
                    pass
            return
        self.tts_requests.append(json.loads(await ws.recv()))
        samples = rtc.AudioFrame(
            b"\x00\x10" * int(RATE * self.speech_seconds), RATE, 1, int(RATE * self.speech_seconds)
        ).to_wav_bytes()
        await ws.send(
            json.dumps({"type": "audio", "data": {"audio": base64.b64encode(samples).decode()}})
        )
        await ws.send(json.dumps({"type": "complete"}))

    def check(self, connection, request):
        listening = request.path.endswith("/stream")
        if (status := self.reject_stt if listening else self.reject_tts) != 0:
            return connection.respond(status, "no")
        return None

    async def hear(self, text: str | None) -> None:
        """The applicant says something. None is a noise without words."""
        ws = self.listening[-1]
        await ws.send(json.dumps({"type": "vad_start"}))
        await asyncio.sleep(0.1)
        await ws.send(json.dumps({"type": "transcript", "text": text or "", "is_final": True}))


class Ear(io.AudioInput):
    """Silence from the microphone, in real time."""

    def __init__(self) -> None:
        super().__init__(label="ear")

    async def __anext__(self) -> rtc.AudioFrame:
        await asyncio.sleep(0.02)
        return rtc.AudioFrame(LOUD[0], RATE, 1, RATE // 50)

    def __aiter__(self):
        return self


class Mouth(io.AudioOutput):
    """Plays audio in real time into nothing, and can be stopped."""

    def __init__(self) -> None:
        super().__init__(
            label="mouth", capabilities=io.AudioOutputCapabilities(pause=False), sample_rate=RATE
        )
        self.seconds = 0.0
        self.playing: asyncio.Task | None = None
        self.cut = 0

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        if self.seconds == 0:
            self.on_playback_started(created_at=0)
        self.seconds += frame.duration

    def flush(self) -> None:
        super().flush()
        if self.seconds:
            self.playing = asyncio.create_task(self._play(self.seconds))
            self.seconds = 0.0

    async def _play(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        self.on_playback_finished(playback_position=seconds, interrupted=False)

    def clear_buffer(self) -> None:
        if self.playing and not self.playing.done():
            self.playing.cancel()
            self.cut += 1
            self.on_playback_finished(playback_position=0, interrupted=True)


@asynccontextmanager
async def call(server: SpeechServer, api: FakeApi, language: Language = Language.hi_IN):
    """One interview call without LiveKit's server."""
    async with websockets.serve(server.handle, "127.0.0.1", 0, process_request=server.check) as s:
        url = f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}"
        listen, speak = partial(make_stt, SETTINGS, base_url=url), make_tts(SETTINGS, language, url)
        session = make_session(listen(language), speak)
        voice = LiveKitVoice(session, listen, speak, language, speech_url=url)
        statuses: list[str] = []

        async def set_status(status: str) -> None:
            voice.closing = voice.closing or status in ("unavailable", "ended")
            statuses.append(status)

        voice.set_status = set_status  # type: ignore[method-assign]
        agent = InterviewAgent()
        interview = agent.interview = Interview(api, voice)
        connect(session, voice, interview)
        mouth = Mouth()
        session.input.audio, session.output.audio = Ear(), mouth
        await session.start(agent)
        await interview.start()
        try:
            yield SimpleNamespace(voice=voice, statuses=statuses, mouth=mouth, session=session)
        finally:
            await session.aclose()


async def until(condition, seconds: float = 6) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


@run
async def test_VOI_02_VOI_03_a_spoken_answer_reaches_the_engine_and_the_reply_is_spoken():
    server, api = SpeechServer(), FakeApi(reply("कोर्स कौन-सा है?"))
    async with call(server, api) as c:
        await until(lambda: "listening" in c.statuses and server.listening)
        await server.hear("मेरा नाम आशा राव है")
        await until(lambda: len(server.tts_requests) == 2)
    assert [turn[1] for turn in api.turns] == ["मेरा नाम आशा राव है"]
    assert [r["text"] for r in server.tts_requests] == ["नमस्ते! आपका नाम?", "कोर्स कौन-सा है?"]
    assert {"speaking", "listening"} <= set(c.statuses)
    assert c.session.llm is None and c.session.vad is None


@run
async def test_section_7_5_the_speech_options_match_the_spec():
    server = SpeechServer()
    async with call(server, FakeApi()):
        await until(lambda: server.listening and server.tts_requests)
    headers, body = server.stt_headers[0], server.tts_requests[0]
    assert headers["model"] == "prisma-v3.0" and headers["format"] == "verbatim"
    assert headers["language_code"] == "indic-auto"
    assert headers["x-language-candidates"] == "hi-IN,en-IN"
    assert not {"keyterms", "topic", "previous_text", "speaker_names"} & set(headers)
    assert "Sunaina" in json.dumps(body) and "timbre-v3.0" in json.dumps(body)


@run
async def test_VOI_03_the_plugin_reports_speech_start_at_once_and_its_end_after_the_words():
    server = SpeechServer()
    async with websockets.serve(server.handle, "127.0.0.1", 0) as s:
        port = s.sockets[0].getsockname()[1]
        stream = make_stt(SETTINGS, Language.en_IN, f"http://127.0.0.1:{port}").stream()
        await until(lambda: server.listening)
        await server.listening[0].send(json.dumps({"type": "vad_start"}))
        first = await asyncio.wait_for(anext(stream), 2)
        assert first.type == stt.SpeechEventType.START_OF_SPEECH  # before any transcript
        words = {"type": "transcript", "text": "fifty thousand", "is_final": True}
        await server.listening[0].send(json.dumps(words))
        rest = [await asyncio.wait_for(anext(stream), 2) for _ in range(2)]
        assert [e.type for e in rest] == [
            stt.SpeechEventType.FINAL_TRANSCRIPT,
            stt.SpeechEventType.END_OF_SPEECH,
        ]
        await stream.aclose()


@run
async def test_VOI_04_the_applicant_can_interrupt_and_a_noise_does_not_lose_the_question():
    server = SpeechServer(speech_seconds=3)
    async with call(server, FakeApi()) as c:
        await until(lambda: c.session.agent_state == "speaking" and server.listening)
        await server.hear(None)
        await until(lambda: c.mouth.cut == 1)
        await until(lambda: len(server.tts_requests) == 2)
    assert server.tts_requests[0]["text"] == server.tts_requests[1]["text"]


@run
async def test_VOI_05_changing_the_language_changes_both_services():
    server = SpeechServer()
    api = FakeApi(reply("तुमचं नाव?", reply_language=Language.mr_IN))
    async with call(server, api) as c:
        await until(lambda: "listening" in c.statuses and server.listening)
        await server.hear("मराठी")
        await until(lambda: len(server.stt_headers) == 2 and len(server.tts_requests) == 2, 3)
        await until(lambda: c.session.agent_state == "listening")
        api.replies.append(reply("पुढचा प्रश्न", reply_language=Language.mr_IN))
        await server.hear("आशा")
        await until(lambda: len(server.tts_requests) == 3)
    assert server.stt_headers[1]["x-language-candidates"] == "mr-IN,en-IN"
    assert "mr-IN" in json.dumps(server.tts_requests[1])


@run
async def test_VOI_07_a_dropped_stream_is_replaced_and_the_question_repeated():
    server, api = SpeechServer(), FakeApi(reply("अगला?"))
    async with call(server, api) as c:
        await until(lambda: "listening" in c.statuses and server.listening)
        await server.listening[0].close(1011, "broken")
        await until(lambda: len(server.listening) == 2 and len(server.tts_requests) == 2)
        await until(lambda: c.session.agent_state == "listening")
        await server.hear("आशा")
        await until(lambda: api.turns)
    assert server.tts_requests[0]["text"] == server.tts_requests[1]["text"]
    assert "unavailable" not in c.statuses


@pytest.mark.parametrize("part", ["reject_stt", "reject_tts"])
@run
async def test_VOI_08_a_rejected_key_offers_chat_within_ten_seconds(part):
    server = SpeechServer()
    setattr(server, part, 401)
    async with call(server, FakeApi()) as c:
        await until(lambda: "unavailable" in c.statuses, 10)
        await asyncio.wait_for(c.voice.left.wait(), 1)


@run
async def test_VOI_08_no_speech_service_is_noticed_before_the_call_starts():
    voice = LiveKitVoice(None, None, None, None, speech_url="http://127.0.0.1:9")  # type: ignore[arg-type]
    assert await asyncio.wait_for(voice.reachable(), 7) is False


@pytest.mark.parametrize(
    ("room", "joins"), [("interview-0b6cbf1e", True), ("kyc-0b6cbf1e", False), ("other", False)]
)
@run
async def test_D_04_the_agent_joins_interview_rooms_only(room, joins):
    did = []

    async def accept(**options):
        did.append(options)

    async def reject():
        did.append(None)

    request = SimpleNamespace(room=SimpleNamespace(name=room), accept=accept, reject=reject)
    await choose_room(request)  # type: ignore[arg-type]
    assert did == (
        [{"name": "AI assistant", "attributes": {"cv_status": "ready"}}] if joins else [None]
    )


def test_SEC_04_transcripts_are_removed_from_log_records():
    record = logging.LogRecord("livekit.agents", logging.WARNING, "", 0, "skipped", None, None)
    setattr(record, "lk.pii.user_input", "मेरा नाम आशा राव है")
    record.room = "interview-1"
    assert drop_private_fields(record) is True
    assert "आशा" not in str(vars(record)) and record.room == "interview-1"


def test_section_7_5_the_worker_refuses_to_start_without_keys(monkeypatch):
    def missing():
        raise worker.SetupError("Voice can't start. Set GNANI_API_KEY in .env.")

    monkeypatch.setattr(worker, "load_settings", missing)
    with pytest.raises(SystemExit) as error:
        worker.main()
    assert "GNANI_API_KEY" in str(error.value)


def test_OD_06_a_busy_machine_still_answers_calls(monkeypatch):
    """LiveKit's defaults refuse calls above 70% CPU. v1 has only this one machine."""
    servers = []
    monkeypatch.setattr(worker, "load_settings", lambda: Settings(livekit_url="ws://x"))
    monkeypatch.setattr(worker.cli, "run_app", servers.append)
    worker.main()
    # LiveKit offers calls only to workers below 0.7, whatever the worker itself would accept.
    # So the load counts calls. A busy laptop must still get its first few.
    assert servers[0].load_fnc is worker.load
    assert worker.load(SimpleNamespace(active_jobs=[])) == 0
    assert worker.load(SimpleNamespace(active_jobs=[1, 2, 3])) < 0.7
    assert worker.load(SimpleNamespace(active_jobs=[1, 2, 3, 4])) > 0.7
    assert servers[0]._num_idle_processes == 1


def test_D_05_the_agent_has_no_model_and_no_instructions():
    agent = InterviewAgent()
    assert isinstance(agent, Agent) and not agent.instructions


@run
async def test_VOI_08_the_live_check_reports_what_was_heard_and_the_delays():
    server = SpeechServer(speech_seconds=0.4)

    async def answer() -> None:
        await until(lambda: server.listening)
        await asyncio.sleep(0.6)
        await server.hear("मुझे साढ़े तीन लाख चाहिए")

    async with websockets.serve(server.handle, "127.0.0.1", 0) as s:
        url = f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}"
        speak, listen = (
            make_tts(SETTINGS, Language.hi_IN, url),
            make_stt(SETTINGS, Language.hi_IN, url),
        )
        heard, _ = await asyncio.gather(live.check(speak, listen, "मुझे साढ़े तीन लाख चाहिए"), answer())
    assert heard.words == "मुझे साढ़े तीन लाख चाहिए"
    assert heard.first_sound_ms > 0 and 0 < heard.words_ms < 3000
