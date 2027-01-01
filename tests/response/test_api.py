"""Phase 3 through the web app: the background worker, the routes and the 25 samples."""

import time
from pathlib import Path

import pytest
import yaml
from starlette.testclient import TestClient

from supportdesk import config
from supportdesk.gate import auth
from supportdesk.web.app import create_app

ROOT = Path(__file__).parents[2]
PASSCODE = "a long test passcode"
HASH = auth.make_hash(PASSCODE)
SAMPLES = yaml.safe_load((ROOT / "data" / "sample_questions.yaml").read_text("utf-8"))["questions"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLOSIP_RETRIEVER", "bm25")
    env = {"DATA_DIR": str(tmp_path), "LLM_MODE": "off", "APPROVER_PASSCODE_HASH": HASH}
    with TestClient(create_app(config.load(env), load_model=lambda cache: object())) as made:
        assert made.post("/api/session", json={"passcode": PASSCODE}).status_code == 200
        yield made


def settle(client, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        rows = client.get("/api/questions").json()["questions"]
        if rows and all(r["status"] not in ("received", "processing") for r in rows):
            return rows
        time.sleep(0.2)
    raise AssertionError("the queue didn't empty")


def test_P3_9_the_25_samples_finish_through_the_app_with_one_outcome_each(client):
    loaded = client.post("/api/samples")
    assert loaded.status_code == 202 and len(loaded.json()["question_ids"]) == 25
    settle(client)
    for row, qid in zip(SAMPLES, loaded.json()["question_ids"], strict=True):
        detail = client.get(f"/api/questions/{qid}").json()
        assert detail["question"]["outcome"] == row["outcome"], row["id"]
        assert detail["sample"] is True and detail["plan"]
        agents = detail["agents"]
        assert set(agents) == {"rag", "compliance", "voice"}
        assert max(a["started_at"] for a in agents.values()) <= min(
            a["ended_at"] for a in agents.values()
        )
        if row["outcome"] == "draft":
            assert detail["reply"].split("\n")[-1].startswith("Last updated from sources: ")
        if row["outcome"] == "refused":
            assert "https://" in detail["reply"] and detail["routing_note"]["team"] == "Compliance"
        if row["outcome"] == "not_covered":
            assert "We searched:" in detail["reply"]
    # loading them again adds nothing: each sample has its own submission id
    assert client.post("/api/samples").json()["question_ids"] == loaded.json()["question_ids"]


def test_the_routing_note_is_separate_from_the_reply_and_counts_the_week(client):
    ids = [
        client.post("/api/questions", json={"text": "HDFC Flexi Cap expense ratio"}).json()[
            "question_id"
        ]
        for _ in range(3)
    ]
    settle(client)
    details = [client.get(f"/api/questions/{qid}").json() for qid in ids]
    assert max(d["routing_note"]["asked_this_week"] for d in details) == 3
    for d in details:
        assert d["routing_note"]["team"] not in d["reply"]


def test_a_question_is_stored_redacted(client):
    qid = client.post("/api/questions", json={"text": "My PAN is ABCDE1234F, what is KYC?"}).json()[
        "question_id"
    ]
    settle(client)
    detail = client.get(f"/api/questions/{qid}").json()
    assert "ABCDE1234F" not in detail["question"]["text"]
    assert (
        "Flagged: personal data was removed from the question." in detail["routing_note"]["flags"]
    )


def test_a_double_click_makes_one_question(client):
    first = client.post("/api/questions", json={"text": "What is KYC?", "submission_id": "abc"})
    again = client.post("/api/questions", json={"text": "What is KYC?", "submission_id": "abc"})
    assert first.json() == again.json()


@pytest.mark.parametrize("text", ["", "x" * 1001])
def test_empty_or_very_long_questions_are_refused(client, text):
    assert client.post("/api/questions", json={"text": text}).status_code == 400


def test_edits_go_through_the_reviewer(client):
    qid = client.post(
        "/api/questions", json={"text": "What is the exit load of HDFC Mid Cap Fund?"}
    ).json()["question_id"]
    settle(client)
    draft = client.get(f"/api/questions/{qid}").json()["draft"]
    text = draft["versions"][0]["text"]
    refused = client.post(
        f"/api/drafts/{draft['draft_id']}/versions", json={"text": text.replace("1%", "5%")}
    )
    assert refused.status_code == 422 and refused.json()["reasons"] == ["R3_numbers"]
    edited = client.post(
        f"/api/drafts/{draft['draft_id']}/versions", json={"text": text.replace(" if", ", if")}
    )
    assert edited.json() == {"version": 2}
    versions = client.get(f"/api/questions/{qid}").json()["draft"]["versions"]
    assert versions[1]["origin"] == "human"
    assert "Flagged: a person edited this text. Compare it with the source." in versions[1]["flags"]


def test_reject_and_key_correction(client):
    qid = client.post(
        "/api/questions", json={"text": "What is the exit load of HDFC Mid Cap Fund?"}
    ).json()["question_id"]
    settle(client)
    assert (
        client.post(f"/api/questions/{qid}/key", json={"question_key": "bad key!"}).status_code
        == 400
    )
    assert client.post(
        f"/api/questions/{qid}/key", json={"question_key": "scheme.exit_load.hdfc-mid-cap"}
    ).json() == {"corrected": True}
    settle(client)
    assert client.get(f"/api/questions/{qid}").json()["question"]["key_method"] == "human"
    assert client.post(f"/api/questions/{qid}/reject").json() == {"rejected": True}
    assert client.post(f"/api/questions/{qid}/reject").status_code == 409
