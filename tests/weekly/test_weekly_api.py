"""The weekly loop through the web app."""

import time

import pytest
from starlette.testclient import TestClient

from supportdesk import config
from supportdesk.gate import auth
from supportdesk.store.db import open_database
from supportdesk.web.app import create_app
from tests.weekly.helpers import fill

PASSCODE = "a long test passcode"
HASH = auth.make_hash(PASSCODE)


def app_for(tmp_path, monkeypatch, stored=True):
    from datetime import date

    monkeypatch.setenv("BOLOSIP_RETRIEVER", "bm25")
    monkeypatch.setenv("RUNNING_DOC_ID", "doc-scratch-123")
    monkeypatch.setenv("WEEKLY_RECIPIENT", "team@example.com")
    if stored:
        db = open_database(tmp_path)
        fill(db, date(2026, 12, 7))
        db.close()
    settings = config.load(
        {"DATA_DIR": str(tmp_path), "LLM_MODE": "off", "APPROVER_PASSCODE_HASH": HASH,
         "PULSE_SALT": "a-test-salt-of-20-chars"}
    )  # fmt: skip
    return TestClient(create_app(settings, load_model=lambda cache: object()))


@pytest.fixture
def client(tmp_path, monkeypatch):
    with app_for(tmp_path, monkeypatch) as made:
        assert made.post("/api/session", json={"passcode": PASSCODE}).status_code == 200
        yield made


def finished(client, run_id):
    for _ in range(200):
        found = client.get(f"/api/runs/{run_id}").json()
        if found["status"] != "running":
            return found
        time.sleep(0.1)
    raise AssertionError("the run did not finish")


def test_a_run_started_in_the_app_ends_in_the_approval_queue(client):
    started = client.post("/api/runs/weekly", json={"week": "2026-W50"})
    assert started.status_code == 202
    found = finished(client, started.json()["run_id"])
    assert (found["status"], len(found["finished_stages"])) == ("complete", 9), found
    waiting = {a["action_id"] for a in client.get("/api/actions").json()["actions"]}
    assert set(found["action_ids"]) <= waiting and len(found["action_ids"]) == 4
    pulse = client.get("/api/pulses/2026-W50").json()
    assert pulse["word_count"] <= 250 and len(pulse["evidence"]["confusion:sell_charges"]) == 8
    assert client.get("/api/pulses").json()["pulses"][0]["status"] == "waiting"
    explainer = client.get("/api/explainers").json()["explainers"][0]
    assert explainer["status"] == "waiting" and len({b["source_url"] for b in
                                                    explainer["bullets"]}) == 2  # fmt: skip


@pytest.mark.parametrize("method,path", [
    ("post", "/api/runs/weekly"), ("get", "/api/runs"), ("get", "/api/runs/x"),
    ("post", "/api/reviews/import"), ("get", "/api/pulses"), ("get", "/api/pulses/preview"),
    ("get", "/api/pulses/2026-W50"), ("get", "/api/explainers"),
])  # fmt: skip
def test_everything_needs_a_sign_in(tmp_path, monkeypatch, method, path):
    with app_for(tmp_path, monkeypatch, stored=False) as client:
        assert getattr(client, method)(path).status_code == 401


@pytest.mark.parametrize("body", [b"{", b"[]", b'{"week": 50}', b'{"week": "2099-W01"}'])
def test_a_bad_week_is_refused(client, body):
    assert client.post("/api/runs/weekly", content=body).status_code == 400
    assert client.get("/api/runs").json() == {"runs": []}


def test_a_review_file_can_be_uploaded_once(client):
    data = b"review_id,rating,text,date\na,5,A new and clean review,2026-12-10\n"
    first = client.post("/api/reviews/import?name=r.csv", content=data)
    assert (first.status_code, first.json()["added"]) == (201, 1)
    again = client.post("/api/reviews/import?name=r.csv", content=data)
    assert again.status_code == 400 and "already imported" in again.json()["error"]


def test_the_preview_counts_this_weeks_questions(client):
    for _ in range(2):
        asked = client.post("/api/questions", json={"text": "What is the DP charge on delivery?"})
        assert asked.status_code in (200, 201, 202), asked.text
    for _ in range(100):
        found = client.get("/api/pulses/preview").json()
        if found["questions"]:
            break
        time.sleep(0.1)
    assert found["needed"] == 5
    assert sum(q["asked"] for q in found["questions"]) in (1, 2)


def test_missing_things_are_404(client):
    assert client.get("/api/runs/none").status_code == 404
    assert client.get("/api/pulses/2020-W01").status_code == 404


def test_an_interrupted_run_continues_at_the_next_start(tmp_path, monkeypatch):
    from datetime import date

    from supportdesk.weekly import run

    db = open_database(tmp_path)
    fill(db, date(2026, 12, 7))
    run_id = run.start(db, "2026-W50", "dry_run", date(2027, 1, 12))
    db.close()
    with app_for(tmp_path, monkeypatch, stored=False) as client:
        client.post("/api/session", json={"passcode": PASSCODE})
        assert finished(client, run_id)["status"] == "complete"
