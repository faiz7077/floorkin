"""Carries out the floor manager's decisions and reports them to the browsers."""

import asyncio
import logging
import time
from collections.abc import Callable

from .floor import Action, AskJudge, Decision, Duck, FloorManager, Line, Speak, Stop, Verdict

log = logging.getLogger("groupcall")


class Conductor:
    def __init__(self, agents: list[str], brain, mouths: dict, publish: Callable[[dict], None],
                 clock: Callable[[], float] = time.monotonic, tick: float = 0.05):
        self.fm = FloorManager(agents)
        self.brain, self.mouths = brain, mouths
        self._publish, self.clock, self._tick = publish, clock, tick
        self._tasks: set[asyncio.Task] = set()
        self._shown = 0  # timeline lines already sent to the browsers
        self._states = {a: "listening" for a in agents}

    # ---------- inputs ----------
    def join(self, person: str) -> None:
        self.fm.join(person)
        self.snapshot()

    def leave(self, person: str) -> None:
        self._do(self.fm.leave(self.clock(), person))

    def speech_start(self, person: str) -> None:
        self._do(self.fm.speech_start(self.clock(), person))

    def speech_end(self, person: str) -> None:
        self._do(self.fm.speech_end(self.clock(), person))

    def interim(self, person: str, text: str) -> None:
        self._publish({"type": "interim", "speaker": person, "text": text})
        self._do(self.fm.interim(self.clock(), person, text))

    def final(self, person: str, text: str) -> None:
        self._do(self.fm.final(self.clock(), person, text))

    def set_muted(self, muted: bool) -> None:
        self._do(self.fm.set_muted(muted))
        self._publish({"type": "muted", "muted": muted})

    def snapshot(self) -> None:
        """Bring someone who just joined up to date."""
        self._publish({
            "type": "snapshot",
            "lines": [self._line(line) for line in self.fm.timeline[-30:]],
            "states": self._states,
            "muted": self.fm.muted,
        })

    # ---------- loop ----------
    async def run(self) -> None:
        while True:
            self._do(self.fm.tick(self.clock()))
            await asyncio.sleep(self._tick)

    async def aclose(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @staticmethod
    def _line(line: Line) -> dict:
        return {"speaker": line.speaker, "text": line.text, "ai": line.is_agent,
                "cut": line.interrupted}

    def _state(self, agent: str, state: str) -> None:
        self._states[agent] = state
        self._publish({"type": "state", "agent": agent, "state": state})

    def _do(self, actions: list[Action]) -> None:
        for line in self.fm.timeline[self._shown:]:
            self._publish({"type": "line", **self._line(line)})
        self._shown = len(self.fm.timeline)
        for action in actions:
            match action:
                case Speak():
                    self.mouths[action.agent].reset()
                    self._state(action.agent, "thinking")
                    self._spawn(self._take_turn(action, self.fm.quiet_since))
                case Duck(on):
                    if self.fm.active:
                        self.mouths[self.fm.active.agent].duck(on)
                case Stop(agent, _):
                    self.mouths[agent].stop()
                case AskJudge(id):
                    self._spawn(self._ask_judge(id))
                case Decision(outcome, why, agent):
                    log.info("%s: %s (%s)", outcome, why, agent or "-")
                    self._publish({"type": "decision", "outcome": outcome, "why": why,
                                   "agent": agent})

    async def _ask_judge(self, id: int) -> None:
        began = self.clock()
        try:
            verdict = await self.brain.judge(list(self.fm.timeline), list(self.fm.humans))
        except Exception as e:  # if the judge is down, agents still answer to their names
            log.warning("judge failed: %r", e)
            verdict = Verdict("none", None, 0.0, "judge unavailable")
        self._metric("judge", self.clock() - began)
        self._do(self.fm.verdict(self.clock(), id, verdict))

    async def _take_turn(self, turn: Speak, quiet_since: float) -> None:
        def started() -> None:
            self.fm.agent_started(turn.turn)
            self._state(turn.agent, "speaking")
            self._metric("response", self.clock() - quiet_since)

        heard, interrupted = "", True
        try:
            words = self.brain.reply(
                turn.agent, turn.reason, list(self.fm.timeline), list(self.fm.humans)
            )
            heard, interrupted = await self.mouths[turn.agent].speak(words, started)
        except Exception as e:
            log.exception("%s could not speak", turn.agent)
            self._publish({"type": "decision", "outcome": "error", "agent": turn.agent,
                           "why": f"could not reply ({type(e).__name__})"})
        self._state(turn.agent, "listening")
        self._do(self.fm.agent_finished(self.clock(), turn.turn, heard, interrupted))

    def _metric(self, name: str, seconds: float) -> None:
        self._publish({"type": "metric", "name": name, "ms": round(seconds * 1000)})
