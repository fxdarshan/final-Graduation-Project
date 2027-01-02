"""The weekly run (architecture 11): nine stages from reviews to items waiting for approval.

Each stage saves what it made, and that it is finished, in one transaction. A restart or a spent
token budget therefore continues from the last finished stage and gives the same result.
The run never approves or writes anything outside the app.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from supportdesk.gate import actions
from supportdesk.llm.gateway import MODEL, Gateway
from supportdesk.logs import event
from supportdesk.ported.pulse.analyze.classify import Item, Tally, classify_items
from supportdesk.ported.pulse.analyze.corpus import load_corpus
from supportdesk.ported.pulse.analyze.rank import (
    RankError,
    Ranking,
    ThemeStat,
    Window,
    rank,
    week_rows,
)
from supportdesk.ported.pulse.analyze.weeks import IsoWeek, week_of
from supportdesk.ported.pulse.compose.pipeline import ComposeError, parse_week
from supportdesk.ported.pulse.ingest.base import IngestError
from supportdesk.ported.pulse.llm.client import LimitReached, LLMError
from supportdesk.ported.pulse.llm.prompts import classify_prompt
from supportdesk.ported.pulse.store.analysis import active_taxonomy, save_assignments
from supportdesk.ported.pulse.store.models import Assignment
from supportdesk.response.knowledge import Knowledge
from supportdesk.store.db import FILE, connect, now, transaction
from supportdesk.weekly import confusion, explainer, pulse, questions, reviews
from supportdesk.weekly.pulse import ANALYSIS, PulseFailed, Wait

STAGES = (
    "ingest", "classify", "rank", "confusion", "questions", "compose", "explainer", "check",
    "actions",
)  # fmt: skip
RETRY_MINUTES = 30
MODEL_TRIES = 5  # a model error that stays must not use up the day's tokens
MIN_WEEKLY = 30  # detailed reviews; fewer widens the window
CLASSIFY_AT_ONCE = 40
IDLE_SECONDS = 60.0
# Problems with the data or the text. The reason is shown, and a person decides what to do.
EXPECTED = (RankError, PulseFailed, reviews.ImportRefused, IngestError)


@dataclass
class Tools:
    """What the stages need from outside."""

    know: Knowledge
    llm: Gateway | None
    salt: str
    topics: dict[str, explainer.Topic]
    adapter: Callable[[], Any] = reviews.play_store
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)

    @classmethod
    def load(cls, know: Knowledge, llm: Gateway | None, salt: str, **more: Any) -> Tools:
        corpora = {"fees": know.fees, "kyc": know.kyc}
        return cls(know, llm, salt, explainer.load(know.config, know.facts, corpora), **more)

    @property
    def corpora(self) -> dict[str, Any]:
        return {"fees": self.know.fees, "kyc": self.know.kyc}


@dataclass
class Run:
    id: str
    week: IsoWeek
    mode: str
    stage: str
    done: dict[str, Any]  # what each finished stage recorded: ids and counts, never text
    first_entry: int  # the token ledger when the run began

    @property
    def pulse_id(self) -> str:
        return f"P-{self.id}"


# --- starting and following a run ------------------------------------------------------------


def start(db: sqlite3.Connection, week: str | None, mode: str, today: date) -> str:
    """Start a run for a complete week, or return the one that is already open."""
    chosen = parse_week(week, today)
    with transaction(db):
        open_run = db.execute(
            "SELECT run_id FROM runs WHERE iso_week = ? AND mode = ?"
            " AND status IN ('running', 'waiting')",
            (chosen.label, mode),
        ).fetchone()
        if open_run:
            db.execute("UPDATE runs SET next_attempt_at = NULL WHERE run_id = ?", (open_run[0],))
            return open_run[0]
        n = db.execute(
            "SELECT count(*) FROM runs WHERE iso_week = ? AND mode = ?", (chosen.label, mode)
        ).fetchone()[0]
        run_id = f"{chosen.label}-{mode}-{n + 1}"
        entry = db.execute("SELECT coalesce(max(entry_id), 0) FROM token_ledger").fetchone()[0]
        db.execute(
            "INSERT INTO runs (run_id, iso_week, mode, window_from, window_to, stage, status,"
            " manifest, created_at) VALUES (?, ?, ?, ?, ?, ?, 'running', ?, ?)",
            (run_id, chosen.label, mode, chosen.start.isoformat(), chosen.end.isoformat(),
             STAGES[0], json.dumps({"first_entry": entry, "done": {}}), now()),
        )  # fmt: skip
    return run_id


def _read(db: sqlite3.Connection, run_id: str) -> Run:
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    manifest = json.loads(row["manifest"])
    return Run(
        run_id, week_of(date.fromisoformat(row["window_from"])), row["mode"], row["stage"],
        manifest["done"], manifest["first_entry"],
    )  # fmt: skip


def _tokens(db: sqlite3.Connection, run: Run) -> int:
    return db.execute(
        "SELECT coalesce(sum(tokens), 0) FROM token_ledger WHERE loop = 'weekly' AND entry_id > ?",
        (run.first_entry,),
    ).fetchone()[0]


def _finish(db: sqlite3.Connection, run: Run, result: dict[str, Any]) -> None:
    """Record a finished stage, inside the stage's own transaction."""
    place = STAGES.index(run.stage)
    last = place == len(STAGES) - 1
    done = {**run.done, run.stage: result}
    manifest = {"first_entry": run.first_entry, "done": done, "tokens": _tokens(db, run)}
    db.execute(
        "UPDATE runs SET manifest = ?, stage = ?, status = ?, next_attempt_at = NULL,"
        " finished_at = ? WHERE run_id = ?",
        (json.dumps(manifest), run.stage if last else STAGES[place + 1],
         "complete" if last else "running", now() if last else None, run.id),
    )  # fmt: skip


