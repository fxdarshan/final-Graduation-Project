"""The Agentic RAG agent (architecture 10.3): canonical answer, plan, retrieve, check, re-plan."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from supportdesk.corpus import fees, kyc, search
from supportdesk.llm.gateway import Gateway, Task
from supportdesk.ported.bolosip.retriever import phrase_topics
from supportdesk.ported.bolosip.schemes import resolve
from supportdesk.ported.bolosip.topics import SCHEME_TOPICS
from supportdesk.response import tools
from supportdesk.response.contract import MAX_PLANS, PLAN_SECONDS, AgentInput, AgentResult, PlanStep
from supportdesk.response.knowledge import Knowledge

SEARCH_TOOLS = ("scheme_facts", "process_facts", "fee_facts")
PLAN_TASK = Task(
    name="plan",
    loop="response",
    system=(
        "You plan searches for a customer-support desk. Reply in JSON as "
        '{"steps": [{"tool": ..., "scheme_id": ..., "topic": ..., "product": ...}]}. '
        "tool is one of scheme_facts (HDFC Mutual Fund scheme facts), process_facts (KYC "
        "and account processes) or fee_facts (Groww charges and statutory levies). Give 1 to 3 "
        "steps, most likely first. Use null for fields you do not know. Never answer the question."
    ),
    seconds=PLAN_SECONDS,
    max_tokens=300,
)


class ProposedStep(BaseModel):
    tool: str
    scheme_id: str | None = None
    topic: str | None = None
    product: str | None = None


class Proposal(BaseModel):
    steps: list[ProposedStep]


def rule_plans(question: str) -> list[str]:
    """Which tools, most likely first. Empty if the words give no sign."""
    text = search.tidy(question)
    scheme = resolve(question)
    named_scheme = scheme.kind in (
        "one",
        "ambiguous",
        "multiple",
        "other_amc",
        "not_covered",
        "non_fund",
    )
    fund_topic = bool(phrase_topics(question))
    fee = search.topic_of(text) is not None
    order: list[str] = []
    if kyc.is_kyc(question):
        order.append("process_facts")
    if (
        fee
        and (not named_scheme or search._FUND_FEE.search(text))
        and not search._FUND_COST.search(text)
    ):
        order.append("fee_facts")
    if named_scheme or fund_topic:
        order.append("scheme_facts")
    if fee and "fee_facts" not in order:
        order.append("fee_facts")
    return order


def valid(proposal: Proposal | None) -> list[PlanStep] | None:
    """Code checks the LLM's plan: known tools, schemes, topics and products, at most 3 steps."""
    if proposal is None or not 1 <= len(proposal.steps) <= 3:
        return None
    topics = set(SCHEME_TOPICS) | {t for t, _ in search.TOPICS} | {t for t, _ in kyc.TOPICS}
    steps = []
    for s in proposal.steps:
        if s.tool not in SEARCH_TOOLS or (s.scheme_id and s.scheme_id not in tools.SCHEME_IDS):
            return None
        if (s.topic and s.topic not in topics) or (s.product and s.product not in fees.PRODUCTS):
            return None
        steps.append(PlanStep(s.tool, s.scheme_id, s.topic, s.product))  # type: ignore[arg-type]
    return steps


def fits(step: PlanStep, found: tools.ToolResult) -> bool:
    """Accept a fact only for the scheme and topic that were planned."""
    if step.scheme_id and found.scheme_id != step.scheme_id:
        return False
    return not (step.topic and found.topic and found.topic.removesuffix("_general") != step.topic)


async def run(data: AgentInput, know: Knowledge, llm: Gateway | None) -> AgentResult:
    question = data.question.value
    steps: list[PlanStep] = []
    if data.key_is_strong:
        found = tools.canonical(question, know)
        steps.append(PlanStep("canonical", result="hit" if found.status == "hit" else "miss"))
        if found.status == "hit":
            return AgentResult(
                "rag", "hit", explainer_ref=found.fact_id, plan=tuple(steps), planned_by="rules"
            )

    planned_by = "rules"
    planned = [PlanStep(tool) for tool in rule_plans(question)]  # type: ignore[arg-type]
    if not planned and llm is not None:
        proposal = await llm.complete(PLAN_TASK, data.question, Proposal)
        checked = valid(proposal)
        if checked:
            planned, planned_by = checked, "llm"
        elif proposal is not None:
            steps.append(PlanStep("scheme_facts", result="rejected"))  # a plan code refused
    if not planned:
        planned = [PlanStep("scheme_facts"), PlanStep("fee_facts")]

    searched: list[str] = []
    clarify: tuple[tools.ToolResult, PlanStep] | None = None
    for step in planned[:MAX_PLANS]:  # each further step is a new plan, after a miss
        found = await asyncio.to_thread(tools.RUN[step.tool], question, know)
        searched += [s for s in found.searched if s not in searched]
        if found.status == "hit" and fits(step, found):
            steps.append(PlanStep(step.tool, step.scheme_id, step.topic, step.product, "hit"))
            fact = know.facts.get(found.fact_id or "")
            return AgentResult(
                "rag", "hit", margin=1.0, fact_id=found.fact_id, searched=tuple(searched),
                plan=tuple(steps), planned_by=planned_by, reason=step.tool,
                extra={"body": found.text or (fact.text if fact else "")},
            )  # fmt: skip
        result = "clarify" if found.status == "clarify" else "miss"
        steps.append(PlanStep(step.tool, step.scheme_id, step.topic, step.product, result))
        if found.status == "clarify" and clarify is None:
            clarify = (found, step)
    if clarify is not None:
        found, step = clarify
        return AgentResult(
            "rag", "clarify", searched=tuple(searched), plan=tuple(steps), planned_by=planned_by,
            reason=found.reason, choices=tuple(found.choices),
        )  # fmt: skip
    return AgentResult(
        "rag",
        "miss",
        searched=tuple(searched),
        plan=tuple(steps),
        planned_by=planned_by,
        reason="nothing_matched",
    )
