"""A short live check of Gnani, without a microphone or LiveKit. It uses paid API calls.

    uv run python -m agent.check hi-IN

It speaks two sentences with the configured voice, plays each into speech to text, and prints what
came back with the delays. The second sentence has an amount in digits, to hear how it is read out.
"""

import argparse
import asyncio
import sys
import time
from typing import NamedTuple

from livekit import rtc
from livekit.agents import stt
from livekit.plugins import gnani

from agent.contract import Language
from agent.settings import SetupError, load_settings
from agent.speech import make_stt, make_tts

SENTENCES = {
    Language.en_IN: (
        "I need three lakh fifty thousand rupees",
        "You need ₹3,50,000. Is that right?",
    ),
    Language.hi_IN: ("मुझे साढ़े तीन लाख चाहिए", "आपको ₹3,50,000 का लोन चाहिए। क्या यह सही है?"),
    Language.mr_IN: ("मला साडेतीन लाख हवे आहेत", "तुम्हाला ₹3,50,000 कर्ज हवं आहे. बरोबर आहे का?"),
}
LISTEN_SECONDS = 8


class Heard(NamedTuple):
    words: str
    first_sound_ms: int
    words_ms: int  # from the end of speech to the transcript


async def speak(tts: gnani.TTS, text: str) -> tuple[list[rtc.AudioFrame], int]:
    started, first, frames = time.perf_counter(), 0.0, []
    async with tts.stream() as stream:
        stream.push_text(text)
        stream.end_input()
        async for audio in stream:
            first = first or time.perf_counter()
            frames.append(audio.frame)
    return frames, round((first - started) * 1000)


async def listen(stt_: gnani.STT, frames: list[rtc.AudioFrame]) -> tuple[str, int]:
    """Play the audio in real time, then silence until the words arrive."""
    spoken_until = 0.0

    async def play(stream: stt.RecognizeStream) -> None:
        nonlocal spoken_until
        for frame in frames:
            stream.push_frame(frame)
            await asyncio.sleep(frame.duration)
        spoken_until = time.perf_counter()
        rate = frames[0].sample_rate
        silence = rtc.AudioFrame(bytes(rate // 50 * 2), rate, 1, rate // 50)
        while True:
            stream.push_frame(silence)
            await asyncio.sleep(silence.duration)

    words, came = "", 0.0
    async with stt_.stream() as stream:
        playing = asyncio.create_task(play(stream))
        try:
            async with asyncio.timeout(sum(f.duration for f in frames) + LISTEN_SECONDS):
                async for event in stream:
                    if event.type == stt.SpeechEventType.FINAL_TRANSCRIPT:
                        words = f"{words} {event.alternatives[0].text}".strip()
                        came = time.perf_counter()
                    if event.type == stt.SpeechEventType.END_OF_SPEECH and spoken_until:
                        break
        except TimeoutError:
            pass
        finally:
            playing.cancel()
    return words, round((came - spoken_until) * 1000) if words else 0


async def check(tts: gnani.TTS, stt_: gnani.STT, text: str) -> Heard:
    frames, first_sound = await speak(tts, text)
    words, delay = await listen(stt_, frames) if frames else ("", 0)
    return Heard(words, first_sound, delay)


async def run(language: Language) -> bool:
    settings = load_settings(needed=("gnani_api_key",))
    print(f"{language}: {settings.gnani_stt_model}, {settings.gnani_tts_voice}")
    good = True
    for text in SENTENCES[language]:
        heard = await check(make_tts(settings, language), make_stt(settings, language), text)
        good = good and bool(heard.words)
        print(f"  said   {text}")
        print(f"  heard  {heard.words or 'NOTHING'}")
        print(f"         sound after {heard.first_sound_ms} ms, words after {heard.words_ms} ms")
    return good


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description="Live check of Gnani speech. Uses paid API calls.")
    parser.add_argument("language", choices=[language.value for language in Language])
    try:
        good = asyncio.run(run(Language(parser.parse_args().language)))
    except SetupError as error:
        sys.exit(str(error))
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
