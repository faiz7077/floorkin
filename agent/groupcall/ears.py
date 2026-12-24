"""One person's microphone: voice detection for speed, speech-to-text for words.

Voice detection runs here for free, all the time. Speech-to-text costs money for every minute it
listens, so it is only open while someone talks and for a short while after.
"""

import asyncio
import logging
from collections import deque
from collections.abc import Callable

from livekit import rtc
from livekit.agents import stt as stt_api
from livekit.agents import vad as vad_api

from .conductor import Conductor

log = logging.getLogger("groupcall")
STT_IDLE_SECONDS = 5.0  # LiveKit limits how many can be open at once (5 on the free plan)
PREROLL_SECONDS = 1.0  # sound kept from just before speech was noticed, so no word is lost


class Words:
    """Speech-to-text that opens when speech starts and closes after a silence."""

    def __init__(self, person: str, conductor: Conductor, open_stt: Callable):
        self.person, self.conductor, self.open_stt = person, conductor, open_stt
        self._recent: deque[rtc.AudioFrame] = deque()
        self._stream = None
        self._reader: asyncio.Task | None = None
        self._talking = False
        self._silence = 0.0

    def push(self, frame: rtc.AudioFrame) -> None:
        if self._stream:
            self._stream.push_frame(frame)
            self._silence = 0.0 if self._talking else self._silence + frame.duration
            if self._silence > STT_IDLE_SECONDS:
                self.close()
            return
        self._recent.append(frame)
        while len(self._recent) * frame.duration > PREROLL_SECONDS:
            self._recent.popleft()

    def start(self) -> None:
        self._talking, self._silence = True, 0.0
        if self._stream:
            return
        self._stream = self.open_stt()
        for frame in self._recent:
            self._stream.push_frame(frame)
        self._recent.clear()
        self._reader = asyncio.create_task(self._read(self._stream))

    def stop(self) -> None:
        self._talking = False

    def close(self) -> None:
        self._stream = None
        if self._reader:
            self._reader.cancel()

    async def aclose(self) -> None:
        self.close()
        if self._reader:
            await asyncio.gather(self._reader, return_exceptions=True)

    async def _read(self, stream) -> None:
        try:
            async for event in stream:
                if not event.alternatives or not event.alternatives[0].text.strip():
                    continue
                if event.type == stt_api.SpeechEventType.INTERIM_TRANSCRIPT:
                    self.conductor.interim(self.person, event.alternatives[0].text)
                elif event.type == stt_api.SpeechEventType.FINAL_TRANSCRIPT:
                    self.conductor.final(self.person, event.alternatives[0].text)
        except Exception as e:
            log.warning("speech-to-text failed for one person: %r", e)
            self.conductor.trouble("hear", e)
        finally:
            if self._stream is stream:  # the next time they speak opens a new one
                self._stream = None
            await stream.aclose()


async def listen(track: rtc.Track, person: str, conductor: Conductor, vad, open_stt: Callable) -> None:
    audio = rtc.AudioStream.from_track(track=track, sample_rate=16000, num_channels=1)
    voices, words = vad.stream(), Words(person, conductor, open_stt)

    async def feed() -> None:
        async for event in audio:
            voices.push_frame(event.frame)
            words.push(event.frame)

    async def detect() -> None:
        async for event in voices:
            if event.type == vad_api.VADEventType.START_OF_SPEECH:
                words.start()
                conductor.speech_start(person)
            elif event.type == vad_api.VADEventType.END_OF_SPEECH:
                words.stop()
                conductor.speech_end(person)

    tasks = [asyncio.create_task(c()) for c in (feed, detect)]
    try:
        # The first to finish means the mic is gone, or voice detection failed.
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
