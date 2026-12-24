"""The two model calls: a quick one to judge, and one to talk.

Models run through LiveKit Inference, so LiveKit keys are all you need.
"""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from typing import Literal

from livekit.agents import APIConnectOptions, APIStatusError, inference, llm
from pydantic import BaseModel

from .floor import Line, Verdict
from .prompts import JUDGE, JUDGE_FORMAT, NOTES, SPEAKER, SPEAKER_TURN, Persona

DEFAULT_MODEL = "deepseek-ai/deepseek-v4.1-flash-1017"
BACKUP_MODEL = "google/gemini-3.1-flash-lite"  # another provider, for when the first is down
JUDGE_SECONDS = 4.0  # a later verdict is useless: the conversation has moved on

log = logging.getLogger("groupcall")


class JudgeOutput(BaseModel):
    kind: Literal["addressed", "open", "volunteer", "none"]
    agent: str = ""
    confidence: float
    reason: str = ""


def render(lines: list[Line], limit: int) -> str:
    return "\n".join(
        f"{line.speaker}: {line.text}{' [cut off]' if line.interrupted else ''}"
        for line in lines[-limit:]
    )


def parse_verdict(text: str) -> Verdict:
    """Read the JSON object in a reply, even if the model wrapped it in other text."""
    text = text.rsplit("</think>", 1)[-1]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON in the judge's reply")
    out = JudgeOutput.model_validate(json.loads(text[start : end + 1]))
    return Verdict(out.kind, out.agent or None, out.confidence, out.reason)


class LiveKitModel:
    def __init__(self, model: str):
        self.llm = inference.LLM(model)
        self.llm.prewarm()  # connect now, not during the first question

    async def stream(self, system: str, user: str, max_tokens: int) -> AsyncIterator[str]:
        context = llm.ChatContext.empty()
        context.add_message(role="system", content=system)
        context.add_message(role="user", content=user)
        # No retries: in a live call, a late answer is worse than none.
        async with self.llm.chat(
            chat_ctx=context,
            conn_options=APIConnectOptions(max_retry=0, timeout=10),
            extra_kwargs={"max_tokens": max_tokens},
        ) as stream:
            async for chunk in stream:
                if chunk.delta and chunk.delta.content:
                    yield chunk.delta.content


class WithBackup:
    """Tries the second model if the first fails before saying anything."""

    def __init__(self, first, second):
        self.models = (first, second)

    async def stream(self, system: str, user: str, max_tokens: int) -> AsyncIterator[str]:
        first, second = self.models
        started = False
        try:
            async for text in first.stream(system, user, max_tokens):
                started = True
                yield text
            return
        except Exception as e:
            if started or out_of_credit(e):  # every model shares the same credit
                raise
            log.warning("model failed, using the backup: %r", e)
        async for text in second.stream(system, user, max_tokens):
            yield text


def out_of_credit(e: BaseException) -> bool:
    return isinstance(e, APIStatusError) and (
        e.status_code == 402
        or (e.status_code == 429 and any(w in f"{e.message} {e.body}".lower() for w in ("credit", "quota")))
    )


class Brain:
    def __init__(self, personas: list[Persona], judge_model=None, reply_model=None):
        self.personas = {p.name: p for p in personas}
        self.judge_model = judge_model or self._model("JUDGE_MODEL")
        self.reply_model = reply_model or self._model("REPLY_MODEL")

    @staticmethod
    def _model(setting: str) -> WithBackup:
        return WithBackup(
            LiveKitModel(os.getenv(setting) or DEFAULT_MODEL),
            LiveKitModel(os.getenv("BACKUP_MODEL") or BACKUP_MODEL),
        )

    async def notes(self, lines: list[Line]) -> str:
        user = f"<transcript>\n{render(lines, 400)}\n</transcript>\n\nWrite the notes."
        async with asyncio.timeout(30):
            return "".join([t async for t in self.reply_model.stream(NOTES, user, 2000)]).strip()

    async def judge(self, lines: list[Line], people: list[str]) -> Verdict:
        system = JUDGE.format(
            agents="\n".join(f"- {p.name}: {p.role}" for p in self.personas.values()),
            people=", ".join(people),
        )
        user = f"<transcript>\n{render(lines, 12)}\n</transcript>\n\n{JUDGE_FORMAT}"
        async with asyncio.timeout(JUDGE_SECONDS):
            return parse_verdict("".join([t async for t in self.judge_model.stream(system, user, 1000)]))

    async def reply(
        self, agent: str, reason: str, lines: list[Line], people: list[str]
    ) -> AsyncIterator[str]:
        me = self.personas[agent]
        others = [n for n in self.personas if n != agent]
        system = SPEAKER.format(
            name=me.name, role=me.role, people=", ".join(people), others=", ".join(others) or "none"
        )
        user = SPEAKER_TURN.format(transcript=render(lines, 100), name=me.name, reason=reason)
        async for text in self.reply_model.stream(system, user, 1000):
            yield text
