import random

import pytest

from groupcall.floor import AskJudge, Config, Decision, Duck, FloorManager, Speak, Stop, Verdict
from groupcall.text import called, is_backchannel, is_stop


class Sim:
    """Plays a scripted conversation through the floor manager on a fake clock."""

    def __init__(self, **cfg):
        self.fm = FloorManager(["Nova", "Rex"], Config(**cfg))
        for p in ("Asha", "Ben", "Priya"):
            self.fm.join(p)
        self.t, self.log = 0.0, []

    def do(self, actions):
        self.log += [(self.t, a) for a in actions]
        return actions

    def wait(self, seconds):
        for _ in range(round(seconds / 0.05)):
            self.t += 0.05
            self.do(self.fm.tick(self.t))

    def say(self, person, text, seconds=1.0):
        self.do(self.fm.speech_start(self.t, person))
        self.wait(seconds)
        self.do(self.fm.speech_end(self.t, person))
        self.do(self.fm.final(self.t, person, text))

    def judge(self, kind, agent="Nova", confidence=0.9):
        self.do(self.fm.verdict(self.t, self.of(AskJudge)[-1].id, Verdict(kind, agent, confidence)))

    def reply(self, text, seconds=1.0):
        turn = self.fm.active.turn
        self.fm.agent_started(turn)
        self.wait(seconds)
        self.do(self.fm.agent_finished(self.t, turn, text))

    def of(self, kind):
        return [a for _, a in self.log if isinstance(a, kind)]

    @property
    def spoke(self):
        return [a.agent for a in self.of(Speak)]


# ---------- 1. who is being spoken to ----------
@pytest.mark.parametrize("text,expected", [
    ("Nova, what do you think?", ["Nova"]),
    ("Hey Nova what is the capital of France", ["Nova"]),
    ("What do you think, Nova?", ["Nova"]),
    ("That's fine. Nova, can you check?", ["Nova"]),
    ("Nova and Rex, debate this.", ["Nova", "Rex"]),
    ("Rex, Nova, go ahead.", ["Rex", "Nova"]),
    ("Nova said that earlier", []),
    ("I think what Nova said was wrong", []),
    ("Nova is wrong about this", []),
    ("Nova can you check that", ["Nova"]),
    ("Innovation is good", []),
    ("nova", ["Nova"]),
])
def test_called(text, expected):
    assert called(text, ["Nova", "Rex"]) == expected


def test_named_agent_answers_after_short_silence():
    s = Sim()
    s.say("Asha", "Nova, what do you think?")
    s.wait(0.2)
    assert s.spoke == []
    s.wait(0.2)
    assert s.spoke == ["Nova"]


def test_quiet_when_a_person_is_called():
    s = Sim()
    s.say("Asha", "Priya, can you take that?")
    s.wait(10)
    assert s.spoke == [] and s.of(AskJudge) == []


def test_unclear_line_goes_to_judge_and_low_confidence_stays_quiet():
    s = Sim()
    s.say("Asha", "What time is it in Tokyo?")
    s.judge("addressed", confidence=0.5)
    s.wait(5)
    assert s.spoke == []


def test_answer_to_an_agents_question_returns_to_it():
    s = Sim()
    s.say("Asha", "Nova, plan a trip.")
    s.wait(0.5)
    s.reply("Where to?")
    s.say("Asha", "Yes")  # a bare "yes" counts when it answers a question
    s.wait(1)
    assert s.spoke == ["Nova", "Nova"]


def test_verdict_about_an_old_line_is_ignored():
    s = Sim()
    s.say("Asha", "What about lunch?")
    old = s.of(AskJudge)[-1].id
    s.say("Ben", "Let's order pizza.")
    s.do(s.fm.verdict(s.t, old, Verdict("addressed", "Nova", 1.0)))
    s.wait(5)
    assert s.spoke == []


# ---------- 2. whose turn is it ----------
def test_open_question_lets_people_answer_first():
    s = Sim()
    s.say("Asha", "Does anyone know a good database?")
    s.judge("open")
    s.wait(1)
    s.say("Ben", "Postgres, always.")
    s.wait(5)
    assert s.spoke == []


def test_open_question_is_answered_if_nobody_does():
    s = Sim()
    s.say("Asha", "Does anyone know a good database?")
    s.judge("open")
    s.wait(1.4)
    assert s.spoke == []
    s.wait(0.3)
    assert s.spoke == ["Nova"]


