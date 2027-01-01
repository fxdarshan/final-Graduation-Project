"""Which MCP tool does each write (config/publish.toml, git-ignored). Draft only: no send tools.

It is a file of its own because Pulse's loader for config/mcp.toml refuses unknown sections.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, model_validator

from supportdesk.ported.pulse.config import McpServer

OPERATIONS = ("docs.append", "gmail.create_draft")


class PublishConfigError(Exception):
    """The mapping is unsafe or incomplete. The app must not start."""


class Binding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server: str
    tool: str


class PublishConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    servers: dict[str, McpServer]
    tools: dict[str, Binding]

    @model_validator(mode="after")
    def _safe(self) -> PublishConfig:
        for op, binding in self.tools.items():
            if op not in OPERATIONS:
                raise ValueError(f"unknown operation {op}")
            if "send" in binding.tool.lower():  # AG-7: checked when loaded and when called
                raise ValueError(f"{op} maps to '{binding.tool}', which looks like a send tool")
            if binding.server not in self.servers:
                raise ValueError(f"{op} uses unknown server '{binding.server}'")
        return self


def load(path: Path) -> PublishConfig | None:
    """None if there is no file. An unsafe file raises, so the app refuses to start."""
    if not path.exists():
        return None
    raw = tomllib.loads(path.read_text("utf-8"))
    raw = {"servers": raw.get("servers", {}), "tools": raw.get("publish_tools", {})}
    try:
        return PublishConfig.model_validate(raw)
    except ValueError as exc:
        raise PublishConfigError(f"config/publish.toml: {exc}") from None
