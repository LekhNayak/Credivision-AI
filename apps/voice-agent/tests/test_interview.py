"""What the voice worker does, without LiveKit, Gnani or a network (VOI-02 to VOI-08)."""

import asyncio
import functools
import uuid

import pytest

from agent.api import ApiDown, ApiRefused
from agent.contract import InternalInterviewView, InterviewStatus, Language, TurnResponse
from agent.interview import Interview


class FakeVoice:
    def __init__(self, *, sound: bool = True, online: bool = True) -> None:
        self.sound, self.online = sound, online
        self.did: list[object] = []

    async def say(self, text: str) -> bool:
        self.did.append(("say", text))
        return self.sound

    async def wait_until_quiet(self) -> None:
        self.did.append("quiet")

    def interrupt(self) -> None:
        self.did.append("interrupt")

    def set_language(self, language: Language) -> None:
        self.did.append(("language", language.value))

    def restart_listening(self) -> None:
        self.did.append("new stream")

    async def reachable(self) -> bool:
        return self.online

    async def set_status(self, status: str) -> None:
        self.did.append(("status", status))

    async def leave(self) -> None:
        self.did.append("leave")

    @property
    def said(self) -> list[str]:
        return [item[1] for item in self.did if isinstance(item, tuple) and item[0] == "say"]

    @property
    def statuses(self) -> list[str]:
        return [item[1] for item in self.did if isinstance(item, tuple) and item[0] == "status"]


class FakeApi:
    def __init__(self, *replies: object, status: InterviewStatus = InterviewStatus.ACTIVE) -> None:
        self.replies, self.status = list(replies), status
        self.turns: list[tuple[str, str, Language]] = []

    async def current(self) -> InternalInterviewView:
        return InternalInterviewView(
            id=uuid.uuid4(),
            status=self.status,
            language=Language.hi_IN,
            reply_key="ask.applicant_name",
            reply_text="नमस्ते! आपका नाम?",
            recording=True,
        )

    async def turn(self, client_turn_id: str, text: str, language: Language) -> TurnResponse:
        self.turns.append((client_turn_id, text, language))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        assert isinstance(reply, TurnResponse)
        return reply


def reply(text: str = "अगला सवाल", **changes: object) -> TurnResponse:
    values = {
        "reply_key": "ask.applicant_dob",
        "reply_text": text,
        "reply_language": Language.hi_IN,
        "accepted_fields": [],
        "needs_clarification": [],
        "progress": {"completed": 1, "total": 13},
        "done": False,
        "handoff": False,
    }
    return TurnResponse.model_validate(values | changes)


async def started(api: FakeApi, voice: FakeVoice) -> Interview:
    interview = Interview(api, voice)
    await interview.start()
    return interview


def run(test):  # type: ignore[no-untyped-def]
    """Run an async test, so no plugin is needed."""

    @functools.wraps(test)
    def wrapper(*args, **kw):  # type: ignore[no-untyped-def]
        asyncio.run(test(*args, **kw))

    return wrapper


@run
async def test_VOI_05_the_language_and_the_first_words_come_from_the_api():
    voice = FakeVoice()
    await started(FakeApi(), voice)
    assert voice.did == [("language", "hi-IN"), ("say", "नमस्ते! आपका नाम?")]


@run
async def test_VOI_02_each_final_transcript_goes_to_the_engine_and_the_reply_is_spoken():
    voice, api = FakeVoice(), FakeApi(reply("जन्मतिथि?"), reply("कोर्स?"))
    interview = await started(api, voice)
    await interview.heard("मेरा नाम आशा राव है")
    await interview.heard("पंद्रह अगस्त")
    assert [turn[1:] for turn in api.turns] == [
        ("मेरा नाम आशा राव है", Language.hi_IN),
        ("पंद्रह अगस्त", Language.hi_IN),
    ]
    assert api.turns[0][0] != api.turns[1][0]
    assert voice.said[1:] == ["जन्मतिथि?", "कोर्स?"]


@run
async def test_VOI_02_an_empty_transcript_is_not_sent():
    voice, api = FakeVoice(), FakeApi()
    await (await started(api, voice)).heard("  ")
    assert api.turns == []


@run
async def test_VOI_05_a_language_change_is_followed():
    voice = FakeVoice()
    interview = await started(FakeApi(reply(reply_language=Language.mr_IN)), voice)
    await interview.heard("हाँ")
    assert ("language", "mr-IN") in voice.did
    assert voice.did.index(("language", "mr-IN")) < voice.did.index(("say", "अगला सवाल"))


@pytest.mark.parametrize("ending", [{"done": True}, {"handoff": True}, {"reply_key": "stopped"}])
@run
async def test_VOI_02_the_call_ends_after_the_last_words(ending):
    voice = FakeVoice()
    interview = await started(FakeApi(reply("धन्यवाद", **ending)), voice)
    await interview.heard("हाँ")
    assert voice.did[-4:] == [("say", "धन्यवाद"), "quiet", ("status", "ended"), "leave"]
    await interview.heard("hello?")  # nothing happens after the end
    await interview.listening_failed(can_retry=True)
    assert voice.did[-1] == "leave"


