"""The database: rules, migrations (RUN-12), snapshots, erasure (GAP-18), rescans (PRV-18)."""

import sqlite3
from datetime import UTC, date, datetime

import pytest

from supportdesk import guard
from supportdesk.store import db as database
from supportdesk.store.erase import ERASED, erase, rescan
from supportdesk.store.snapshot import ANY, diff, snapshot
from supportdesk.store.write import add_question, add_review, iso_week

T = "2026-12-20T10:00:00.000+00:00"
SECRET = "Zqx account mystery phrase"


@pytest.fixture
def db(tmp_path):
    connection = database.open_database(tmp_path)
    yield connection
    connection.close()


def action(
    db, action_id="A-1", subject="P-1", status="pending", payload="text", kind="pulse_to_doc"
):
    db.execute(
        "INSERT INTO actions VALUES (?, ?, ?, 1, 'dry_run', 'running_doc', ?, 'hash', ?, ?)",
        (action_id, kind, subject, payload, status, T),
    )


def review(db, key="R-1", text="Charges are unclear"):
    return add_review(
        db, guard.redact(text), review_key=key, match_key=f"m-{key}", route="csv",
        rating=2, review_date=date(2026, 12, 15),
    )  # fmt: skip


def pulse(db, body):
    db.execute(
        "INSERT INTO runs (run_id, iso_week, mode, window_from, window_to, stage, status,"
        " created_at) VALUES ('RUN', '2026-W51', 'dry_run', ?, ?, 'done', 'complete', ?)",
        (T, T, T),
    )
    db.execute(
        "INSERT INTO pulses VALUES ('P-1', 'RUN', '2026-W51', 1, ?, 5, 'waiting', ?)", (body, T)
    )


# --- rules held by the database itself ------------------------------------------------------------


def test_every_table_in_the_architecture_exists(db):
    expected = """reviews themes assignments review_fee_tags runs pulses evidence explainers
        explainer_facts explainer_keys questions imports agent_runs drafts draft_versions
        routing_notes actions action_facts approvals executions token_ledger erasures sessions
        meta""".split()
    assert sorted(snapshot(db)) == sorted(expected)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_AG_4_an_action_can_be_carried_out_once(db):
    action(db)
    insert = "INSERT INTO executions (action_id, state) VALUES ('A-1', 'approved')"
    db.execute(insert)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(insert)


def test_GAP_21_one_pending_action_per_subject(db):
    action(db, "A-1")
    with pytest.raises(sqlite3.IntegrityError):
        action(db, "A-2")
    db.execute("UPDATE actions SET status = 'void' WHERE action_id = 'A-1'")
    action(db, "A-2")
    action(db, "A-3", kind="email_draft")


def test_one_active_explainer_per_topic(db):
    def add(version, status):
        db.execute(
            "INSERT INTO explainers VALUES (?, NULL, 'dp', ?, 't', '[]', 's', ?, ?)",
            (f"E-{version}", version, status, T),
        )

    add(1, "active")
    add(2, "waiting")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE explainers SET status = 'active' WHERE version = 2")


