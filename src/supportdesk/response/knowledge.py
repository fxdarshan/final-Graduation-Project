"""Everything the agents may search, loaded once at start (architecture 8.5)."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from supportdesk.corpus import fees, schemes
from supportdesk.corpus.fees import Fact
from supportdesk.ported.bolosip.retriever import Retriever

INDIA = ZoneInfo("Asia/Kolkata")
SCHEME_PAGES = "HDFC Mutual Fund scheme pages (27 schemes) and AMFI/SEBI notes"


def today_in_india() -> date:
    from datetime import datetime

    return datetime.now(INDIA).date()


@dataclass
class Knowledge:
    fees: fees.FeeCorpus
    kyc: fees.FeeCorpus
    retriever: Retriever
    config: Path
    today: Callable[[], date] = today_in_india
    facts: dict[str, Fact] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.facts = {
            f.id: f
            for f in (
                *schemes.load(self.retriever.corpus_path.parent),
                *self.fees.facts,
                *self.kyc.facts,
            )
        }

    @classmethod
    def load(cls, root: Path, loaded: dict[str, fees.FeeCorpus] | None = None) -> Knowledge:
        loaded = loaded or {name: fees.load(root / "data", name) for name in ("fees", "kyc")}
        mode = os.environ.get("BOLOSIP_RETRIEVER", "auto")
        retriever = Retriever(root / "data" / "corpus.json", mode=mode)
        return cls(loaded["fees"], loaded["kyc"], retriever, root / "config")

    def corpus_for(self, fact: Fact) -> fees.FeeCorpus | None:
        return {"process": self.kyc, "platform": self.fees, "regulator": self.fees}.get(fact.set)

    def in_conflict(self, fact: Fact) -> bool:
        corpus = self.corpus_for(fact)
        if corpus is None:
            return False
        return any(fact.fact_key == c.fact_key for c in corpus.conflicts(self.today()))

    def names(self, corpus: fees.FeeCorpus, sets: tuple[str, ...] | None = None) -> tuple[str, ...]:
        return tuple(
            s.name
            for s in corpus.sources.values()
            if s.authority is not None and (sets is None or s.set in sets)
        )
