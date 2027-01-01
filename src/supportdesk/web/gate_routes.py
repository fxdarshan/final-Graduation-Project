"""Routes for actions and approvals (architecture 13, P4.9).

The approver sees the stored payload itself and sends back its hash, so what is approved is
exactly what was shown (AG-2, AG-3).
"""

from __future__ import annotations

import json
import sqlite3

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from supportdesk.gate import actions, executor
from supportdesk.store import erase as erasing
from supportdesk.store.db import FILE, connect
from supportdesk.web.access import APPROVER, signed_in


def _open(request: Request) -> sqlite3.Connection:
    return connect(request.app.state.settings.data_dir / FILE)


def _facts(request: Request):
    known = request.app.state.knowledge.facts
    return lambda fact_id: known[fact_id].fact_hash if fact_id in known else None


def _show(db: sqlite3.Connection, action_id: str) -> dict | None:
    row = db.execute("SELECT * FROM actions WHERE action_id = ?", (action_id,)).fetchone()
    if row is None:
        return None
    run = db.execute("SELECT * FROM executions WHERE action_id = ?", (action_id,)).fetchone()
    facts = db.execute(
        "SELECT fact_id, fact_hash FROM action_facts WHERE action_id = ?", (action_id,)
    )
    payload = json.loads(row["payload"])
    return {
        **{
            k: row[k]
            for k in (
                "action_id",
                "type",
                "subject_id",
                "subject_version",
                "mode",
                "destination_key",
                "status",
                "created_at",
            )
        },
        "payload": payload,  # exactly what will be written
        "hash": row["payload_hash"],
        "leaves_the_app": row["type"] in actions.EXTERNAL,
        "tool": executor.OPERATION.get(row["type"]),
        "words": len(payload.get("text", "").split()),
        "facts": [dict(f) for f in facts],
        "execution": dict(run) if run else None,
    }


def _run(request: Request, work, *args):
    def job():
        db = _open(request)
        try:
            return work(db, *args)
        finally:
            db.close()

    return run_in_threadpool(job)


@signed_in
async def list_actions(request: Request) -> JSONResponse:
    status = request.query_params.get("status", "pending")

    def work(db):
        ids = [
            r[0]
            for r in db.execute(
                "SELECT action_id FROM actions WHERE status = ? ORDER BY created_at", (status,)
            )
        ]
        return [_show(db, i) for i in ids]

    return JSONResponse({"actions": await _run(request, work)})


@signed_in
async def show_action(request: Request) -> JSONResponse:
    found = await _run(request, _show, request.path_params["action_id"])
    return JSONResponse(found) if found else JSONResponse({"error": "no such action"}, 404)


async def _approve_and_run(request: Request, action_id: str, shown_hash: str) -> JSONResponse:
    state = request.app.state
    facts = _facts(request)
    try:
        status = await _run(
            request,
            lambda db: actions.approve(
                db,
                action_id,
                shown_hash,
                approver=APPROVER,
                mode=state.settings.publish_mode,
                facts=facts,
            ),
        )
    except actions.Refused as refused:
        message = {
            "changed": "Something changed. Please review it again.",
            "fact_changed": "A cited fact changed. Please review it again.",
        }
        return JSONResponse(
            {"error": refused.reason, "message": message.get(refused.reason, refused.reason)}, 409
        )
    if status == "approved":  # it leaves the app: the executor writes it, once
        db = _open(request)
        try:
            status = await executor.execute(db, action_id, state.writer, facts)
        finally:
            db.close()
    return JSONResponse({"action_id": action_id, "status": status})


@signed_in
async def approve(request: Request) -> JSONResponse:
    body = await request.json()
    return await _approve_and_run(
        request, request.path_params["action_id"], str(body.get("hash", ""))
    )


@signed_in
async def reject(request: Request) -> JSONResponse:
    try:
        await _run(
            request,
            lambda db: actions.reject(db, request.path_params["action_id"], approver=APPROVER),
        )
    except actions.Refused as refused:
        return JSONResponse({"error": refused.reason}, 409)
    return JSONResponse({"status": "rejected"})


@signed_in
async def resolve(request: Request) -> JSONResponse:
    present = (await request.json()).get("present")
    if not isinstance(present, bool):
        return JSONResponse({"error": "say whether the entry is there: true or false"}, 400)
    try:
        state = await _run(
            request,
            lambda db: actions.resolve_unknown(
                db, request.path_params["action_id"], present=present
            ),
        )
    except actions.Refused as refused:
        return JSONResponse({"error": refused.reason}, 409)
    return JSONResponse({"status": state})


