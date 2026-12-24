"""Carries out the floor manager's decisions and reports them to the browsers."""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Callable

from .brain import out_of_credit
from .floor import Action, AskJudge, Decision, Duck, FloorManager, Line, Speak, Stop, Verdict

log = logging.getLogger("groupcall")
MAX_TYPED = 500
SNAPSHOT_BYTES = 12_000  # LiveKit drops data messages over about 15 KB


class Conductor:
    def __init__(self, agents: list[str], brain, mouths: dict, publish: Callable[[dict], None],
                 clock: Callable[[], float] = time.monotonic, tick: float = 0.05):
        self.fm = FloorManager(agents)
        self.brain, self.mouths = brain, mouths
        self._publish, self.clock, self._tick = publish, clock, tick
        self._tasks: set[asyncio.Task] = set()
        self._shown = 0  # timeline lines already sent to the browsers
        self._states = {a: "listening" for a in agents}
        self.id = uuid.uuid4().hex[:8]  # line ids start again when the AIs rejoin a call
        self.names: dict[str, str] = {}  # identity -> the name used in the transcript
        self.last_heard = clock()  # when a person last said something
        self._typed: dict[str, float] = {}
        self._notes: dict = {"type": "notes", "text": "", "busy": False}
        self._trouble_at: dict[str, float] = {}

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
        self.last_heard = self.clock()
        self._do(self.fm.final(self.clock(), person, text))

    def typed(self, person: str, text: str) -> None:
        """A written message counts the same as saying it."""
        now, text = self.clock(), " ".join(text.split())[:MAX_TYPED]
        if text and now - self._typed.get(person, float("-inf")) >= 0.5:
            self._typed[person] = now
            self.last_heard = now
            self._do(self.fm.typed(now, person, text))

    def trouble(self, what: str, e: BaseException) -> None:
        """Tell the callers when a service fails, but not over and over."""
        now = self.clock()
        if now - self._trouble_at.get(what, float("-inf")) < 15:
            return
        self._trouble_at[what] = now
        if out_of_credit(e):
            code, why = "credit", "the AI credit for this app is used up"
        else:
            code, why = what, {"hear": "speech recognition dropped out", "reply": "couldn't reply",
                               "notes": "couldn't write the notes"}[what]
        self._publish({"type": "trouble", "code": code})
        self._publish({"type": "decision", "outcome": "error", "why": why, "agent": None})

    def write_notes(self) -> None:
        if not self._notes["busy"] and self.fm.timeline:
            self._set_notes(self._notes["text"], busy=True)
            self._spawn(self._write_notes())

    async def _write_notes(self) -> None:
        text = self._notes["text"]
        try:
            text = await self.brain.notes(list(self.fm.timeline))
        except Exception as e:
            log.warning("notes failed: %r", e)
            self.trouble("notes", e)
        self._set_notes(text[:6000], busy=False)

    def _set_notes(self, text: str, busy: bool) -> None:
        self._notes = {"type": "notes", "text": text, "busy": busy}
        self._publish(self._notes)

    def set_muted(self, muted: bool) -> None:
        self._do(self.fm.set_muted(muted))
        self._publish({"type": "muted", "muted": muted})

    def snapshot(self) -> None:
        """Bring someone who just joined up to date."""
        first = max(0, len(self.fm.timeline) - 40)
        lines = [self._line(i, line) for i, line in enumerate(self.fm.timeline[first:], first)]
        while len(json.dumps(lines)) > SNAPSHOT_BYTES:
            lines.pop(0)
        self._publish({
            "type": "snapshot",
            "call": self.id,
            "lines": lines,
            "names": self.names,
            "states": self._states,
            "muted": self.fm.muted,
        })
        if self._notes["text"]:
            self._publish(self._notes)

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
    def _line(id: int, line: Line) -> dict:
        return {"id": id, "speaker": line.speaker, "text": line.text, "ai": line.is_agent,
                "cut": line.interrupted}

    def _state(self, agent: str, state: str) -> None:
        self._states[agent] = state
        self._publish({"type": "state", "agent": agent, "state": state})

    def _do(self, actions: list[Action]) -> None:
        for id in range(self._shown, len(self.fm.timeline)):
            self._publish({"type": "line", **self._line(id, self.fm.timeline[id])})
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
            self.trouble("reply", e)
        self._state(turn.agent, "listening")
        self._do(self.fm.agent_finished(self.clock(), turn.turn, heard, interrupted))

    def _metric(self, name: str, seconds: float) -> None:
        self._publish({"type": "metric", "name": name, "ms": round(seconds * 1000)})
