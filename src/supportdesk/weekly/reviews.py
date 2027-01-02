"""Getting reviews in (architecture 11.4): a CSV or JSON file, or the public Play Store reader.

Pulse's parsers do the reading. Text is redacted before it is stored, and ids are hashed with
the same salt as Pulse, so a review keeps its id.

One review, one row (GAP-12): a file and the Play Store can give the same review different ids,
so rows from a file are also paired one to one, by date, rating and text, with rows that came
from the store. Three stored and four in the file adds one.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from supportdesk import guard
from supportdesk.logs import event
from supportdesk.ported.pulse.config import ColumnMapping, PlayPublicSettings, Settings
from supportdesk.ported.pulse.ingest import file_import as files
from supportdesk.ported.pulse.ingest.base import IngestError, SourceAdapter
from supportdesk.ported.pulse.ingest.pipeline import STORE, ensure_salt
from supportdesk.ported.pulse.privacy.allowlist import extract, missing_required_columns
from supportdesk.ported.pulse.store.models import RawReview
from supportdesk.store.db import now, transaction
from supportdesk.store.write import INDIA, save_review

Route = Literal["play", "csv", "pulse_export"]
EXPORT = "supportdesk-pulse-export"  # the first line of an export from Pulse
OLDEST = date(2020, 1, 1)


class ImportRefused(Exception):
    """The file can't be used. Messages never include review text."""


@dataclass
class Counts:
    read: int = 0
    added: int = 0
    updated: int = 0
    known: int = 0  # already stored under the same id
    paired: int = 0  # already stored from the other route (GAP-12)
    merged: int = 0  # identical rows in a file without ids
    redacted: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)

    @property
    def kept(self) -> int:
        return self.added + self.updated + self.known + self.paired + self.merged

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "skipped": dict(self.skipped), "kept": self.kept}


@dataclass(frozen=True)
class Row:
    key: str
    has_id: bool
    rating: int
    day: date
    text: guard.SafeText
    app_version: str | None
    language: str

    def match_key(self, salt: str) -> str:
        words = " ".join(self.text.value.casefold().split())
        parts = ("match", self.day.isoformat(), str(self.rating), words, salt)
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _row(
    raw: RawReview, columns: ColumnMapping, salt: str, since: date, until: date, today: date
) -> Row | str:
    """One redacted row, or why it was skipped. The raw text goes no further than this."""
    values = extract(raw, columns)
    rating = files.parse_rating(values["rating"])
    if rating is None:
        return "bad_rating"
    day = files.parse_date(values["date"], None, UTC, INDIA)
    if day is None:
        return "bad_date"
    if day > today:
        return "future_date"
    if not since <= day <= until:
        return "outside_window"
    text = files.normalize_text(values["text"])
    if not text:
        return "empty_text"
    if len(text) > files.MAX_TEXT_LENGTH:
        return "too_long"
    source_id = (values["review_id"] or "").strip()
    key = (
        files.review_key(STORE, source_id, salt)
        if source_id
        else files.fingerprint_key(STORE, day, rating, text, salt)
    )
    safe = guard.redact(text)
    version = (values["app_version"] or "").strip()[:40] or None
    return Row(key, bool(source_id), rating, day, safe, version, files.detect_language(safe.value))


def store_rows(db: sqlite3.Connection, rows: Iterable[Row], route: Route, salt: str, c: Counts):
    """Save rows inside the caller's transaction, pairing a file's rows with the store's."""
    spare: dict[str, int] = {}  # match key: stored rows from the other route, not yet paired
    seen: set[str] = set()
    for row in rows:
        c.redacted += bool(row.text.kinds)
        if row.key in seen:
            c.merged += 1
            continue
        seen.add(row.key)
        match = row.match_key(salt)
        known = db.execute("SELECT 1 FROM reviews WHERE review_key = ?", (row.key,)).fetchone()
        if not known:
            if match not in spare:
                others = "= 'csv'" if route != "csv" else "!= 'csv'"
                spare[match] = db.execute(
                    f"SELECT count(*) FROM reviews WHERE match_key = ? AND route {others}", (match,)
                ).fetchone()[0]
            if spare[match]:
                spare[match] -= 1
                c.paired += 1
                continue
        result = save_review(
            db, row.text, review_key=row.key, match_key=match, route=route, rating=row.rating,
            review_date=row.day, app_version=row.app_version, language=row.language,
        )  # fmt: skip
        if result == "erased":
            c.skipped["erased"] += 1
        else:
            setattr(c, result, getattr(c, result) + 1)


def add_raw(
    db: sqlite3.Connection, raws: Iterable[RawReview], columns: ColumnMapping, route: Route, *,
    salt: str, today: date, since: date = OLDEST, until: date | None = None,
) -> Counts:  # fmt: skip
    """Read everything first, then store it in one transaction: a bad file stores nothing."""
    until = until or today
    counts, rows, without_id = Counts(), [], 0
    for raw in raws:
        if counts.read == 0 and (missing := missing_required_columns(raw, columns)):
            raise ImportRefused(f"the file has no '{missing[0][1]}' column")
        counts.read += 1
        row = _row(raw, columns, salt, since, until, today)
        if isinstance(row, str):
            counts.skipped[row] += 1
        else:
            rows.append(row)
            without_id += not row.has_id
    ensure_salt(db, salt)
    with transaction(db):
        store_rows(db, rows, route, salt, counts)
    if without_id:
        counts.warnings.append(
            f"{without_id} rows have no review id. {counts.merged} identical rows were merged."
        )
    event("reviews_in", route=route, **{k: v for k, v in counts.as_dict().items()
                                        if isinstance(v, int)})  # fmt: skip
    return counts


