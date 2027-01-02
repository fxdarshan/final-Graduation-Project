"""Routes for the weekly loop (architecture 14): runs, review imports, pulses and explainers."""

from __future__ import annotations

import json
import sqlite3

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from supportdesk.store.db import FILE, connect
from supportdesk.store.write import iso_week
from supportdesk.web.access import signed_in
from supportdesk.weekly import questions, reviews, run

MAX_BYTES = 20_000_000


def _run(request: Request, work, *args):
    def job():
        db = connect(request.app.state.settings.data_dir / FILE)
        try:
            return work(db, *args)
        finally:
            db.close()

    return run_in_threadpool(job)


def _show_run(db: sqlite3.Connection, run_id: str) -> dict | None:
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    manifest = json.loads(row["manifest"])
    done = manifest["done"]
    return {
        "run_id": run_id,
        "week": row["iso_week"],
        "mode": row["mode"],
        "status": row["status"],
        "stage": row["stage"],
        "finished_stages": [s for s in run.STAGES if s in done],
        "reason": manifest.get("reason") if row["status"] in ("waiting", "failed") else None,
        "next_attempt_at": row["next_attempt_at"],
        "tokens": manifest.get("tokens", 0),
        "reviews_in": done.get("ingest"),
        "wording": done.get("compose", {}).get("wording"),
        "model_rejected": done.get("compose", {}).get("model_rejected"),
        "explainer": done.get("explainer"),
        "explainer_problems": done.get("check", {}).get("explainer_problems", []),
        "action_ids": done.get("actions", {}).get("action_ids", []),
    }


@signed_in
async def start(request: Request) -> JSONResponse:
    """Start a week, or continue the run that is already open for it."""
    raw = await request.body()
    try:
        week = json.loads(raw).get("week") if raw else None
        if week is not None and not isinstance(week, str):
            raise ValueError
    except (ValueError, AttributeError):
        return JSONResponse({"error": "give a week such as 2026-W50, or nothing"}, 400)
    state = request.app.state
    today, mode = state.knowledge.today(), state.settings.publish_mode
    try:
        run_id = await _run(request, run.start, week, mode, today)
    except run.ComposeError as exc:
        return JSONResponse({"error": str(exc)}, 400)
    state.weekly.wake.set()
    return JSONResponse({"run_id": run_id}, 202)


@signed_in
async def list_runs(request: Request) -> JSONResponse:
    def work(db):
        ids = db.execute("SELECT run_id FROM runs ORDER BY created_at DESC LIMIT 50").fetchall()
        return [_show_run(db, i[0]) for i in ids]

    return JSONResponse({"runs": await _run(request, work)})


@signed_in
async def show_run(request: Request) -> JSONResponse:
    found = await _run(request, _show_run, request.path_params["run_id"])
    return JSONResponse(found) if found else JSONResponse({"error": "no such run"}, 404)


@signed_in
async def import_reviews(request: Request) -> JSONResponse:
    """The file is the request body; `?name=` gives its type. It is never saved to disk."""
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MAX_BYTES:
            return JSONResponse({"error": "the file is over 20 MB"}, 413)
    state = request.app.state
    name = request.query_params.get("name", "")

    def work(db):
        return reviews.import_file(
            db, name, bytes(data), salt=state.settings.review_salt, today=state.knowledge.today()
        )

    try:
        return JSONResponse(await _run(request, work), 201)
    except reviews.ImportRefused as refused:
        return JSONResponse({"error": str(refused)}, 400)


@signed_in
async def list_pulses(request: Request) -> JSONResponse:
    def work(db):
        rows = db.execute(
            "SELECT p.pulse_id, p.iso_week, p.version, p.word_count, p.status, r.mode, p.created_at"
            " FROM pulses p JOIN runs r USING (run_id) ORDER BY p.iso_week DESC, p.created_at DESC"
        )
        return [dict(r) for r in rows]

    return JSONResponse({"pulses": await _run(request, work)})


@signed_in
async def show_pulse(request: Request) -> JSONResponse:
    """The newest pulse of a week, with the ids behind every count."""

    def work(db):
        row = db.execute(
            "SELECT * FROM pulses WHERE iso_week = ? ORDER BY created_at DESC LIMIT 1",
            (request.path_params["week"],),
        ).fetchone()
        if row is None:
            return None
        evidence: dict[str, list[str]] = {}
        for section, ref in db.execute(
            "SELECT section, ref_id FROM evidence WHERE owner_type = 'pulse' AND owner_id = ?"
            " ORDER BY section, ref_id",
            (row["pulse_id"],),
        ):
            evidence.setdefault(section, []).append(ref)
        return {**dict(row), "evidence": evidence}

    found = await _run(request, work)
    return JSONResponse(found) if found else JSONResponse({"error": "no pulse for that week"}, 404)


@signed_in
async def preview(request: Request) -> JSONResponse:
    """This week's questions so far, counted exactly as the pulse counts them. No model."""
    from datetime import UTC, datetime

    week = iso_week(datetime.now(UTC))
    found = await _run(request, questions.repeated, week, 1)
    return JSONResponse({"week": week, "needed": questions.AT_LEAST, "questions": found})


@signed_in
async def list_explainers(request: Request) -> JSONResponse:
    def work(db):
        rows = db.execute("SELECT * FROM explainers ORDER BY topic, version DESC").fetchall()
        return [
            {
                **dict(r),
                "bullets": json.loads(r["bullets"]) if r["bullets"].startswith("[{") else [],
                "keys": [
                    k[0]
                    for k in db.execute(
                        "SELECT question_key FROM explainer_keys WHERE explainer_id = ?",
                        (r["explainer_id"],),
                    )
                ],
            }
            for r in rows
        ]

    return JSONResponse({"explainers": await _run(request, work)})


ROUTES = [
    Route("/api/runs", list_runs, methods=["GET"]),
    Route("/api/runs/weekly", start, methods=["POST"]),
    Route("/api/runs/{run_id}", show_run, methods=["GET"]),
    Route("/api/reviews/import", import_reviews, methods=["POST"]),
    Route("/api/pulses", list_pulses, methods=["GET"]),
    Route("/api/pulses/preview", preview, methods=["GET"]),
    Route("/api/pulses/{week}", show_pulse, methods=["GET"]),
    Route("/api/explainers", list_explainers, methods=["GET"]),
]
