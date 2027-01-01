"""The question queue and its records (architecture 10.1, P3.1, P3.8).

A question is claimed, worked on, and its results are saved in one transaction. If the app
stops half way, the question goes back to the queue on the next start; nothing is saved twice.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass

from supportdesk import guard
from supportdesk.response import keys, reviewer
from supportdesk.response.contract import AgentInput
from supportdesk.response.knowledge import Knowledge
from supportdesk.response.orchestrator import Decision
from supportdesk.store.db import now, transaction

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class Claimed:
    question_id: str
    attempt: int
    data: AgentInput


def recover(db: sqlite3.Connection) -> int:
    """After a restart: questions left half done go back to the queue."""
    with transaction(db):
        return db.execute(
            "UPDATE questions SET status = 'received' WHERE status = 'processing'"
        ).rowcount


def claim(db: sqlite3.Connection, know: Knowledge) -> Claimed | None:
    """The next question, urgent ones first, then the oldest."""
    with transaction(db):
        row = db.execute(
            "SELECT * FROM questions WHERE status = 'received'"
            " ORDER BY urgent_reason IS NULL, received_at LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        attempt = row["attempts"] + 1
        text = guard.redact(row["text"])  # already redacted; this makes it a SafeText again
        key_row = (row["question_key"], row["key_method"], row["key_is_strong"])
        if row["key_method"] != "human":
            found = keys.key_for(text.value, know.config)
            key_row = (found.key, found.method, int(found.strong)) if found else (None, None, None)
        db.execute(
            "UPDATE questions SET status = 'processing', attempts = ?, question_key = ?,"
            " key_method = ?, key_is_strong = ? WHERE question_id = ?",
            (attempt, *key_row, row["question_id"]),
        )
    data = AgentInput(
        question=text,
        question_key=key_row[0],
        key_is_strong=bool(key_row[2]),
        iso_week=row["iso_week"],
        urgent=row["urgent_reason"],
        pii_kinds=tuple(json.loads(row["pii_kinds"])),
    )
    return Claimed(row["question_id"], attempt, data)


def count_this_week(db: sqlite3.Connection, week: str, key: str) -> int:
    """Section 12.2: refused questions don't count; ones with no outcome yet do."""
    return db.execute(
        "SELECT COUNT(*) FROM questions WHERE iso_week = ? AND question_key = ?"
        " AND outcome IS NOT 'refused' AND question_key NOT LIKE 'sensitive.%'",
        (week, key),
    ).fetchone()[0]


def save(db: sqlite3.Connection, job: Claimed, decision: Decision, know: Knowledge) -> bool:
    """Store everything for one question at once. False if another worker already did."""
    qid = job.question_id
    with transaction(db):
        row = db.execute(
            "SELECT status, attempts FROM questions WHERE question_id = ?", (qid,)
        ).fetchone()
        if row is None or row["status"] != "processing" or row["attempts"] != job.attempt:
            return False
        for name, r in decision.results.items():
            db.execute(
                "INSERT OR REPLACE INTO agent_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (qid, job.attempt, name, r.started_at, r.ended_at, r.status, json.dumps(r.stored()),
                 r.reason if r.status == "error" else None),
            )  # fmt: skip
        if decision.outcome is None:
            failures = db.execute(
                "SELECT COUNT(DISTINCT attempt) FROM agent_runs WHERE question_id = ?"
                " AND status = 'error' AND agent IN ('compliance', 'rag')",
                (qid,),
            ).fetchone()[0]
            # After a person's retry, one more failure is enough to show it to them again.
            status = "failed" if failures >= MAX_ATTEMPTS else "received"
            db.execute("UPDATE questions SET status = ? WHERE question_id = ?", (status, qid))
            return True
        voice = decision.results.get("voice")
        db.execute(
            "INSERT OR REPLACE INTO routing_notes VALUES (?, ?, ?, ?, ?, ?)",
            (qid, decision.team, decision.reason, voice.theme_id if voice else None,
             voice.asked_this_week if voice else 0, json.dumps(decision.flags)),
        )  # fmt: skip
        if decision.outcome == "draft" and decision.fact_id:
            fact = know.facts[decision.fact_id]
            old = db.execute("SELECT * FROM drafts WHERE question_id = ?", (qid,)).fetchone()
            if old is None:  # a key correction keeps the same draft, with a new version
                draft_id, version = f"D-{uuid.uuid4().hex[:12]}", 1
                db.execute("INSERT INTO drafts VALUES (?, ?, 'pending', 1)", (draft_id, qid))
            else:
                draft_id, version = old["draft_id"], old["current_version"] + 1
                db.execute(
                    "UPDATE drafts SET status = 'pending', current_version = ? WHERE draft_id = ?",
                    (version, draft_id),
                )
            db.execute(
                "INSERT INTO draft_versions (draft_id, version, text, fact_id, fact_hash,"
                " source_url, last_checked, origin, flags, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'fact', ?, ?)",
                (draft_id, version, decision.reply, fact.id, fact.fact_hash, fact.source_url,
                 fact.as_of.isoformat(), json.dumps(decision.flags), now()),
            )  # fmt: skip
        db.execute(
            "UPDATE questions SET status = 'pending_review', outcome = ? WHERE question_id = ?",
            (decision.outcome, qid),
        )
    return True


