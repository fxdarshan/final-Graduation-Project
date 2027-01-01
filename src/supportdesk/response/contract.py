"""What agents receive and return (architecture 10.2).

Results hold ids and fixed codes only. There is no free-text field, so agent state has nowhere
to keep a customer's words or personal data (SC-1).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

from supportdesk.guard import SafeText

Tool = Literal["canonical", "scheme_facts", "process_facts", "fee_facts"]
TOOLS: tuple[Tool, ...] = ("canonical", "scheme_facts", "process_facts", "fee_facts")
Status = Literal["hit", "miss", "block", "clarify", "error"]

AGENT_SECONDS = 10.0
PLAN_SECONDS = 3.0  # the LLM's plan proposal; rules plan if it is slower
MAX_PLANS = 2


@dataclass(frozen=True)
class AgentInput:
    question: SafeText
    question_key: str | None
    key_is_strong: bool  # may a canonical answer be used?
    iso_week: str
    urgent: str | None = None
    pii_kinds: tuple[str, ...] = ()  # kinds removed when the question arrived, never values


@dataclass(frozen=True)
class PlanStep:
    """One search the Agentic RAG agent chose. Only ids from fixed lists."""

    tool: Tool
    scheme_id: str | None = None
    topic: str | None = None
    product: str | None = None
    result: Literal["hit", "miss", "clarify", "rejected"] = "miss"


@dataclass(frozen=True)
class AgentResult:
    agent: str
    status: Status
    margin: float = 0.0
    fact_id: str | None = None
    explainer_ref: str | None = None
    searched: tuple[str, ...] = ()  # names of the documents searched
    plan: tuple[PlanStep, ...] = ()
    planned_by: Literal["rules", "llm", ""] = ""
    reason: str = ""  # a fixed code, never free text
    review_ids: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()  # names to choose from when the status is "clarify"
    team: str | None = None
    theme_id: str | None = None
    asked_this_week: int = 0
    started_at: str = ""
    ended_at: str = ""
    extra: dict[str, str] = field(default_factory=dict)  # codes only, such as the scheme id

    def stored(self) -> dict:
        """The form kept in agent_runs.result."""
        kept = {k: v for k, v in asdict(self).items() if v not in ("", (), [], {}, None, 0, 0.0)}
        if "extra" in kept:  # the reply body is fact text, kept in the draft, not here
            kept["extra"] = {k: v for k, v in kept["extra"].items() if k != "body"} or None
        return {k: v for k, v in kept.items() if v is not None}
