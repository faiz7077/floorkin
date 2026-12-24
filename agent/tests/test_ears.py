"""Speech-to-text should be open only when needed, and never lose words."""

import asyncio
from types import SimpleNamespace as NS

import pytest
from livekit import rtc
from livekit.agents import APIStatusError
from livekit.agents.stt import SpeechEventType

from groupcall.brain import WithBackup, out_of_credit
from groupcall.ears import Words

FRAME = rtc.AudioFrame.create(16000, 1, 160)  # 10 ms


class FakeStream:
    def __init__(self, error=None):
        self.frames, self.events, self.error, self.closed = 0, asyncio.Queue(), error, False

    def push_frame(self, frame): self.frames += 1

    async def __aiter__(self):
        if self.error:
            raise self.error
        while True:
            yield await self.events.get()

    async def aclose(self): self.closed = True


class FakeSTT:
    def __init__(self, *errors): self.streams, self.errors = [], list(errors)

    def stream(self):
        self.streams.append(FakeStream(self.errors.pop(0) if self.errors else None))
        return self.streams[-1]


class Log:
    def __init__(self): self.said, self.problems = [], []
    def final(self, person, text): self.said.append((person, text))
    def interim(self, person, text): pass
    def trouble(self, what, e): self.problems.append(what)


async def test_silence_costs_nothing_and_early_sound_is_kept():
    stt = FakeSTT()
    words = Words("Asha", Log(), stt.stream)
    for _ in range(500):
        words.push(FRAME)
    assert not stt.streams
    words.start()
    assert 95 <= stt.streams[0].frames <= 100  # the last second came along


async def test_closes_after_a_silence_and_opens_again():
    stt, log = FakeSTT(), Log()
    words = Words("Asha", log, stt.stream)
    words.start()
    stt.streams[0].events.put_nowait(NS(type=SpeechEventType.FINAL_TRANSCRIPT, alternatives=[NS(text="Hello.")]))
    await asyncio.sleep(0)
    words.stop()
    for _ in range(400):
        words.push(FRAME)
    await asyncio.sleep(0.01)
    assert not stt.streams[0].closed and log.said == [("Asha", "Hello.")]
    for _ in range(110):
        words.push(FRAME)
    await asyncio.sleep(0.01)
    assert stt.streams[0].closed
    words.start()
    assert len(stt.streams) == 2
    await words.aclose()


async def test_a_long_speech_is_never_closed():
    stt = FakeSTT()
    words = Words("Asha", Log(), stt.stream)
    words.start()
    for _ in range(3000):
        words.push(FRAME)
    assert len(stt.streams) == 1 and stt.streams[0].frames == 3000
    await words.aclose()


async def test_failure_is_reported_and_the_next_sentence_works():
    stt, log = FakeSTT(RuntimeError("down")), Log()
    words = Words("Asha", log, stt.stream)
    words.start()
    await asyncio.sleep(0.01)
    assert log.problems == ["hear"]
    words.push(FRAME)
    words.start()
    assert len(stt.streams) == 2
    await words.aclose()


class Model:
    def __init__(self, *parts): self.parts = parts

    async def stream(self, *_):
        for part in self.parts:
            if isinstance(part, Exception):
                raise part
            yield part


async def say(*models): return "".join([t async for t in WithBackup(*models).stream("", "", 1)])


async def test_backup_model():
    assert await say(Model(RuntimeError()), Model("hi")) == "hi"
    with pytest.raises(RuntimeError):  # half a reply was already spoken: don't start another
        await say(Model("a", RuntimeError()), Model("hi"))
    broke = APIStatusError("Inference credits exceeded", status_code=429)
    assert out_of_credit(broke) and not out_of_credit(APIStatusError("rpm limit", status_code=429))
    with pytest.raises(APIStatusError):
        await say(Model(broke), Model("hi"))
