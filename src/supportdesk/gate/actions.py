"""Actions and approvals (architecture 13.1 to 13.3, AG-1 to AG-4).

Each action is separate: approving one starts nothing else. An approval holds only if the
action is still pending, its hash still matches (type, content, destination, version, mode)
and every fact it cites is unchanged (GAP-06).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from supportdesk.store.db import now, transaction

EXTERNAL = ("pulse_to_doc", "explainer_to_doc", "email_draft")
INTERNAL = ("activate_explainer", "mark_ready")
# A destination is stored by name. Its value comes from the environment and is hashed, never
# stored, so a recipient's address stays out of the database and a changed Doc voids approval.
DESTINATIONS = {
    "running_doc": "RUNNING_DOC_ID",
    "weekly_recipient": "WEEKLY_RECIPIENT",
    "support": "",
}
EXPIRES_AFTER_SECONDS = 3600  # GAP-25

FactLookup = Callable[[str], str | None]  # fact id -> its current hash, or None if gone


class Refused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason  # not_found, not_pending, wrong_mode, changed, fact_changed


def destination_value(key: str, env: Mapping[str, str] = os.environ) -> str:
    name = DESTINATIONS[key]
    return env.get(name, "").strip() if name else "internal"


def payload_hash(
    type_: str, payload: dict, destination_key: str, version: int, mode: str, env: Mapping[str, str]
) -> str:
    where = hashlib.sha256(destination_value(destination_key, env).encode()).hexdigest()
    body = json.dumps(
        {
            "type": type_,
            "payload": payload,
            "destination": [destination_key, where],
            "version": version,
            "mode": mode,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode()).hexdigest()


def reference(action_id: str) -> str:
    return "SD-" + hashlib.sha256(action_id.encode()).hexdigest()[:6].upper()


def create(
    db: sqlite3.Connection,
    type_: str,
    subject_id: str,
    version: int,
    payload: dict,
    *,
    mode: str,
    destination_key: str,
    facts: Mapping[str, str] = {},
    env: Mapping[str, str] = os.environ,
) -> str:
    """Store one action in a transaction of its own."""
    with transaction(db):
        return add(
            db, type_, subject_id, version, payload,
            mode=mode, destination_key=destination_key, facts=facts, env=env,
        )  # fmt: skip


def add(
    db: sqlite3.Connection,
    type_: str,
    subject_id: str,
    version: int,
    payload: Mapping[str, str],
    *,
    mode: str,
    destination_key: str,
    facts: Mapping[str, str] = {},
    env: Mapping[str, str] = os.environ,
) -> str:
    """Store one action inside the caller's transaction. An older pending action for the same
    subject becomes void (GAP-21)."""
    action_id = f"A-{uuid.uuid4().hex[:12]}"
    payload = dict(payload)
    if type_ in ("pulse_to_doc", "explainer_to_doc"):  # the entry can be found in the Doc later
        payload["text"] = f"{payload['text'].rstrip()}\nRef: {reference(action_id)}"
    digest = payload_hash(type_, payload, destination_key, version, mode, env)
    db.execute(
        "UPDATE actions SET status = 'void'"
        " WHERE type = ? AND subject_id = ? AND status = 'pending'",
        (type_, subject_id),
    )
    db.execute(
        "INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
        (action_id, type_, subject_id, version, mode, destination_key,
         json.dumps(payload, ensure_ascii=False), digest, now()),
    )  # fmt: skip
    for fact_id, fact_hash in facts.items():
        db.execute("INSERT INTO action_facts VALUES (?, ?, ?)", (action_id, fact_id, fact_hash))
    return action_id


def mark_written(db: sqlite3.Connection, action_id: str) -> None:
    """A pulse that is in the Doc is published, so a later version is titled "Revised"."""
    db.execute(
        "UPDATE pulses SET status = 'published' WHERE status != 'void' AND pulse_id ="
        " (SELECT subject_id FROM actions WHERE action_id = ? AND type = 'pulse_to_doc')",
        (action_id,),
    )


def still_valid(
    db: sqlite3.Connection, action: sqlite3.Row, facts: FactLookup, env: Mapping[str, str]
) -> str | None:
    """Why the action may no longer go ahead, or None."""
    payload = json.loads(action["payload"])
    again = payload_hash(
        action["type"],
        payload,
        action["destination_key"],
        action["subject_version"],
        action["mode"],
        env,
    )
    if again != action["payload_hash"]:
        return "changed"
    for row in db.execute(
        "SELECT fact_id, fact_hash FROM action_facts WHERE action_id = ?", (action["action_id"],)
    ):
        if facts(row["fact_id"]) != row["fact_hash"]:
            return "fact_changed"
    return None


def _void(db: sqlite3.Connection, action_id: str) -> None:
    db.execute("UPDATE actions SET status = 'void' WHERE action_id = ?", (action_id,))


def approve(
    db: sqlite3.Connection,
    action_id: str,
    shown_hash: str,
    *,
    approver: str,
    mode: str,
    facts: FactLookup,
    env: Mapping[str, str] = os.environ,
) -> str:
    """Approve exactly what was shown. Returns the new status: approved, or done if internal."""
    with transaction(db):
        action = db.execute("SELECT * FROM actions WHERE action_id = ?", (action_id,)).fetchone()
        if action is None:
            raise Refused("not_found")
        if action["status"] != "pending":
            raise Refused("not_pending")  # a double click, or a second tab
        if action["mode"] != mode:
            raise Refused("wrong_mode")  # GAP-07: dry_run items never go out live
        problem = (
            "changed"
            if shown_hash != action["payload_hash"]
            else still_valid(db, action, facts, env)
        )
        if problem:
            _void(db, action_id)
            status = "void"
        else:
            db.execute(
                "INSERT INTO approvals (action_id, decision, payload_hash, approver, decided_at)"
                " VALUES (?, 'approved', ?, ?, ?)",
                (action_id, action["payload_hash"], approver, now()),
            )
            status = _finish_internal(db, action) if action["type"] in INTERNAL else "approved"
            db.execute(
                "INSERT INTO executions (action_id, state, started_at, finished_at, result_code)"
                " VALUES (?, ?, ?, ?, ?)",
                (action_id, status, now() if status == "done" else None,
                 now() if status == "done" else None, "internal" if status == "done" else None),
            )  # fmt: skip
            db.execute("UPDATE actions SET status = ? WHERE action_id = ?", (status, action_id))
    if problem:  # raised after the commit, so the void is kept
        raise Refused(problem)
    return status


def _finish_internal(db: sqlite3.Connection, action: sqlite3.Row) -> str:
    """Internal actions finish inside the approval's transaction and never call MCP."""
    if action["type"] == "mark_ready":
        draft = db.execute(
            "SELECT * FROM drafts WHERE draft_id = ?", (action["subject_id"],)
        ).fetchone()
        if (
            draft is None
            or draft["current_version"] != action["subject_version"]
            or draft["status"] != "pending"
        ):
            raise Refused("changed")
        db.execute("UPDATE drafts SET status = 'ready' WHERE draft_id = ?", (draft["draft_id"],))
        db.execute(
            "UPDATE questions SET status = 'ready' WHERE question_id = ?", (draft["question_id"],)
        )
    elif action["type"] == "activate_explainer":
        row = db.execute(
            "SELECT topic FROM explainers WHERE explainer_id = ?", (action["subject_id"],)
        ).fetchone()
        if row is None:
            raise Refused("not_found")
        db.execute(
            "UPDATE explainers SET status = 'replaced' WHERE topic = ? AND status = 'active'",
            (row["topic"],),
        )
        db.execute(
            "UPDATE explainers SET status = 'active' WHERE explainer_id = ?",
            (action["subject_id"],),
        )
    return "done"