def test_AG_6_history_cannot_be_rewritten(db):
    action(db)
    db.execute("INSERT INTO approvals VALUES (1, 'A-1', 'approved', 'hash', 'owner', ?)", (T,))
    db.execute("INSERT INTO executions (action_id, state) VALUES ('A-1', 'done')")
    for change in (
        "UPDATE approvals SET decision = 'rejected'",
        "DELETE FROM approvals",
        "UPDATE executions SET state = 'failed'",
        "DELETE FROM executions",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(change)


def test_SC_1_plain_strings_are_refused(db):
    with pytest.raises(TypeError, match="SafeText, not str"):
        add_question(db, "my PAN is ABCDE1234F", origin="form")
    with pytest.raises(TypeError):
        add_review(
            db, "text", review_key="R", match_key="m", route="csv", rating=1,
            review_date=date(2026, 12, 1),
        )  # fmt: skip
    assert diff(snapshot(db), snapshot(db)) == {}


def test_GAP_09_a_double_click_stores_one_question(db):
    ids = {add_question(db, guard.redact("hi"), origin="form", submission_id="s1") for _ in "ab"}
    assert len(ids) == 1
    assert db.execute("SELECT count(*) FROM questions").fetchone()[0] == 1


def test_weeks_follow_india_and_the_year_boundary():
    assert iso_week(datetime(2026, 12, 20, 18, 29, tzinfo=UTC)) == "2026-W51"  # Sunday 23:59
    assert iso_week(datetime(2026, 12, 20, 18, 31, tzinfo=UTC)) == "2026-W52"  # Monday 00:01
    assert iso_week(datetime(2027, 1, 3, 12, tzinfo=UTC)) == "2026-W53"
    assert iso_week(datetime(2027, 1, 4, 12, tzinfo=UTC)) == "2027-W01"


# --- migrations -----------------------------------------------------------------------------------


def test_RUN_12_a_failed_change_is_undone_and_the_backup_kept(tmp_path):
    db = database.open_database(tmp_path)
    add_question(db, guard.redact("keep me"), origin="sample")
    before = snapshot(db)
    scripts = {1: "", 2: "CREATE TABLE extra (id TEXT); INSERT INTO nowhere VALUES (1);"}
    with pytest.raises(database.DatabaseError, match="change 2 failed and was undone"):
        database.migrate(db, tmp_path / "backups", scripts)
    assert diff(before, snapshot(db)) == {}
    assert db.execute("PRAGMA user_version").fetchone()[0] == 1
    db.close()
    (backup,) = (tmp_path / "backups").iterdir()
    copy = sqlite3.connect(backup)
    assert copy.execute("SELECT text FROM questions").fetchone()[0] == "keep me"
    copy.close()


def test_a_newer_database_is_refused(tmp_path):
    db = database.open_database(tmp_path)
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(database.DatabaseError, match="version 99"):
        database.open_database(tmp_path)


# --- snapshots ------------------------------------------------------------------------------------


def test_the_comparison_sees_every_kind_of_change(db):
    kept = add_question(db, guard.redact("one"), origin="sample")
    gone = add_question(db, guard.redact("two"), origin="sample")
    before = snapshot(db)
    db.execute("UPDATE questions SET attempts = 1 WHERE question_id = ?", (kept,))
    db.execute("DELETE FROM questions WHERE question_id = ?", (gone,))
    action(db)
    changed = diff(before, snapshot(db))
    assert changed == {"questions": {kept: "updated", gone: "removed"}, "actions": {ANY: "added"}}
    assert changed != {"questions": {kept: "updated", gone: "removed"}}
    assert changed != {"questions": {kept: "updated"}, "actions": {ANY: "added"}}


def test_any_matches_exactly_one_row(db):
    before = snapshot(db)
    action(db, "A-1", "P-1")
    assert diff(before, snapshot(db)) == {"actions": {ANY: "added"}}
    action(db, "A-2", "P-2")
    assert diff(before, snapshot(db)) != {"actions": {ANY: "added"}}


# --- erasure --------------------------------------------------------------------------------------


def on_disk(folder):
    return b"".join(p.read_bytes() for p in folder.glob(f"{database.FILE}*"))


def test_GAP_18_erasing_a_review_removes_every_copy(db, tmp_path):
    review(db, text=SECRET)
    pulse(db, f"A user said: {SECRET[:12]}")
    db.execute("INSERT INTO evidence VALUES ('pulse', 'P-1', 'quote.1', 'review', 'R-1')")
    action(db, "A-1", "P-1", payload=f"entry {SECRET[:12]}")
    action(db, "A-2", "OTHER", payload=f"copy of {SECRET}")
    action(db, "A-3", "UNRELATED", payload="stays")
    assert SECRET.encode() in on_disk(tmp_path)
    before = snapshot(db)

    result = erase(db, "review", "R-1", kind="name", approver="owner")

    assert diff(before, snapshot(db)) == {
        "reviews": {"R-1": "updated"},
        "pulses": {"P-1": "updated"},
        "actions": {"A-1": "updated", "A-2": "updated"},
        "erasures": {ANY: "added"},
    }
    assert sorted(result.voided) == ["A-1", "A-2"]
    assert result.log_cleared
    assert SECRET[:12].encode() not in on_disk(tmp_path)
    assert db.execute("SELECT status FROM pulses").fetchone()[0] == "void"


def test_GAP_18_an_erased_review_does_not_come_back(db):
    review(db, text=SECRET)
    erase(db, "review", "R-1", kind="name", approver="owner")
    db.execute("DELETE FROM reviews")
    assert review(db, text=SECRET) is False


def test_GAP_18_a_write_already_in_google_is_reported(db):
    question = add_question(db, guard.redact(SECRET), origin="form")
    action(db, "A-1", "P-9", status="done", payload=f"asked: {SECRET}")
    result = erase(db, "question", question, kind="other", approver="owner")
    assert result.in_google == ["A-1"]
    assert db.execute("SELECT payload FROM actions").fetchone()[0] == f"asked: {ERASED}"


def test_GAP_18_erasing_a_draft_erases_all_its_versions(db):
    question = add_question(db, guard.redact("q"), origin="form")
    db.execute("INSERT INTO drafts VALUES ('D-1', ?, 'pending', 2)", (question,))
    for version in (1, 2):
        db.execute(
            "INSERT INTO draft_versions (draft_id, version, text, origin, created_at)"
            " VALUES ('D-1', ?, ?, 'human', ?)",
            (version, f"{SECRET} {version}", T),
        )
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE draft_versions SET text = 'rewritten'")
    erase(db, "draft", "D-1", kind="name", approver="owner")
    assert {r[0] for r in db.execute("SELECT text FROM draft_versions")} == {ERASED}


def test_erasing_something_unknown_changes_nothing(db):
    before = snapshot(db)
    with pytest.raises(LookupError):
        erase(db, "question", "Q-none", kind="name", approver="owner")
    assert diff(before, snapshot(db)) == {}


def test_PRV_18_stored_text_is_scanned_again_when_patterns_improve(db):
    question = add_question(db, guard.redact("hello"), origin="form")
    fine = add_question(db, guard.redact("What are DP charges?"), origin="form")
    db.execute(  # as if an older pattern set had let this through
        "UPDATE questions SET text = 'PAN ABCDE1234F' WHERE question_id = ?", (question,)
    )
    link = "https://groww.in/pricing"
    db.execute("INSERT INTO drafts VALUES ('D-1', ?, 'pending', 1)", (fine,))
    db.execute(
        "INSERT INTO draft_versions (draft_id, version, text, source_url, origin, created_at)"
        " VALUES ('D-1', 1, ?, ?, 'fact', ?)",
        (f"₹20 a sell order. Source: {link}", link, T),
    )
    before = snapshot(db)
    assert rescan(db) == 1
    assert diff(before, snapshot(db)) == {
        "questions": {question: "updated"},
        "meta": {"pii_version": "added"},
    }
    assert rescan(db) == 0
