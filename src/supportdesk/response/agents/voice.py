"""The Voice of customer agent: team, related theme, and how often this was asked this week.

It reads the count through a function the orchestrator gives it, so it never opens the store.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

from supportdesk.response import keys
from supportdesk.response.contract import AgentInput, AgentResult


async def run(data: AgentInput, config: Path, count: Callable[[str, str], int]) -> AgentResult:
    key = data.question_key
    # In a thread, so it runs beside the other agents
    asked = await asyncio.to_thread(lambda: count(data.iso_week, key) if key else 0)
    return AgentResult(
        "voice",
        "hit",
        team=keys.team_for(data.question_key, config),
        theme_id=keys.theme_for(data.question_key, config),
        asked_this_week=asked,
        reason="routed",
    )
