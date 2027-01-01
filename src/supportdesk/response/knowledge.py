"""Everything the agents may search, loaded once at start (architecture 8.5)."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from supportdesk.corpus import embedder, fees, schemes
from supportdesk.corpus.fees import Fact
from supportdesk.ported.bolosip import embedder as bolosip_embedder
from supportdesk.ported.bolosip import vectorstore
from supportdesk.ported.bolosip.retriever import Retriever

INDIA = ZoneInfo("Asia/Kolkata")


def share_model(retriever: Retriever, model: Any, chroma_dir: Path) -> None:
    """Search schemes by meaning with the app's model, after BoloSIP's own checks.

    If the stored vectors don't match the facts, the keyword search stays, as in BoloSIP.
    """
    folder = retriever.corpus_path.parent
    vectors, meta = vectorstore.load_vectors(folder / "embeddings.npy", folder / "embeddings.json")
    sha = bolosip_embedder.texts_hash(retriever.chunks)
    if meta is None or meta.get("model") != embedder.MODEL or meta.get("texts_sha256") != sha:
        retriever.reason = "stored vectors missing or stale"
        return
    if vectorstore.mismatch(vectors, meta, retriever.chunks):
        retriever.reason = "stored vectors damaged"
        return
    store = vectorstore.open_store(retriever.chunks, sha, chroma_dir)
    if store is not None:
        retriever.embedder = bolosip_embedder.Embedder(model, embedder.MODEL)
        retriever.store, retriever.reason = store, ""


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
    def load(
        cls,
        root: Path,
        loaded: dict[str, fees.FeeCorpus] | None = None,
        *,
        model: Any = None,
        data_dir: Path | None = None,
    ) -> Knowledge:
        """`model` is the app's embedding model. It is shared, never loaded a second time:
        two copies of it don't fit in the host's 1 GB."""
        loaded = loaded or {name: fees.load(root / "data", name) for name in ("fees", "kyc")}
        retriever = Retriever(root / "data" / "corpus.json", mode="bm25")
        if hasattr(model, "embed") and os.environ.get("BOLOSIP_RETRIEVER", "auto") != "bm25":
            share_model(retriever, model, (data_dir or root / "data") / "chroma")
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
