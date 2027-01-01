"""Phase 4 through the web app: sign-in, approving exactly what was shown, and the demo."""

import time

import pytest
from starlette.testclient import TestClient

from supportdesk import config
from supportdesk.gate import auth, executor
from supportdesk.publish import config as publish_config
from supportdesk.web.app import create_app

PASSCODE = "a long test passcode"
HASH = auth.make_hash(PASSCODE)


def app_for(tmp_path, monkeypatch, **env):
    monkeypatch.setenv("BOLOSIP_RETRIEVER", "bm25")
    monkeypatch.setenv("RUNNING_DOC_ID", "doc-scratch-123")
    monkeypatch.setenv("WEEKLY_RECIPIENT", "team@example.com")
    settings = config.load(
        {"DATA_DIR": str(tmp_path), "LLM_MODE": "off", "APPROVER_PASSCODE_HASH": HASH, **env}
    )
    return TestClient(create_app(settings, load_model=lambda cache: object()))


@pytest.fixture
def client(tmp_path, monkeypatch):
    with app_for(tmp_path, monkeypatch) as made:
        assert made.post("/api/session", json={"passcode": PASSCODE}).status_code == 200
        yield made


def test_AG_8_nothing_can_be_read_or_approved_without_signing_in(tmp_path, monkeypatch):
    with app_for(tmp_path, monkeypatch) as client:
        assert client.get("/api/actions").status_code == 401
        assert client.post("/api/actions/A-1/approve", json={"hash": "x"}).status_code == 401
        assert client.post("/api/questions", json={"text": "What is KYC?"}).status_code == 401
        assert client.get("/api/questions").status_code == 401
        assert client.get("/api/health").status_code == 200  # the health page stays open


def test_GAP_26_wrong_passcodes_lock_the_address(tmp_path, monkeypatch):
    with app_for(tmp_path, monkeypatch) as client:
        for _ in range(5):
            assert client.post("/api/session", json={"passcode": "wrong"}).status_code == 401
        assert client.post("/api/session", json={"passcode": PASSCODE}).status_code == 429


def test_requests_from_another_site_are_refused(client):
    other = {"origin": "https://evil.example"}
    assert client.post("/api/samples/pulse", headers=other).status_code == 403
    assert (
        client.post("/api/session", json={"passcode": PASSCODE}, headers=other).status_code == 403
    )


def test_without_a_passcode_nobody_can_sign_in(tmp_path, monkeypatch):
    with app_for(tmp_path, monkeypatch, APPROVER_PASSCODE_HASH="") as client:
        assert client.post("/api/session", json={"passcode": ""}).status_code == 503


def test_signing_out_ends_the_session(client):
    client.delete("/api/session")
    assert client.get("/api/actions").status_code == 401


def test_to_show_approve_a_doc_entry_in_dry_run_and_the_email_stays_pending(client):
    doc, mail = client.post("/api/samples/pulse").json()["action_ids"]
    shown = client.get(f"/api/actions/{doc}").json()
    assert shown["leaves_the_app"] and shown["tool"] == "docs.append"
    assert shown["payload"]["text"].split("\n")[-1].startswith("Ref: SD-")
    assert (
        client.post(f"/api/actions/{doc}/approve", json={"hash": "not what was shown"}).status_code
        == 409
    )
    doc, mail = client.post("/api/samples/pulse").json()["action_ids"]  # the refused one is void
    shown = client.get(f"/api/actions/{doc}").json()
    result = client.post(f"/api/actions/{doc}/approve", json={"hash": shown["hash"]})
    assert result.json() == {"action_id": doc, "status": "done"}
    audit = client.get(f"/api/actions/{doc}").json()
    assert audit["execution"]["state"] == "done" and audit["execution"]["external_ref"].startswith(
        "fake-"
    )
    assert client.get(f"/api/actions/{mail}").json()["status"] == "pending"
    written = client.app.state.writer.written
    assert len(written) == 1 and written[0][1]["content"] == shown["payload"]["text"]
    assert (
        client.post(f"/api/actions/{doc}/approve", json={"hash": shown["hash"]}).status_code == 409
    )


def settle(client):
    for _ in range(300):
        rows = client.get("/api/questions").json()["questions"]
        if rows and all(r["status"] not in ("received", "processing") for r in rows):
            return
        time.sleep(0.1)
    raise AssertionError("the queue didn't empty")


def test_approving_a_draft_marks_that_version_ready_and_nothing_leaves(client):
    qid = client.post(
        "/api/questions", json={"text": "What is the exit load of HDFC Mid Cap Fund?"}
    ).json()["question_id"]
    settle(client)
    draft = client.get(f"/api/questions/{qid}").json()["draft"]
    assert (
        client.post(f"/api/drafts/{draft['draft_id']}/approve", json={"version": 2}).status_code
        == 409
    )
    done = client.post(f"/api/drafts/{draft['draft_id']}/approve", json={"version": 1})
    assert done.json()["status"] == "done"
    detail = client.get(f"/api/questions/{qid}").json()
    assert detail["question"]["status"] == "ready" and detail["draft"]["status"] == "ready"
    assert (
        client.post(f"/api/drafts/{draft['draft_id']}/approve", json={"version": 1}).status_code
        == 409
    )
    assert client.app.state.writer.calls == 0


def test_GAP_18_erasing_a_question_from_the_app(client):
    qid = client.post("/api/questions", json={"text": "What is KYC?"}).json()["question_id"]
    settle(client)
    erased = client.post("/api/erasures", json={"subject_type": "question", "subject_id": qid})
    assert erased.status_code == 200
    assert client.get(f"/api/questions/{qid}").json()["question"]["text"] == "[erased]"


def test_AG_7_the_app_refuses_to_start_with_a_send_tool_mapped(tmp_path, monkeypatch):
    bad = tmp_path / "mcp.toml"
    bad.write_text(
        '[servers.gws]\ntransport = "http"\nurl = "https://example.com/mcp"\n'
        '[publish_tools."gmail.create_draft"]\nserver = "gws"\ntool = "send_gmail_message"\n'
    )
    real = executor.writer_for
    monkeypatch.setattr(executor, "writer_for", lambda mode, path: real(mode, bad))
    with pytest.raises(publish_config.PublishConfigError), app_for(tmp_path / "data", monkeypatch):
        pass
