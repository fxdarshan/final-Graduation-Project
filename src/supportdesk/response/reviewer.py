"""The reviewer (architecture 10.5). It sees the draft and its fact, not which agent chose it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from supportdesk import guard
from supportdesk.corpus.fees import Fact
from supportdesk.ported.bolosip.composer import numbers_and_dates
from supportdesk.ported.bolosip.textutil import split_sentences
from supportdesk.response.replies import FOOTER, show_date

PROTECTED = ("not", "no", "up to", "minimum", "maximum", "whichever", "per", "only", "except")
_LINK = re.compile(r"https?://\S+")
_SLANG = re.compile(
    r"[!\U0001F300-\U0001FAFF\u2600-\u27BF]|\b(?:guaranteed?|promise|definitely|bro|lol|pls)\b",
    re.I,
)


@dataclass
class Review:
    blocks: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.blocks


def _words(text: str) -> set[str]:
    low = f" {text.lower()} "
    return {w for w in PROTECTED if re.search(rf"\b{w}\b", low)}


def review(
    text: str,
    fact: Fact,
    *,
    today: date,
    origin: str = "fact",
    question_kinds: tuple[str, ...] = (),
    margin: float = 1.0,
    conflict: bool = False,
) -> Review:
    out = Review()
    lines = text.rstrip().split("\n")
    body = " ".join(line for line in lines if not line.startswith(("Source: ", FOOTER)))
    if not 1 <= len(split_sentences(body)) <= 3:
        out.blocks.append("R1_sentences")
    links = _LINK.findall(text)
    if len(links) != 1 or links[0].rstrip(".,)") != fact.source_url:
        out.blocks.append("R2_link")
    got_numbers, got_dates = numbers_and_dates(body)
    fact_numbers, fact_dates = numbers_and_dates(fact.text)
    if not got_numbers <= fact_numbers or not got_dates <= fact_dates:
        out.blocks.append("R3_numbers")
    if guard.personal_data(text, facts=[fact.text], links=[fact.source_url]):
        out.blocks.append("R4_personal_data")
    if guard.advice_or_returns(body):
        out.blocks.append("R5_advice")
    if _SLANG.search(body):
        out.blocks.append("R6_tone")
    if origin == "llm" and not _words(fact.text) <= _words(body):
        out.blocks.append("R11_protected_words")
    if lines[-1] != f"{FOOTER}{show_date(fact.as_of)}":
        out.blocks.append("R13_footer")
    if conflict:
        out.flags.append("source_conflict")
    if fact.is_old(today):
        out.flags.append("fact_old")
    if margin < 0.05:
        out.flags.append("weak_match")
    if question_kinds:
        out.flags.append("personal_data_removed")
    if origin == "human":
        out.flags.append("edited")
    return out