def test_never_starts_while_anyone_is_talking():
    s = Sim()
    s.do(s.fm.speech_start(s.t, "Ben"))
    s.say("Asha", "Nova, summarise.")
    s.wait(2)
    assert s.spoke == []
    s.do(s.fm.speech_end(s.t, "Ben"))
    s.wait(0.5)
    assert s.spoke == ["Nova"]


def test_question_split_into_two_pieces_gets_one_reply():
    s = Sim()
    s.say("Asha", "Nova, what's the best database")
    s.wait(0.2)
    s.say("Asha", "for a small team?")
    s.wait(2)
    assert s.spoke == ["Nova"]


def test_continuing_while_agent_is_thinking_restarts_the_reply():
    s = Sim()
    s.say("Asha", "Nova, what's the best database")
    s.wait(0.5)
    turn = s.fm.active.turn
    s.say("Asha", "for a small team?")
    assert len(s.of(Stop)) == 1
    s.do(s.fm.agent_finished(s.t, turn, "", interrupted=True))
    s.wait(1)
    assert s.spoke == ["Nova", "Nova"]


def test_volunteering_is_rate_limited():
    s = Sim()
    for _ in range(2):
        s.say("Asha", "The capital of Australia is Sydney.")
        s.judge("volunteer")
        s.wait(3.5)
        if s.fm.active:
            s.reply("Small thing: it's Canberra.")
    assert s.spoke == ["Nova"]


# ---------- 3. interruptions ----------
def talking():
    s = Sim()
    s.say("Asha", "Nova, tell us a story.")
    s.wait(0.5)
    s.fm.agent_started(s.fm.active.turn)
    return s


def test_backchannel_ducks_then_resumes():
    s = talking()
    s.say("Ben", "Yeah, right.", 0.4)
    s.wait(0.2)
    assert [d.on for d in s.of(Duck)] == [True, False]
    assert s.of(Stop) == []


def test_cough_does_not_stop_the_agent():
    s = talking()
    s.do(s.fm.speech_start(s.t, "Ben"))
    s.wait(2)
    assert [d.on for d in s.of(Duck)] == [True, False] and s.of(Stop) == []


@pytest.mark.parametrize("person", ["Asha", "Ben", "Priya"])
def test_anyone_can_interrupt(person):
    s = talking()
    s.do(s.fm.interim(s.t, person, "hang on that's not"))
    assert [a.agent for a in s.of(Stop)] == ["Nova"]


def test_interrupting_to_talk_to_a_person_keeps_agent_quiet():
    s = talking()
    turn = s.fm.active.turn
    s.say("Ben", "Priya, did you send the file?")
    s.do(s.fm.agent_finished(s.t, turn, "Once upon a", interrupted=True))
    s.wait(5)
    assert s.spoke == ["Nova"]
    assert s.fm.timeline[-1].text == "Once upon a" and s.fm.timeline[-1].interrupted


def test_stop_command_gets_no_reply():
    s = talking()
    turn = s.fm.active.turn
    s.say("Ben", "Nova, stop!", 0.3)
    s.do(s.fm.agent_finished(s.t, turn, "Once", interrupted=True))
    s.wait(5)
    assert s.spoke == ["Nova"]


def test_text_rules():
    assert is_backchannel("Uh-huh, okay") and not is_backchannel("okay but why")
    assert is_stop("Wait. Stop.", ["Nova"]) and is_stop("Nova, wait, that's enough", ["Nova"])
    assert is_stop("Stop, stop!", ["Nova"]) and not is_stop("stop by the shop", ["Nova"])


# ---------- 4. loops ----------
def test_two_agents_take_turns_then_yield():
    s = Sim()
    s.say("Asha", "Nova and Rex, debate tabs versus spaces.")
    s.wait(1)
    s.reply("Tabs. Rex, what do you say?")
    s.wait(1)
    s.reply("Spaces. Nova, your turn?")
    s.wait(30)
    assert s.spoke == ["Nova", "Rex"]


def test_mute_button():
    s = talking()
    turn = s.fm.active.turn
    s.do(s.fm.set_muted(True))
    assert s.of(Stop)
    s.do(s.fm.agent_finished(s.t, turn, "Once", interrupted=True))
    s.say("Asha", "Nova, hello?")
    s.wait(5)
    assert s.spoke == ["Nova"]


