"""Phase 5: the weekly run, from stored reviews to items waiting for approval."""

import asyncio
import json
import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from supportdesk import guard
from supportdesk.gate import actions, executor
from supportdesk.publish.fake import FakeWriter
from supportdesk.store.db import open_database
from supportdesk.store.erase import erase
from supportdesk.store.write import add_question, iso_week
from supportdesk.weekly import explainer, pulse, run
from tests.weekly.helpers import CONFUSED, ENV, MIX, TODAY, database, knowledge, made, put, tools

W50 = "2026-W50"


@pytest.fixture(scope="module")
def know():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BOLOSIP_RETRIEVER", "bm25")
        return knowledge()


def go(db, t, week=W50, mode="dry_run"):
    run_id = run.start(db, week, mode, TODAY)
    return run_id, run.advance(db, run_id, t)


def manifest(db, run_id):
    return json.loads(
        db.execute("SELECT manifest FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
    )


def body(db, run_id):
    return db.execute("SELECT body FROM pulses WHERE run_id = ?", (run_id,)).fetchone()[0]


def test_WL_8_a_run_ends_with_four_items_waiting_and_nothing_approved(tmp_path, know):
    db = database(tmp_path)
    run_id, status = go(db, tools(know))
    assert status == "complete", manifest(db, run_id)
    found = made(db)
    assert [(t, st) for t, _, _, st, _ in found["actions"]] == [
        ("activate_explainer", "pending"), ("email_draft", "pending"),
        ("explainer_to_doc", "pending"), ("pulse_to_doc", "pending"),
    ]  # fmt: skip
    assert found["pulses"][0][4] == "waiting"
    assert db.execute("SELECT count(*) FROM approvals").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM executions").fetchone()[0] == 0
    text = body(db, run_id)
    assert pulse.words(text) <= 250
    assert "Charges when you sell shares: 8 reviews (16 Nov – 13 Dec 2026)" in text
    assert manifest(db, run_id)["tokens"] == 0


def test_WL_2_every_count_equals_its_evidence_rows(tmp_path, know):
    db = database(tmp_path)
    run_id, _ = go(db, tools(know))
    rows = dict(db.execute("SELECT section, count(*) FROM evidence WHERE owner_type = 'pulse'"
                           " GROUP BY section").fetchall())  # fmt: skip
    assert rows["theme:app_trading_reliability"] == MIX["app_trading_reliability"]
    assert rows["reviews"] == rows["detailed"] == sum(MIX.values()) + 2
    assert rows["confusion:sell_charges"] == 8
    assert all(rows[f"quote:{i}"] == 1 for i in (1, 2, 3))
    # Taking one row away is noticed before approval.
    db.execute("DELETE FROM evidence WHERE rowid IN (SELECT rowid FROM evidence"
               " WHERE section = 'confusion:sell_charges' LIMIT 1)")  # fmt: skip
    assert run.pulse_problems(db, run._read(db, run_id)) == [
        "confusion:sell_charges: 8 counted, 7 stored"
    ]


class Stop(BaseException):
    """The process dies here."""


@pytest.mark.parametrize("stage", run.STAGES)
def test_P5_9_a_stop_at_any_stage_gives_the_same_result(tmp_path, know, monkeypatch, stage):
    whole = database(tmp_path / "whole")
    go(whole, tools(know))
    db = database(tmp_path / "stopped")
    finish, stopped = run._finish, []

    def dies_once(conn, job, result):
        if job.stage == stage and not stopped:
            stopped.append(stage)
            raise Stop  # after the stage's work, before it is saved
        finish(conn, job, result)

    monkeypatch.setattr(run, "_finish", dies_once)
    with pytest.raises(Stop):
        go(db, tools(know))
    db.close()
    db = open_database(tmp_path / "stopped")
    run_id = db.execute("SELECT run_id FROM runs WHERE status = 'running'").fetchone()[0]
    assert run.advance(db, run_id, tools(know)) == "complete"
    assert stopped and made(db) == made(whole)


def test_a_shutdown_between_stages_leaves_the_run_resumable(tmp_path, know):
    db = database(tmp_path)
    run_id = run.start(db, W50, "dry_run", TODAY)
    assert run.advance(db, run_id, tools(know), lambda stage: stage != "compose") == "running"
    assert run.start(db, W50, "dry_run", TODAY) == run_id  # the open run, not a second one
    assert run.advance(db, run_id, tools(know)) == "complete"


def test_a_week_without_confusion_says_so(tmp_path, know):
    db = database(tmp_path, confused=0)
    run_id, status = go(db, tools(know))
    assert status == "complete"
    assert "No recurring product or fee confusion (16 Nov – 13 Dec 2026)." in body(db, run_id)
    assert [a[0] for a in made(db)["actions"]] == ["email_draft", "pulse_to_doc"]
    assert manifest(db, run_id)["done"]["explainer"]["error"] == "no recurring confusion"


def test_two_confused_reviews_are_not_recurring(tmp_path, know):
    db = database(tmp_path, confused=0)
    for n in (1, 2):
        put(db, CONFUSED.format(n=n), date(2026, 12, 8), theme="charges_fees")
    run_id, _ = go(db, tools(know))
    assert "No recurring product or fee confusion" in body(db, run_id)


def test_confusion_without_an_official_source_is_named_but_not_explained(tmp_path, know):
    db = database(tmp_path, confused=0)
    for n in range(4):
        put(db, f"My withdrawal number {n} is still pending and has not arrived in the bank.",
            date(2026, 12, 8), theme="money_account")  # fmt: skip
    run_id, status = go(db, tools(know))
    assert status == "complete"
    assert "Withdrawals that have not arrived: 4 reviews" in body(db, run_id)
    assert "No explainer yet" in body(db, run_id)
    assert manifest(db, run_id)["done"]["explainer"]["error"] == "no official source"


def test_GAP_22_a_failed_explainer_does_not_stop_the_pulse(tmp_path, know, monkeypatch):
    db = database(tmp_path)
    monkeypatch.setattr(explainer, "check", lambda made, today: ["a fact is too old"])
    run_id, status = go(db, tools(know))
    assert status == "complete"
    assert [a[0] for a in made(db)["actions"]] == ["email_draft", "pulse_to_doc"]
    assert manifest(db, run_id)["done"]["check"]["explainer_problems"] == ["a fact is too old"]
    assert made(db)["explainers"][0][4] == "void"


def test_a_failed_pulse_fails_the_run_and_creates_nothing(tmp_path, know, monkeypatch):
    db = database(tmp_path)
    monkeypatch.setattr(pulse, "problems", lambda *a: ["300 words"])
    run_id, status = go(db, tools(know))
    assert (status, made(db)["actions"]) == ("failed", [])
    assert manifest(db, run_id)["reason"] == "check: 300 words"
    assert made(db)["pulses"][0][4] == "void"


def test_an_unexpected_error_shows_its_type_and_never_its_message(tmp_path, know, monkeypatch):
    def broken(*args):
        raise KeyError("text of a review")

    db = database(tmp_path)
    monkeypatch.setitem(run.WORK, "rank", broken)
    run_id, status = go(db, tools(know))
    assert (status, manifest(db, run_id)["reason"]) == ("failed", "rank: KeyError")


@pytest.mark.parametrize("arrives", ["stop", "a run"])
def test_the_runner_never_misses_a_signal_while_it_looks_for_work(tmp_path, arrives):
    runner = run.Runner(tmp_path, tools=None)
    looked, worked = [], []

    def due():
        looked.append(1)
        if len(looked) == 1:  # it finds nothing, and the signal arrives before it can sleep
            loop.call_soon_threadsafe(runner.stop if arrives == "stop" else runner.wake.set)
            time.sleep(0.05)
            return None
        if arrives == "a run" and not worked:
            return "R-1"
        runner._stopping = True
        return None

    async def main():
        nonlocal loop
        loop = asyncio.get_running_loop()
        await asyncio.wait_for(runner.run_forever(), 5)

    loop = None
    runner._due, runner._work = due, worked.append
    asyncio.run(main())
    assert worked == ([] if arrives == "stop" else ["R-1"])


# --- running a week again ------------------------------------------------------------------------


def test_GAP_21_a_repeat_run_replaces_the_items_still_waiting(tmp_path, know):
    db = database(tmp_path)
    first, _ = go(db, tools(know))
    second, status = go(db, tools(know))
    assert (status, second != first) == ("complete", True)
    states = db.execute("SELECT status, count(*) FROM actions GROUP BY 1 ORDER BY 1").fetchall()
    assert [tuple(s) for s in states] == [("pending", 4), ("void", 4)]
    assert [p[4] for p in made(db)["pulses"]] == ["replaced", "waiting"]
    assert "Revised" not in body(db, second)  # the first was never published


async def _write(db, know, kind):
    lookup = {i: f.fact_hash for i, f in know.facts.items()}.get
    row = db.execute("SELECT * FROM actions WHERE type = ? AND status = 'pending'",
                     (kind,)).fetchone()  # fmt: skip
    status = actions.approve(
        db, row["action_id"], row["payload_hash"], approver="t", mode="dry_run", facts=lookup,
        env=ENV,
    )  # fmt: skip
    writer = FakeWriter()
    if status == "approved":
        status = await executor.execute(db, row["action_id"], writer, lookup, ENV)
    return status, writer


def approve(db, know, kind):
    return asyncio.run(_write(db, know, kind))


def test_WKL_12_a_second_entry_for_a_published_week_is_titled_revised(tmp_path, know):
    db = database(tmp_path)
    go(db, tools(know))
    status, writer = approve(db, know, "pulse_to_doc")
    assert (status, len(writer.written)) == ("done", 1)
    assert made(db)["pulses"][0][4] == "published"
    second, _ = go(db, tools(know))
    assert body(db, second).startswith("Revised: Groww Review Pulse: 2026-W50")
    assert [p[4] for p in made(db)["pulses"]] == ["published", "waiting"]


def test_the_explainer_items_pass_the_gate_and_an_unchanged_one_is_not_repeated(tmp_path, know):
    db = database(tmp_path)
    go(db, tools(know))
    assert approve(db, know, "explainer_to_doc")[0] == "done"  # its fact hashes are the corpus's
    assert approve(db, know, "activate_explainer")[0] == "done"
    assert made(db)["explainers"][0][4] == "active"
    second, _ = go(db, tools(know))
    assert "unchanged" in manifest(db, second)["done"]["explainer"]["error"]
    assert made(db)["explainers"][0][4] == "active"


def test_erasing_a_quoted_review_during_the_run_stops_the_pulse(tmp_path, know):
    db = database(tmp_path)
    run_id = run.start(db, W50, "dry_run", TODAY)
    run.advance(db, run_id, tools(know), lambda stage: stage != "actions")
    quoted = db.execute("SELECT ref_id FROM evidence WHERE section = 'quote:1'").fetchone()[0]
    erase(db, "review", quoted, kind="name", approver="t")
    assert run.advance(db, run_id, tools(know)) == "failed"
    assert made(db)["actions"] == []


# --- weeks (P5.11) --------------------------------------------------------------------------------


def test_P5_11_the_year_boundary(tmp_path, know):
    """2026 has a week 53: 28 Dec to 3 Jan. 2027-W01 is 4 to 10 Jan."""
    db = database(tmp_path, monday=date(2027, 1, 4))
    w53, _ = go(db, tools(know), "2026-W53")
    w01, _ = go(db, tools(know), "2027-W01")
    assert "2026-W53 (28 Dec 2026 – 3 Jan 2027)" in body(db, w53)
    assert "2027-W01 (4–10 Jan 2027)" in body(db, w01)
    assert "(14 Dec 2026 – 10 Jan 2027)" in body(db, w01)  # four weeks, across the year
    ranking = run._unpack(manifest(db, w01)["done"]["rank"]["ranking"])
    top = ranking.top[0]
    assert (top.prev_count, top.change) == (MIX["app_trading_reliability"], "=")  # from W53
    assert iso_week(datetime(2027, 1, 3, 18, 29, tzinfo=UTC)) == "2026-W53"
    assert iso_week(datetime(2027, 1, 3, 18, 30, tzinfo=UTC)) == "2027-W01"  # midnight in India


@pytest.mark.parametrize("week", ["2027-W03", "2027-W60", "last week", "2026-W54"])
def test_a_week_that_is_not_complete_or_real_is_refused(tmp_path, week):
    with pytest.raises(run.ComposeError):
        run.start(database(tmp_path), week, "dry_run", TODAY)


def test_a_week_with_few_reviews_widens_and_says_so(tmp_path, know):
    few = {"app_trading_reliability": 4, "ease_of_use": 3, "customer_support": 3}
    db = database(tmp_path, mix=few, confused=0)
    run_id, status = go(db, tools(know))
    assert status == "complete", manifest(db, run_id)
    assert "themes use 2 weeks (30 Nov – 13 Dec 2026): 20 detailed reviews" in body(db, run_id)


# --- questions in the pulse -----------------------------------------------------------------------


def ask(db, text, n, origin, day=date(2026, 12, 9)):
    for _ in range(n):
        at = datetime(day.year, day.month, day.day, 9, tzinfo=UTC)
        q = add_question(db, guard.redact(text), origin=origin, received_at=at)
        db.execute("UPDATE questions SET question_key = 'fee.dp_charge.delivery', key_is_strong = 1"
                   " WHERE question_id = ?", (q,))  # fmt: skip


def test_CN_1_questions_asked_five_times_appear_with_samples_marked(tmp_path, know):
    db = database(tmp_path)
    ask(db, "What is the DP charge on delivery?", 4, "form")
    ask(db, "DP charge on a delivery sale, please?", 2, "sample")
    ask(db, "What is the DP charge on delivery?", 5, "form", day=date(2026, 12, 14))  # next week
    run_id, _ = go(db, tools(know))
    assert '"What is the DP charge on delivery?": asked 6 times (2 sample questions)' in body(
        db, run_id
    )
    assert db.execute("SELECT count(*) FROM evidence WHERE ref_type = 'question'"
                      ).fetchone()[0] == 6  # fmt: skip


def test_four_questions_are_not_repeated(tmp_path, know):
    db = database(tmp_path)
    ask(db, "What is the DP charge on delivery?", 4, "form")
    assert "None asked 5 times this week." in body(db, go(db, tools(know))[0])


# --- length and quotes ----------------------------------------------------------------------------


def longest_page(db, know):
    """Quotes of 25 words, summaries of 15, actions of 18 and two long questions."""
    run_id, _ = go(db, tools(know))
    ranking = run._unpack(manifest(db, run_id)["done"]["rank"]["ranking"])
    note = pulse.rules_note(
        db, ranking, pulse.candidates(db, ranking),
        {s.theme_id: [] for s in ranking.top}, know.config, TODAY,
    )  # fmt: skip
    words = " ".join(f"word{'x' * i}" for i in range(25)) + "."
    quotes = [replace(q, text=words, start=0, end=len(words)) for q in note.quotes]
    note = replace(
        note, quotes=quotes,
        summaries={k: " ".join(["word"] * 15) for k in note.summaries},
        actions=[replace(a, title="do this now please", rationale=" ".join(["why"] * 14))
                 for a in note.actions],
    )  # fmt: skip
    question = " ".join(["question"] * 15)
    asked = tuple(pulse.Asked(f"k{i}", question, 7, 7) for i in range(3))
    line = ("Withdrawals that have not arrived: 12 reviews (16 Nov – 13 Dec 2026). No explainer"
            " yet: it needs two official pages. Charges when you sell shares: 11 reviews, brokerage"
            " named most.")  # fmt: skip
    return pulse.Page(note, line, asked, revised=True), words


def test_P5_6_the_longest_pulse_fits_and_keeps_its_quotes_whole(tmp_path, know):
    page, words = longest_page(database(tmp_path), know)
    assert pulse.words(page.text()) > 250
    short = pulse.fit(page)
    text = short.text()
    assert pulse.words(f"{text}\nRef: SD-ABC123") <= 250
    assert text.count(words) == 3
    assert "2 more in the app" in text
    assert short.drop_summaries == 3  # summaries went first


def test_summaries_are_shortened_before_anything_else(tmp_path, know):
    page, _ = longest_page(database(tmp_path), know)
    page = replace(page, asked=page.asked[:1])
    short = pulse.fit(page)
    assert short.drop_summaries and not short.one_question and not short.short_actions


def test_SC_3_a_review_that_mentions_returns_is_never_quoted(tmp_path, know):
    db = database(tmp_path)
    for theme in ("app_trading_reliability", "ease_of_use", "customer_support"):
        for n in range(6):
            put(db, f"My portfolio made 24% returns in this app, order {n}, charts are fine.",
                date(2026, 12, 8), theme=theme, rating=5)  # fmt: skip
    run_id, status = go(db, tools(know))
    assert status == "complete"
    assert "returns" not in body(db, run_id)


def test_the_last_check_catches_a_bad_quote():
    quote = "I made 24% returns with this app in one month"
    text = f"“{quote}”"
    assert "a quote gives advice or mentions returns" in pulse.problems(text, [(quote, quote)] * 3)
    assert "a quote is not word for word in its review" in pulse.problems(
        "“The app is slow”", [("The app is slow", "The app was slow")] * 3
    )
    assert pulse.problems("word " * 260, [])[0] == "260 words"


def test_the_rule_wording_always_fits_pulses_limits(know):
    import itertools
    import re

    for theme, points in pulse._points(know.config / "theme_points.yaml").items():
        for a, b in itertools.permutations(points, 2):
            text = f"Reviewers mostly mention {a['point']}, then {b['point']}."
            assert pulse.words(text) <= 15, (theme, text)
        for p in points:
            assert pulse.words(f"{p['action']} {p['why']}") <= 18
            assert not re.search(r"\d", p["point"] + p["action"] + p["why"])


# --- explainers.yaml ------------------------------------------------------------------------------


def broken(know, tmp_path, old, new):
    text = (know.config / "explainers.yaml").read_text("utf-8")
    assert text.count(old) >= 1
    (tmp_path / "explainers.yaml").write_text(text.replace(old, new, 1), "utf-8")
    return explainer.load(tmp_path, know.facts, {"fees": know.fees, "kyc": know.kyc})


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("keys: [fee.dp_charge.delivery]", "keys: [fee.dp_charge.delivery, fee.stt.delivery]",
         "fee.stt.delivery is not answered"),
        ("keys: [fee.dp_charge.delivery]", "keys: [fee.dp_charge.intraday]", "GAP-01"),
        ("keys: [fee.dp_charge.delivery]", "keys: [fee.dp_charge]", "GAP-01"),
        ("cite: help_stocks", "cite: pricing", "doesn't state every figure"),
        ("fact: law:stt_delivery", "fact: law:made_up", "unknown fact"),
        ("tags: [fno]", "tags: [fno, brokerage]", "already belongs"),
    ],
)  # fmt: skip
def test_GAP_01_a_mistake_in_explainers_yaml_stops_the_app(know, tmp_path, old, new, problem):
    with pytest.raises(explainer.CorpusError, match=problem):
        broken(know, tmp_path, old, new)


def test_EXP_01_one_official_page_gives_no_explainer_and_names_it(know):
    t = tools(know)
    with pytest.raises(explainer.NoExplainer, match="only one official page .*pricing for stocks"):
        explainer.build(t.topics["mtf"], know.facts, t.corpora, TODAY)


def test_old_facts_stop_an_explainer(know):
    t = tools(know)
    built = explainer.build(t.topics["sell_charges"], know.facts, t.corpora, TODAY)
    later = built.last_checked + timedelta(days=31)
    assert explainer.check(built, built.last_checked + timedelta(days=30)) == []
    assert any("over 30 days" in p for p in explainer.check(built, later))


def test_every_bullet_is_a_stored_fact_word_for_word(know):
    t = tools(know)
    stored = {f.text for f in know.facts.values()}
    for topic in t.topics.values():
        try:
            built = explainer.build(topic, know.facts, t.corpora, TODAY)
        except explainer.NoExplainer:
            continue
        assert {f.text for f in built.bullets} <= stored
        assert len(built.pages) == 2 and len(built.bullets) <= 6
