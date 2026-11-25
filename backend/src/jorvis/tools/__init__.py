"""Tool registry.

Each tool is an async function ``fn(ctx, **args) -> dict``. The decorator records the
JSON schema the model sees and a short human title for the island's step list.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

from google.genai import types

from ..errors import ToolError
from ..paths import PathGuard


class ConfirmGateLike(Protocol):
    yolo: bool

    def request(self, *, task_id: str, question: str, details: list[str],
                action: Callable[[], Awaitable[dict]]) -> dict: ...


@dataclass
class ToolContext:
    task_id: str
    guard: PathGuard
    confirm: ConfirmGateLike
    progress: Callable[[str], Awaitable[None]]
    step_delay: float = 0.0  # seconds; paces bulk operations so progress is visible
    controller: Any = None   # TaskManager, for the control tools (cancel / confirm)

    async def pace(self) -> None:
        """Cancellation point between bulk steps (Stop works mid-operation)."""
        await asyncio.sleep(self.step_delay)

    async def ask_confirmation(self, question: str, details: list[str],
                               action: Callable[[], Awaitable[dict]]) -> dict:
        """Park a sensitive action until the user says yes. In YOLO mode it runs at once."""
        if getattr(self.confirm, "yolo", False):
            result = await action()
            return {**result, "auto_approved": "YOLO mode is on, so this ran without asking."}
        return self.confirm.request(task_id=self.task_id, question=question,
                                    details=details, action=action)


ToolFn = Callable[..., Awaitable[dict]]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    fn: ToolFn
    title: Callable[[dict], str]

    def declaration(self, non_blocking: bool) -> types.FunctionDeclaration:
        return types.FunctionDeclaration(
            name=self.name,
            description=self.description,
            parameters_json_schema=self.parameters,
            behavior=types.Behavior.NON_BLOCKING if non_blocking else None,
        )


REGISTRY: dict[str, ToolSpec] = {}


def tool(name: str, description: str, properties: dict | None = None,
         required: list[str] | None = None, title: str | Callable[[dict], str] | None = None):
    def wrap(fn: ToolFn) -> ToolFn:
        schema: dict[str, Any] = {"type": "object", "properties": properties or {}}
        if required:
            schema["required"] = required
        if callable(title):
            title_fn = title
        else:
            fixed = title or name.replace("_", " ").capitalize()
            title_fn = lambda _args, fixed=fixed: fixed  # noqa: E731
        REGISTRY[name] = ToolSpec(name, description, schema, fn, title_fn)
        return fn

    return wrap


def load_all() -> dict[str, ToolSpec]:
    # Importing the modules registers their tools.
    from . import apps, control, docs, files, freecad, input, screen, system, web, windows  # noqa: F401

    return REGISTRY


__all__ = ["REGISTRY", "ToolContext", "ToolError", "ToolSpec", "load_all", "tool"]
