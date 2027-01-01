"""Is the right fact found? Scores every fee and scheme question (Docs/eval.md section 11.2)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from evals import retrieval_eval as bolosip
from supportdesk.corpus import fees, kyc
from supportdesk.corpus.search import Ask, Found, Miss, search
from supportdesk.ported.bolosip.retriever import Retriever

ROOT = Path(__file__).parents[1]
FEE_SETS = ("fees", "fees_holdout", "fees_fresh")
KYC_SETS = ("kyc", "kyc_holdout", "kyc_fresh")
SCHEME_SETS = ("facts", "paraphrases", "general", "holdout", "holdout2")
ANSWERS = ("not_covered", "clarify")


@dataclass
class Score:
    name: str
    total: int = 0
    correct: int = 0
    top3: int | None = None  # fees are found by name, so they have no ranked list
    missed: list[str] = field(default_factory=list)  # safe: no fact given
    wrong: list[str] = field(default_factory=list)  # a different fact, given with confidence

    def add(self, key: str, correct: bool, gave_fact: bool) -> None:
        self.total += 1
        if correct:
            self.correct += 1
        else:
            (self.wrong if gave_fact else self.missed).append(key)


def fee_scores(today: date) -> list[Score]:
    corpus = fees.load(ROOT / "data")
    scores = []
    for name in FEE_SETS:
        score = Score(name)
        for row in bolosip.load(name):
            found = search(corpus, row["question"], config=ROOT / "config", today=today)
            if isinstance(found, Ask | Miss):
                got = "clarify" if isinstance(found, Ask) else "not_covered"
            else:
                got = found.fact.id.split(":")[1]
            score.add(row["id"], got in row["expect"], got not in ANSWERS)
        scores.append(score)
    return scores


def kyc_scores(today: date) -> list[Score]:
    corpus = fees.load(ROOT / "data", "kyc")
    scores = []
    for name in KYC_SETS:
        score = Score(name)
        for row in bolosip.load(name):
            found = kyc.search(corpus, row["question"], config=ROOT / "config", today=today)
            got = found.fact.topic if isinstance(found, Found) else "not_covered"
            score.add(row["id"], got in row["expect"], got != "not_covered")
        scores.append(score)
    return scores


def scheme_scores() -> tuple[str, list[Score]]:
    retriever = Retriever(mode=os.environ.get("BOLOSIP_RETRIEVER", "bm25"))
    scores = []
    for name in SCHEME_SETS:
        score = Score(name, top3=0)
        ranked = 0
        for case in bolosip.load(name):
            decision = bolosip.decide(retriever, case["question"])
            right = bolosip.is_correct(retriever, case, decision)
            score.add(case["id"], right, decision.kind == "answer")
            if case["expect"]["kind"] == "answer" and "topic" in case["expect"]:
                ranked += 1
                score.top3 += bolosip.reciprocal_rank(retriever, case, 3) > 0
        score.top3 = round(100 * score.top3 / ranked) if ranked else None
        scores.append(score)
    return retriever.backend_name(), scores


def report(today: date) -> tuple[list[str], bool]:
    """The lines of the report, and whether it passes: no fee question may go wrong."""
    backend, schemes = scheme_scores()
    fee = fee_scores(today) + kyc_scores(today)
    lines = [
        f"Scheme search: {backend}. Fees and KYC facts are found by name. No LLM.",
        "",
        "| Set | Correct | Safe miss | **Wrong** | In the top 3 |",
        "|---|---|---|---|---|",
    ]
    for s in fee + schemes:
        wrong = f"{len(s.wrong)}" + (f" ({', '.join(s.wrong)})" if s.wrong else "")
        top = "-" if s.top3 is None else f"{s.top3}%"
        row = f"| {s.name} | {s.correct} of {s.total} | {len(s.missed)} | {wrong} | {top} |"
        lines.append(row)
    return lines, all(s.correct == s.total for s in fee)
