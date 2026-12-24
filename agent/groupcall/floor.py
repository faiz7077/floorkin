"""The floor manager: decides which agent may speak, when, and when it must stop.

Pure logic. No audio, network or clock: callers pass the time in and carry out
the returned actions. That is what lets whole conversations run as unit tests.
"""

from dataclasses import dataclass, field

from .text import called, is_backchannel, is_stop


@dataclass
class Config:
    wait_named: float = 0.3  # room silence needed when an agent was called by name
    wait_answer: float = 0.8  # ... when a person replies to an agent's question
    wait_open: float = 1.5  # ... when the question was for the whole room
    wait_volunteer: float = 3.0  # ... when an agent offers something unasked
    volunteer_cooldown: float = 60.0
    max_agent_turns: int = 2  # in a row, before a human must speak
    min_confidence: float = 0.7
    answer_window: float = 10.0  # how long an agent's question stays "open"
    late_words: float = 1.0  # transcription can trail the voice by this much
    noise_timeout: float = 1.5  # sound but no words: treat as a cough
    stale_speaker: float = 8.0  # no words for this long: speaker's end was missed
    pending_ttl: float = 20.0


@dataclass
class Line:
    t: float
    speaker: str
    text: str
    is_agent: bool = False
    interrupted: bool = False


# --- actions returned to the runtime ---
@dataclass
class Speak:
    agent: str
    turn: int
    reason: str


@dataclass
class Duck:
    on: bool


@dataclass
class Stop:
    agent: str
    reason: str


@dataclass
class AskJudge:
    id: int


@dataclass
class Decision:
    """For the debug panel: why something did or did not happen."""

    outcome: str  # speak | quiet | wait | stop | resume
    why: str
    agent: str | None = None


Action = Speak | Duck | Stop | AskJudge | Decision


@dataclass
class Verdict:
    kind: str  # addressed | open | volunteer | none
    agent: str | None
    confidence: float
    reason: str = ""


@dataclass
class Pending:
    agents: list[str]
    wait: float
    reason: str
    by: str
    t: float
    kind: str = "named"


@dataclass
class Active:
    agent: str
    turn: int
    source: Pending
    t: float = 0.0  # when it was given the floor
    started: bool = False  # audio is audible
    stopping: bool = False
    ducked_at: float | None = None