@run
async def test_VOI_06_an_ended_interview_is_not_continued():
    voice = FakeVoice()
    await started(FakeApi(status=InterviewStatus.ENDED), voice)
    assert voice.did == [("status", "ended"), "leave"]


@run
async def test_VOI_06_coming_back_repeats_the_current_question():
    voice = FakeVoice()
    interview = await started(FakeApi(), voice)
    await interview.start()
    assert len(voice.said) == 2


@run
async def test_VOI_04_speech_interrupts_the_agent():
    voice = FakeVoice()
    interview = await started(FakeApi(reply()), voice)
    interview.speech_started(agent_was_speaking=True)
    assert voice.did[-1] == "interrupt"
    interview.transcript_came()
    await interview.speech_ended()
    await interview.heard("हाँ")
    assert voice.said == ["नमस्ते! आपका नाम?", "अगला सवाल"]


@run
async def test_VOI_04_a_cough_does_not_lose_the_question():
    voice = FakeVoice()
    interview = await started(FakeApi(), voice)
    interview.speech_started(agent_was_speaking=True)
    await interview.speech_ended()  # no words came out of it
    assert voice.said == ["नमस्ते! आपका नाम?"] * 2
    interview.speech_started(agent_was_speaking=False)
    await interview.speech_ended()
    assert len(voice.said) == 2


@run
async def test_VOI_07_a_failed_stream_is_replaced_and_the_question_repeated():
    voice = FakeVoice()
    interview = await started(FakeApi(reply("कोर्स?")), voice)
    await interview.heard("आशा")
    await interview.listening_failed(can_retry=True)
    assert voice.did[-2:] == ["new stream", ("say", "कोर्स?")]
    assert "unavailable" not in voice.statuses


@run
async def test_VOI_08_repeated_failures_offer_chat():
    voice = FakeVoice()
    interview = await started(FakeApi(), voice)
    for _ in range(3):
        await interview.listening_failed(can_retry=True)
    assert voice.did.count("new stream") == 2
    assert voice.did[-2:] == [("status", "unavailable"), "leave"]


@run
async def test_VOI_08_failures_far_apart_do_not_add_up():
    clock = [0.0]
    voice = FakeVoice()
    interview = Interview(FakeApi(), voice, clock=lambda: clock[0])
    await interview.start()
    for _ in range(5):
        clock[0] += 61
        await interview.listening_failed(can_retry=True)
    assert voice.did.count("new stream") == 5


@run
async def test_VOI_08_a_rejected_key_offers_chat_at_once():
    voice = FakeVoice()
    interview = await started(FakeApi(), voice)
    await interview.listening_failed(can_retry=False)
    assert voice.statuses == ["unavailable"] and "new stream" not in voice.did


@run
async def test_VOI_08_an_unreachable_speech_service_offers_chat_before_the_first_word():
    voice = FakeVoice(online=False)
    await started(FakeApi(), voice)
    assert voice.did == [("status", "unavailable"), "leave"]


@run
async def test_VOI_08_no_sound_offers_chat():
    voice = FakeVoice(sound=False)
    await started(FakeApi(), voice)
    assert voice.statuses == ["unavailable"]
    other = FakeVoice()
    await (await started(FakeApi(), other)).speaking_failed()
    assert other.statuses == ["unavailable"]


@run
async def test_INT_13_a_lost_reply_is_asked_for_again_with_the_same_id():
    voice, api = FakeVoice(), FakeApi(ApiDown(), reply("जन्मतिथि?"))
    interview = await started(api, voice)
    await interview.heard("आशा राव")
    assert api.turns[0][0] == api.turns[1][0]
    assert voice.said[-1] == "जन्मतिथि?"


@run
async def test_VOI_08_a_dead_api_offers_chat():
    voice = FakeVoice()
    interview = await started(FakeApi(ApiDown(), ApiDown()), voice)
    await interview.heard("आशा राव")
    assert voice.did[-2:] == [("status", "unavailable"), "leave"]


@pytest.mark.parametrize("code", ["INTERVIEW_ENDED", "CONSENT_REQUIRED", "NOT_FOUND"])
@run
async def test_VOI_05_a_session_closed_elsewhere_ends_the_call(code):
    voice = FakeVoice()
    interview = await started(FakeApi(ApiRefused(code)), voice)
    await interview.heard("आशा राव")
    assert voice.did[-2:] == [("status", "ended"), "leave"]


@pytest.mark.parametrize("code", ["RATE_LIMITED", "TURN_IN_PROGRESS"])
@run
async def test_SEC_06_a_busy_engine_repeats_the_question(code):
    voice = FakeVoice()
    interview = await started(FakeApi(ApiRefused(code)), voice)
    await interview.heard("आशा राव")
    assert voice.said == ["नमस्ते! आपका नाम?"] * 2
