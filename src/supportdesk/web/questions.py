"""API routes for questions and drafts (architecture section 14, P3.10).

Replies for refusals, misses and clarifications are built from stored codes when shown, so the
only reply text stored is a draft. The routing note is a separate field from the reply.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import yaml
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from supportdesk import guard
from supportdesk.response import queue, replies
from supportdesk.store import write
from supportdesk.store.db import FILE, connect
from supportdesk.web.access import signed_in

MAX_CHARS = 1_000
SHOWN = (
    "question_id", "text", "status", "outcome", "question_key", "key_method", "key_is_strong",
    "urgent_reason", "origin", "received_at",
)  # fmt: skip


def _db(request: Request) -> sqlite3.Connection:
    return connect(request.app.state.settings.data_dir / FILE)


def _run(request: Request, work, *args):
    def job():
        db = _db(request)
        try:
            return work(db, *args)
        finally:
            db.close()

    return run_in_threadpool(job)


def _submit(db: sqlite3.Connection, text: str, origin: str, submission_id: str | None) -> str:
    safe = guard.redact(text)
    return write.add_question(
        db, safe, origin=origin, submission_id=submission_id, urgent_reason=guard.urgent(text)
    )  # type: ignore[arg-type]


@signed_in
async def submit(request: Request) -> JSONResponse:
    body = await request.json()
    text = str(body.get("text", "")).strip()
    if not text or len(text) > MAX_CHARS:
        return JSONResponse({"error": f"a question needs 1 to {MAX_CHARS} characters"}, 400)
    qid = await _run(request, _submit, text, "form", body.get("submission_id"))
    request.app.state.worker.wake.set()
    return JSONResponse({"question_id": qid}, 202)


def load_samples(root: Path) -> list[dict]:
    return yaml.safe_load((root / "data" / "sample_questions.yaml").read_text("utf-8"))["questions"]


@signed_in
async def samples(request: Request) -> JSONResponse:
    rows = load_samples(request.app.state.settings.root)
    ids = [await _run(request, _submit, r["text"], "sample", f"sample-{r['id']}") for r in rows]
    request.app.state.worker.wake.set()
    return JSONResponse({"question_ids": ids, "note": "These are invented sample questions."}, 202)


def _list(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute(
        "SELECT question_id, text, status, outcome, question_key, urgent_reason, origin,"
        " received_at FROM questions ORDER BY urgent_reason IS NULL, received_at DESC LIMIT 200"
    )
    return [dict(r) for r in rows]


@signed_in
async def list_questions(request: Request) -> JSONResponse:
    return JSONResponse({"questions": await _run(request, _list)})


def _detail(db: sqlite3.Connection, qid: str) -> dict | None:
    q = db.execute("SELECT * FROM questions WHERE question_id = ?", (qid,)).fetchone()
    if q is None:
        return None
    attempt = q["attempts"]
    runs = {
        r["agent"]: {**dict(r), "result": json.loads(r["result"])}
        for r in db.execute(
            "SELECT * FROM agent_runs WHERE question_id = ? AND attempt = ?", (qid, attempt)
        )
    }
    note = db.execute("SELECT * FROM routing_notes WHERE question_id = ?", (qid,)).fetchone()
    draft = db.execute("SELECT * FROM drafts WHERE question_id = ?", (qid,)).fetchone()
    versions = []
    if draft:
        versions = [
            {**dict(v), "flags": replies.flag_sentences(json.loads(v["flags"]))}
            for v in db.execute(
                "SELECT * FROM draft_versions WHERE draft_id = ? ORDER BY version",
                (draft["draft_id"],),
            )
        ]
    flags = json.loads(note["flags"]) if note else []
    return {
        "question": {k: q[k] for k in SHOWN},
        "sample": q["origin"] == "sample",
        "reply": _reply(q["outcome"], runs, versions),
        "plan": runs.get("rag", {}).get("result", {}).get("plan", []),
        "planned_by": runs.get("rag", {}).get("result", {}).get("planned_by"),
        "agents": {
            n: {k: r[k] for k in ("started_at", "ended_at", "status")} for n, r in runs.items()
        },
        "routing_note": dict(note) | {"flags": replies.flag_sentences(flags)} if note else None,
        "draft": dict(draft) | {"versions": versions} if draft else None,
    }  # fmt: skip


def _reply(outcome: str | None, runs: dict, versions: list[dict]) -> str | None:
    rag = runs.get("rag", {}).get("result", {})
    if outcome == "draft" and versions:
        return versions[-1]["text"]
    if outcome == "refused":
        return replies.refusal(runs["compliance"]["result"].get("reason", "advice"))
    if outcome == "needs_clarification":
        comp = runs.get("compliance", {}).get("result", {})
        if comp.get("status") == "clarify":
            return replies.clarify("language", ())
        return replies.clarify(rag.get("reason", ""), tuple(rag.get("choices", ())))
    if outcome == "not_covered":
        urgent = runs.get("compliance", {}).get("result", {}).get("extra", {}).get("urgent")
        if urgent in ("account_security", "distress"):
            return None  # a person writes this reply
        return replies.not_covered(tuple(rag.get("searched", ())))
    return None


@signed_in
async def question(request: Request) -> JSONResponse:
    found = await _run(request, _detail, request.path_params["qid"])
    return JSONResponse(found) if found else JSONResponse({"error": "no such question"}, 404)


@signed_in
async def retry(request: Request) -> JSONResponse:
    done = await _run(request, queue.retry, request.path_params["qid"])
    request.app.state.worker.wake.set()
    return JSONResponse({"retried": done}, 200 if done else 409)


@signed_in
async def correct_key(request: Request) -> JSONResponse:
    key = str((await request.json()).get("question_key", "")).strip()
    if (
        not key
        or len(key) > 120
        or not all(part.replace("-", "").replace("_", "").isalnum() for part in key.split("."))
    ):
        return JSONResponse({"error": "a key looks like scheme.exit_load.hdfc-mid-cap"}, 400)
    done = await _run(request, queue.correct_key, request.path_params["qid"], key)
    request.app.state.worker.wake.set()
    return JSONResponse({"corrected": done}, 200 if done else 409)


@signed_in
async def edit_draft(request: Request) -> JSONResponse:
    text = str((await request.json()).get("text", ""))
    try:
        version = await _run(
            request,
            queue.add_version,
            request.path_params["draft_id"],
            text,
            request.app.state.knowledge,
        )
    except queue.EditRefused as refused:
        return JSONResponse(
            {"error": "the reviewer refused this edit", "reasons": refused.reasons}, 422
        )
    return JSONResponse({"version": version})


@signed_in
async def reject(request: Request) -> JSONResponse:
    done = await _run(request, queue.reject, request.path_params["qid"])
    return JSONResponse({"rejected": done}, 200 if done else 409)


ROUTES = [
    Route("/api/questions", submit, methods=["POST"]),
    Route("/api/questions", list_questions, methods=["GET"]),
    Route("/api/samples", samples, methods=["POST"]),
    Route("/api/questions/{qid}", question, methods=["GET"]),
    Route("/api/questions/{qid}/retry", retry, methods=["POST"]),
    Route("/api/questions/{qid}/key", correct_key, methods=["POST"]),
    Route("/api/questions/{qid}/reject", reject, methods=["POST"]),
    Route("/api/drafts/{draft_id}/versions", edit_draft, methods=["POST"]),
]
