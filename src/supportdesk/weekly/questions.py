"""Questions asked at least 5 times in a week (architecture 12.2, CN-1)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from supportdesk import guard
from supportdesk.response.keys import wording_for

AT_LEAST = 5
_COUNTED = (
    " FROM questions WHERE iso_week = ? AND outcome IS NOT 'refused' AND follow_up_to IS NULL"
    " AND question_key NOT LIKE 'sensitive.%'"
)


def repeated(db: sqlite3.Connection, week: str, at_least: int = AT_LEAST) -> list[dict]:
    rows = db.execute(
        "SELECT question_key AS key, count(*) AS asked, sum(origin = 'sample') AS samples"
        f"{_COUNTED} GROUP BY question_key HAVING count(*) >= ? ORDER BY asked DESC, key",
        (week, at_least),
    )
    return [dict(r) for r in rows]


def ids(db: sqlite3.Connection, week: str, key: str) -> list[str]:
    query = f"SELECT question_id{_COUNTED} AND question_key = ? ORDER BY question_id"
    return [r[0] for r in db.execute(query, (week, key))]


def wording(db: sqlite3.Connection, week: str, key: str, config: Path) -> str | None:
    """The key's standard wording, or the shortest customer wording that passes every check."""
    if standard := wording_for(key, config):
        return standard
    texts = [
        " ".join(r[0].split())
        for r in db.execute(f"SELECT text{_COUNTED} AND question_key = ?", (week, key))
    ]
    fine = [
        t
        for t in texts
        if guard.REDACTED not in t
        and not guard.personal_data(t)
        and not guard.advice_or_returns(t, quote=True)
        and 2 <= len(t.split()) <= 15
    ]
    return min(fine, key=lambda t: (len(t), t)) if fine else None
