"""Compare the whole database before and after an action (architecture 20.2)."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

Snapshot = dict[str, dict[str, str]]


class _Any:
    """Stands for exactly one row whose id isn't known in advance."""

    def __repr__(self) -> str:
        return "ANY"


ANY: Any = _Any()


def snapshot(db: sqlite3.Connection) -> Snapshot:
    """A fingerprint of every row in every table: {table: {row id: hash}}."""
    query = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    result: Snapshot = {}
    for (table,) in db.execute(query).fetchall():
        columns = db.execute(f'PRAGMA table_info("{table}")').fetchall()
        key = [c["name"] for c in sorted(columns, key=lambda c: c["pk"]) if c["pk"]]
        rows = {}
        for row in db.execute(f'SELECT * FROM "{table}"'):
            row_id = "|".join(str(row[name]) for name in key)
            rows[row_id] = hashlib.sha256(repr(tuple(row)).encode()).hexdigest()
        result[table] = rows
    return result


class Changes(dict[str, dict[Any, str]]):
    """What changed. Compares equal to a plain dict, in which ANY matches one unnamed row."""

    def __eq__(self, expected: object) -> bool:
        if not isinstance(expected, dict) or self.keys() != expected.keys():
            return False
        return all(_rows_match(self[table], expected[table]) for table in self)

    def __ne__(self, expected: object) -> bool:
        return not self == expected

    __hash__ = None  # type: ignore[assignment]


def _rows_match(actual: dict[Any, str], expected: dict[Any, str]) -> bool:
    left = dict(actual)
    for row_id, change in expected.items():
        if row_id is not ANY and left.pop(row_id, None) != change:
            return False
    return list(left.values()) == [expected[ANY]] if ANY in expected else not left


def diff(before: Snapshot, after: Snapshot) -> Changes:
    changes = Changes()
    for table in before.keys() | after.keys():
        old, new = before.get(table, {}), after.get(table, {})
        rows = {}
        for row_id in old.keys() | new.keys():
            if row_id not in old:
                rows[row_id] = "added"
            elif row_id not in new:
                rows[row_id] = "removed"
            elif old[row_id] != new[row_id]:
                rows[row_id] = "updated"
        if rows:
            changes[table] = rows
    return changes
