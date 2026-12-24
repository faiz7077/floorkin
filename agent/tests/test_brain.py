import pytest

from groupcall.brain import Brain, parse_verdict
from groupcall.floor import Line
from groupcall.prompts import PERSONAS

GOOD = '{"kind": "open", "agent": "Nova", "confidence": 0.8, "reason": "asked the group"}'


@pytest.mark.parametrize("text", [
    GOOD,
    f"```json\n{GOOD}\n```",
    f"<think>maybe {{none}}?</think>{GOOD}",
    f"Here you go: {GOOD}",
])
def test_verdict_is_found_in_messy_output(text):
    v = parse_verdict(text)
    assert (v.kind, v.agent, v.confidence) == ("open", "Nova", 0.8)


@pytest.mark.parametrize("text", ["", "I think Nova", '{"kind": "maybe", "confidence": 1}'])
def test_unusable_output_is_an_error(text):
    with pytest.raises(ValueError):
        parse_verdict(text)


async def test_prompts_are_filled_in():
    seen = []

    class Model:
        async def stream(self, system, user, max_tokens):
            seen.append(system + user)
            yield GOOD

    brain = Brain(PERSONAS, Model(), Model())
    lines = [Line(0, "Asha", "What's a B-tree?"), Line(1, "Nova", "A kind of", True, True)]
    assert (await brain.judge(lines, ["Asha", "Ben"])).agent == "Nova"
    assert [t async for t in brain.reply("Rex", "called by name", lines, ["Asha", "Ben"])] == [GOOD]
    for text in seen:
        assert "Asha: What's a B-tree?\nNova: A kind of [cut off]" in text and "Asha, Ben" in text
        assert "{people}" not in text and "{agents}" not in text
