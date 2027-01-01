from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from supportdesk import config, guard, logs
from supportdesk.corpus import fees
from supportdesk.gate import executor
from supportdesk.publish.fake import FakeWriter
from supportdesk.store import db, write
from supportdesk.web.app import create_app


def make(tmp_path: Path, model: object | None = object(), **env: str) -> TestClient:
    settings = config.load({"DATA_DIR": str(tmp_path), **env})
    return TestClient(create_app(settings, load_model=lambda cache: model))


def test_health_reports_storage_and_model(tmp_path):
    with make(tmp_path) as client:
        body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["embeddings"] is True
    assert body["mode"] == "dry_run"


def test_start_count_survives_a_restart(tmp_path):
    for expected in (1, 2):
        with make(tmp_path) as client:
            assert client.get("/api/health").json()["starts"] == expected


def test_health_fails_when_storage_is_unavailable(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    with make(blocked) as client:
        assert client.get("/api/health").status_code == 503


def test_app_refuses_to_start_without_the_model(tmp_path):
    with pytest.raises(RuntimeError), make(tmp_path, model=None, REQUIRE_MODEL="1"):
        pass


def test_home_page_shows_the_disclaimer(tmp_path):
    with make(tmp_path) as client:
        assert "No investment advice" in client.get("/").text


def test_trial_routes_are_off_by_default(tmp_path):
    with make(tmp_path) as client:
        assert client.get("/api/trial/address").status_code == 404
        assert client.get("/api/trial/reviews").status_code == 404


def test_address_trial_shows_only_the_callers_own_headers(tmp_path):
    with make(tmp_path, TRIALS="1") as client:
        sent = {"X-Forwarded-For": "203.0.113.9", "Authorization": "x"}
        body = client.get("/api/trial/address", headers=sent).json()
    assert body["headers"] == {"x-forwarded-for": ["203.0.113.9"]}


def test_unknown_publish_mode_is_refused():
    with pytest.raises(ValueError):
        config.load({"PUBLISH_MODE": "on"})


def test_the_app_starts_with_the_llm_off(tmp_path):
    with make(tmp_path, LLM_MODE="off") as client:
        body = client.get("/api/health").json()
    assert (body["status"], body["llm"], body["tokens_today"]) == ("ok", "llm_off", 0)


def test_RUN_12_the_app_does_not_start_after_a_failed_change(tmp_path, monkeypatch):
    with make(tmp_path):
        pass
    monkeypatch.setattr(db, "migrations", lambda: {1: "", 2: "NOT SQL"})
    with pytest.raises(db.DatabaseError), make(tmp_path):
        pass
    assert list((tmp_path / "backups").iterdir())


def test_SC_1_a_pan_reaches_neither_the_database_nor_the_log_nor_the_screen(tmp_path, caplog):
    with make(tmp_path, LLM_MODE="off") as client, caplog.at_level("DEBUG"):
        safe = guard.redact("My PAN is ABCDE1234F. Why was I charged a DP fee?")
        connection = db.connect(tmp_path / db.FILE)
        question = write.add_question(connection, safe, origin="form")
        shown = connection.execute("SELECT text FROM questions").fetchone()[0]
        logs.event("question", id=question, kinds=len(safe.kinds))
        page = client.get("/").text + client.get("/api/health").text
        connection.close()
    # Read after the app stops, so what the worker wrote is included and no file is locked.
    files = b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
    assert shown == "My PAN is [redacted]. Why was I charged a DP fee?"
    assert b"ABCDE1234F" not in files
    assert b"[redacted]" in files  # the search itself works
    assert "ABCDE1234F" not in caplog.text + page + shown


@pytest.mark.parametrize("unapproved", [None, "fees", "kyc"])
def test_D5_unapproved_facts_cannot_go_live(tmp_path, monkeypatch, unapproved):
    data = Path(__file__).parents[1] / "data"
    real = {name: fees.load(data, name) for name in ("fees", "kyc")}

    def load(folder, name="fees"):
        return replace(real[name], approved=name != unapproved)

    monkeypatch.setattr(fees, "load", load)
    monkeypatch.setattr(executor, "writer_for", lambda mode, path: FakeWriter())  # no mcp.toml here
    if unapproved is None:
        with make(tmp_path, PUBLISH_MODE="live") as client:
            facts = client.get("/api/health").json()["curated_facts"]
        assert facts["fees"]["count"] >= 30 and facts["kyc"]["count"] >= 15
    else:
        with pytest.raises(fees.CorpusError, match=f"data/{unapproved}.yaml is not approved"):
            make(tmp_path, PUBLISH_MODE="live").__enter__()


def test_rehearsal_mode_runs_with_unapproved_facts(tmp_path):
    with make(tmp_path) as client:
        facts = client.get("/api/health").json()["curated_facts"]
    assert facts["kyc"] == {"count": 15, "approved": False, "oldest": "2027-01-01"}
