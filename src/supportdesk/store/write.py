"""Writes of user and review text. Text must be SafeText: a plain string is refused."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from supportdesk.guard import SafeText
from supportdesk.store.db import now, transaction

INDIA = ZoneInfo("Asia/Kolkata")


def _require_safe(text: object) -> None:
    if not isinstance(text, SafeText):
        raise TypeError(f"text must be SafeText, not {type(text).__name__}")


def iso_week(moment: datetime) -> str:
    """The week in India, such as 2026-W53."""
    year, week, _ = moment.astimezone(INDIA).isocalendar()
    return f"{year}-W{week:02}"


def add_question(
    db: sqlite3.Connection,
    text: SafeText,
    *,
    origin: Literal["sample", "form", "csv"],
    submission_id: str | None = None,
    urgent_reason: str | None = None,
    received_at: datetime | None = None,
) -> str:
    """Store a question and return its id. The same submission twice gives the same id."""
    _require_safe(text)
    received_at = received_at or datetime.now(UTC)
    question_id = f"Q-{uuid.uuid4().hex[:12]}"
    with transaction(db):
        if submission_id is not None:
            query = "SELECT question_id FROM questions WHERE submission_id = ?"
            if same := db.execute(query, (submission_id,)).fetchone():
                return same["question_id"]
        db.execute(
            "INSERT INTO questions (question_id, text, pii_kinds, received_at, iso_week, status,"
            " origin, submission_id, urgent_reason) VALUES (?, ?, ?, ?, ?, 'received', ?, ?, ?)",
            (
                question_id,
                text,
                json.dumps(text.kinds),
                received_at.astimezone(UTC).isoformat(timespec="milliseconds"),
                iso_week(received_at),
                origin,
                submission_id,
                urgent_reason,
            ),
        )
    return question_id


def save_review(
    db: sqlite3.Connection,
    text: SafeText,
    *,
    review_key: str,
    match_key: str,
    route: Literal["play", "csv", "pulse_export"],
    rating: int,
    review_date: date,
    app_version: str | None = None,
    language: str | None = None,
) -> Literal["added", "updated", "known", "erased"]:
    """Store a review inside the caller's transaction. If its author changed the text or rating,
    the row is updated and its theme and fee tags are removed, so it is read again."""
    _require_safe(text)
    erased = "SELECT 1 FROM erasures WHERE subject_type = 'review' AND subject_id = ?"
    if db.execute(erased, (review_key,)).fetchone():
        return "erased"
    old = db.execute(
        "SELECT text, rating FROM reviews WHERE review_key = ?", (review_key,)
    ).fetchone()
    if old and (old["text"], old["rating"]) == (text.value, rating):
        return "known"
    if old:
        db.execute("DELETE FROM assignments WHERE review_key = ?", (review_key,))
        db.execute("DELETE FROM review_fee_tags WHERE review_key = ?", (review_key,))
        db.execute(
            "UPDATE reviews SET text = ?, rating = ?, match_key = ?, review_date = ?, language = ?,"
            " app_version = ?, was_redacted = ? WHERE review_key = ?",
            (text, rating, match_key, review_date.isoformat(), language, app_version,
             int(bool(text.kinds)), review_key),
        )  # fmt: skip
        return "updated"
    db.execute(
        "INSERT INTO reviews (review_key, match_key, route, rating, text, review_date,"
        " app_version, language, was_redacted, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (review_key, match_key, route, rating, text, review_date.isoformat(), app_version,
         language, int(bool(text.kinds)), now()),
    )  # fmt: skip
    return "added"


def add_review(
    db: sqlite3.Connection,
    text: SafeText,
    *,
    review_key: str,
    match_key: str,
    route: Literal["play", "csv", "pulse_export"],
    rating: int,
    review_date: date,
    app_version: str | None = None,
    language: str | None = None,
) -> bool:
    """Store a review. False if it is already there, or was erased before."""
    _require_safe(text)
    with transaction(db):
        erased = "SELECT 1 FROM erasures WHERE subject_type = 'review' AND subject_id = ?"
        if db.execute(erased, (review_key,)).fetchone():
            return False
        done = db.execute(
            "INSERT INTO reviews (review_key, match_key, route, rating, text, review_date,"
            " app_version, language, was_redacted, ingested_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (review_key) DO NOTHING",
            (
                review_key,
                match_key,
                route,
                rating,
                text,
                review_date.isoformat(),
                app_version,
                language,
                int(bool(text.kinds)),
                now(),
            ),
        )
    return done.rowcount == 1
