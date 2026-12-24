"""One AI participant's voice: text in, audio out, able to stop instantly."""

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import numpy as np
from livekit import rtc

from .text import sentences

DUCK_GAIN = 0.25
CHARS_PER_SECOND = 15  # only used to estimate a sentence whose audio is incomplete


@dataclass
class _Sentence:
    text: str
    seconds: float = 0.0  # synthesised so far
    played: float = 0.0
    done: bool = False


def heard_part(s: _Sentence) -> str:
    total = s.seconds if s.done else max(s.seconds, len(s.text) / CHARS_PER_SECOND)
    if total <= 0 or s.played <= 0:
        return ""
    words = s.text.split()
    return " ".join(words[: int(len(words) * min(1.0, s.played / total) + 0.01)])


class Mouth:
    def __init__(self, tts, source: rtc.AudioSource, voice: str):
        self.tts = tts  # shared by every AI in the call
        self.voice = voice
        self.source = source
        self.gain = 1.0
        self._stop = asyncio.Event()
        self._current: _Sentence | None = None

    def duck(self, on: bool) -> None:
        self.gain = DUCK_GAIN if on else 1.0

    def stop(self) -> None:
        if self._stop.is_set():
            return
        if self._current:
            self._current.played -= self.source.queued_duration
        self._stop.set()
        self.source.clear_queue()

    def reset(self) -> None:
        """Call before each turn, so a stop during 'thinking' is not lost."""
        self._stop.clear()
        self._current = None
        self.gain = 1.0

    async def speak(
        self, text: AsyncIterator[str], on_start: Callable[[], None]
    ) -> tuple[str, bool]:
        """Play the text. Returns (what was heard, was it interrupted)."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        play = asyncio.create_task(self._play(queue, on_start))
        produce = asyncio.create_task(self._produce(text, queue))
        stopped = asyncio.create_task(self._stop.wait())
        try:
            await asyncio.wait({play, stopped}, return_when=asyncio.FIRST_COMPLETED)
            if self._stop.is_set():
                heard = [s.text for s in self._finished]
                if self._current and self._current not in self._finished:
                    heard.append(heard_part(self._current))
                return " ".join(h for h in heard if h), True
            play.result()
            produce.result()
            return " ".join(s.text for s in self._finished), False
        finally:
            for task in (play, produce, stopped):
                task.cancel()
            await asyncio.gather(play, produce, stopped, return_exceptions=True)

    async def _produce(self, text: AsyncIterator[str], queue: asyncio.Queue) -> None:
        try:
            buffer = ""
            async for delta in text:
                buffer += delta
                ready, buffer = sentences(buffer)
                for sentence in ready:
                    await self._synthesise(sentence, queue)
            if buffer.strip():
                await self._synthesise(buffer.strip(), queue)
        finally:
            await queue.put(None)

    async def _synthesise(self, sentence: str, queue: asyncio.Queue) -> None:
        item = _Sentence(sentence)
        # A stream keeps the voice it was opened with, so another AI can use the same connection next.
        self.tts.update_options(voice=self.voice)
        async with self.tts.stream() as stream:
            stream.push_text(sentence)
            stream.end_input()
            async for audio in stream:
                item.seconds += audio.frame.duration
                await queue.put((item, audio.frame))
        item.done = True
        await queue.put((item, None))

    async def _play(self, queue: asyncio.Queue, on_start: Callable[[], None]) -> None:
        self._finished: list[_Sentence] = []
        started = False
        while (entry := await queue.get()) is not None:
            item, frame = entry
            if frame is None:
                self._finished.append(item)
                continue
            self._current = item
            for piece in self._pieces(frame):
                if self._stop.is_set():
                    return
                await self.source.capture_frame(piece)
                item.played += piece.duration
                if not started:
                    started = True
                    on_start()
        await self.source.wait_for_playout()

    def _pieces(self, frame: rtc.AudioFrame):
        """20 ms slices, so volume changes and stops take effect quickly."""
        samples = np.frombuffer(frame.data, dtype=np.int16)
        size = frame.sample_rate // 50 * frame.num_channels
        for i in range(0, len(samples), size):
            chunk = samples[i : i + size]
            if self.gain != 1.0:
                chunk = (chunk * self.gain).astype(np.int16)
            yield rtc.AudioFrame(
                chunk.tobytes(), frame.sample_rate, frame.num_channels, len(chunk) // frame.num_channels
            )
