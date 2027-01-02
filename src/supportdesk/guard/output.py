"""The strict check for anything the system is about to show, store or write (architecture 7.3)."""

from __future__ import annotations

import re
from collections.abc import Iterable

from supportdesk.guard import intent, pii

REFERENCE = re.compile(r"\bRef: SD-[A-Z0-9]{6}\b(?![\w-])")

_ADVICE = intent._any(
    r"\b(?:you|users?|investors?|customers?|one)\s+(?:should|must|ought\s+to|need\s+to|could|may\s+want\s+to|can\s+consider)"
    r"\s+(?:\w+\s+){0,2}(?:buy|sell|invest|hold|exit|switch|redeem|avoid)\b",
    r"\b(?:we|i)\s+(?:would\s+)?(?:recommend|suggest|advise)\b|\bconsider\s+(?:buying|selling|investing|switching|holding)\b",
    r"\b(?:do\s+not|don't|never|always|please)\s+(?:buy|sell|invest)\b|\b(?:buy|sell|invest)\s+(?:now|today|immediately)\b",
    r"(?:^|[.!?:;]\s+)(?:buy|sell)\s+(?:more|your|this|these|those|some|all)\b",  # a bare command
    r"\b(?:avoid|stay\s+away\s+from)\s+(?:this|that|these|such)\s+(?:stock|share|fund|scheme)s?\b",
    r"\b(?:great|excellent|solid|strong|attractive)\s+(?:investment|buy|returns?|fund|stock)\b",
)
_FIGURE = r"(?:\d+(?:\.\d+)?\s*(?:%|percent\b|x\b|times\b)|(?:₹|rs\.?\s?)\s*\d[\d,]*)"
_RETURN_FIGURE = intent._any(
    rf"{_FIGURE}\s*(?:\w+\s+){{0,3}}(?:returns?|cagr|xirr|profits?|gains?|growth|loss(?:es)?|yield)\b",
    rf"\b(?:returns?|returned|cagr|xirr|profits?|gain(?:s|ed)?|yield(?:s|ed)?|grew|earned|made|lost)\b[^.\n]{{0,40}}{_FIGURE}",
    r"\b(?:doubled|tripled|double|triple)\s+(?:my|your|the|their)?\s*(?:money|investment|capital)\b",
    r"\bguarantee\w*\s+(?:returns?|profits?|income|gains?)\b",
)


def advice_or_returns(text: str, *, quote: bool = False) -> tuple[str, ...]:
    """Why this text may not be used. Empty if it is fine. There is no exception for fees.

    A customer's quote may call a fee high. Our own text may not.
    """
    plain, _ = intent._tidy(text)
    problems = []
    if _ADVICE.search(plain) or intent._HARD_ADVICE.search(plain):
        problems.append("advice")
    if _RETURN_FIGURE.search(intent._NOT_RETURNS.sub(" ", plain)):
        problems.append("return_figure")
    if not quote and intent._OPINION.search(plain):
        problems.append("opinion")
    return tuple(problems)


def personal_data(
    text: str, *, facts: Iterable[str] = (), links: Iterable[str] = ()
) -> list[pii.Hit]:
    """Personal data in our own output, ignoring only what is known to be ours (GAP-15).

    Allowed: the exact text of an approved fact, the exact links given (the allow-list and
    the running Doc), and `Ref: SD-` with six characters.
    """

    def blank(match: re.Match[str]) -> str:
        return " " * len(match.group())

    for fact in sorted({f for f in facts if f.strip()}, key=len, reverse=True):
        text = re.sub(rf"(?<![\w@]){re.escape(fact)}(?![\w@])", blank, text)
    for link in sorted(set(links), key=len, reverse=True):
        text = re.sub(rf"{re.escape(link)}(?=$|[\s)\]>\"',;]|\.(?:\s|$))", blank, text)
    return pii.find(REFERENCE.sub(blank, text))


def redact_output(text: str, *, facts: Iterable[str] = (), links: Iterable[str] = ()) -> str:
    """Our own output with any personal data removed. Used when patterns improve (PRV-18)."""
    for hit in reversed(personal_data(text, facts=facts, links=links)):
        text = text[: hit.start] + pii.REDACTED + text[hit.end :]
    return text
