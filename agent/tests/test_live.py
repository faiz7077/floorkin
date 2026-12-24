"""The real conductor and mouth, with fake voice, model and speaker."""

import asyncio
import time

import numpy as np
from livekit import rtc

from groupcall.conductor import Conductor
from groupcall.floor import Verdict
from groupcall.mouth import Mouth

RATE = 24000


class FakeSource:
    """Plays in real time, like a WebRTC track with a 200 ms buffer."""

    def __init__(self):
        self.until, self.samples = 0.0, []

    @property
    def queued_duration(self):
        return max(0.0, self.until - time.monotonic())

    async def capture_frame(self, frame):
        self.samples.append(np.frombuffer(frame.data, np.int16).max())
        self.until = max(self.until, time.monotonic()) + frame.duration
        await asyncio.sleep(max(0, self.queued_duration - 0.2))

    def clear_queue(self):
        self.until = 0.0

    async def wait_for_playout(self):
        await asyncio.sleep(self.queued_duration)


class FakeTTS:
    def synthesize(self, text):
        class Stream:
            async def __aenter__(s): return s
            async def __aexit__(s, *_): pass
            async def __aiter__(s):
                for _ in text.split():  # 100 ms of audio per word
                    data = np.full(RATE // 10, 8000, np.int16).tobytes()
                    yield type("A", (), {"frame": rtc.AudioFrame(data, RATE, 1, RATE // 10)})
        return Stream()


class FakeBrain:
    def __init__(self, text="One two three four five six. Seven eight nine ten.", fail=False):
        self.text, self.fail = text, fail

    async def judge(self, lines, people):
        return Verdict("none", None, 1.0, "people talking")

    async def reply(self, agent, reason, lines, people):
        if self.fail:
            raise RuntimeError("model down")
        for word in self.text.split(" "):
            yield word + " "


class Call:
    def __init__(self, **kw):
        self.events, self.source = [], FakeSource()
        mouths = {n: Mouth(FakeTTS(), self.source) for n in ("Nova", "Rex")}
        self.c = Conductor(["Nova", "Rex"], FakeBrain(**kw), mouths, self.events.append, tick=0.01)

    async def __aenter__(self):
        self.loop = asyncio.create_task(self.c.run())
        for p in ("Asha", "Ben"):
            self.c.join(p)
        return self

    async def __aexit__(self, *_):
        self.loop.cancel()
        await self.c.aclose()

    def say(self, person, text):
        self.c.speech_start(person)
        self.c.speech_end(person)
        self.c.final(person, text)

    async def until(self, **match):
        async with asyncio.timeout(4):
            while not any(match.items() <= e.items() for e in self.events):
                await asyncio.sleep(0.005)

    def ai_lines(self):
        return [e for e in self.events if e["type"] == "line" and e["ai"]]


async def test_full_reply_is_recorded():
    async with Call() as call:
        call.say("Asha", "Nova, count.")
        await call.until(type="line", ai=True)
        assert call.ai_lines()[0]["text"] == "One two three four five six. Seven eight nine ten."
        assert not call.ai_lines()[0]["cut"]


async def test_interruption_is_fast_and_only_heard_words_are_kept():
    async with Call() as call:
        call.say("Asha", "Nova, count.")
        await call.until(type="state", state="speaking")
        await asyncio.sleep(0.35)
        began = time.monotonic()
        call.c.interim("Ben", "no that's wrong")
        await call.until(type="line", ai=True)
        assert time.monotonic() - began < 0.1
        assert call.ai_lines()[0]["cut"]
        assert call.ai_lines()[0]["text"] in ("One two", "One two three", "One two three four")


async def test_volume_drops_while_someone_makes_a_sound():
    async with Call() as call:
        call.say("Asha", "Nova, count.")
        await call.until(type="state", state="speaking")
        call.c.speech_start("Ben")
        await asyncio.sleep(0.2)
        assert call.source.samples[0] == 8000 and call.source.samples[-1] == 2000
        call.c.speech_end("Ben")
        await call.until(type="line", ai=True)
        assert call.source.samples[-1] == 8000 and not call.ai_lines()[0]["cut"]


async def test_second_agent_follows_the_first():
    async with Call(text="Short.") as call:
        call.say("Asha", "Nova and Rex, debate this.")
        await call.until(type="line", speaker="Rex")
        assert [e["speaker"] for e in call.ai_lines()] == ["Nova", "Rex"]


async def test_a_failing_model_frees_the_floor():
    async with Call(fail=True) as call:
        call.say("Asha", "Nova, count.")
        await call.until(type="decision", outcome="error")
        await asyncio.sleep(0.05)
        assert call.c.fm.active is None
