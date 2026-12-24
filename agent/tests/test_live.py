"""The real conductor and mouth, with fake voice, model and speaker."""

import asyncio
import json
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
    def __init__(self):
        self.voice, self.said = None, []

    def update_options(self, voice):
        self.voice = voice

    def stream(tts):
        class Stream:
            voice, text = tts.voice, ""
            def push_text(s, text): s.text += text
            def end_input(s): tts.said.append((s.voice, s.text))
            async def __aenter__(s): return s
            async def __aexit__(s, *_): pass
            async def __aiter__(s):
                for _ in s.text.split():  # 100 ms of audio per word
                    data = np.full(RATE // 10, 8000, np.int16).tobytes()
                    yield type("A", (), {"frame": rtc.AudioFrame(data, RATE, 1, RATE // 10)})
        return Stream()


class FakeBrain:
    def __init__(self, text="One two three four five six. Seven eight nine ten.", fail=False):
        self.text, self.fail = text, fail

    async def judge(self, lines, people):
        return Verdict("none", None, 1.0, "people talking")

    async def notes(self, lines):
        if self.fail:
            raise RuntimeError("model down")
        return "Summary"

    async def reply(self, agent, reason, lines, people):
        if self.fail:
            raise RuntimeError("model down")
        for word in self.text.split(" "):
            yield word + " "


class Call:
    def __init__(self, **kw):
        self.events, self.source = [], FakeSource()
        self.tts = FakeTTS()  # shared, as in a real call
        mouths = {n: Mouth(self.tts, self.source, f"{n} voice") for n in ("Nova", "Rex")}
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


async def test_typed_messages_get_answers():
    async with Call(text="Short.") as call:
        call.c.typed("Asha", "  Nova,\n count. ")
        call.c.typed("Asha", "flood")  # too soon after the last one
        await call.until(type="line", speaker="Nova")
        assert [e["text"] for e in call.events if e["type"] == "line"] == ["Nova, count.", "Short."]


async def test_snapshot_always_fits_in_one_message():
    async with Call() as call:
        call.c.set_muted(True)
        for i in range(60):
            call.c.final("Asha", f"{i} " + "x" * 490)
        call.c.snapshot()
        shot = [e for e in call.events if e["type"] == "snapshot"][-1]
        assert len(json.dumps(shot)) < 15_000
        assert shot["lines"][-1]["id"] == 59 and len(shot["lines"]) > 10


async def test_notes_are_shared_and_failures_are_explained():
    async with Call() as call:
        call.c.write_notes()  # nothing said yet
        assert not [e for e in call.events if e["type"] == "notes"]
        call.c.final("Asha", "I'll book the hall.")
        call.c.write_notes()
        await call.until(type="notes", text="Summary", busy=False)
        call.c.brain.fail = True
        call.c.write_notes()
        await call.until(type="trouble", code="notes")
        await asyncio.sleep(0.02)
        last = [e for e in call.events if e["type"] == "notes"][-1]
        assert last["text"] == "Summary" and not last["busy"]  # the old notes stay


async def test_each_ai_keeps_its_own_voice_on_the_shared_connection():
    async with Call(text="Short answer.") as call:
        for name in ("Nova", "Rex", "Nova"):
            call.tts.said.clear()
            call.c.typed("Asha", f"{name}, what do you think?")
            for _ in range(300):
                if call.tts.said:
                    break
                await asyncio.sleep(0.01)
            assert call.tts.said == [(f"{name} voice", "Short answer.")]
            await asyncio.sleep(0.6)
