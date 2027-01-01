"""Who may use the routes (P4.7): a signed-in approver, from the app's own pages."""

from __future__ import annotations

import functools
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from supportdesk.gate import auth
from supportdesk.store.db import FILE, connect

COOKIE = "desk_session"
APPROVER = "approver"  # one approver; no name or address is stored


def address(request: Request) -> str:
    header = request.app.state.settings.proxy_header
    if header and request.headers.get(header):
        return request.headers[header].split(",")[-1].strip()  # the hop the proxy saw
    return request.client.host if request.client else "unknown"


def _same_site(request: Request) -> bool:
    """Host is ours, and a browser's Origin, when sent, is the same host (no cross-site forms)."""
    host = request.headers.get("host", "").lower()
    expected = request.app.state.settings.public_host
    if expected and host != expected:
        return False
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc.lower() == host


def _with_db(request: Request, work, *args):
    """Runs in a worker thread, with a connection made in that thread."""
    db = connect(request.app.state.settings.data_dir / FILE)
    try:
        return work(db, *args)
    finally:
        db.close()


def _check(request: Request, token: str | None) -> bool:
    return _with_db(request, auth.valid, token)


def signed_in(handler):
    @functools.wraps(handler)
    async def wrapped(request: Request) -> Response:
        if not _same_site(request):
            return JSONResponse({"error": "request from another site"}, 403)
        if not await run_in_threadpool(_check, request, request.cookies.get(COOKIE)):
            return JSONResponse({"error": "sign in first"}, 401)
        return await handler(request)

    return wrapped


async def sign_in(request: Request) -> Response:
    settings = request.app.state.settings
    if not _same_site(request):
        return JSONResponse({"error": "request from another site"}, 403)
    if not settings.passcode_hash:
        return JSONResponse({"error": "no passcode is set, so nobody can sign in"}, 503)
    who, lockout = address(request), request.app.state.lockout
    if lockout.locked(who):
        return JSONResponse({"error": "too many wrong tries; wait 15 minutes"}, 429)
    passcode = str((await request.json()).get("passcode", ""))
    if not await run_in_threadpool(auth.matches, passcode, settings.passcode_hash):
        lockout.failed(who)
        return JSONResponse({"error": "wrong passcode"}, 401)
    lockout.passed(who)
    token = await run_in_threadpool(_with_db, request, auth.start_session)
    response = JSONResponse({"signed_in": True})
    response.set_cookie(
        COOKIE, token, max_age=auth.SESSION_HOURS * 3600, httponly=True, samesite="strict",
        secure=request.url.scheme == "https" or bool(settings.public_host),
    )  # fmt: skip
    return response


async def sign_out(request: Request) -> Response:
    await run_in_threadpool(_with_db, request, auth.end_session, request.cookies.get(COOKIE))
    response = JSONResponse({"signed_in": False})
    response.delete_cookie(COOKIE)
    return response
