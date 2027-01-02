"""Invented reviews for the weekly loop. Nothing here is a real review."""

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import yaml

from supportdesk import guard
from supportdesk.response.knowledge import Knowledge
from supportdesk.store.db import open_database, transaction
from supportdesk.store.write import save_review
from supportdesk.weekly import run

ROOT = Path(__file__).parents[2]
TODAY = date(2027, 1, 12)  # within 30 days of the facts' last check
ENV = {"RUNNING_DOC_ID": "doc-scratch-123", "WEEKLY_RECIPIENT": "team@example.com"}

TEXTS = {
    "app_trading_reliability": [
        "The app froze for a whole minute while my order number {n} was waiting to go through.",
        "Charts stop loading after lunch and the watchlist number {n} never refreshes for me.",
        "My stop loss order number {n} did not execute even though the market touched it.",
    ],
    "ease_of_use": [
        "A simple and clean app that made my investing step number {n} easy to understand.",
        "Very smooth screens, and even a beginner can start a SIP in lesson number {n} here.",
    ],
    "customer_support": [
        "Support sent the same scripted reply to ticket number {n} and nobody solved anything.",
        "I waited days for an answer on ticket number {n} and then it was closed without a fix.",
    ],
    "money_account": [
        "My deposit number {n} took three days to show up in the trading balance."
    ],
    "charges_fees": [
        "The brokerage on order number {n} is far too high for small investors like me."
    ],
}  # fmt: skip
CONFUSED = "I do not understand why DP charges were deducted on my sale number {n} this week."
# How many of each theme in a week: 34 detailed reviews.
MIX = {"app_trading_reliability": 12, "ease_of_use": 9, "customer_support": 7,
       "money_account": 3, "charges_fees": 3}  # fmt: skip


def put(db, text, day, *, theme=None, rating=2, key=None, route="play"):
    key = key or hashlib.sha256(f"{text}{day}".encode()).hexdigest()
    save_review(
        db, guard.redact(text), review_key=key, match_key=key, route=route, rating=rating,
        review_date=day, language="en",
    )  # fmt: skip
    if theme:
        db.execute(
            "INSERT OR REPLACE INTO assignments (review_key, taxonomy_ver, theme_id, model,"
            " prompt_ver) VALUES (?, 1, ?, 'test', 'test')",
            (key, theme),
        )
    return key


def add_themes(db):
    for t in yaml.safe_load((ROOT / "config/themes.yaml").read_text("utf-8"))["themes"]:
        db.execute(
            "INSERT INTO themes VALUES (?, 1, ?, ?, ?, 1)",
            (t["id"], t["name"], t["description"], json.dumps(t["inclusion_rules"])),
        )


def fill(db, last_monday, *, weeks=5, confused=2, classified=True, mix=MIX):
    """Invented weeks, and one review after the last, so it counts as stored in full."""
    with transaction(db):
        if classified:
            add_themes(db)
        for back in range(weeks):
            monday = last_monday - timedelta(weeks=back)
            n = back * 1000
            for theme, count in mix.items():
                for i in range(count):
                    n += 1
                    text = TEXTS[theme][i % len(TEXTS[theme])].format(n=n)
                    put(
                        db, text, monday + timedelta(days=i % 7),
                        theme=theme if classified else None,
                        rating=5 if theme == "ease_of_use" else 1 + i % 3,
                    )  # fmt: skip
            for i in range(confused):
                n += 1
                put(
                    db, CONFUSED.format(n=n), monday + timedelta(days=i),
                    theme="charges_fees" if classified else None, rating=1,
                )  # fmt: skip
        put(db, "Good app", last_monday + timedelta(days=7), rating=5)


def knowledge(today=TODAY):
    know = Knowledge.load(ROOT)
    know.today = lambda: today
    return know


def tools(know, llm=None, **more):
    return run.Tools.load(know, llm, "s" * 20, env=ENV, **more)


def database(folder, monday=date(2026, 12, 7), **more):
    db = open_database(folder)
    fill(db, monday, **more)
    return db


def made(db):
    """Everything a run made, without random action ids and times."""

    def rows(query):
        return [tuple(r) for r in db.execute(query)]

    return {
        "pulses": rows("SELECT pulse_id, version, body, word_count, status FROM pulses"),
        "evidence": rows("SELECT * FROM evidence ORDER BY 1, 2, 3, 4, 5"),
        "explainers": rows("SELECT explainer_id, title, bullets, short_answer, status"
                           " FROM explainers"),
        "tags": rows("SELECT * FROM review_fee_tags ORDER BY 1, 2"),
        "actions": sorted(
            (t, s, v, st, json.loads(p)["text"].split("\nRef: ")[0])
            for t, s, v, st, p in rows(
                "SELECT type, subject_id, subject_version, status, payload FROM actions"
            )
        ),
        "runs": rows("SELECT run_id, stage, status FROM runs"),
    }  # fmt: skip
