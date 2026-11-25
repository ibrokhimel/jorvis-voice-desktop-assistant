"""In-memory timer / reminder scheduler (one asyncio task per timer)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable

log = logging.getLogger("jorvis.timers")


async def _log_due(timer: dict) -> None:
    log.info("timer due: %s", timer)


class TimerService:
    def __init__(self) -> None:
        self.on_due: Callable[[dict], Awaitable[None]] = _log_due
        self.on_change: Callable[[], Awaitable[None]] | None = None  # the list changed (for the island's panel)
        self._timers: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._next = 1

    def add(self, label: str, due_epoch: float, kind: str = "timer") -> dict:
        tid = f"t{self._next}"
        self._next += 1
        timer = {"id": tid, "label": label, "due": due_epoch, "kind": kind}
        self._timers[tid] = timer
        self._tasks[tid] = asyncio.get_running_loop().create_task(self._run(tid))
        self._changed()
        return dict(timer)

    def _changed(self) -> None:
        if self.on_change:
            asyncio.get_running_loop().create_task(self.on_change())

    async def _run(self, tid: str) -> None:
        timer = self._timers[tid]
        await asyncio.sleep(max(0.0, timer["due"] - time.time()))
        self._timers.pop(tid, None)
        self._tasks.pop(tid, None)
        self._changed()
        try:
            await self.on_due(dict(timer))
        except Exception:  # noqa: BLE001 - a bad callback must not kill the service
            log.exception("on_due failed for %s", tid)

    def list(self) -> list[dict]:
        now = time.time()
        return [{**t, "remaining": max(0.0, t["due"] - now)}
                for t in sorted(self._timers.values(), key=lambda t: t["due"])]

    def cancel(self, id_or_label: str) -> dict | None:
        key = (id_or_label or "").strip().lower()
        timers = list(self._timers.values())
        found = (next((t for t in timers if t["id"] == key), None)
                 or next((t for t in timers if t["label"].lower() == key), None)
                 or next((t for t in timers if key and key in t["label"].lower()), None))
        if found is None:
            return None
        self._timers.pop(found["id"], None)
        task = self._tasks.pop(found["id"], None)
        if task:
            task.cancel()
        self._changed()
        return dict(found)


SERVICE = TimerService()