def _note(
    db: sqlite3.Connection, run: Run, status: str, reason: str, again: str | None,
    model_error: bool = False,
) -> None:  # fmt: skip
    with transaction(db):
        manifest = json.loads(
            db.execute("SELECT manifest FROM runs WHERE run_id = ?", (run.id,)).fetchone()[0]
        )
        manifest |= {"reason": reason, "tokens": _tokens(db, run)}
        manifest["model_errors"] = manifest.get("model_errors", 0) + model_error
        db.execute(
            "UPDATE runs SET status = ?, manifest = ?, next_attempt_at = ?, finished_at = ?"
            " WHERE run_id = ?",
            (status, json.dumps(manifest), again, now() if status == "failed" else None, run.id),
        )
    event("weekly", run=run.id, stage=run.stage, status=status)


def _model_errors(db: sqlite3.Connection, run_id: str) -> int:
    """Model errors in this stage so far. A finished stage starts the count again."""
    row = db.execute("SELECT manifest FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    return json.loads(row[0]).get("model_errors", 0)


def _next_try(reason: str) -> str:
    """Half an hour, or just after midnight UTC when the day's tokens are spent."""
    at = datetime.now(UTC) + timedelta(minutes=RETRY_MINUTES)
    if reason in ("our_budget", "daily_limit"):
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).date()
        at = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 0, 5, tzinfo=UTC)
    return at.isoformat(timespec="milliseconds")