class EditRefused(Exception):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__(", ".join(reasons))
        self.reasons = reasons


def add_version(db: sqlite3.Connection, draft_id: str, text: str, know: Knowledge) -> int:
    """A person's edit becomes a new version, after the reviewer. The old one stays.

    A draft is our own text, so it gets the output check (R4), which allows the cited link.
    Personal data in an edit blocks it.
    """
    text = text.replace("\r\n", "\n").strip()
    with transaction(db):
        draft = db.execute("SELECT * FROM drafts WHERE draft_id = ?", (draft_id,)).fetchone()
        if draft is None or draft["status"] != "pending":
            raise EditRefused(["not_editable"])
        last = db.execute(
            "SELECT * FROM draft_versions WHERE draft_id = ? AND version = ?",
            (draft_id, draft["current_version"]),
        ).fetchone()
        fact = know.facts.get(last["fact_id"] or "")
        if fact is None:
            raise EditRefused(["fact_gone"])
        checked = reviewer.review(text, fact, today=know.today(), origin="human")
        if not checked.passed:
            raise EditRefused(checked.blocks)
        version = draft["current_version"] + 1
        db.execute(
            "INSERT INTO draft_versions (draft_id, version, text, fact_id, fact_hash, source_url,"
            " last_checked, origin, flags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'human', ?, ?)",
            (draft_id, version, text, fact.id, fact.fact_hash, fact.source_url,
             fact.as_of.isoformat(), json.dumps(checked.flags), now()),
        )  # fmt: skip
        db.execute("UPDATE drafts SET current_version = ? WHERE draft_id = ?", (version, draft_id))
    return version


def reject(db: sqlite3.Connection, question_id: str) -> bool:
    with transaction(db):
        done = db.execute(
            "UPDATE questions SET status = 'rejected'"
            " WHERE question_id = ? AND status = 'pending_review'",
            (question_id,),
        ).rowcount
        db.execute(
            "UPDATE drafts SET status = 'rejected' WHERE question_id = ? AND status = 'pending'",
            (question_id,),
        )
    return bool(done)


def retry(db: sqlite3.Connection, question_id: str) -> bool:
    with transaction(db):
        return bool(db.execute(
            "UPDATE questions SET status = 'received' WHERE question_id = ? AND status = 'failed'",
            (question_id,),
        ).rowcount)  # fmt: skip


def correct_key(db: sqlite3.Connection, question_id: str, key: str) -> bool:
    """An approver's key is strong (12.1). The question is worked on again with it."""
    with transaction(db):
        row = db.execute(
            "SELECT status FROM questions WHERE question_id = ?", (question_id,)
        ).fetchone()
        if row is None or row["status"] not in ("pending_review", "failed"):
            return False
        db.execute(
            "UPDATE questions SET question_key = ?, key_method = 'human', key_is_strong = 1,"
            " status = 'received', outcome = NULL WHERE question_id = ?",
            (key, question_id),
        )
        drafts = [
            r[0]
            for r in db.execute("SELECT draft_id FROM drafts WHERE question_id = ?", (question_id,))
        ]
        for draft_id in drafts:
            db.execute("UPDATE drafts SET status = 'void' WHERE draft_id = ?", (draft_id,))
    return True
