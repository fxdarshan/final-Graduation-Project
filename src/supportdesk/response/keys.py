"""Question keys (architecture 12.1): the same question in other words gets the same key.

1. A phrase from config/question_keys.yaml.
2. The rules that search the facts: scheme and topic, fee topic and product, KYC topic.
3. Otherwise an `unmapped.*` key from the question's main words, so repeats still group.

A key from steps 1 and 2 is strong and may get a canonical answer. Step 3 is weak. Matching by
embeddings, and measuring its limits, needs the model and is not done yet.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from supportdesk.corpus import kyc, search
from supportdesk.ported.bolosip.retriever import phrase_topics, tokenize
from supportdesk.ported.bolosip.schemes import resolve


@dataclass(frozen=True)
class Key:
    key: str
    method: str  # phrase, rules, group or human
    strong: bool


@cache
def _config(path: Path) -> dict:
    return yaml.safe_load(path.read_text("utf-8"))


def team_for(key: str | None, config: Path) -> str:
    teams = _config(config / "question_keys.yaml")["teams"]
    return teams.get((key or "unmapped").split(".")[0], teams["unmapped"])


def theme_for(key: str | None, config: Path) -> str | None:
    return _config(config / "question_keys.yaml")["themes"].get((key or "").split(".")[0])


def wording_for(key: str, config: Path) -> str | None:
    rows = _config(config / "question_keys.yaml")["keys"]
    return next((r["wording"] for r in rows if r["key"] == key), None)


def key_for(question: str, config: Path) -> Key | None:
    text = search.tidy(question)
    for row in _config(config / "question_keys.yaml")["keys"]:
        if any(re.search(rf"\b{re.escape(p)}\b", text) for p in row["phrases"]):
            return Key(row["key"], "phrase", True)
    if kyc.is_kyc(question) and (topic := kyc.topic_of(text)):
        return Key(f"kyc.{topic.removesuffix('_general')}", "rules", True)
    fee_topic = search.topic_of(text)
    scheme = resolve(question)
    fund_topics = sorted(phrase_topics(question))
    if scheme.kind == "one" and len(fund_topics) == 1 and not search._FUND_FEE.search(text):
        return Key(f"scheme.{fund_topics[0]}.{scheme.scheme_id}", "rules", True)
    if fee_topic:
        products = search.products_of(text)
        tail = f".{products[0]}" if len(products) == 1 else ""
        return Key(f"fee.{fee_topic}{tail}", "rules", True)
    if scheme.kind == "one":
        return Key(
            f"scheme.{fund_topics[0] if fund_topics else 'about'}.{scheme.scheme_id}",
            "rules",
            bool(fund_topics),
        )
    words = sorted({w for w in tokenize(text) if len(w) > 2})[:6]
    if not words:
        return None  # a greeting or an empty message is not counted
    return Key(
        "unmapped." + hashlib.sha256(" ".join(words).encode()).hexdigest()[:10], "group", False
    )
