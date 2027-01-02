"""Curated facts with live page checks: Groww's charges and statutory charges from
data/fees.yaml, and KYC facts from data/kyc.yaml (architecture 8).

A person writes each fact. The daily check (sources.py) proves that its page still says so.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from supportdesk import guard
from supportdesk.guard import FactText

PRODUCTS = ("delivery", "intraday", "futures", "options", "mtf", "mutual_fund")
SETS = ("scheme", "platform", "regulator", "process")
PREFIX = {"platform": "groww", "regulator": "law", "process": "kyc"}
HOSTS = frozenset(
    {
        "groww.in",
        "www.nseindia.in",
        "nsearchives.nseindia.com",
        "www.hdfcfund.com",
        "www.amfiindia.com",
        "www.sebi.gov.in",
    }
)  # exact names: groww.in.example.com is not groww.in (SRC-14)
OLD_AFTER_DAYS = 30
Show = tuple[tuple[str, ...], ...]


class CorpusError(Exception):
    """The fact files contradict themselves. The app must not start."""


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    url: str
    set: str
    authority: int | None  # 1 is the most trusted. None means watched, never cited
    static: bool = False


@dataclass(frozen=True)
class Fact:
    id: str
    set: str
    topic: str
    products: tuple[str, ...]
    text: str
    fact_key: str
    fact_value: str
    authority: int
    source_url: str
    source_name: str
    valid_from: date | None
    as_of: date
    source: str = field(repr=False, default="")

    @property
    def fact_hash(self) -> str:
        """Changes with anything except the "last checked" date (GAP-14)."""
        content = {k: str(v) for k, v in asdict(self).items() if k not in ("as_of", "source")}
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()

    def for_model(self) -> FactText:
        return FactText(self.text)

    def is_old(self, today: date) -> bool:
        return (today - self.as_of).days > OLD_AFTER_DAYS


@dataclass(frozen=True)
class Statement:
    """Another official page stating a fact, possibly with another value."""

    key: str
    value: str
    source: Source
    note: str = ""


@dataclass(frozen=True)
class Conflict:
    fact_key: str
    used: str | None  # the value we answer with. None if equally trusted pages disagree
    values: tuple[tuple[str, str], ...]  # (value, page address)
    note: str = ""


@dataclass(frozen=True)
class Check:
    """Labels and figures that must appear on one page, in this order and close together."""

    source: str
    owner: str
    show: Show


@dataclass(frozen=True)
class FeeCorpus:
    facts: tuple[Fact, ...]
    sources: dict[str, Source]
    statements: tuple[Statement, ...]
    checks: tuple[Check, ...]
    approved: bool
    checked: dict[str, date] = field(default_factory=dict)  # source key: when it last agreed

    def current(self, today: date) -> list[Fact]:
        """One fact per key: the newest that has started, without undecided conflicts."""
        newest: dict[str, Fact] = {}
        for fact in self.facts:
            if fact.valid_from and fact.valid_from > today:
                continue  # announced, but not in force yet (SRC-07)
            kept = newest.get(fact.fact_key)
            if kept is None or (fact.valid_from or date.min) > (kept.valid_from or date.min):
                newest[fact.fact_key] = fact
        undecided = {c.fact_key for c in self.conflicts(today) if c.used is None}
        return [f for f in newest.values() if f.fact_key not in undecided]

    def conflicts(self, today: date) -> list[Conflict]:
        """Facts that official pages state differently (architecture 8.4)."""
        said: dict[str, list[tuple[int, str, str, str]]] = defaultdict(list)
        live = [f for f in self.facts if not (f.valid_from and f.valid_from > today)]
        for fact in live:
            later = [f for f in live if f.fact_key == fact.fact_key and f is not fact]
            if any((f.valid_from or date.min) > (fact.valid_from or date.min) for f in later):
                continue  # replaced by a newer fact
            said[fact.fact_key].append((fact.authority, fact.fact_value, fact.source_url, ""))
        for s in self.statements:
            said[s.key].append((s.source.authority or 99, s.value, s.source.url, s.note))
        found = []
        for key, rows in sorted(said.items()):
            if len({value for _, value, _, _ in rows}) < 2:
                continue
            top = min(authority for authority, *_ in rows)
            best = {value for authority, value, _, _ in rows if authority == top}
            notes = " ".join(note for *_, note in rows if note)
            pages = tuple((value, url) for _, value, url, _ in sorted(rows))
            found.append(Conflict(key, best.pop() if len(best) == 1 else None, pages, notes))
        return found


def is_official(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc in HOSTS


def _show(rows: Any) -> Show:
    return tuple(tuple(str(text) for text in row) for row in rows or [])


def build(raw: dict[str, Any], seen: dict[str, date] | None = None) -> FeeCorpus:
    """Read and check the fact file. `seen`: when each page last passed the daily check."""
    problems: list[str] = []
    sources = {
        key: Source(
            key=key,
            name=s["name"],
            url=s["url"],
            set=s["set"],
            authority=None if s.get("watch_only") else s["authority"],
            static=bool(s.get("static")),
        )
        for key, s in raw["sources"].items()
    }
    problems += [f"{s.key}: {s.url} is not allowed" for s in sources.values()
                 if not is_official(s.url)]  # fmt: skip
    facts, checks = [], []
    for f in raw["facts"]:
        source = sources[f["source"]]
        if source.authority is None:
            problems.append(f"{f['id']}: cites a page that is only watched")
            continue
        if unknown := set(f["products"]) - set(PRODUCTS):
            problems.append(f"{f['id']}: unknown products {sorted(unknown)}")
        if not f.get("show") and not source.static:
            problems.append(f"{f['id']}: nothing proves that its page says so")
        if bad := guard.advice_or_returns(f["text"]):
            problems.append(f"{f['id']}: {bad}")
        facts.append(
            Fact(
                id=f"{PREFIX[source.set]}:{f['id']}",
                set=source.set,
                topic=f["topic"],
                products=tuple(f["products"]),
                text=f["text"],
                fact_key=f["key"],
                fact_value=f["value"],
                authority=source.authority,
                source_url=source.url,
                source_name=source.name,
                valid_from=f.get("valid_from"),
                as_of=(seen or {}).get(source.key, raw["checked_on"]),
                source=source.key,
            )
        )
        checks.append(Check(source.key, f["id"], _show(f.get("show"))))
        checks += [Check(k, f["id"], _show(rows)) for k, rows in f.get("also_on", {}).items()]
    ids = [f.id for f in facts]
    problems += [f"{i}: used twice" for i in {i for i in ids if ids.count(i) > 1}]
    statements = []
    for s in raw.get("statements", []):
        statements.append(Statement(s["key"], s["value"], sources[s["source"]], s.get("note", "")))
        checks.append(Check(s["source"], f"statement {s['key']}", _show(s.get("show"))))
    keys = {f.fact_key for f in facts}
    problems += [f"statement about unknown key {s.key}" for s in statements if s.key not in keys]
    problems += [f"{c.owner}: unknown source {c.source}" for c in checks if c.source not in sources]
    if problems:
        raise CorpusError("; ".join(problems))
    checks = [c for c in checks if c.show]
    return FeeCorpus(
        tuple(facts),
        sources,
        tuple(statements),
        tuple(checks),
        raw["approved"] is True,
        {key: (seen or {}).get(key, raw["checked_on"]) for key in sources},
    )


def load(data: Path, name: str = "fees") -> FeeCorpus:
    """`name`: "fees" for data/fees.yaml, "kyc" for data/kyc.yaml."""
    raw = yaml.safe_load((data / f"{name}.yaml").read_text("utf-8"))
    seen_file = data / f"{name}_checked.json"
    seen = json.loads(seen_file.read_text("utf-8")) if seen_file.exists() else {}
    dates = {key: date.fromisoformat(day) for key, day in seen.items()}
    return build(raw, {k: max(day, raw["checked_on"]) for k, day in dates.items()})
