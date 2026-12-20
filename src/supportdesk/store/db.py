"""Opening and migrating the database (architecture section 6)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

from supportdesk.guard import SafeText

FILE = "supportdesk.db"
WAIT_SECONDS = 5

# Lets a SafeText be a query value. A plain string still works for ids and codes.
sqlite3.register_adapter(SafeText, lambda safe: safe.value)


class DatabaseError(Exception):
    """The database can't be migrated. The app must not start."""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def migrations() -> dict[int, str]:
    folder = resources.files("supportdesk.store") / "migrations"
    found = {}
    for file in folder.iterdir():
        number = re.match(r"(\d{4})_\w+\.sql$", file.name)
        if number:
            found[int(number[1])] = file.read_text("utf-8")
    return found


def connect(path: Path) -> sqlite3.Connection:
    """Open the database. Each thread or piece of work uses its own connection."""
    db = sqlite3.connect(path, timeout=WAIT_SECONDS, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA secure_delete = ON")  # erased text is overwritten, not just unlinked
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("PRAGMA synchronous = FULL")  # an approval must survive a power cut
    return db


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[None]:
    """All or nothing. Takes the write lock first, so a check and its update can't be split."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def migrate(
    db: sqlite3.Connection, backups: Path, scripts: Mapping[int, str] | None = None
) -> None:
    """Bring the schema up to date. A failed change is undone, and its backup is kept (RUN-12)."""
    scripts = migrations() if scripts is None else scripts
    current = db.execute("PRAGMA user_version").fetchone()[0]
    target = max(scripts)
    if current > target:
        raise DatabaseError(f"the database is at version {current}, this code knows {target}")
    if current == target:
        return
    if current:
        _backup(db, backups, current)
    for version in range(current + 1, target + 1):
        try:
            db.executescript(
                f"BEGIN IMMEDIATE;\n{scripts[version]}\nPRAGMA user_version = {version};\nCOMMIT;"
            )
        except (sqlite3.Error, KeyError) as exc:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise DatabaseError(f"database change {version} failed and was undone: {exc}") from None


def _backup(db: sqlite3.Connection, folder: Path, version: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    copy = sqlite3.connect(folder / f"supportdesk-v{version}-{stamp}.db")
    try:
        db.backup(copy)
    finally:
        copy.close()


def open_database(data_dir: Path) -> sqlite3.Connection:
    data_dir.mkdir(parents=True, exist_ok=True)
    db = connect(data_dir / FILE)
    try:
        migrate(db, data_dir / "backups")
    except BaseException:
        db.close()
        raise
    return db


def get_meta(db: sqlite3.Connection, key: str) -> str | None:
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row and row["value"]


def set_meta(db: sqlite3.Connection, key: str, value: str) -> None:
    db.execute(
        "INSERT INTO meta VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
