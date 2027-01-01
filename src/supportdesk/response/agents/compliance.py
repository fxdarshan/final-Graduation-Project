"""The Compliance agent: advice, comparisons, returns, instructions. It can only block."""

from __future__ import annotations

import asyncio

from supportdesk import guard
from supportdesk.response.contract import AgentInput, AgentResult


async def run(data: AgentInput) -> AgentResult:
    intent = await asyncio.to_thread(guard.check, data.question.value)  # runs beside the others
    urgent = data.urgent or intent.urgent
    extra = {"urgent": urgent} if urgent else {}
    if intent.refused:
        return AgentResult("compliance", "block", reason=intent.reason or "", extra=extra)
    if intent.reason == "language":
        return AgentResult("compliance", "clarify", reason="language", extra=extra)
    return AgentResult("compliance", "hit", reason="allowed", extra=extra)
