"""The background worker (P3.1): two questions at a time, each with its own connection."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from supportdesk.llm.gateway import Gateway
from supportdesk.logs import event
from supportdesk.response import orchestrator, queue
from supportdesk.response.knowledge import Knowledge
from supportdesk.store.db import FILE, connect

AT_ONCE = 2
IDLE_SECONDS = 1.0


class Worker:
    def __init__(self, data_dir: Path, know: Knowledge, llm: Gateway | None) -> None:
        self.path = data_dir / FILE
        self.know = know
        self.llm = llm
        self.wake = asyncio.Event()

    def _with_db(self, work, *args):
        db = connect(self.path)
        try:
            return work(db, *args)
        finally:
            db.close()

    def count(self, week: str, key: str) -> int:
        return self._with_db(queue.count_this_week, week, key)

    async def one(self) -> bool:
        """Work on the next question. False if the queue is empty."""
        job = await asyncio.to_thread(self._with_db, queue.claim, self.know)
        if job is None:
            return False
        decision = await orchestrator.decide(job.data, self.know, self.llm, self.count)
        saved = await asyncio.to_thread(self._with_db, queue.save, job, decision, self.know)
        event("question", outcome=decision.outcome or "retry", reason=decision.reason, saved=saved)
        return True

    async def drain(self) -> int:
        """Work until the queue is empty, two at a time. Returns how many were handled."""
        handled = 0

        async def lane() -> None:
            nonlocal handled
            while await self.one():
                handled += 1

        await asyncio.gather(*(lane() for _ in range(AT_ONCE)))
        return handled

    async def run_forever(self) -> None:
        await asyncio.to_thread(self._with_db, queue.recover)
        while True:
            await self.drain()
            self.wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(), IDLE_SECONDS)
