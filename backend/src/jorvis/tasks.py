"""TaskManager: every tool call runs as its own cancellable asyncio.Task.

The island gets ``task_started`` / ``task_progress`` / ``task_done`` events; the model gets the
result through ``on_done``. Stop (voice, Esc or the button) cancels tasks between steps.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Awaitable, Callable

from .confirm import ConfirmGate
from .errors import ToolError
from .paths import PathGuard
from .tools import REGISTRY, ToolContext

log = logging.getLogger("jorvis.tasks")
Emit = Callable[[dict], Awaitable[None]]
OnDone = Callable[[dict], Awaitable[None]]

CANCELLED = {"ok": False, "error_code": "cancelled", "message": "Stopped by the user before it finished."}
# Control tools are instant and would only clutter the step list.
QUIET = {"cancel_task", "confirm_action"}


class TaskManager:
    def __init__(self, emit: Emit, guard: PathGuard, confirm: ConfirmGate, step_delay: float = 0.0):
        self._emit = emit
        self.guard = guard
        self.confirm = confirm
        self.step_delay = step_delay
        self._tasks: dict[str, asyncio.Task] = {}

    @property
    def running(self) -> list[str]:
        return [tid for tid, t in self._tasks.items() if not t.done()]

    def start(self, name: str, args: dict | None, call_id: str | None, on_done: OnDone) -> str:
        tid = call_id or uuid.uuid4().hex[:8]
        args = dict(args or {})
        spec = REGISTRY.get(name)
        quiet = name in QUIET

        async def progress(text: str) -> None:
            if not quiet:
                await self._emit({"type": "task_progress", "id": tid, "text": text})

        async def runner() -> None:
            if spec is None:
                await on_done({"ok": False, "error_code": "unknown_tool", "message": f"No tool called {name}."})
                return
            title = spec.title(args)
            if not quiet:
                await self._emit({"type": "task_started", "id": tid, "title": title, "tool": name})
            ctx = ToolContext(task_id=tid, guard=self.guard, confirm=self.confirm, progress=progress,
                              step_delay=self.step_delay, controller=self)
            status = "ok"
            try:
                result = await spec.fn(ctx, **args)
            except asyncio.CancelledError:
                result, status = CANCELLED, "cancelled"
            except ToolError as e:
                result, status = e.to_dict(), "failed"
            except TypeError as e:  # model sent wrong/missing arguments
                result, status = {"ok": False, "error_code": "bad_args", "message": str(e)}, "failed"
            except Exception as e:  # noqa: BLE001 - surface any failure to the user, never crash
                log.exception("tool %s failed", name)
                result, status = {"ok": False, "error_code": "internal",
                                  "message": f"Something went wrong: {e}"}, "failed"
            if status == "ok" and result.get("status") == "needs_confirmation":
                status = "awaiting"
            elif status == "ok" and result.get("ok") is False:
                status = "failed"
            if not quiet:
                summary = {"ok": "Done", "cancelled": "Stopped", "awaiting": "Waiting for your OK",
                           "failed": result.get("message", "Failed")}[status]
                await self._emit({"type": "task_done", "id": tid, "status": status, "summary": summary})
            log.info("tool %s(%s) -> %s", name, args, status)
            if status == "ok" and not quiet:
                made = result.get("saved") or result.get("renamed_to")
                if isinstance(made, str) and made:  # shown as an activity card in the island's panel
                    await self._emit({"type": "file", "path": made, "name": made.replace("\\", "/").rsplit("/", 1)[-1],
                                     "action": "Saved" if result.get("saved") else "Renamed"})
            try:
                await on_done(result)
            except Exception:  # noqa: BLE001
                log.exception("could not deliver result of %s", name)

        self._tasks[tid] = asyncio.create_task(runner(), name=f"tool:{name}:{tid}")
        self._tasks[tid].add_done_callback(lambda _t, tid=tid: self._tasks.pop(tid, None))
        return tid

    def start_coro(self, title: str, make: Callable[[], Awaitable[dict]], on_done: OnDone) -> str:
        """Run non-tool work (e.g. an on-screen 'Yes') under the same cancel semantics."""
        tid = "u" + uuid.uuid4().hex[:7]

        async def runner() -> None:
            try:
                result = await make()
            except asyncio.CancelledError:
                result = CANCELLED
            except ToolError as e:
                result = e.to_dict()
            await on_done(result)

        self._tasks[tid] = asyncio.create_task(runner(), name=f"ui:{title}")
        self._tasks[tid].add_done_callback(lambda _t, tid=tid: self._tasks.pop(tid, None))
        return tid

    def cancel(self, task_id: str = "all", exclude: str | None = None) -> list[str]:
        targets = [tid for tid in self.running if tid != exclude and (task_id == "all" or tid == task_id)]
        for tid in targets:
            self._tasks[tid].cancel()
        if task_id == "all":
            asyncio.get_running_loop().create_task(self.confirm.cancel_all())
        return targets
