"""The orchestrator (architecture 10.4): run the agents together, then apply six rules in order.

It decides and reviews. It does not write: the queue stores its decision in one transaction.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from supportdesk.llm.gateway import Gateway
from supportdesk.response import replies, reviewer
from supportdesk.response.agents import compliance, rag, voice
from supportdesk.response.contract import AGENT_SECONDS, AgentInput, AgentResult
from supportdesk.response.knowledge import Knowledge
from supportdesk.store.db import now as stamp

NO_REPLY = ("account_security", "distress")  # a person answers these (GAP-24)


@dataclass
class Decision:
    outcome: str | None  # draft, not_covered, refused, needs_clarification; None means try again
    reply: str | None  # the draft, or the fixed reply to approve
    results: dict[str, AgentResult]
    team: str
    reason: str
    flags: list[str] = field(default_factory=list)
    fact_id: str | None = None


async def timed(
    name: str, work: Awaitable[AgentResult], seconds: float = AGENT_SECONDS
) -> AgentResult:
    started = stamp()
    try:
        result = await asyncio.wait_for(work, seconds)
    except TimeoutError:
        result = AgentResult(name, "error", reason="timeout")
    except Exception as exc:  # an agent's failure is a result, never a crash
        result = AgentResult(name, "error", reason=type(exc).__name__)
    return replace(result, started_at=started, ended_at=stamp())


async def decide(
    data: AgentInput,
    know: Knowledge,
    llm: Gateway | None,
    count: Callable[[str, str], int],
    *,
    agents: dict[str, Callable[[], Awaitable[AgentResult]]] | None = None,
) -> Decision:
    work = agents or {
        "rag": lambda: rag.run(data, know, llm),
        "compliance": lambda: compliance.run(data),
        "voice": lambda: voice.run(data, know.config, count),
    }
    done = await asyncio.gather(*(timed(name, make()) for name, make in work.items()))
    results = {r.agent: r for r in done}
    results.update(
        {
            name: AgentResult(name, "error", reason="bad_result")
            for name in work
            if name not in results
        }
    )
    rag_r, comp, voc = results["rag"], results["compliance"], results["voice"]
    team = voc.team or "Support"
    flags = ["voice_failed"] if voc.status == "error" else []
    if data.pii_kinds:
        flags.append("personal_data_removed")
    urgent = comp.extra.get("urgent") or data.urgent
    if urgent == "shared_secret":
        flags.append("shared_secret")

    # Rule 1: Compliance failed, so nothing may be sent. Try again.
    if comp.status == "error":
        return Decision(None, None, results, team, "compliance_failed", flags)
    if urgent in NO_REPLY:
        return Decision("not_covered", None, results, "Support", f"urgent_{urgent}", flags)
    # Rule 2: refused, politely, with an education link.
    if comp.status == "block":
        return Decision(
            "refused",
            replies.refusal(comp.reason),
            results,
            "Compliance",
            f"refused_{comp.reason}",
            [*flags, "refused"],
        )
    if comp.status == "clarify":
        return Decision(
            "needs_clarification", replies.clarify("language", ()), results, team, "language", flags
        )
    if rag_r.status == "error":  # nothing was searched, so "not covered" would be untrue
        return Decision(None, None, results, team, "rag_failed", flags)
    # Rule 3 (phase 6): a canonical answer, word for word. Rule 4: ask which one.
    if rag_r.status == "clarify":
        text = replies.clarify(rag_r.reason, rag_r.choices)
        return Decision("needs_clarification", text, results, team, rag_r.reason, flags)
    # Rule 5: a draft from one fact, if the reviewer passes it.
    if rag_r.status == "hit" and rag_r.fact_id in know.facts:
        fact = know.facts[rag_r.fact_id]
        text = replies.draft(rag_r.extra.get("body") or fact.text, fact)
        checked = reviewer.review(
            text, fact, today=know.today(), question_kinds=data.pii_kinds,
            margin=rag_r.margin, conflict=know.in_conflict(fact),
        )  # fmt: skip
        if not checked.passed and text != replies.draft(
            fact.text, fact
        ):  # fall back to the stored fact
            text = replies.draft(fact.text, fact)
            checked = reviewer.review(
                text, fact, today=know.today(), question_kinds=data.pii_kinds, margin=rag_r.margin
            )
        if checked.passed:
            if not data.key_is_strong:
                checked.flags.append("weak_key")
            all_flags = list(dict.fromkeys([*flags, *checked.flags]))
            return Decision(
                "draft", text, results, team, f"{rag_r.reason}_draft", all_flags, rag_r.fact_id
            )
        flags += [f"review_{b}" for b in checked.blocks]
    # Rule 6: nothing matched. Name every document tried.
    return Decision(
        "not_covered", replies.not_covered(rag_r.searched), results, team, "not_covered", flags
    )
