"""What one write call did (architecture 13.4)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

# A refusal that says nothing changed. Anything else that isn't a success may have written.
_REFUSED = re.compile(
    r"\b(?:400|401|403|404|429)\b|rate.?limit|quota|unauthori[sz]ed|forbidden|permission|"
    r"not found|invalid|credential|sign in|expired",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Outcome:
    state: Literal["done", "failed", "unknown"]
    code: str  # a short fixed code, never the text written
    external_ref: str | None = None  # the document or draft id


def from_error(message: str) -> Outcome:
    if "OUTCOME_UNKNOWN" in message or not _REFUSED.search(message):
        return Outcome("unknown", "outcome_unknown")
    return Outcome("failed", "refused")
