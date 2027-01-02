"""The executor: the only code that may reach MCP (AG-1, architecture 13.4).

States: approved, calling, then done, failed or unknown. The write happens once. If the app
stops before the call, the action continues on the next start, within an hour of approval.
If it stops during the call, the action is `unknown` and a person checks the Doc.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from supportdesk.gate import actions
from supportdesk.gate.actions import EXPIRES_AFTER_SECONDS, FactLookup
from supportdesk.logs import event
from supportdesk.publish import config as publish_config
from supportdesk.publish.fake import FakeWriter
from supportdesk.publish.outcome import Outcome
from supportdesk.store.db import now, transaction

PublishConfigError = publish_config.PublishConfigError
OPERATION = {
    "pulse_to_doc": "docs.append",
    "explainer_to_doc": "docs.append",
    "email_draft": "gmail.create_draft",
}


class Writer(Protocol):
    async def write(self, operation: str, arguments: dict[str, str]) -> Outcome: ...


def writer_for(mode: str, config_path: Path) -> Writer:
    """dry_run writes to the fake. live needs a safe config/publish.toml, or the app won't start.

    The file is checked in both modes, so a send tool is caught before anyone relies on it.
    """
    loaded = publish_config.load(config_path)
    if mode != "live":
        return FakeWriter()
    if loaded is None or set(loaded.tools) != set(publish_config.OPERATIONS):
        raise PublishConfigError(
            "live mode needs config/publish.toml mapping docs.append and gmail.create_draft"
        )
    from supportdesk.publish.mcp import McpWriter  # the MCP library loads only in live mode

    return McpWriter(loaded)


def arguments(action: sqlite3.Row, env: Mapping[str, str]) -> dict[str, str]:
    payload = json.loads(action["payload"])
    where = actions.destination_value(action["destination_key"], env)
    if action["type"] == "email_draft":
        return {"to": where, "subject": payload["title"], "body": payload["text"]}
    return {"document_id": where, "content": payload["text"]}


def _start(
    db: sqlite3.Connection, action_id: str, facts: FactLookup, env: Mapping[str, str]
) -> sqlite3.Row | None:
    """Move approved to calling, after the checks pass again. None if it must not go ahead."""
    with transaction(db):
        action = db.execute("SELECT * FROM actions WHERE action_id = ?", (action_id,)).fetchone()
        run = db.execute("SELECT * FROM executions WHERE action_id = ?", (action_id,)).fetchone()
        if action is None or run is None or run["state"] != "approved":
            return None
        decided = db.execute(
            "SELECT decided_at FROM approvals WHERE action_id = ?", (action_id,)
        ).fetchone()
        late = actions.age_seconds(decided["decided_at"]) > EXPIRES_AFTER_SECONDS
        if late or actions.still_valid(db, action, facts, env):
            db.execute(
                "UPDATE executions SET state = 'void', finished_at = ?, result_code = ?"
                " WHERE action_id = ?",
                (now(), "expired" if late else "changed", action_id),
            )
            db.execute("UPDATE actions SET status = 'void' WHERE action_id = ?", (action_id,))
            return None
        db.execute(
            "UPDATE executions SET state = 'calling', started_at = ? WHERE action_id = ?",
            (now(), action_id),
        )
        db.execute("UPDATE actions SET status = 'calling' WHERE action_id = ?", (action_id,))
    return action


async def execute(
    db: sqlite3.Connection,
    action_id: str,
    writer: Writer,
    facts: FactLookup,
    env: Mapping[str, str] = os.environ,
) -> str:
    action = _start(db, action_id, facts, env)
    if action is None:
        row = db.execute(
            "SELECT state FROM executions WHERE action_id = ?", (action_id,)
        ).fetchone()
        return row["state"] if row else "missing"
    try:
        outcome = await writer.write(OPERATION[action["type"]], arguments(action, env))
    except Exception:  # anything odd after the call started may have written
        outcome = Outcome("unknown", "writer_error")
    with transaction(db):
        db.execute(
            "UPDATE executions SET state = ?, finished_at = ?, result_code = ?, external_ref = ?"
            " WHERE action_id = ?",
            (outcome.state, now(), outcome.code, outcome.external_ref, action_id),
        )
        db.execute("UPDATE actions SET status = ? WHERE action_id = ?", (outcome.state, action_id))
        if outcome.state == "done":
            actions.mark_written(db, action_id)
    event("action", type=action["type"], state=outcome.state, code=outcome.code)
    return outcome.state


async def recover(
    db: sqlite3.Connection, writer: Writer, facts: FactLookup, env: Mapping[str, str] = os.environ
) -> None:
    """At start: a call that was under way may have written, so it is unknown. Approved ones
    that never started continue, if still within the hour and still valid."""
    with transaction(db):
        db.execute(
            "UPDATE executions SET state = 'unknown', result_code = 'stopped_mid_call'"
            " WHERE state = 'calling'"
        )
        db.execute("UPDATE actions SET status = 'unknown' WHERE status = 'calling'")
    waiting = [
        r[0] for r in db.execute("SELECT action_id FROM executions WHERE state = 'approved'")
    ]
    for action_id in waiting:
        await execute(db, action_id, writer, facts, env)
