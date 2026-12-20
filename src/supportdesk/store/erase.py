"""Removing personal data that slipped through (architecture 6.4, GAP-18 and PRV-18)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Literal

from supportdesk import guard
from supportdesk.logs import event
from supportdesk.store.db import get_meta, now, set_meta, transaction

ERASED = "[erased]"
Subject = Literal["question", "review", "draft"]

# Every column that can hold a copy of user, review or generated text.
TEXT_COLUMNS = {
    "questions": ["text"],
    "reviews": ["text"],
    "draft_versions": ["text"],
    "pulses": ["body"],
    "explainers": ["title", "bullets", "short_answer"],
    "actions": ["payload"],
}
_OWN_TEXT = {
    "question": ("questions", "question_id"),
    "review": ("reviews", "review_key"),
    "draft": ("draft_versions", "draft_id"),
}
_REACHES_GOOGLE = ("pulse_to_doc", "explainer_to_doc", "email_draft")


@dataclass
class Erased:
    """What happened. `in_google` lists writes that a person must remove there by hand."""

    voided: list[str] = field(default_factory=list)
    in_google: list[str] = field(default_factory=list)
    log_cleared: bool = False


def erase(
    db: sqlite3.Connection, subject: Subject, subject_id: str, *, kind: str, approver: str
) -> Erased:
    """Replace the text of a question, review or draft in every table that has a copy."""
    table, key = _OWN_TEXT[subject]
    result = Erased()
    with transaction(db):
        rows = db.execute(f"SELECT text FROM {table} WHERE {key} = ?", (subject_id,)).fetchall()
        if not rows:
            raise LookupError(f"no {subject} has this id")
        db.execute(f"UPDATE {table} SET text = ? WHERE {key} = ?", (ERASED, subject_id))
        for owner in [subject_id, *_void_quoting_pulses(db, subject, subject_id)]:
            for (action,) in db.execute(
                "SELECT action_id FROM actions WHERE subject_id = ?", (owner,)
            ).fetchall():
                _erase_action(db, action, ERASED, result)
        for text in {row["text"] for row in rows} - {ERASED, ""}:
            _erase_copies(db, text, result)
        db.execute(
            "INSERT INTO erasures (subject_type, subject_id, kind, approver, erased_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (subject, subject_id, kind, approver, now()),
        )
    result.log_cleared = _clear_log(db)
    # The host keeps this line, so erasures can be repeated after a backup is restored.
    event("erased", subject=subject, id=subject_id, log_cleared=result.log_cleared)
    return result


def _clear_log(db: sqlite3.Connection) -> bool:
    """Empty the write-ahead log, which still holds the old pages. False if a reader blocks it."""
    return db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0


def _void_quoting_pulses(db: sqlite3.Connection, ref_type: str, ref_id: str) -> list[str]:
    """A pulse that quoted the text has to be generated again."""
    quoting = (
        "SELECT DISTINCT owner_id FROM evidence WHERE owner_type = 'pulse'"
        " AND section LIKE 'quote%' AND ref_type = ? AND ref_id = ?"
    )
    pulses = [row[0] for row in db.execute(quoting, (ref_type, ref_id))]
    for pulse in pulses:
        db.execute(
            "UPDATE pulses SET body = ?, status = 'void' WHERE pulse_id = ?", (ERASED, pulse)
        )
    return pulses


def _erase_action(db: sqlite3.Connection, action_id: str, payload: str, result: Erased) -> None:
    row = db.execute(
        "SELECT status, type FROM actions WHERE action_id = ?", (action_id,)
    ).fetchone()
    db.execute("UPDATE actions SET payload = ? WHERE action_id = ?", (payload, action_id))
    if row["status"] in ("pending", "approved"):
        db.execute("UPDATE actions SET status = 'void' WHERE action_id = ?", (action_id,))
        db.execute(
            "UPDATE executions SET state = 'void', finished_at = ?"
            " WHERE action_id = ? AND state = 'approved'",
            (now(), action_id),
        )
        result.voided.append(action_id)
    elif row["status"] in ("calling", "done", "unknown") and row["type"] in _REACHES_GOOGLE:
        result.in_google.append(action_id)


def _erase_copies(db: sqlite3.Connection, text: str, result: Erased) -> None:
    """Copies that no id points to, such as a question repeated inside a draft."""
    for table, columns in TEXT_COLUMNS.items():
        for column in columns:
            query = f"SELECT rowid, {column} AS copy FROM {table} WHERE instr({column}, ?)"
            for row in db.execute(query, (text,)).fetchall():
                new = row["copy"].replace(text, ERASED)
                if table == "actions":
                    action = db.execute(
                        "SELECT action_id FROM actions WHERE rowid = ?", (row["rowid"],)
                    ).fetchone()[0]
                    _erase_action(db, action, new, result)
                else:
                    db.execute(
                        f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (new, row["rowid"])
                    )


def rescan(db: sqlite3.Connection, version: int = guard.PATTERN_VERSION) -> int:
    """Check all stored text again after the patterns improve. Returns how many texts changed."""
    if get_meta(db, "pii_version") == str(version):
        return 0
    changed = 0
    with transaction(db):
        links = {row[0] for row in db.execute("SELECT source_url FROM explainer_facts")}
        links |= {row[0] for row in db.execute("SELECT source_url FROM draft_versions") if row[0]}
        for table, columns in TEXT_COLUMNS.items():
            for column in columns:
                for row in db.execute(f"SELECT rowid, {column} AS text FROM {table}").fetchall():
                    if table in ("questions", "reviews"):
                        new = guard.redact(row["text"]).value
                    else:
                        new = guard.redact_output(row["text"], links=links)
                    if new == row["text"]:
                        continue
                    changed += 1
                    db.execute(
                        f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (new, row["rowid"])
                    )
                    if table == "actions":  # no longer the content that was shown
                        db.execute(
                            "UPDATE actions SET status = 'void'"
                            " WHERE rowid = ? AND status = 'pending'",
                            (row["rowid"],),
                        )
        set_meta(db, "pii_version", str(version))
    if changed:
        _clear_log(db)
    event("rescan", version=version, changed=changed)
    return changed
