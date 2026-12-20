"""One token budget for both loops, kept in the database (architecture 9.1).

Tokens are reserved before a call and corrected after it, so two calls at the same moment
can't both use the last of the budget (BUD-02), and a call that fails stays counted (BUD-03).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from supportdesk.ported.pulse.llm.client import LimitReached
from supportdesk.store.db import connect, get_meta, set_meta, transaction
from supportdesk.store.write import iso_week

Loop = Literal["weekly", "response"]
DAILY_CAP = 180_000  # Groq's free plan allows 200,000
WEEKLY_HOLD = 60_000  # kept for the weekly run on Mondays until it finishes
_BLOCKED = "llm_blocked_until"


class OverBudget(LimitReached):
    """Our own limit, not Groq's."""


@dataclass
class Ledger:
    path: Path
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def _day(self) -> str:
        return self.clock().astimezone(UTC).date().isoformat()

    def _used(self, db: sqlite3.Connection, loop: Loop | None = None) -> int:
        query = "SELECT coalesce(sum(tokens), 0) FROM token_ledger WHERE day = ?"
        if loop:
            return db.execute(f"{query} AND loop = ?", (self._day(), loop)).fetchone()[0]
        return db.execute(query, (self._day(),)).fetchone()[0]

    def _held_for_weekly(self, db: sqlite3.Connection) -> int:
        """What a reply must leave alone: the part of Monday's allowance not used yet."""
        moment = self.clock()
        if moment.astimezone(UTC).weekday() != 0:
            return 0
        last_week = iso_week(moment - timedelta(days=7))
        done = "SELECT 1 FROM runs WHERE iso_week = ? AND status = 'complete'"
        if db.execute(done, (last_week,)).fetchone():
            return 0
        return max(0, WEEKLY_HOLD - self._used(db, "weekly"))

    def reserve(self, loop: Loop, stage: str, tokens: int) -> int:
        """Set tokens aside and return the entry's id. Raises OverBudget if they don't fit."""
        try:
            db = connect(self.path)
            try:
                with transaction(db):
                    limit = DAILY_CAP
                    if loop == "response":
                        limit -= self._held_for_weekly(db)
                    used = self._used(db)
                    if used + tokens > limit:
                        raise OverBudget(f"{used:,} of {limit:,} tokens are used today")
                    entry = db.execute(
                        "INSERT INTO token_ledger (day, loop, stage, tokens, state)"
                        " VALUES (?, ?, ?, ?, 'reserved')",
                        (self._day(), loop, stage, tokens),
                    ).lastrowid
                assert entry is not None
                return entry
            finally:
                db.close()
        except sqlite3.Error as exc:  # can't count, so don't spend
            raise OverBudget(f"the budget can't be read ({type(exc).__name__})") from None

    def settle(self, entry: int, tokens: int) -> None:
        """Replace a reservation with what was really used."""
        db = connect(self.path)
        try:
            db.execute(
                "UPDATE token_ledger SET tokens = ?, state = 'used' WHERE entry_id = ?",
                (tokens, entry),
            )
        finally:
            db.close()

    def used_today(self) -> int:
        db = connect(self.path)
        try:
            return self._used(db)
        finally:
            db.close()

    def block(self, seconds: float) -> None:
        """Groq says its limit is reached. It is right, whatever our own count says (BUD-04)."""
        db = connect(self.path)
        try:
            set_meta(db, _BLOCKED, (self.clock() + timedelta(seconds=seconds)).isoformat())
        finally:
            db.close()

    def blocked(self) -> bool:
        try:
            db = connect(self.path)
            try:
                until = get_meta(db, _BLOCKED)
            finally:
                db.close()
        except sqlite3.Error:
            return True
        return until is not None and self.clock() < datetime.fromisoformat(until)


@dataclass
class CallBudget:
    """One call's reservation, in the shape the ported Groq client expects."""

    ledger: Ledger
    loop: Loop
    stage: str
    entry: int | None = None

    def require(self, need: int) -> None:
        self.entry = self.ledger.reserve(self.loop, self.stage, need)

    def spend(self, tokens: int) -> None:
        if self.entry is not None:
            self.ledger.settle(self.entry, tokens)