def import_file(
    db: sqlite3.Connection, name: str, data: bytes, *, salt: str, today: date
) -> dict[str, Any]:
    """A reviews file, or an export from Pulse. The same file is refused a second time."""
    digest = hashlib.sha256(data).hexdigest()
    if db.execute("SELECT 1 FROM imports WHERE file_hash = ?", (digest,)).fetchone():
        raise ImportRefused("this file was already imported")
    try:
        text = files.decode(data, "the file")
        if EXPORT in text[:200]:
            counts = load_export(db, text, salt)
        else:
            suffix = name.lower().rsplit(".", 1)[-1]
            read = {"csv": files._read_csv, "jsonl": files._read_jsonl, "json": files._read_json}
            if suffix not in read:
                raise ImportRefused("use a .csv, .json or .jsonl file")
            counts = add_raw(
                db, read[suffix](text, "the file"), ColumnMapping(), "csv", salt=salt, today=today
            )
    except IngestError as exc:
        raise ImportRefused(str(exc)) from None
    if not counts.read:
        raise ImportRefused("the file has no reviews")
    found = counts.as_dict()
    db.execute(
        "INSERT INTO imports VALUES (?, 'reviews', ?, ?)", (digest, now(), json.dumps(found))
    )
    return found


# --- the public Play Store listing -----------------------------------------------------------


def play_store() -> SourceAdapter:
    from supportdesk.ported.pulse.ingest.play_public import PlayPublicAdapter

    app = Settings().app
    return PlayPublicAdapter(
        app.play_package_id, lang=app.locale.split("_")[0], country=app.country,
        settings=PlayPublicSettings(), local_tz=ZoneInfo("Asia/Kolkata"),
    )  # fmt: skip


def read_week(
    db: sqlite3.Connection, start: date, end: date, *, salt: str, today: date,
    adapter: Callable[[], SourceAdapter] = play_store,
) -> dict[str, Any]:  # fmt: skip
    """The weekly default. A week that is already stored in full isn't read again."""
    newest = db.execute("SELECT max(review_date) FROM reviews").fetchone()[0]
    if newest and date.fromisoformat(newest) > end:
        return {"read": 0, "already_stored": True}
    # Also fill a gap since the newest stored review, up to the four weeks the ranking looks at.
    since = min(start, date.fromisoformat(newest)) if newest else start - timedelta(days=28)
    since = max(since, start - timedelta(days=28))
    source = adapter()
    assert source.columns is not None
    counts = add_raw(
        db, source.fetch(since, end), source.columns, "play",
        salt=salt, today=today, since=since, until=end,
    )  # fmt: skip
    return counts.as_dict()


# --- the reviews Pulse already has (P5.2) ----------------------------------------------------


def export_lines(old: sqlite3.Connection) -> Iterable[str]:
    """Pulse's reviews with their ids and themes, redacted again with today's patterns."""
    fingerprint = old.execute("SELECT value FROM meta WHERE key = 'salt_fingerprint'").fetchone()
    themes = old.execute(
        "SELECT theme_id, taxonomy_ver, name, description, inclusion_rules, active FROM themes"
    ).fetchall()
    yield json.dumps(
        {"kind": EXPORT, "salt": fingerprint[0], "themes": [list(t) for t in themes],
         "made": datetime.now(UTC).date().isoformat()}
    )  # fmt: skip
    rows = old.execute(
        "SELECT r.review_key, r.rating, r.text, r.review_date, r.app_version, r.language,"
        " r.was_redacted, a.taxonomy_ver, a.theme_id, a.model, a.prompt_ver"
        " FROM reviews r LEFT JOIN assignments a ON a.review_key = r.review_key"
        " ORDER BY r.review_date, r.review_key"
    )
    for r in rows:
        row = list(r)
        safe = guard.redact(row[2])
        row[2], row[6] = safe.value, int(bool(row[6] or safe.kinds))
        yield json.dumps(row, ensure_ascii=False)


def load_export(db: sqlite3.Connection, text: str, salt: str) -> Counts:
    head, *lines = [line for line in text.split("\n") if line.strip()]
    info = json.loads(head)
    stored = db.execute("SELECT value FROM meta WHERE key = 'salt_fingerprint'").fetchone()
    if stored and stored[0] != info["salt"]:
        raise ImportRefused("the export was made with another PULSE_SALT")
    counts = Counts()
    with transaction(db):
        if not stored:
            db.execute("INSERT INTO meta VALUES ('salt_fingerprint', ?)", (info["salt"],))
        for theme_id, version, name, description, rules, active in info["themes"]:
            db.execute(
                "INSERT INTO themes VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                (theme_id, version, name, description, rules, active),
            )
        for line in lines:
            key, rating, words, day, app, lang, was, version, theme, model, prompt = json.loads(
                line
            )
            counts.read += 1
            safe = guard.redact(words)
            counts.redacted += bool(was)
            row = Row(key, True, rating, date.fromisoformat(day), safe, app, lang)
            # The export's own ids are trusted, so its rows are never paired with each other.
            result = save_review(
                db, safe, review_key=key, match_key=row.match_key(salt), route="pulse_export",
                rating=rating, review_date=row.day, app_version=app, language=lang,
            )  # fmt: skip
            if result == "erased":
                counts.skipped["erased"] += 1
                continue
            setattr(counts, result, getattr(counts, result) + 1)
            if was:
                db.execute("UPDATE reviews SET was_redacted = 1 WHERE review_key = ?", (key,))
            if version is not None:
                db.execute(
                    "INSERT INTO assignments (review_key, taxonomy_ver, theme_id, model,"
                    " prompt_ver)"
                    " VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (key, version, theme, model, prompt),
                )
    return counts
