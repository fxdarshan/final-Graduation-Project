"""The weekly loop with the model on. A stand-in replaces Groq; nothing here calls it."""

import json
import re

import pytest

from supportdesk.llm.budget import DAILY_CAP, Ledger
from supportdesk.llm.gateway import MODEL, Gateway, _Pace
from supportdesk.store.db import FILE
from supportdesk.weekly import run
from tests.llm.test_gateway import Reply
from tests.weekly.helpers import TEXTS, TODAY, database, knowledge, tools

WORDS = {t: [x.split("{n}")[0][:25] for x in texts] for t, texts in TEXTS.items()}


@pytest.fixture(scope="module")
def know():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BOLOSIP_RETRIEVER", "bm25")
        return knowledge()


def reply(made, tokens=900):
    return Reply(body={
        "choices": [{"message": {"content": json.dumps(made)}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": tokens, "completion_tokens": 0},
    })  # fmt: skip


class Groq:
    """Gives each review its theme. `spend` uses up the day's budget after that many requests."""

    def __init__(self, compose=None, ledger=None, spend=None):
        self.sent, self.compose, self.ledger, self.spend = [], compose, ledger, spend

    def request(self, method, url, json=None):
        text = json_text(json)
        self.sent.append(text)
        if "classify public Google Play reviews" not in json["messages"][0]["content"]:
            return reply(self.compose(text))
        if self.spend == len(self.sent):
            self.ledger.block(3600)
        found = []
        for line in text.splitlines():
            if line.startswith("{"):
                row = loads(line)
                theme = next((t for t, starts in WORDS.items()
                              if any(row["text"].startswith(s) for s in starts)), None)  # fmt: skip
                found.append({"id": row["id"], "theme_id": theme})
        return reply({"results": found})


loads = json.loads


def json_text(body):
    return loads(body["messages"][1]["content"])["text"]


def gateway(tmp_path, groq):
    clock = [0.0]  # the limiter's waits pass at once

    def sleep(seconds):
        clock[0] += seconds

    pace = _Pace(clock=lambda: clock[0], limit=10**9, left=10**9)
    ledger = Ledger(tmp_path / FILE)
    groq.ledger = ledger
    return Gateway(ledger, http=groq, sleep=sleep, pace=pace), ledger


def draft(excerpt=None, action="Show order status sooner"):
    """Makes a valid draft from the prompt, or one with the given first quote or action."""

    def make(text):
        rows = [loads(x) for x in text.splitlines() if x.startswith("{")]
        samples = {r["theme_id"]: list(map(int, r["sample"])) for r in rows if "sample" in r}
        quotes = {r["theme_id"]: r for r in rows if str(r.get("id", "")).startswith("q")}
        made = {
            "themes": [
                {"theme_id": t, "points": [{"point": "slow replies", "sample_ids": ids[:3]}],
                 "summary": "Reviewers say replies are slow."}
                for t, ids in samples.items()
            ],
            "quotes": [{"id": q["id"], "excerpt": q["text"]} for q in quotes.values()],
            "actions": [
                {"solves": "slow replies", "title": f"{action} {n}", "theme_id": t,
                 "rationale": "replies are slow"}
                for n, t in zip(("today", "weekly", "always"), samples, strict=True)
            ],
        }  # fmt: skip
        if excerpt:
            made["quotes"][0]["excerpt"] = excerpt
        return made

    return make


def begin(tmp_path, know, groq):
    db = database(tmp_path, classified=False)
    llm, ledger = gateway(tmp_path, groq)
    run_id = run.start(db, "2026-W50", "dry_run", TODAY)
    return db, tools(know, llm), run_id, ledger


def state(db, run_id):
    return json.loads(
        db.execute("SELECT manifest FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
    )


def test_the_model_writes_the_pulse_and_its_tokens_are_recorded(tmp_path, know):
    groq = Groq(draft())
    db, t, run_id, ledger = begin(tmp_path, know, groq)
    assert run.advance(db, run_id, t) == "complete", state(db, run_id)
    found = state(db, run_id)
    assert found["done"]["compose"]["wording"] == MODEL
    assert found["tokens"] == ledger.used_today() == 900 * len(groq.sent)
    body = db.execute("SELECT body FROM pulses").fetchone()[0]
    assert "Reviewers say replies are slow." in body and "Show order status sooner today" in body
    assert db.execute("SELECT count(*) FROM assignments").fetchone()[0] == 36  # the week only


def test_a_spent_budget_waits_and_then_continues_without_repeating_work(
    tmp_path, know, monkeypatch
):
    monkeypatch.setattr(run, "CLASSIFY_AT_ONCE", 20)
    groq = Groq(draft(), spend=1)
    db, t, run_id, ledger = begin(tmp_path, know, groq)
    assert run.advance(db, run_id, t) == "waiting"
    assert state(db, run_id)["reason"] == "daily_limit"
    row = db.execute("SELECT stage, next_attempt_at, finished_at FROM runs").fetchone()
    assert row["stage"] == "classify" and row["next_attempt_at"] and row["finished_at"] is None
    assert db.execute("SELECT count(*) FROM assignments").fetchone()[0] == 20  # the work is kept
    ledger.block(-1)
    assert run.advance(db, run_id, t) == "complete"
    asked = [s for s in groq.sent if "Quote candidates" not in s]
    assert [len(re.findall(r'^{"id"', s, re.M)) for s in asked] == [20, 16]


def test_the_days_own_cap_waits_until_tomorrow(tmp_path, know):
    db, t, run_id, ledger = begin(tmp_path, know, Groq(draft()))
    entry = ledger.reserve("weekly", "test", 1000)
    ledger.settle(entry, DAILY_CAP)
    assert run.advance(db, run_id, t) == "waiting"
    assert state(db, run_id)["reason"] == "our_budget"
    assert "T00:05:00" in db.execute("SELECT next_attempt_at FROM runs").fetchone()[0]


def test_without_a_model_new_reviews_wait_and_nothing_is_guessed(tmp_path, know):
    db = database(tmp_path, classified=False)
    run_id = run.start(db, "2026-W50", "dry_run", TODAY)
    assert run.advance(db, run_id, tools(know)) == "waiting"
    assert state(db, run_id)["reason"] == "no_api_key"
    assert db.execute("SELECT count(*) FROM assignments").fetchone()[0] == 0


@pytest.mark.parametrize(
    "compose",
    [
        draft(excerpt="The app was frozen for one whole minute yesterday"),
        draft(action="Buy more shares now because"),
    ],
    ids=["a quote not in the review", "advice"],
)
def test_P5_7_rejected_model_text_is_replaced_by_the_fixed_wording(tmp_path, know, compose):
    db, t, run_id, _ = begin(tmp_path, know, Groq(compose))
    assert run.advance(db, run_id, t) == "complete"
    made = state(db, run_id)["done"]["compose"]
    assert made["wording"] == "rules" and made["model_rejected"]
    body = db.execute("SELECT body FROM pulses").fetchone()[0]
    assert "Reviewers mostly mention" in body
    assert "one whole minute yesterday" not in body and "Buy more" not in body


def test_a_model_error_that_stays_stops_after_five_tries(tmp_path, know):
    def broken(text):
        raise ValueError

    db, t, run_id, _ = begin(tmp_path, know, Groq(broken))
    got = [run.advance(db, run_id, t) for _ in range(run.MODEL_TRIES)]
    assert got == ["waiting"] * 4 + ["failed"]
    assert state(db, run_id)["reason"] == "compose: model: ValueError"


def test_SC_1_no_personal_data_and_no_store_ids_reach_the_model(tmp_path, know):
    groq = Groq(draft())
    db, t, run_id, _ = begin(tmp_path, know, groq)
    run.advance(db, run_id, t)
    keys = [r[0] for r in db.execute("SELECT review_key FROM reviews")]
    assert groq.sent and not any(k in s for s in groq.sent for k in keys)
