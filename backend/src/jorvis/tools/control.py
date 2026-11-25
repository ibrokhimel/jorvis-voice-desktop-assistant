"""Control tools: cancel running work, answer a pending confirmation."""

from __future__ import annotations

from . import ToolContext, ToolError, tool


@tool(
    "cancel_task",
    "Stop running actions. Call this when the user says stop, cancel, never mind, or changes their mind mid-task.",
    {"task_id": {"type": "string", "description": "A specific task id, or 'all' (default)."}},
    title="Stop current work",
)
async def cancel_task(ctx: ToolContext, task_id: str = "all") -> dict:
    cancelled = ctx.controller.cancel(task_id or "all", exclude=ctx.task_id)
    return {"ok": True, "cancelled": cancelled, "message": "Stopped." if cancelled else "Nothing was running."}


@tool(
    "confirm_action",
    "Answer a pending confirmation. ONLY call this after the user has clearly said yes or no out loud "
    "in response to your question. Never approve on your own.",
    {
        "confirmation_id": {"type": "string"},
        "approved": {"type": "boolean", "description": "true if the user said yes, false if no."},
    },
    ["confirmation_id", "approved"],
    title=lambda a: "Confirmed" if a.get("approved") else "Declined",
)
async def confirm_action(ctx: ToolContext, confirmation_id: str, approved: bool) -> dict:
    gate = ctx.controller.confirm
    if approved and not gate.user_spoke_since(confirmation_id):
        raise ToolError(
            "no_user_answer",
            "The user hasn't answered yet. Ask them out loud and wait for a yes or no.",
        )
    return await gate.resolve(confirmation_id, approved, source="voice")
