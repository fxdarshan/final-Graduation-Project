"""The real writer: connect (retried), check the tools, then write exactly once (AG-5).

Pulse's client retries writes on timeouts, which is safe for replacing a document and unsafe
for an append: a timeout can come after Google added the text. Here the write is never retried.
"""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from typing import Any

from mcp import Client

from supportdesk.ported.pulse.publish.mcp_client import _all_tools, _brief, _parse, open_target
from supportdesk.publish.config import PublishConfig
from supportdesk.publish.outcome import Outcome, from_error

CONNECT_TRIES = 3
WRITE_SECONDS = 90.0
_ID_KEYS = ("documentId", "document_id", "draftId", "draft_id", "id")


class McpWriter:
    def __init__(self, config: PublishConfig, targets: dict[str, Any] | None = None) -> None:
        self.config = config
        self.targets = targets or {}

    async def _connect(self, stack: AsyncExitStack, server: str) -> Client:
        problem = "not_tried"
        for attempt in range(CONNECT_TRIES):  # nothing has been written yet, so retrying is safe
            try:
                target = self.targets.get(server) or await open_target(
                    server, self.config.servers[server], stack
                )
                return await stack.enter_async_context(Client(target))
            except Exception as exc:
                problem = _brief(exc)
                await asyncio.sleep(2**attempt)
        raise ConnectionError(problem)

    async def write(self, operation: str, arguments: dict[str, str]) -> Outcome:
        binding = self.config.tools.get(operation)
        if binding is None:
            return Outcome("failed", "not_mapped")
        if "send" in binding.tool.lower():
            return Outcome("failed", "send_tool_refused")
        async with AsyncExitStack() as stack:
            try:
                client = await self._connect(stack, binding.server)
                if binding.tool not in await _all_tools(client):
                    return Outcome("failed", "tool_missing")
            except Exception:
                return Outcome("failed", "connect_failed")  # nothing was sent
            try:  # the one write: never repeated
                result = await asyncio.wait_for(
                    client.call_tool(binding.tool, arguments), WRITE_SECONDS
                )
            except Exception as exc:
                return from_error(_brief(exc))
            text = "\n".join(getattr(b, "text", "") for b in (result.content or []))
            if getattr(result, "is_error", False):
                return from_error(text)
            return Outcome(
                "done", "ok", _reference(getattr(result, "structured_content", None), text)
            )


def _reference(structured: Any, text: str) -> str | None:
    """The document or draft id, from the structured reply or the JSON text."""
    found = structured if isinstance(structured, dict) else _parse(text)
    if isinstance(found, dict) and isinstance(found.get("result"), dict):
        found = found["result"]
    if not isinstance(found, dict):
        return None
    return next((str(found[k]) for k in _ID_KEYS if found.get(k)), None)
