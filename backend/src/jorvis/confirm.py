"""ConfirmGate: sensitive actions are parked here until the user says yes/no (voice) or taps a button.

Two-phase design so it works with both blocking and non-blocking tool calls:
1. The sensitive tool returns ``needs_confirmation`` at once and the island shows a confirm card.
2. The answer comes either from the model calling ``confirm_action`` after the user spoke,
   or from the on-screen Yes/No button. Only then does the parked action run.

Guard: a voice approval only counts if the user actually took a turn after the request,
so the model cannot approve on its own.
"""

from __future__ import annotations

import asyncio
import itertools
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

from .errors import ToolError

Emit = Callable[[dict], Awaitable[None]]
EXPIRY_S = 180


@dataclass
class Pending:
    id: str
    task_id: str
    question: str
    details: list[str]
    action: Callable[[], Awaitable[dict]]
    turn_at: int
    created: float


class ConfirmGate:
    def __init__(self, emit: Emit):
        self._emit = emit
        self._pending: dict[str, Pending] = {}
        self._ids = itertools.count(1)
        self.user_turns = 0
        self.yolo = False  # tray "YOLO mode": sensitive actions run without asking

    # --- bookkeeping -------------------------------------------------------
    def note_user_turn(self) -> None:
        self.user_turns += 1

    def user_spoke_since(self, cid: str) -> bool:
        p = self._pending.get(cid)
        return bool(p and self.user_turns > p.turn_at)

    def get(self, cid: str) -> Pending | None:
        return self._pending.get(cid)

    @property
    def pending_ids(self) -> list[str]:
        return list(self._pending)

    # --- flow --------------------------------------------------------------
    def request(self, *, task_id: str, question: str, details: list[str],
                action: Callable[[], Awaitable[dict]]) -> dict:
        cid = f"c{next(self._ids)}"
        self._pending[cid] = Pending(cid, task_id, question, details, action, self.user_turns, time.monotonic())
        asyncio.get_running_loop().create_task(self._emit({
            "type": "confirm_request", "id": cid, "task_id": task_id,
            "question": question, "details": details[:12], "more": max(0, len(details) - 12),
        }))
        return {
            "ok": True,
            "status": "needs_confirmation",
            "confirmation_id": cid,
            "question": question,
            "details": details[:12],
            "instructions": "Nothing has been done yet. Ask the user to confirm in one short spoken sentence, "
                            "then wait for their answer and call confirm_action.",
        }

    async def resolve(self, cid: str, approved: bool, source: str) -> dict:
        p = self._pending.pop(cid, None)
        if p is None:
            raise ToolError("unknown_confirmation", "That request already expired or was answered.")
        await self._emit({"type": "confirm_resolved", "id": cid, "approved": approved, "source": source})
        if time.monotonic() - p.created > EXPIRY_S:
            raise ToolError("expired", "That request expired, so I didn't do anything. Ask me again.")
        if not approved:
            await self._emit({"type": "task_done", "id": p.task_id, "status": "declined",
                              "summary": "Declined — nothing changed"})
            return {"ok": True, "approved": False, "message": "Declined. Nothing was changed."}

        await self._emit({"type": "task_started", "id": p.task_id, "title": p.question.rstrip("?")})
        try:
            result = await p.action()
        except asyncio.CancelledError:
            await self._emit({"type": "task_done", "id": p.task_id, "status": "cancelled", "summary": "Stopped"})
            raise
        except ToolError as e:
            await self._emit({"type": "task_done", "id": p.task_id, "status": "failed", "summary": e.message})
            return e.to_dict()
        await self._emit({"type": "task_done", "id": p.task_id, "status": "ok", "summary": "Done"})
        return {"approved": True, **result}

    async def cancel_all(self) -> list[str]:
        ids = list(self._pending)
        for cid in ids:
            p = self._pending.pop(cid)
            await self._emit({"type": "confirm_resolved", "id": cid, "approved": False, "source": "cancel"})
            await self._emit({"type": "task_done", "id": p.task_id, "status": "cancelled", "summary": "Cancelled"})
        return ids