def _ready_action(db: sqlite3.Connection, draft_id: str, version: int, mode: str) -> str:
    draft = db.execute("SELECT * FROM drafts WHERE draft_id = ?", (draft_id,)).fetchone()
    if draft is None or draft["status"] != "pending" or draft["current_version"] != version:
        raise actions.Refused("changed")
    shown = db.execute(
        "SELECT * FROM draft_versions WHERE draft_id = ? AND version = ?", (draft_id, version)
    ).fetchone()
    facts = {shown["fact_id"]: shown["fact_hash"]} if shown["fact_id"] else {}
    return actions.create(
        db,
        "mark_ready",
        draft_id,
        version,
        {"text": shown["text"]},
        mode=mode,
        destination_key="support",
        facts=facts,
    )


@signed_in
async def approve_draft(request: Request) -> JSONResponse:
    """The action is made now, from the version on the approver's screen (architecture 13.1)."""
    version = (await request.json()).get("version")
    if not isinstance(version, int):
        return JSONResponse({"error": "give the version you are approving"}, 400)
    mode = request.app.state.settings.publish_mode
    try:
        action_id = await _run(
            request, _ready_action, request.path_params["draft_id"], version, mode
        )
    except actions.Refused as refused:
        return JSONResponse(
            {"error": refused.reason, "message": "This draft changed. Please review it again."}, 409
        )
    shown = await _run(request, _show, action_id)
    return await _approve_and_run(request, action_id, shown["hash"])


SAMPLE_PULSE = (
    "SAMPLE PULSE, invented for the demonstration\n"
    "Week 2027-W01\n"
    "Top theme: Charges and fees.\n"
    "The same fund's expense ratio was asked 5 times (5 sample questions).\n"
    "Source: https://groww.in/mutual-funds/hdfc-flexi-cap-fund-direct-growth"
)


@signed_in
async def sample_pulse(request: Request) -> JSONResponse:
    """Dry run only: a Doc entry and an email draft to approve separately, until phase 5."""
    mode = request.app.state.settings.publish_mode
    if mode != "dry_run":
        return JSONResponse({"error": "samples exist only in dry_run"}, 403)

    def work(db):
        doc = actions.create(
            db,
            "pulse_to_doc",
            "sample-pulse-2027-W01",
            1,
            {"title": "Sample pulse 2027-W01", "text": SAMPLE_PULSE},
            mode=mode,
            destination_key="running_doc",
        )
        mail = actions.create(
            db,
            "email_draft",
            "sample-pulse-2027-W01",
            1,
            {"title": "Sample pulse 2027-W01", "text": SAMPLE_PULSE},
            mode=mode,
            destination_key="weekly_recipient",
        )
        return [doc, mail]

    return JSONResponse({"action_ids": await _run(request, work)}, 201)


@signed_in
async def erasure(request: Request) -> JSONResponse:
    """GAP-18: erase one question, review or draft everywhere, and say what Google still has."""
    body = await request.json()
    subject, subject_id, kind = (
        body.get("subject_type"),
        body.get("subject_id"),
        body.get("kind", "on_request"),
    )
    if subject not in ("question", "review", "draft") or not isinstance(subject_id, str):
        return JSONResponse({"error": "give subject_type and subject_id"}, 400)
    try:
        done = await _run(
            request,
            lambda db: erasing.erase(
                db, subject, subject_id, kind=str(kind)[:40], approver=APPROVER
            ),
        )
    except LookupError:
        return JSONResponse({"error": "no such item"}, 404)
    return JSONResponse(
        {
            "voided": done.voided,
            "remove_by_hand_in_google": done.in_google,
            "log_cleared": done.log_cleared,
        }
    )


ROUTES = [
    Route("/api/actions", list_actions, methods=["GET"]),
    Route("/api/actions/{action_id}", show_action, methods=["GET"]),
    Route("/api/actions/{action_id}/approve", approve, methods=["POST"]),
    Route("/api/actions/{action_id}/reject", reject, methods=["POST"]),
    Route("/api/actions/{action_id}/resolve", resolve, methods=["POST"]),
    Route("/api/drafts/{draft_id}/approve", approve_draft, methods=["POST"]),
    Route("/api/samples/pulse", sample_pulse, methods=["POST"]),
    Route("/api/erasures", erasure, methods=["POST"]),
]
