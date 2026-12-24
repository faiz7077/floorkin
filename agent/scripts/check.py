"""Try every live service once, using a few cents of credit.

Run from agent/:  uv run python -m scripts.check
"""

import asyncio
import time

import aiohttp
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import inference
from livekit.agents.stt import SpeechEventType

from groupcall.brain import Brain
from groupcall.floor import Line
from groupcall.prompts import PERSONAS

PEOPLE = ["Asha", "Ben", "Priya"]
# (conversation, acceptable kinds)
CASES = [
    ("Asha: Nova, how far is the moon?|Nova: About 384,000 kilometres.|Asha: And the sun?", {"addressed"}),
    ("Nova: Postgres would be my pick.|Ben: Why not MySQL?", {"addressed"}),
    ("Rex: That deadline is not realistic.|Asha: Okay, what would be realistic then?", {"addressed"}),
    ("Ben: Does anyone know what a B-tree is?", {"open"}),
    ("Asha: What's a good way to split rent when the rooms are different sizes?", {"open"}),
    ("Asha: I finished the slides.|Ben: Nice, can you send them?", {"none"}),
    ("Ben: Did you eat yet?", {"none"}),
    ("Priya: Honestly I'm so tired today.", {"none"}),
    ("Asha: Are you free on Friday?|Priya: I think so, let me check.", {"none"}),
    ("Nova: The train takes three hours.|Asha: Ben, should we just drive?|Ben: Yeah, I can take my car.", {"none"}),
    ("Ben: Nova was pretty useful yesterday.", {"none"}),
    ("Asha: Yaar kal ka plan kya hai, tum log aa rahe ho?", {"none"}),
]


def lines(text: str) -> list[Line]:
    split = [row.split(": ", 1) for row in text.split("|")]
    return [Line(i, who, said, who in ("Nova", "Rex")) for i, (who, said) in enumerate(split)]


async def check_judge(brain: Brain) -> None:
    async def one(text: str, wanted: set[str]):
        began = time.monotonic()
        try:
            v = await brain.judge(lines(text), PEOPLE)
            got, extra = v.kind, f"{v.agent or '-'} {v.confidence:.2f} {v.reason}"
        except Exception as e:
            got, extra = "ERROR", repr(e)[:150]
        return got in wanted, time.monotonic() - began, got, extra, text

    results = []
    for i in range(0, len(CASES), 3):  # a few at a time, so the timings stay realistic
        results += await asyncio.gather(*(one(*c) for c in CASES[i : i + 3]))
    for ok, secs, got, extra, text in results:
        print(f"  {'ok ' if ok else 'BAD'} {secs:4.1f}s {got:9} {extra} <- {text.split('|')[-1]}")
    times = sorted(r[1] for r in results)
    print(f"judge: {sum(r[0] for r in results)}/{len(results)} right, typical {times[len(times) // 2]:.1f}s, slowest {times[-1]:.1f}s")


async def check_reply(brain: Brain) -> None:
    for agent, text in [
        ("Nova", "Asha: Nova, what's the capital of Australia?"),
        ("Rex", "Ben: Let's rewrite the whole app this weekend.|Ben: Rex, what do you think?"),
        ("Nova", "Asha: Nova, hum log Goa kab jaaye, December ya March?"),
    ]:
        began, first, reply = time.monotonic(), None, ""
        async for part in brain.reply(agent, "called by name", lines(text), PEOPLE):
            first = first or time.monotonic() - began
            reply += part
        print(f"  {agent}: first words {first or 0:.1f}s, done {time.monotonic() - began:.1f}s: {reply}")


async def check_speech(http: aiohttp.ClientSession) -> None:
    said = "Nova, what do you think about this plan?"
    frames: list[rtc.AudioFrame] = []
    for persona in PERSONAS:
        began, first = time.monotonic(), None
        tts = inference.TTS("cartesia/sonic-3", voice=persona.voice, http_session=http)
        async with tts.synthesize(said) as stream:
            made = []
            async for audio in stream:
                first = first or time.monotonic() - began
                made.append(audio.frame)
        frames = frames or made
        print(f"  {persona.name}'s voice: first sound {first:.1f}s, {sum(f.duration for f in made):.1f}s of audio")

    stt = inference.STT("deepgram/nova-3", language="multi", http_session=http)
    stream = stt.stream()
    ended = 0.0

    async def feed() -> None:
        nonlocal ended
        for frame in frames:
            stream.push_frame(frame)
            await asyncio.sleep(frame.duration)
        ended = time.monotonic()
        quiet = rtc.AudioFrame.create(frames[0].sample_rate, 1, frames[0].sample_rate // 50)
        for _ in range(100):
            stream.push_frame(quiet)
            await asyncio.sleep(0.02)
        stream.end_input()

    task = asyncio.create_task(feed())
    async for event in stream:
        if event.type == SpeechEventType.FINAL_TRANSCRIPT and event.alternatives[0].text:
            late = time.monotonic() - ended if ended else 0
            print(f"  heard: {event.alternatives[0].text!r} ({late:.1f}s after the audio ended)")
    await task
    await stream.aclose()


async def main() -> None:
    load_dotenv()
    brain = Brain(PERSONAS)
    async with aiohttp.ClientSession() as http:
        for name, check in (("judge", check_judge(brain)), ("reply", check_reply(brain)), ("speech", check_speech(http))):
            print(f"--- {name}")
            try:
                async with asyncio.timeout(45):
                    await check
            except Exception as e:
                print(f"  FAILED: {e!r}"[:400])


asyncio.run(main())