def reject(db: sqlite3.Connection, action_id: str, *, approver: str) -> None:
    with transaction(db):
        action = db.execute("SELECT * FROM actions WHERE action_id = ?", (action_id,)).fetchone()
        if action is None:
            raise Refused("not_found")
        if action["status"] != "pending":
            raise Refused("not_pending")
        db.execute(
            "INSERT INTO approvals (action_id, decision, payload_hash, approver, decided_at)"
            " VALUES (?, 'rejected', ?, ?, ?)",
            (action_id, action["payload_hash"], approver, now()),
        )
        db.execute("UPDATE actions SET status = 'rejected' WHERE action_id = ?", (action_id,))


def resolve_unknown(db: sqlite3.Connection, action_id: str, *, present: bool) -> str:
    """P4.8: the approver looked for the `Ref:` line in the Doc, or the draft in Gmail."""
    state = "done" if present else "failed"
    with transaction(db):
        row = db.execute(
            "SELECT state FROM executions WHERE action_id = ?", (action_id,)
        ).fetchone()
        if row is None or row["state"] != "unknown":
            raise Refused("not_unknown")
        db.execute(
            "UPDATE executions SET state = ?, finished_at = ?, result_code = ? WHERE action_id = ?",
            (state, now(), "checked_by_approver", action_id),
        )
        db.execute("UPDATE actions SET status = ? WHERE action_id = ?", (state, action_id))
        if present:
            mark_written(db, action_id)
    return state


def age_seconds(stamp: str, at: datetime | None = None) -> float:
    return ((at or datetime.now(UTC)) - datetime.fromisoformat(stamp)).total_seconds()
