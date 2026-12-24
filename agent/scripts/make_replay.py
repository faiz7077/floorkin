"""Record the sample call shown at /replay.

The words are scripted. Every decision comes from the real conductor and floor
manager, run at 10x speed. Run from agent/:  uv run python -m scripts.make_replay
"""

import asyncio
import json
import pathlib
import time

from groupcall.conductor import Conductor
from groupcall.floor import Verdict

SPEED = 10
OUT = pathlib.Path(__file__).parents[2] / "web/public/replay.json"
began = time.monotonic()
log: list[dict] = []


def clock() -> float:
    return (time.monotonic() - began) * SPEED


async def pause(seconds: float) -> None:
    await asyncio.sleep(seconds / SPEED)


def publish(event: dict) -> None:
    if event["type"] == "metric":
        return  # timings here are simulated, so don't show them as real
    log.append({"t": round(clock(), 2), "event": event})


class Brain:
    replies = iter([
        "Go somewhere you can reach in three hours. Lonavala is easy, and it's cheap midweek.",
        "I'd plan it in three parts. First pick the date, then book the villa, then work out who is driving and",
        "Book now. Prices only go up, and a fixed date gets people to commit.",
        "Or you lose the deposit when two people drop out. Get a yes from everyone first.",
    ])
    verdicts = iter([
        Verdict("none", None, 0.95, "Asha is opening the discussion"),
        Verdict("none", None, 0.95, "Ben is sharing an opinion"),
        Verdict("open", "Nova", 0.88, "question to the whole group"),
    ])

    async def judge(self, lines, people):
        await pause(0.4)
        return next(self.verdicts)

    def reply(self, agent, reason, lines, people):
        return next(self.replies)


class Mouth:
    def reset(self):
        self.stopped = False

    def duck(self, on):
        pass

    def stop(self):
        self.stopped = True

    async def speak(self, text, on_start):
        await pause(0.8)
        on_start()
        words = text.split()
        for i in range(len(words)):
            if self.stopped:
                return " ".join(words[:i]), True
            await pause(0.32)
        return text, False


async def main() -> None:
    call = Conductor(["Nova", "Rex"], Brain(), {"Nova": Mouth(), "Rex": Mouth()}, publish, clock, 0.05 / SPEED)
    loop = asyncio.create_task(call.run())
    for person in ("Asha", "Ben", "Priya"):
        call.join(person)

    async def say(person: str, text: str, then: float) -> None:
        call.speech_start(person)
        publish({"type": "speaking", "speaker": person, "on": True})
        words = text.split()
        for i in range(1, len(words) + 1):
            await pause(0.3)
            call.interim(person, " ".join(words[:i]))
        call.speech_end(person)
        publish({"type": "speaking", "speaker": person, "on": False})
        call.final(person, text)
        await pause(then)

    await pause(1)
    await say("Asha", "Okay, we need to plan the team trip.", 0.3)
    await say("Ben", "Honestly I just want somewhere quiet.", 1.5)
    await say("Asha", "Priya, are you free on the 14th?", 1.2)
    await say("Priya", "Yeah.", 1.0)
    await say("Ben", "So where should we even go?", 4.0)
    await say("Asha", "Yeah, right.", 5.0)
    await say("Ben", "Nova, how do we organise it?", 4.5)
    await say("Priya", "Wait, Asha, who has the budget?", 1.5)
    await say("Asha", "Nova and Rex, should we book now or later?", 17)
    loop.cancel()
    await call.aclose()
    OUT.write_text(json.dumps(log, indent=0))
    print(f"{len(log)} events, {log[-1]['t']}s -> {OUT}")
    for entry in log:
        if entry["event"]["type"] in ("line", "decision"):
            print(entry["t"], {k: v for k, v in entry["event"].items() if k != "type"})


asyncio.run(main())
