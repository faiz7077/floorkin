"""One person's microphone: voice detection for speed, speech-to-text for words."""

import asyncio

from livekit import rtc
from livekit.agents import stt as stt_api
from livekit.agents import vad as vad_api

from .conductor import Conductor


async def listen(track: rtc.Track, person: str, conductor: Conductor, vad, stt) -> None:
    audio = rtc.AudioStream.from_track(track=track, sample_rate=16000, num_channels=1)
    voices, words = vad.stream(), stt.stream()

    async def feed() -> None:
        async for event in audio:
            voices.push_frame(event.frame)
            words.push_frame(event.frame)

    async def detect() -> None:
        async for event in voices:
            if event.type == vad_api.VADEventType.START_OF_SPEECH:
                conductor.speech_start(person)
            elif event.type == vad_api.VADEventType.END_OF_SPEECH:
                conductor.speech_end(person)

    async def transcribe() -> None:
        async for event in words:
            if not event.alternatives or not event.alternatives[0].text.strip():
                continue
            if event.type == stt_api.SpeechEventType.INTERIM_TRANSCRIPT:
                conductor.interim(person, event.alternatives[0].text)
            elif event.type == stt_api.SpeechEventType.FINAL_TRANSCRIPT:
                conductor.final(person, event.alternatives[0].text)

    tasks = [asyncio.create_task(c()) for c in (feed, detect, transcribe)]
    try:
        # The first to finish means the mic is gone, or a service failed.
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(
            voices.aclose(), words.aclose(), audio.aclose(), return_exceptions=True
        )
        conductor.speech_end(person)
