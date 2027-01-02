"""The web app: a home page, a health check, the question and draft routes, and trial routes."""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from supportdesk import __version__, trials
from supportdesk.config import Settings
from supportdesk.corpus import embedder, fees
from supportdesk.gate import auth, executor
from supportdesk.llm.budget import Ledger
from supportdesk.llm.gateway import Gateway
from supportdesk.response.knowledge import Knowledge
from supportdesk.response.worker import Worker
from supportdesk.store.db import FILE, connect, open_database
from supportdesk.store.erase import rescan
from supportdesk.store.volume import record_start
from supportdesk.web import access, gate_routes, questions, weekly_routes
from supportdesk.weekly import run as weekly

DISCLAIMER = "Facts-only. No investment advice."
HOME = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Support Desk</title></head>
<body><h1>The Support Desk</h1><p><strong>{DISCLAIMER}</strong></p>
<p>This site is being built.</p></body></html>"""


def memory_mb() -> int | None:
    """Memory in use now. Linux only, which is what the host runs."""
    try:
        with open("/proc/self/status") as status:
            line = next(x for x in status if x.startswith("VmRSS:"))
    except (OSError, StopIteration):
        return None
    return int(line.split()[1]) // 1024


def prepare_database(settings: Settings) -> bool:
    """Open and migrate the database, then scan it again if the privacy patterns are newer.

    False if the folder can't be used. A failed migration raises, so the app doesn't start.
    """
    try:
        db = open_database(settings.data_dir)
    except (OSError, sqlite3.OperationalError):
        return False
    try:
        rescan(db)
    finally:
        db.close()
    return True


STOP_SECONDS = 30
FACT_FILES = ("fees", "kyc")  # data/fees.yaml and data/kyc.yaml


def load_facts(settings: Settings) -> dict[str, fees.FeeCorpus]:
    """Invalid facts stop the app. So does going live with facts nobody has checked."""
    loaded = {name: fees.load(settings.root / "data", name) for name in FACT_FILES}
    for name, corpus in loaded.items():
        if settings.publish_mode == "live" and not corpus.approved:
            raise fees.CorpusError(f"data/{name}.yaml is not approved, so the app can't run live")
    return loaded


async def recover_actions(app: Starlette) -> None:
    """Section 13.4: finish what an earlier start approved but never began, within the hour."""
    known = app.state.knowledge.facts
    db = connect(app.state.settings.data_dir / FILE)
    try:
        await executor.recover(
            db, app.state.writer, lambda f: known[f].fact_hash if f in known else None
        )
    finally:
        db.close()


def create_app(settings: Settings, load_model: Callable[..., Any] = embedder.load) -> Starlette:
    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        # First: an unsafe tool mapping (a send tool) stops the app before anything else (AG-7).
        app.state.writer = executor.writer_for(
            settings.publish_mode, settings.root / "config" / "publish.toml"
        )
        app.state.lockout = auth.Lockout()
        app.state.model = await run_in_threadpool(load_model, settings.model_cache)
        if settings.require_model and app.state.model is None:
            raise RuntimeError("the embedding model didn't load")
        app.state.facts = await run_in_threadpool(load_facts, settings)
        app.state.database = await run_in_threadpool(prepare_database, settings)
        app.state.llm = Gateway(Ledger(settings.data_dir / FILE), mode=settings.llm_mode)
        app.state.starts = record_start(settings.data_dir)
        app.state.reviews_trial = None
        app.state.settings = settings
        app.state.knowledge = await run_in_threadpool(
            lambda: Knowledge.load(settings.root, app.state.facts, model=app.state.model)
        )
        app.state.worker = Worker(settings.data_dir, app.state.knowledge, app.state.llm)
        # A mistake in config/explainers.yaml stops the app, like one in the facts.
        app.state.weekly = weekly.Runner(
            settings.data_dir,
            weekly.Tools.load(app.state.knowledge, app.state.llm, settings.review_salt),
        )
        tasks = []
        if app.state.database:
            await recover_actions(app)
            tasks = [
                asyncio.create_task(app.state.worker.run_forever()),
                asyncio.create_task(app.state.weekly.run_forever()),
            ]
        try:
            yield
        finally:
            if tasks:
                app.state.weekly.stop()  # finishes the stage under way; the rest waits
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(asyncio.shield(tasks[1]), STOP_SECONDS)
            for task in tasks:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    async def home(request: Request) -> HTMLResponse:
        return HTMLResponse(HOME)

    async def health(request: Request) -> JSONResponse:
        state = request.app.state
        ok = state.starts is not None and state.database
        body = {
            "status": "ok" if ok else "storage unavailable",
            "version": __version__,
            "mode": settings.publish_mode,
            "embeddings": state.model is not None,
            "starts": state.starts,
            "curated_facts": {
                name: {
                    "count": len(corpus.facts),
                    "approved": corpus.approved,
                    "oldest": min(f.as_of for f in corpus.facts).isoformat(),
                }
                for name, corpus in state.facts.items()
            },
            "llm": (state.llm.waiting_for() or state.llm.problem or "ok") if ok else None,
            "tokens_today": state.llm.ledger.used_today() if ok else None,
            "memory_mb": memory_mb(),
        }
        return JSONResponse(body, status_code=200 if ok else 503)

    async def address_trial(request: Request) -> JSONResponse:
        """V7: show callers the address headers of their own request."""
        names = ("x-forwarded-for", "x-real-ip", "x-envoy-external-address", "forwarded")
        seen = {n: request.headers.getlist(n) for n in names if n in request.headers}
        peer = request.client.host if request.client else None
        return JSONResponse({"headers": seen, "peer": peer})

    async def reviews_trial(request: Request) -> JSONResponse:
        """V2: one attempt per start, so visitors can't make the host call Google repeatedly."""
        state = request.app.state
        if state.reviews_trial is None:
            state.reviews_trial = {"ok": False, "detail": "running"}
            state.reviews_trial = await run_in_threadpool(trials.reviews)
        return JSONResponse(state.reviews_trial)

    routes = [
        Route("/", home),
        Route("/api/health", health),
        Route("/api/session", access.sign_in, methods=["POST"]),
        Route("/api/session", access.sign_out, methods=["DELETE"]),
        *questions.ROUTES,
        *gate_routes.ROUTES,
        *weekly_routes.ROUTES,
    ]
    if settings.trials:
        routes += [
            Route("/api/trial/address", address_trial),
            Route("/api/trial/reviews", reviews_trial),
        ]
    return Starlette(routes=routes, lifespan=lifespan)
