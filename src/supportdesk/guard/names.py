"""Personal names. A clear cue is redacted; a likely name without one is only flagged."""

from __future__ import annotations

import re

from supportdesk.guard.words import COMMON_WORDS

_ANY = r"(?:[A-Za-z][A-Za-z'\u2019]+|[\u0900-\u097f]+)"
_CAP = r"[A-Z][a-z]{2,}"

# Cue, then the pattern one word of the name must fit. Group 1 of the cue is not used.
_CUES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:my|full|father'?s|mother'?s|husband'?s|wife'?s)\s+(?:full\s+|good\s+)?name\s*"
            r"(?:is|:|-|=)\s*",
            re.I,
        ),
        _ANY,
    ),
    (
        re.compile(
            r"\b(?:mera|meri|mere|humara)\s+(?:pura\s+|poora\s+)?na+m\s*(?:hai\s+|:|-)?\s*", re.I
        ),
        _ANY,
    ),
    (re.compile(r"मेरा\s+(?:पूरा\s+)?नाम\s*[:\-]?\s*"), _ANY),
    (re.compile(r"\b(?:name\s+is|name\s*:|named|naam)\s*:?\s+", re.I), _CAP),
    (re.compile(r"\b(?:mr|mrs|shri|smt|shrimati)\b\.?\s*", re.I), _ANY),
    (re.compile(r"\b(?:Ms|Miss|Dr|Sir|Madam|MS|MISS|DR)\b\.?\s+"), _CAP),
    (re.compile(r"\b(?:agent|executive|advisor|manager|rm|representative)\s+", re.I), _CAP),
    (re.compile(r"(?:\b(?:I am|I'm|I\u2019m|i am|i'm|[Tt]his is|[Mm]yself)\s+)"), _CAP),
    (re.compile(r"\b(?:regards|sincerely|faithfully|truly)\b[\s,.:-]*", re.I), _ANY),
    (re.compile(r"\b(?:thanks|thank you|dhanyavaad|dhanyawad)\b[\s,.:-]*", re.I), _CAP),
    (re.compile(r"(?:^|[\n.!?])\s*[-~]\s*(?=[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s*[.!]?\s*$)"), _CAP),
    (
        re.compile(
            r"\b(?:my|our|mera|meri|mere)\s+(?:son|daughter|wife|husband|father|mother|brother|sister"
            r"|friend|uncle|aunt|beta|beti|papa|mummy|bhai|behen|pati|patni)(?:'s\s+name\s+is)?\s+",
            re.I,
        ),
        _CAP,
    ),
    (re.compile(r"\bthis\s+is\s+(?=\w+\s+(?:here|this\s+side|speaking)\b)", re.I), _ANY),
)
_FROM_TEAM = re.compile(
    rf"\b(?P<name>{_CAP})\s+(?i:from|of|at)\s+(?i:support|customer care|customer support|"
    r"groww|the support team|helpdesk)\b"
)
_PAIR = re.compile(rf"\b(?P<a>{_CAP})\s+(?P<b>{_CAP})\b")
_MOST = 3  # words in a name


def _common(word: str) -> bool:
    return word.lower().strip("'\u2019") in COMMON_WORDS


def cued_names(text: str) -> list[tuple[int, int]]:
    """Names that follow a clear cue such as "my name is"."""
    found = [m.span("name") for m in _FROM_TEAM.finditer(text) if not _common(m.group("name"))]
    for cue, shape in _CUES:
        word = re.compile(shape)
        for match in cue.finditer(text):
            start = end = match.end()
            for _ in range(_MOST):
                part = word.match(text, end if end == start else end + 1)
                if not part or _common(part.group()) or (end > start and text[end] not in " ."):
                    break
                end = part.end()
                if end < len(text) and text[end] not in " .":
                    break
            if end > start:
                found.append((start, end))
    return found


def likely_names(text: str) -> list[tuple[int, int]]:
    """Pairs of capitalised words. Often wrong, so these are flagged and never redacted."""
    return [
        m.span()
        for m in _PAIR.finditer(text)
        if not (_common(m.group("a")) or _common(m.group("b")))
    ]
