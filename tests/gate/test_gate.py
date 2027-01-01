"""Phase 4: the approval gate. Each test compares the database before and after."""

import asyncio
import json
import threading

import pytest
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from supportdesk.gate import actions, auth, executor
from supportdesk.publish import config as publish_config
from supportdesk.publish import mcp as publish_mcp
from supportdesk.publish.fake import FakeWriter
from supportdesk.store.db import connect, open_database

ENV = {"RUNNING_DOC_ID": "doc-scratch-123", "WEEKLY_RECIPIENT": "team@example.com"}
FACTS = {"groww:dp_charge_delivery": "hash-1"}
TEXT = "Pulse for 2027-W01\nTop theme: Charges and fees."


@pytest.fixture
def db(tmp_path):
    connection = open_database(tmp_path)
    yield connection
    connection.close()


def facts(table=FACTS):
    return lambda fact_id: table.get(fact_id)


def snapshot(db) -> dict:
    names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {n: sorted(map(tuple, db.execute(f"SELECT * FROM {n}"))) for n in names if n != "meta"}


def changed(before, after) -> set[str]:
    return {t for t in before if before[t] != after[t]}


def make_pair(db, mode="dry_run"):
    body = {"title": "Pulse", "text": TEXT}
    doc = actions.create(
        db,
        "pulse_to_doc",
        "pulse-1",
        1,
        body,
        mode=mode,
        destination_key="running_doc",
        facts=FACTS,
        env=ENV,
    )
    mail = actions.create(
        db,
        "email_draft",
        "pulse-1",
        1,
        body,
        mode=mode,
        destination_key="weekly_recipient",
        env=ENV,
    )
    return doc, mail


def hash_of(db, action_id):
    return db.execute(
        "SELECT payload_hash FROM actions WHERE action_id = ?", (action_id,)
    ).fetchone()[0]


def status(db, action_id):
    return db.execute("SELECT status FROM actions WHERE action_id = ?", (action_id,)).fetchone()[0]


def approve_and_run(db, action_id, writer, *, table=FACTS, env=ENV, mode="dry_run"):
    state = actions.approve(
        db,
        action_id,
        hash_of(db, action_id),
        approver="approver",
        mode=mode,
        facts=facts(table),
        env=env,
    )
    if state == "approved":
        state = asyncio.run(executor.execute(db, action_id, writer, facts(table), env))
    return state


# --- the nine tests of phase 4 --------------------------------------------------------------------


def test_AG_1_approving_the_doc_entry_appends_once_and_leaves_the_email_pending(db):
    doc, mail = make_pair(db)
    writer, before = FakeWriter(), snapshot(db)
    assert approve_and_run(db, doc, writer) == "done"
    after = snapshot(db)
    assert changed(before, after) == {"actions", "approvals", "executions"}
    assert len(writer.written) == 1
    operation, arguments = writer.written[0]
    assert operation == "docs.append" and arguments["document_id"] == "doc-scratch-123"
    assert arguments["content"].startswith(TEXT) and arguments["content"].split("\n")[
        -1
    ].startswith("Ref: SD-")
    assert status(db, mail) == "pending"
    assert [r for r in after["actions"] if r[0] == mail] == [
        r for r in before["actions"] if r[0] == mail
    ]


