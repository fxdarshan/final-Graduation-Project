"""The four tools the Agentic RAG agent may plan (architecture 10.3). Each reads, never writes."""

from __future__ import annotations

from dataclasses import dataclass

from supportdesk.corpus import kyc, search
from supportdesk.ported.bolosip import pipeline, registry
from supportdesk.response.knowledge import SCHEME_PAGES, Knowledge


@dataclass(frozen=True)
class ToolResult:
    status: str  # hit, miss or clarify
    fact_id: str | None = None
    text: str | None = None  # the reply body, built from the fact only
    searched: tuple[str, ...] = ()
    reason: str = ""
    choices: tuple[str, ...] = ()
    scheme_id: str | None = None
    topic: str | None = None


def canonical(question: str, know: Knowledge) -> ToolResult:
    """An active explainer for a strong key. There are none until phase 6."""
    return ToolResult("miss", reason="no_canonical")


def scheme_facts(question: str, know: Knowledge) -> ToolResult:
    """BoloSIP's pipeline, unchanged: it resolves the scheme and topic and checks the match."""
    reply, _ = pipeline.handle(question, retriever=know.retriever)
    searched = (SCHEME_PAGES,)
    if reply.kind == "clarify":
        return ToolResult(
            "clarify", searched=searched, reason="which_scheme", choices=reply.candidates or ()
        )
    if reply.kind != "answer" or reply.source is None:
        return ToolResult("miss", searched=searched, reason=f"scheme_{reply.kind}")
    chunk = _chunk_for(know, reply.text, reply.source.url, reply.scheme_id)
    if chunk is None:
        return ToolResult("miss", searched=searched, reason="scheme_fact_unknown")
    return ToolResult(
        "hit",
        fact_id=f"scheme:{chunk['id']}",
        text=reply.text,
        searched=searched,
        scheme_id=chunk.get("scheme_id"),
        topic=chunk["topic"],
    )


def _chunk_for(know: Knowledge, text: str, url: str, scheme_id: str | None) -> dict | None:
    same = [
        c
        for c in know.retriever.chunks
        if c["source_url"] == url and c.get("scheme_id") == scheme_id
    ]
    return next(
        (c for c in same if " ".join(c["text"].split())[:50] in " ".join(text.split())), None
    )


def fee_facts(question: str, know: Knowledge) -> ToolResult:
    found = search.search(know.fees, question, config=know.config, today=know.today())
    if isinstance(found, search.Ask):
        return ToolResult(
            "clarify",
            searched=know.names(know.fees, ("platform", "regulator")),
            reason="which_product",
            choices=found.products,
            topic=found.topic,
        )
    if isinstance(found, search.Miss):
        return ToolResult(
            "miss", searched=know.names(know.fees, found.searched), reason=found.reason
        )
    return ToolResult(
        "hit",
        found.fact.id,
        found.fact.text,
        know.names(know.fees, ("platform", "regulator")),
        topic=found.fact.topic,
    )


def process_facts(question: str, know: Knowledge) -> ToolResult:
    found = kyc.search(know.kyc, question, config=know.config, today=know.today())
    if isinstance(found, search.Miss):
        return ToolResult("miss", searched=found.searched, reason=found.reason)
    return ToolResult(
        "hit", found.fact.id, found.fact.text, know.names(know.kyc), topic=found.fact.topic
    )


RUN = {
    "canonical": canonical,
    "scheme_facts": scheme_facts,
    "fee_facts": fee_facts,
    "process_facts": process_facts,
}
SCHEME_IDS = frozenset(registry.BY_ID)