# ---------- people talking over each other ----------
def overlap(s, words):
    """Asha asks Nova something while Ben is still finishing a sentence of his own."""
    s.do(s.fm.speech_start(s.t, "Asha"))
    s.wait(1)
    s.do(s.fm.speech_start(s.t, "Ben"))
    s.wait(1)
    s.do(s.fm.speech_end(s.t, "Asha"))
    s.do(s.fm.final(s.t, "Asha", "Nova, what is the capital of Australia?"))
    s.wait(1)
    s.do(s.fm.speech_end(s.t, "Ben"))
    s.do(s.fm.final(s.t, "Ben", words))
    s.wait(1)


def test_a_question_survives_someone_else_finishing_their_sentence():
    s = Sim()
    overlap(s, "I will send them tonight, Priya.")
    assert s.spoke == ["Nova"] and not s.of(AskJudge)


def test_two_people_calling_different_agents_both_get_answers():
    s = Sim()
    overlap(s, "Rex, what's wrong with my plan?")
    assert s.spoke == ["Nova"]
    s.reply("Canberra.")
    s.wait(1)
    assert s.spoke == ["Nova", "Rex"]


def test_a_real_answer_from_a_person_still_cancels_the_question():
    s = Sim()
    s.do(s.fm.speech_start(s.t, "Asha"))
    s.do(s.fm.speech_end(s.t, "Asha"))
    s.do(s.fm.final(s.t, "Asha", "Nova, what is the capital of Australia?"))
    s.wait(0.2)
    s.say("Ben", "It's Canberra.")  # started after the question
    s.wait(3)
    assert s.spoke == [] and s.of(AskJudge)


def test_words_transcribed_late_do_not_interrupt():
    s = Sim()
    s.do(s.fm.speech_start(s.t, "Ben"))
    s.wait(1)
    s.do(s.fm.speech_start(s.t, "Asha"))
    s.wait(1)
    s.do(s.fm.speech_end(s.t, "Ben"))
    s.do(s.fm.speech_end(s.t, "Asha"))
    s.do(s.fm.final(s.t, "Asha", "Nova, are you there?"))
    s.wait(0.4)
    assert s.spoke == ["Nova"]
    s.do(s.fm.interim(s.t, "Ben", "I will send them"))
    s.do(s.fm.final(s.t, "Ben", "I will send them tonight."))
    assert not s.of(Stop) and not s.fm.speaking


def test_late_stop_still_stops():
    s = Sim()
    s.do(s.fm.speech_start(s.t, "Ben"))
    s.do(s.fm.speech_end(s.t, "Ben"))
    s.do(s.fm.final(s.t, "Asha", "Nova, tell us a story."))
    s.wait(0.5)
    assert s.spoke == ["Nova"]
    s.do(s.fm.final(s.t, "Ben", "Stop."))
    assert len(s.of(Stop)) == 1


def test_random_chaos_never_breaks_the_rules():
    lines = ["Nova, go on", "yeah", "Priya, your view?", "what about cost?", "stop", "Nova and Rex, discuss"]
    for seed in range(200):
        rng = random.Random(seed)
        s = Sim()
        for _ in range(150):
            person, active = rng.choice(s.fm.humans), s.fm.active
            before = len(s.log)
            event = rng.randrange(6)
            if event == 0:
                s.do(s.fm.speech_start(s.t, person))
            elif event == 1:
                s.do(s.fm.speech_end(s.t, person))
            elif event == 2:
                line = rng.choice(lines)
                s.do(s.fm.final(s.t, person, line))
            elif event == 3 and active:
                s.do(s.fm.agent_finished(s.t, active.turn, "Well, what next?", active.stopping))
            elif event == 4 and s.of(AskJudge):
                s.judge(rng.choice(["addressed", "open", "volunteer", "none"]), rng.choice(["Nova", "Rex"]))
            else:
                for _ in range(rng.randrange(40)):
                    busy, was = bool(s.fm.speaking), s.fm.active
                    s.t += 0.05
                    acts = s.do(s.fm.tick(s.t))
                    if any(isinstance(a, Speak) for a in acts):
                        assert was is None, "two agents at once"
                        assert not s.fm.speaking, "talked over a person"
            assert s.fm.agent_turns <= s.fm.cfg.max_agent_turns
            assert all(isinstance(a, (Speak, Stop, Duck, AskJudge, Decision)) for _, a in s.log[before:])