def advance(
    db: sqlite3.Connection, run_id: str, tools: Tools, go_on: Callable[[str], bool] = lambda s: True
) -> str:
    """Work through the remaining stages. Returns the run's status.

    `go_on` is asked before each stage; False stops there, and the run stays resumable.
    """
    db.execute("UPDATE runs SET status = 'running' WHERE run_id = ? AND status = 'waiting'",
               (run_id,))  # fmt: skip
    while True:
        status = db.execute("SELECT status FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
        run = _read(db, run_id)
        if status != "running" or not go_on(run.stage):
            return status
        try:
            WORK[run.stage](db, run, tools)
        except Wait as wait:
            model_error = wait.reason.startswith("model: ")
            if model_error and _model_errors(db, run_id) + 1 >= MODEL_TRIES:
                _note(db, run, "failed", f"{run.stage}: {wait.reason}", None)
                return "failed"
            _note(db, run, "waiting", wait.reason, _next_try(wait.reason), model_error)
            return "waiting"
        except EXPECTED as exc:
            _note(db, run, "failed", f"{run.stage}: {exc}", None)
            return "failed"
        except Exception as exc:  # the type only: a message could repeat review text
            _note(db, run, "failed", f"{run.stage}: {type(exc).__name__}", None)
            return "failed"
        event("weekly", run=run.id, stage=run.stage, status="done")


# --- the stages ------------------------------------------------------------------------------


def _evidence(
    db: sqlite3.Connection, owner: str, section: str, ids: list[str], *, kind: str = "review",
    owner_type: str = "pulse",
) -> int:  # fmt: skip
    """P5.5: one row for every id behind a count, quote or theme."""
    db.executemany(
        "INSERT OR IGNORE INTO evidence VALUES (?, ?, ?, ?, ?)",
        [(owner_type, owner, section, kind, i) for i in ids],
    )
    return len(ids)


def _ingest(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    counts = reviews.read_week(
        db, run.week.start, run.week.end, salt=tools.salt, today=tools.know.today(),
        adapter=tools.adapter,
    )  # fmt: skip
    newest = db.execute("SELECT max(review_date) FROM reviews").fetchone()[0]
    if newest is None or date.fromisoformat(newest) < run.week.end - timedelta(days=1):
        raise PulseFailed(f"the newest review is from {newest}, so the week isn't complete")
    with transaction(db):
        _finish(db, run, counts)


def _classify(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    """Only reviews without a theme go to the model. Each request is saved as it finishes."""
    if active_taxonomy(db) is None:
        raw = yaml.safe_load((tools.know.config / "themes.yaml").read_text("utf-8"))
        with transaction(db):
            db.executemany(
                "INSERT INTO themes VALUES (?, ?, ?, ?, ?, 1)",
                [(t["id"], raw["taxonomy_ver"], t["name"], t["description"],
                  json.dumps(t.get("inclusion_rules", []))) for t in raw["themes"]],
            )  # fmt: skip
    taxonomy = active_taxonomy(db)
    assert taxonomy is not None
    since = run.week.start
    if len(load_corpus(db, since, run.week.end, ANALYSIS)) < MIN_WEEKLY:
        since = run.week.end - timedelta(days=27)
    have = {
        r[0]
        for r in db.execute(
            "SELECT review_key FROM assignments WHERE taxonomy_ver = ?", (taxonomy.version,)
        )
    }
    todo = [
        Item(r.review_key, r.rating, r.text)
        for r in load_corpus(db, since, run.week.end, ANALYSIS)
        if r.review_key not in have
    ]
    if todo and pulse.model_is_off(tools.llm):
        raise Wait("no_api_key" if tools.llm is None else str(tools.llm.waiting_for()))
    prompt, tally = classify_prompt(taxonomy.themes), Tally()
    for at in range(0, len(todo), CLASSIFY_AT_ONCE):
        chunk = todo[at : at + CLASSIFY_AT_ONCE]
        try:
            got = classify_items(
                pulse.WeeklyModel(tools.llm, "classify"), prompt, chunk,  # type: ignore[arg-type]
                batch_size=CLASSIFY_AT_ONCE, theme_ids=taxonomy.ids, tally=tally,
            )  # fmt: skip
        except LimitReached as exc:
            raise Wait(str(exc)) from None
        except LLMError as exc:
            raise Wait(f"model: {exc}") from None
        with transaction(db):
            save_assignments(
                db,
                [
                    Assignment(
                        review_key=key,
                        taxonomy_ver=taxonomy.version,
                        theme_id=found.theme_id if found else None,
                        model=MODEL,
                        prompt_ver=prompt.version,
                    )  # fmt: skip
                    for key, found in got.items()
                ],
            )
    with transaction(db):
        _finish(db, run, {"classified": len(todo), "left_unassigned": tally.failed})


def _pack(ranking: Ranking) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(ranking), default=lambda d: d.isoformat()))


def _unpack(raw: dict[str, Any]) -> Ranking:
    def days(d: dict[str, str]) -> tuple[date, date]:
        return date.fromisoformat(d["start"]), date.fromisoformat(d["end"])

    stats = [ThemeStat(**{**s, "trend": tuple(s["trend"])}) for s in raw["stats"]]
    return Ranking(
        **{**raw, "week": IsoWeek(*days(raw["week"])), "window": Window(*days(raw["window"])),
           "stats": stats}
    )  # fmt: skip


def _rank(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    with transaction(db):  # the counts and their evidence are read at the same moment
        taxonomy = active_taxonomy(db)
        assert taxonomy is not None
        ranking = rank(db, taxonomy, run.week, ANALYSIS, min_weekly_reviews=MIN_WEEKLY)
        rows, _ = week_rows(db, taxonomy.version, ranking.window, ANALYSIS)
        week = (run.week.start.isoformat(), run.week.end.isoformat())
        every = [r[0] for r in db.execute(
            "SELECT review_key FROM reviews WHERE review_date BETWEEN ? AND ?", week)]  # fmt: skip
        owner = run.pulse_id
        counts = {
            "reviews": _evidence(db, owner, "reviews", every),
            "detailed": _evidence(db, owner, "detailed", [r.review_key for r in rows]),
        }
        for stat in ranking.stats:
            keys = [r.review_key for r in rows if r.theme_id == stat.theme_id]
            counts[f"theme:{stat.theme_id}"] = _evidence(db, owner, f"theme:{stat.theme_id}", keys)
        _finish(db, run, {"ranking": _pack(ranking), "counts": counts})


def _confusion(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    window = Window(run.week.end - timedelta(days=7 * confusion.WEEKS - 1), run.week.end)
    tags_of = {t.id: list(t.tags) for t in tools.topics.values()}
    with transaction(db):
        tagged = confusion.tag_reviews(db, window.start, window.end)
        found = []
        for group in confusion.groups(db, window.start, window.end, tags_of):
            topic = tools.topics.get(group.topic)
            why = "no official source"
            if topic:
                try:
                    explainer.build(topic, tools.know.facts, tools.corpora, tools.know.today())
                    why = ""
                except explainer.NoExplainer as none:
                    why = str(none)
            section = f"confusion:{group.topic}"
            found.append(
                {"topic": group.topic, "reviews": _evidence(
                    db, run.pulse_id, section, list(group.reviews)),
                 "most_named": group.most_named, "tags": group.counts, "no_explainer": why}
            )  # fmt: skip
        chosen = next((g["topic"] for g in found if not g["no_explainer"]), None)
        _finish(
            db, run,
            {"tagged": tagged, "groups": found, "chosen": chosen,
             "from": window.start.isoformat(), "to": window.end.isoformat()},
        )  # fmt: skip


def _questions(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    with transaction(db):
        found = questions.repeated(db, run.week.label)
        for q in found:
            keys = questions.ids(db, run.week.label, q["key"])
            _evidence(db, run.pulse_id, f"question:{q['key']}", keys, kind="question")
        _finish(db, run, {"repeated": found})


def confusion_line(stage: dict[str, Any], tools: Tools) -> str:
    """Names the specific charge or step, its count and its window (WL-3)."""
    start, end = date.fromisoformat(stage["from"]), date.fromisoformat(stage["to"])
    when = pulse.date_range(start, end)
    if not stage["groups"]:
        return f"No recurring product or fee confusion ({when})."
    names = explainer.tag_names(tools.know.config)

    def say(group: dict[str, Any], window: bool) -> str:
        topic = tools.topics.get(group["topic"])
        name = topic.name if topic else names.get(group["topic"], group["topic"])
        most = names.get(group["most_named"] or "")
        also = f", {most} named most" if most and len(group["tags"]) > 1 else ""
        return f"{name}: {group['reviews']} reviews{f' ({when})' if window else ''}{also}."

    first = stage["groups"][0]
    line = say(first, True)
    if first["no_explainer"]:
        line += " No explainer yet: it needs two official pages."
        if chosen := next((g for g in stage["groups"] if g["topic"] == stage["chosen"]), None):
            line += f" {say(chosen, False)}"
    return line


def _compose(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    ranking = _unpack(run.done["rank"]["ranking"])
    quotable = pulse.candidates(db, ranking)
    today = tools.know.today()
    note, wording, rejected = None, "rules", None
    if not pulse.model_is_off(tools.llm):
        assert tools.llm is not None
        try:
            note, wording = pulse.model_note(tools.llm, ranking, quotable, today), MODEL
        except pulse.ModelRejected as exc:
            rejected = str(exc)  # names rules and lengths
    if note is None:
        members = {
            s.theme_id: [r[0] for r in db.execute(
                "SELECT ref_id FROM evidence WHERE owner_id = ? AND section = ? ORDER BY ref_id",
                (run.pulse_id, f"theme:{s.theme_id}"))]
            for s in ranking.top
        }  # fmt: skip
        note = pulse.rules_note(db, ranking, quotable, members, tools.know.config, today)
    asked = tuple(
        pulse.Asked(
            q["key"],
            questions.wording(db, run.week.label, q["key"], tools.know.config),
            q["asked"],
            q["samples"],
        )  # fmt: skip
        for q in run.done["questions"]["repeated"]
    )
    same_week = (
        " FROM pulses p JOIN runs r USING (run_id) WHERE p.iso_week = ? AND r.mode = ?",
        (run.week.label, run.mode),
    )
    with transaction(db):
        version = db.execute(f"SELECT coalesce(max(p.version), 0) + 1{same_week[0]}",
                             same_week[1]).fetchone()[0]  # fmt: skip
        revised = db.execute(f"SELECT 1{same_week[0]} AND p.status = 'published'",
                             same_week[1]).fetchone()  # fmt: skip
        page = pulse.fit(
            pulse.Page(
                note, confusion_line(run.done["confusion"], tools), asked, revised=bool(revised)
            )
        )
        text = page.text()
        # Void until the check stage passes it, so a half-checked pulse is never used.
        db.execute(
            "INSERT INTO pulses VALUES (?, ?, ?, ?, ?, ?, 'void', ?)",
            (run.pulse_id, run.id, run.week.label, version, text, pulse.words(text), now()),
        )
        for i, quote in enumerate(note.quotes, 1):
            _evidence(db, run.pulse_id, f"quote:{i}", [quote.review_key])
        _finish(
            db, run,
            {"version": version, "title": page.title, "words": pulse.words(text),
             "wording": wording, "model_rejected": rejected,
             "shortened": [k for k in ("drop_summaries", "one_question",
                                                           "short_actions") if getattr(page, k)],
             "action_themes": [a.theme_id for a in note.actions]},
        )  # fmt: skip


def _explainer(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    """GAP-22: whatever goes wrong here is recorded, and the pulse goes on."""
    chosen = run.done["confusion"]["chosen"]
    made, result = None, {"explainer_id": None, "error": None}
    if chosen is None:
        groups = run.done["confusion"]["groups"]
        result["error"] = groups[0]["no_explainer"] if groups else "no recurring confusion"
    else:
        try:
            made = explainer.build(
                tools.topics[chosen], tools.know.facts, tools.corpora, tools.know.today()
            )
        except Exception as exc:
            result["error"] = (
                str(exc) if isinstance(exc, explainer.NoExplainer) else type(exc).__name__
            )
    with transaction(db):
        if made and _same_as_active(db, made):
            result["error"] = "unchanged: the active explainer already says this"
        elif made:
            version = db.execute(
                "SELECT coalesce(max(version), 0) + 1 FROM explainers WHERE topic = ?", (chosen,)
            ).fetchone()[0]
            result |= {"explainer_id": f"E-{chosen}-v{version}", "version": version}
            _store_explainer(db, run, made, result["explainer_id"], version, tools)
        _finish(db, run, result)


def _bullets(made: explainer.Explainer) -> str:
    return json.dumps(
        [{"text": f.text, "fact_id": f.id, "source_url": f.source_url} for f in made.bullets],
        ensure_ascii=False,
    )


def _same_as_active(db: sqlite3.Connection, made: explainer.Explainer) -> bool:
    row = db.execute(
        "SELECT explainer_id, title, bullets FROM explainers WHERE topic = ? AND status = 'active'",
        (made.topic.id,),
    ).fetchone()
    return bool(row) and (row["title"], row["bullets"]) == (made.topic.title, _bullets(made))


def _store_explainer(
    db: sqlite3.Connection,
    run: Run,
    made: explainer.Explainer,
    explainer_id: str,
    version: int,
    tools: Tools,
) -> None:
    db.execute(
        "INSERT INTO explainers VALUES (?, ?, ?, ?, ?, ?, ?, 'void', ?)",
        (explainer_id, run.id, made.topic.id, version, made.topic.title, _bullets(made),
         made.short_answer, now()),
    )  # fmt: skip
    # The stored fact's own hash: `fact` may cite another page that also states it.
    for number, fact in [(0, made.short_fact), *enumerate(made.bullets, 1)]:
        db.execute(
            "INSERT INTO explainer_facts VALUES (?, ?, ?, ?, ?)",
            (explainer_id, number, fact.id, tools.know.facts[fact.id].fact_hash, fact.source_url),
        )
    db.executemany(
        "INSERT INTO explainer_keys VALUES (?, ?)", [(explainer_id, k) for k in made.topic.keys]
    )
    for kind, section, ids in (
        ("fact", "bullets", [f.id for f in made.bullets]),
        ("review", "confusion", [r[0] for r in db.execute(
            "SELECT ref_id FROM evidence WHERE owner_id = ? AND section = ?",
            (run.pulse_id, f"confusion:{made.topic.id}"))]),
    ):  # fmt: skip
        _evidence(db, explainer_id, section, ids, kind=kind, owner_type="explainer")


def pulse_problems(db: sqlite3.Connection, run: Run) -> list[str]:
    body = db.execute("SELECT body FROM pulses WHERE pulse_id = ?", (run.pulse_id,)).fetchone()[0]
    said = [line.split("“", 1)[1].rsplit("”", 1)[0] for line in body.split("\n") if "“" in line]
    sources = [
        row[0]
        for row in db.execute(
            "SELECT r.text FROM evidence e JOIN reviews r ON r.review_key = e.ref_id"
            " WHERE e.owner_id = ? AND e.section LIKE 'quote:%' ORDER BY e.section",
            (run.pulse_id,),
        )
    ]
    found = pulse.problems(body, list(zip(said, sources, strict=False)))
    expected = {
        **run.done["rank"]["counts"],
        **{f"confusion:{g['topic']}": g["reviews"] for g in run.done["confusion"]["groups"]},
        **{f"question:{q['key']}": q["asked"] for q in run.done["questions"]["repeated"]},
    }
    rows = dict(
        db.execute(
            "SELECT section, count(*) FROM evidence WHERE owner_id = ? GROUP BY section",
            (run.pulse_id,),
        ).fetchall()
    )
    found += [f"{s}: {n} counted, {rows.get(s, 0)} stored" for s, n in expected.items()
              if rows.get(s, 0) != n]  # fmt: skip
    return found


def _check(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    if found := pulse_problems(db, run):
        raise PulseFailed("; ".join(found))
    made_id, trouble = run.done["explainer"]["explainer_id"], []
    if made_id:
        topic = tools.topics[run.done["confusion"]["chosen"]]
        try:
            again = explainer.build(topic, tools.know.facts, tools.corpora, tools.know.today())
            trouble = explainer.check(again, tools.know.today())
            stored = db.execute(
                "SELECT bullets FROM explainers WHERE explainer_id = ?", (made_id,)
            ).fetchone()[0]
            if stored != _bullets(again):
                trouble.append("a fact changed during the run")
        except explainer.NoExplainer as none:
            trouble = [str(none)]
    with transaction(db):
        db.execute("UPDATE pulses SET status = 'waiting' WHERE pulse_id = ?", (run.pulse_id,))
        if made_id and not trouble:
            db.execute(
                "UPDATE explainers SET status = 'waiting' WHERE explainer_id = ?", (made_id,)
            )
        _finish(db, run, {"explainer_problems": trouble})


def _replace_older(db: sqlite3.Connection, run: Run, topic: str | None) -> int:
    """GAP-21: items from an older run of this week, or of this topic, stop waiting."""
    old = [r[0] for r in db.execute(
        "SELECT p.pulse_id FROM pulses p JOIN runs r USING (run_id) WHERE p.iso_week = ?"
        " AND r.mode = ? AND p.status = 'waiting' AND p.pulse_id != ?",
        (run.week.label, run.mode, run.pulse_id))]  # fmt: skip
    db.executemany("UPDATE pulses SET status = 'replaced' WHERE pulse_id = ?", [(i,) for i in old])
    if topic:
        made = [r[0] for r in db.execute(
            "SELECT explainer_id FROM explainers WHERE topic = ? AND status = 'waiting'"
            " AND explainer_id != ?", (topic, run.done["explainer"]["explainer_id"]))]  # fmt: skip
        db.executemany(
            "UPDATE explainers SET status = 'replaced' WHERE explainer_id = ?", [(i,) for i in made]
        )
        old += made
    return sum(
        db.execute(
            "UPDATE actions SET status = 'void' WHERE subject_id = ? AND status = 'pending'", (i,)
        ).rowcount
        for i in old
    )


def _actions(db: sqlite3.Connection, run: Run, tools: Tools) -> None:
    """P5.10: each item waits for its own approval. Nothing here approves or writes."""
    done = run.done["compose"]
    made_id = run.done["explainer"]["explainer_id"]
    if run.done["check"]["explainer_problems"]:
        made_id = None
    with transaction(db):
        voided = _replace_older(db, run, run.done["confusion"]["chosen"] if made_id else None)
        row = db.execute("SELECT * FROM pulses WHERE pulse_id = ?", (run.pulse_id,)).fetchone()
        if row["status"] != "waiting":  # a quoted review was erased meanwhile
            raise PulseFailed("the pulse was withdrawn while the run was under way")
        same: dict[str, Any] = {"mode": run.mode, "env": tools.env}
        doc = tools.env.get("RUNNING_DOC_ID", "").strip()
        link = f"\n\nRunning Doc: https://docs.google.com/document/d/{doc}" if doc else ""
        ids = [
            actions.add(
                db, "pulse_to_doc", run.pulse_id, done["version"],
                {"title": done["title"], "text": row["body"]},
                destination_key="running_doc", **same,
            ),
            actions.add(
                db, "email_draft", run.pulse_id, done["version"],
                {"title": done["title"], "text": row["body"] + link},
                destination_key="weekly_recipient", **same,
            ),
        ]  # fmt: skip
        if made_id:
            e = db.execute("SELECT * FROM explainers WHERE explainer_id = ?", (made_id,)).fetchone()
            facts = {r["fact_id"]: r["fact_hash"] for r in db.execute(
                "SELECT fact_id, fact_hash FROM explainer_facts WHERE explainer_id = ?",
                (made_id,))}  # fmt: skip
            topic = tools.topics[e["topic"]]
            text = explainer.build(
                topic, tools.know.facts, tools.corpora, tools.know.today()
            ).doc_text()
            ids += [
                actions.add(
                    db, "explainer_to_doc", made_id, e["version"],
                    {"title": e["title"], "text": text},
                    destination_key="running_doc", facts=facts, **same,
                ),
                actions.add(
                    db, "activate_explainer", made_id, e["version"],
                    {"title": e["title"], "text": e["short_answer"],
                     "keys": ", ".join(topic.keys)},
                    destination_key="support", facts=facts, **same,
                ),
            ]  # fmt: skip
        _finish(db, run, {"action_ids": ids, "voided": voided})


WORK: dict[str, Callable[[sqlite3.Connection, Run, Tools], None]] = {
    "ingest": _ingest,
    "classify": _classify,
    "rank": _rank,
    "confusion": _confusion,
    "questions": _questions,
    "compose": _compose,
    "explainer": _explainer,
    "check": _check,
    "actions": _actions,
}


# --- in the app ------------------------------------------------------------------------------


class Runner:
    """Works on one run at a time in its own thread, and continues waiting or interrupted runs.

    It never starts a week by itself. The Monday schedule is phase 8.
    """

    def __init__(self, data_dir: Path, tools: Tools) -> None:
        self.path, self.tools = data_dir / FILE, tools
        self.wake = asyncio.Event()
        self._stopping = False

    def _due(self) -> str | None:
        db = connect(self.path)
        try:
            row = db.execute(
                "SELECT run_id FROM runs WHERE status = 'running' OR (status = 'waiting'"
                " AND (next_attempt_at IS NULL OR next_attempt_at <= ?)) ORDER BY created_at",
                (now(),),
            ).fetchone()
            return row and row[0]
        finally:
            db.close()

    def _work(self, run_id: str) -> str:
        db = connect(self.path)
        try:
            return advance(db, run_id, self.tools, lambda stage: not self._stopping)
        finally:
            db.close()

    async def run_forever(self) -> None:
        while not self._stopping:
            self.wake.clear()  # before looking, so a run or a stop that arrives now isn't missed
            while not self._stopping and (run_id := await asyncio.to_thread(self._due)):
                await asyncio.to_thread(self._work, run_id)
            if self._stopping:
                break
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(), IDLE_SECONDS)

    def stop(self) -> None:
        """Finish the stage under way, then stop. The next start continues from there."""
        self._stopping = True
        self.wake.set()


__all__ = ["STAGES", "ComposeError", "Runner", "Tools", "advance", "start"]
