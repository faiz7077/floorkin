"""Cheap text rules that run before any model is asked."""

import re

_FILLER = r"(?:(?:hey|hi|hello|ok|okay|so|and|but|well|right|alright|yeah|yes|um|uh|now|thanks|thank you)[\s,]+)*"

BACKCHANNELS = {
    "yeah", "yep", "yes", "yup", "ok", "okay", "right", "sure", "mhm", "mm", "hmm", "hm", "uh huh",
    "mm hmm", "mm hm", "uh", "um", "ah", "oh", "wow", "nice", "cool", "true", "exactly", "totally",
    "got it", "i see", "makes sense", "of course", "good", "great", "haha",
    "haan", "han", "achha", "acha", "theek hai", "thik hai", "sahi", "sahi hai",
}
STOPS = {
    "stop", "stop it", "stop talking", "wait", "hold on", "hang on", "one second", "quiet",
    "be quiet", "shush", "enough", "that's enough", "that is enough", "pause", "ruko", "ruk jao", "bas",
}


def normalise(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower().replace("-", " ")).split())


def _only(words: list[str], phrases: set[str]) -> bool:
    """True when the words can be split entirely into the given phrases."""
    if not words:
        return True
    return any(
        " ".join(words[:n]) in phrases and _only(words[n:], phrases)
        for n in range(1, min(3, len(words)) + 1)
    )


def is_backchannel(text: str) -> bool:
    """True when the whole utterance is made of listening noises ("yeah, right")."""
    words = normalise(text).split()
    return bool(words) and _only(words, BACKCHANNELS)


def is_stop(text: str, names: list[str]) -> bool:
    """True when the whole utterance only asks an agent to stop ("Nova, wait, stop")."""
    ignore = {n.lower() for n in names} | {"hey", "ok", "okay", "please"}
    words = [w for w in normalise(text).split() if w not in ignore]
    return bool(words) and _only(words, STOPS)


def called(text: str, names: list[str]) -> list[str]:
    """Names being spoken TO, not merely spoken ABOUT, in the order they were said.

    "Nova, thoughts?" and "what do you think, Nova?" call Nova.
    "Nova said that earlier" does not.
    """
    if not names:
        return []
    one = "(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + ")"
    group = rf"(?P<g>{one}(?:(?:\s*,\s*|\s+)(?:and\s+)?{one})*)"
    verbs = r"(?:(?:can|could|would|will|do|did|are|have) you|what|why|how|when|where|who|which|please|tell|give|explain|help|summari[sz]e|debate|let's)"
    patterns = [
        rf"(?:^|[.!?]\s+){_FILLER}{group}\s*(?:[,.!?:]|$|\s+{verbs}\b)",  # start of a sentence
        rf",\s*{group}\s*(?:[,.!?]|$)",  # set off by commas
        rf"\b(?:you|ask|over to|hear from|it to)\s+{group}\s*(?:[,.!?]|$)",
    ]
    hits: dict[str, int] = {}
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            for name in names:
                at = re.search(rf"\b{re.escape(name)}\b", match["g"], re.I)
                if at:
                    pos = match.start("g") + at.start()
                    hits[name] = min(pos, hits.get(name, pos))
    return sorted(hits, key=hits.__getitem__)


def sentences(buffer: str) -> tuple[list[str], str]:
    """Split off complete sentences; return them and the unfinished remainder."""
    parts = re.split(r"(?<=[.!?])\s+", buffer)
    return [p for p in parts[:-1] if p.strip()], parts[-1]