@dataclass
class FloorManager:
    agents: list[str]
    cfg: Config = field(default_factory=Config)

    def __post_init__(self) -> None:
        self.humans: list[str] = []
        self.timeline: list[Line] = []
        self.speaking: dict[str, float] = {}  # person -> last sign of life
        self._began: dict[str, float] = {}  # person -> start of what they last said
        self._ended: dict[str, float] = {}
        self.quiet_since = 0.0
        self.pending: Pending | None = None
        self.active: Active | None = None
        self.agent_turns = 0
        self.muted = False
        self._turn = 0
        self._judge = 0
        self._asked: tuple[str, float] | None = None  # agent whose question is open
        self._last_volunteer = float("-inf")

    # ---------- people ----------
    def join(self, person: str) -> None:
        if person not in self.humans:
            self.humans.append(person)

    def leave(self, t: float, person: str) -> list[Action]:
        if person in self.humans:
            self.humans.remove(person)
        return self.speech_end(t, person)

    def set_muted(self, muted: bool) -> list[Action]:
        self.muted = muted
        self._judge += 1
        self.pending = None
        out: list[Action] = [Decision("quiet", "AI muted" if muted else "AI unmuted")]
        if muted:
            out += self._stop("muted by a participant")
        return out

    # ---------- human speech ----------
    def speech_start(self, t: float, person: str) -> list[Action]:
        if person not in self.speaking:
            self._began[person] = t
        self.speaking[person] = t
        a = self.active
        if a and not a.stopping and a.ducked_at is None:
            a.ducked_at = t
            return [Duck(True)]
        return []

    def interim(self, t: float, person: str, text: str) -> list[Action]:
        if person not in self.speaking and t - self._ended.get(person, float("-inf")) < self.cfg.late_words:
            return self._barge(person, text, final=False)  # words catching up with a voice that stopped
        out = [] if person in self.speaking else self.speech_start(t, person)
        self.speaking[person] = t
        return out + self._barge(person, text, final=False)

    def speech_end(self, t: float, person: str) -> list[Action]:
        if self.speaking.pop(person, None) is not None:
            self.quiet_since = self._ended[person] = t
        return []

    def typed(self, t: float, person: str, text: str) -> list[Action]:
        self._began[person] = t
        return self.final(t, person, text)

    def final(self, t: float, person: str, text: str) -> list[Action]:
        """A finished piece of transcript. Speech may still be going on."""
        text = text.strip()
        if not text:
            return []
        self.timeline.append(Line(t, person, text))
        if person in self.speaking:
            self.speaking[person] = t
        else:
            self.quiet_since = max(self.quiet_since, t - self.cfg.wait_named)

        answering = self._answering(t)
        if is_backchannel(text) and not answering:
            return []  # "yeah" is neither a turn nor an interruption
        # The interrupted reply was for this same person, who simply kept going.
        resumed = None
        a = self.active
        if a and not a.started and a.source.by == person:
            resumed = a.source
        out = self._barge(person, text, final=True)
        self.agent_turns = 0
        self._judge += 1  # any verdict still in flight is about an older line
        if self.muted:
            return out
        if is_stop(text, self.agents):
            self.pending = None
            return out + [Decision("quiet", "asked to stop")]
        return out + self._route(t, person, text, answering, resumed)

    def _answering(self, t: float) -> str | None:
        if self._asked and t - self._asked[1] <= self.cfg.answer_window:
            return self._asked[0]
        return None

    def _route(
        self, t: float, person: str, text: str, answering: str | None, resumed: Pending | None
    ) -> list[Action]:
        agents = called(text, self.agents)
        others = [h for h in self.humans if h != person]
        people = called(text, others)
        self._asked = None

        first = self.pending
        if first and first.kind == "named" and first.by != person and self._before(person, first.t):
            # They were already talking when someone else called an agent, so this isn't a reply to
            # that question and must not cancel it.
            first.agents += [a for a in agents if a not in first.agents]
            first.t = t
            return [Decision("wait", f"{first.by} asked first", first.agents[0])]
        if agents:
            return self._queue(t, agents, self.cfg.wait_named, f"{person} called {' and '.join(agents)}", person)
        if people:
            self.pending = None
            return [Decision("quiet", f"{person} is talking to {people[0]}")]
        if answering:
            return self._queue(
                t, [answering], self.cfg.wait_answer, f"{person} answered its question", person
            )
        keep = self.pending or resumed
        if keep and keep.by == person:
            # Same person continuing: "Nova, what's best?" ... "for a small team"
            keep.t = t
            self.pending = keep
            return [Decision("wait", f"{person} is still talking", keep.agents[0])]
        self.pending = None
        return [AskJudge(self._judge)]

    def verdict(self, t: float, id: int, v: Verdict) -> list[Action]:
        if id != self._judge or self.muted:
            return []  # the conversation moved on
        if v.kind == "none" or v.agent not in self.agents:
            return [Decision("quiet", v.reason or "not for an agent")]
        if v.confidence < self.cfg.min_confidence:
            return [Decision("quiet", f"unsure ({v.confidence:.0%}): {v.reason}", v.agent)]
        if v.kind == "volunteer" and t - self._last_volunteer < self.cfg.volunteer_cooldown:
            return [Decision("quiet", "offered something recently", v.agent)]
        wait = {
            "addressed": self.cfg.wait_named,
            "open": self.cfg.wait_open,
            "volunteer": self.cfg.wait_volunteer,
        }[v.kind]
        by = self.timeline[-1].speaker if self.timeline else ""
        return self._queue(t, [v.agent], wait, v.reason or v.kind, by, v.kind)

    def _queue(
        self, t: float, agents: list[str], wait: float, reason: str, by: str, kind: str = "named"
    ) -> list[Action]:
        self.pending = Pending(agents, wait, reason, by, t, kind)
        return [Decision("wait", f"{reason}; needs {wait:g}s of silence", agents[0])]

    def _before(self, person: str, t: float) -> bool:
        """Did this person start what they are saying before time t?"""
        return self._began.get(person, float("inf")) < t

    # ---------- interruptions ----------
    def _barge(self, person: str, text: str, final: bool) -> list[Action]:
        a = self.active
        if not a or a.stopping or is_backchannel(text):
            return []
        # One unfinished word may still turn into "yeah, right"; wait for more.
        if not final and len(text.split()) < 2 and not is_stop(text, self.agents):
            return []
        # Someone else's words from before this turn, transcribed late. Not an interruption.
        late = person not in self.speaking and a.source.by != person and self._before(person, a.t)
        if late and not is_stop(text, self.agents):
            return []
        return self._stop(f"{person} interrupted")

    def _stop(self, reason: str) -> list[Action]:
        a = self.active
        if not a or a.stopping:
            return []
        a.stopping = True
        return [Stop(a.agent, reason), Decision("stop", reason, a.agent)]

    # ---------- agent speech ----------
    def agent_started(self, turn: int) -> None:
        if self.active and self.active.turn == turn:
            self.active.started = True

    def agent_finished(
        self, t: float, turn: int, heard: str, interrupted: bool = False
    ) -> list[Action]:
        """`heard` is only what was actually played to the room."""
        a = self.active
        if not a or a.turn != turn:
            return []
        self.active = None
        self.quiet_since = max(self.quiet_since, t)
        heard = heard.strip()
        if heard:
            self.timeline.append(Line(t, a.agent, heard, True, interrupted))
            self.agent_turns += 1
            if heard.endswith("?") and not interrupted:
                self._asked = (a.agent, t)
        rest = a.source.agents[1:]
        if rest and not interrupted and self.pending is None:
            # A human asked for several agents, so the next one takes over.
            self.pending = Pending(rest, self.cfg.wait_named, a.source.reason, a.source.by, t)
        return []

    # ---------- time ----------
    def tick(self, t: float) -> list[Action]:
        """Call about 20 times a second."""
        for person, seen in list(self.speaking.items()):
            if t - seen > self.cfg.stale_speaker:
                self.speech_end(t, person)

        a = self.active
        if a:
            if a.ducked_at is not None and not a.stopping:
                noise = t - a.ducked_at > self.cfg.noise_timeout
                if not self.speaking or noise:
                    a.ducked_at = None
                    return [Duck(False), Decision("resume", "not an interruption", a.agent)]
            return []

        p = self.pending
        if not p or self.muted or self.speaking:
            return []
        if t - p.t > self.cfg.pending_ttl:
            self.pending = None
            return [Decision("quiet", "the moment passed", p.agents[0])]
        if t - self.quiet_since < p.wait:
            return []
        self.pending = None
        if self.agent_turns >= self.cfg.max_agent_turns:
            return [Decision("quiet", "agents must let a person speak", p.agents[0])]
        if p.kind == "volunteer":
            self._last_volunteer = t
        self._turn += 1
        self.active = Active(p.agents[0], self._turn, p, t)
        return [
            Speak(p.agents[0], self._turn, p.reason),
            Decision("speak", p.reason, p.agents[0]),
        ]