def test_AG_4_approving_twice_at_the_same_moment_appends_once(tmp_path, db):
    doc, _ = make_pair(db)
    shown = hash_of(db, doc)
    start, results = threading.Barrier(2), []

    def click():
        own = connect(tmp_path / "supportdesk.db")
        start.wait()
        try:
            results.append(
                actions.approve(
                    own, doc, shown, approver="approver", mode="dry_run", facts=facts(), env=ENV
                )
            )
        except actions.Refused as refused:
            results.append(refused.reason)
        finally:
            own.close()

    threads = [threading.Thread(target=click) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["approved", "not_pending"]
    writer = FakeWriter()
    assert asyncio.run(executor.execute(db, doc, writer, facts(), ENV)) == "done"
    assert (
        asyncio.run(executor.execute(db, doc, writer, facts(), ENV)) == "done"
    )  # a repeat does nothing
    assert len(writer.written) == 1
    assert db.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == 1


def test_AG_3_a_changed_content_after_viewing_voids_the_approval(db):
    doc, _ = make_pair(db)
    shown = hash_of(db, doc)
    payload = json.loads(
        db.execute("SELECT payload FROM actions WHERE action_id = ?", (doc,)).fetchone()[0]
    )
    payload["text"] += " Extra."
    db.execute("UPDATE actions SET payload = ? WHERE action_id = ?", (json.dumps(payload), doc))
    before = snapshot(db)
    with pytest.raises(actions.Refused, match="changed"):
        actions.approve(db, doc, shown, approver="approver", mode="dry_run", facts=facts(), env=ENV)
    assert changed(before, snapshot(db)) == {"actions"} and status(db, doc) == "void"
    assert db.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == 0


def test_AG_3_a_changed_destination_voids_the_approval(db):
    doc, _ = make_pair(db)
    writer = FakeWriter()
    with pytest.raises(actions.Refused, match="changed"):
        approve_and_run(db, doc, writer, env={**ENV, "RUNNING_DOC_ID": "another-doc"})
    assert status(db, doc) == "void" and writer.calls == 0


def test_AG_5_written_then_timed_out_is_unknown_and_never_called_again(db):
    doc, _ = make_pair(db)
    writer = FakeWriter(mode="write_then_timeout")
    assert approve_and_run(db, doc, writer) == "unknown"
    asyncio.run(executor.recover(db, writer, facts(), ENV))
    assert writer.calls == 1 and len(writer.written) == 1
    before = snapshot(db)
    assert (
        actions.resolve_unknown(db, doc, present=True) == "done"
    )  # the approver found the Ref line
    assert changed(before, snapshot(db)) == {"actions", "executions"}
    with pytest.raises(actions.Refused):
        actions.resolve_unknown(db, doc, present=False)


def test_a_refusal_is_failed_and_a_plain_timeout_is_unknown(db):
    doc, mail = make_pair(db)
    assert approve_and_run(db, doc, FakeWriter(mode="refuse")) == "failed"
    assert approve_and_run(db, mail, FakeWriter(mode="timeout")) == "unknown"


def test_AG_5_stopping_before_the_call_continues_and_during_it_is_unknown(db):
    doc, mail = make_pair(db)
    for action_id in (doc, mail):
        actions.approve(
            db,
            action_id,
            hash_of(db, action_id),
            approver="approver",
            mode="dry_run",
            facts=facts(),
            env=ENV,
        )
    assert executor._start(db, mail, facts(), ENV) is not None  # the app stops during this call
    writer, before = FakeWriter(), snapshot(db)
    asyncio.run(executor.recover(db, writer, facts(), ENV))
    assert changed(before, snapshot(db)) == {"actions", "executions"}
    assert status(db, doc) == "done" and status(db, mail) == "unknown"
    assert [op for op, _ in writer.written] == ["docs.append"]  # the email was not sent again


def test_GAP_25_an_approval_left_for_over_an_hour_needs_a_new_one(db, monkeypatch):
    doc, _ = make_pair(db)
    actions.approve(
        db, doc, hash_of(db, doc), approver="approver", mode="dry_run", facts=facts(), env=ENV
    )
    monkeypatch.setattr(actions, "age_seconds", lambda stamp, at=None: 3601)
    writer = FakeWriter()
    asyncio.run(executor.recover(db, writer, facts(), ENV))
    assert status(db, doc) == "void" and writer.calls == 0


def test_GAP_06_a_cited_fee_that_changed_voids_the_approval_though_the_text_is_the_same(db):
    doc, _ = make_pair(db)
    writer, before = FakeWriter(), snapshot(db)
    with pytest.raises(actions.Refused, match="fact_changed"):
        approve_and_run(db, doc, writer, table={"groww:dp_charge_delivery": "hash-2"})
    assert changed(before, snapshot(db)) == {"actions"} and status(db, doc) == "void"
    assert writer.calls == 0


def test_GAP_07_an_item_made_in_dry_run_cannot_be_approved_live(db):
    doc, _ = make_pair(db)
    before = snapshot(db)
    with pytest.raises(actions.Refused, match="wrong_mode"):
        actions.approve(
            db, doc, hash_of(db, doc), approver="approver", mode="live", facts=facts(), env=ENV
        )
    assert changed(before, snapshot(db)) == set()


def test_AG_7_a_send_tool_is_refused_when_loaded(tmp_path):
    bad = tmp_path / "mcp.toml"
    bad.write_text(
        '[servers.gws]\ntransport = "http"\nurl = "https://example.com/mcp"\n'
        '[publish_tools."docs.append"]\nserver = "gws"\ntool = "append_to_google_doc"\n'
        '[publish_tools."gmail.create_draft"]\nserver = "gws"\ntool = "send_email"\n'
    )
    for mode in ("dry_run", "live"):
        with pytest.raises(publish_config.PublishConfigError, match="send tool"):
            executor.writer_for(mode, bad)


def test_live_mode_needs_both_writes_mapped(tmp_path):
    with pytest.raises(publish_config.PublishConfigError):
        executor.writer_for("live", tmp_path / "missing.toml")
    assert isinstance(executor.writer_for("dry_run", tmp_path / "missing.toml"), FakeWriter)


def test_a_newer_version_voids_the_older_pending_one(db):
    first, _ = make_pair(db)
    body = {"title": "Pulse", "text": TEXT + " Revised."}
    second = actions.create(
        db,
        "pulse_to_doc",
        "pulse-1",
        2,
        body,
        mode="dry_run",
        destination_key="running_doc",
        env=ENV,
    )
    assert (status(db, first), status(db, second)) == ("void", "pending")


def test_rejecting_one_action_touches_nothing_else(db):
    doc, mail = make_pair(db)
    before = snapshot(db)
    actions.reject(db, doc, approver="approver")
    assert changed(before, snapshot(db)) == {"actions", "approvals"}
    assert status(db, mail) == "pending"


# --- the real writer, against an in-memory MCP server -------------------------------------------


def server_with(behaviour: str):
    server, calls = MCPServer("docs-stub"), []

    @server.tool()
    async def append_to_google_doc(document_id: str, content: str) -> dict:
        calls.append(document_id)
        if behaviour == "refuse":
            raise ToolError("403 forbidden: no permission")
        if behaviour == "slow":
            await asyncio.sleep(1)
        if behaviour == "unknown":
            raise ToolError("OUTCOME_UNKNOWN: the request may have been applied")
        return {"documentId": document_id}

    @server.tool()
    def create_gmail_draft(to: str, subject: str, body: str) -> dict:
        return {"draftId": "draft-1"}

    return server, calls


CONFIG = publish_config.PublishConfig.model_validate({
    "servers": {"gws": {"transport": "http", "url": "https://example.com/mcp"}},
    "tools": {"docs.append": {"server": "gws", "tool": "append_to_google_doc"},
              "gmail.create_draft": {"server": "gws", "tool": "create_gmail_draft"}},
})  # fmt: skip


@pytest.mark.parametrize(
    ("behaviour", "state"),
    [("ok", "done"), ("refuse", "failed"), ("unknown", "unknown"), ("slow", "unknown")],
)
def test_AG_5_the_real_writer_calls_the_tool_exactly_once(behaviour, state, monkeypatch):
    monkeypatch.setattr(publish_mcp, "WRITE_SECONDS", 0.2)
    server, calls = server_with(behaviour)
    writer = publish_mcp.McpWriter(CONFIG, targets={"gws": server})
    outcome = asyncio.run(writer.write("docs.append", {"document_id": "doc-1", "content": "x"}))
    assert outcome.state == state and calls == ["doc-1"]
    if state == "done":
        assert outcome.external_ref == "doc-1"


# --- sign-in ----------------------------------------------------------------------------------


def test_a_passcode_is_kept_only_as_a_hash():
    stored = auth.make_hash("a long test passcode")
    assert "a long test passcode" not in stored
    assert auth.matches("a long test passcode", stored) and not auth.matches("wrong", stored)


def test_GAP_26_five_wrong_tries_lock_the_address_for_15_minutes():
    clock = [0.0]
    lockout = auth.Lockout(clock=lambda: clock[0])
    for _ in range(5):
        lockout.failed("1.2.3.4")
    assert lockout.locked("1.2.3.4") and not lockout.locked("5.6.7.8")
    clock[0] = 15 * 60 + 1
    assert not lockout.locked("1.2.3.4")


def test_sessions_expire_and_end(db):
    token = auth.start_session(db)
    assert auth.valid(db, token) and not auth.valid(db, "guess") and not auth.valid(db, None)
    auth.end_session(db, token)
    assert not auth.valid(db, token)
