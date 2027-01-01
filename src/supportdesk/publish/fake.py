"""A fake MCP writer (P4.6). It records what it was asked to write and never leaves the app.

`dry_run` uses it, and tests use its modes: ok, refuse, timeout, and write_then_timeout,
where the text is written but the reply is lost.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from supportdesk.publish.outcome import Outcome, from_error


@dataclass
class FakeWriter:
    mode: str = "ok"
    written: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    calls: int = 0

    async def write(self, operation: str, arguments: dict[str, str]) -> Outcome:
        self.calls += 1
        if self.mode == "refuse":
            return from_error("403 permission denied")
        if self.mode == "timeout":
            return from_error("TimeoutError")
        self.written.append((operation, dict(arguments)))
        if self.mode == "write_then_timeout":
            return from_error("TimeoutError")
        return Outcome("done", "ok", f"fake-{self.calls}")
