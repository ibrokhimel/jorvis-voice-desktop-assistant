"""FreeCAD tools: a small MCP client for the sibling task's server (01-freecad-mcp).

The server (``freecad-ai-mcp``, stdio) talks to a running FreeCAD GUI through the
"AI Bridge" addon (JSON lines over TCP 127.0.0.1:9890). One lazily-started session
lives for the whole process, owned by a background task so the stdio context is
entered and exited in the same task.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import Any

from ..config import TASK_ROOT
from . import ToolContext, ToolError, tool

SERVER_DIR = TASK_ROOT.parent / "01-freecad-mcp" / "mcp_server"
SERVER_TOOLS = (
    "ping, get_design_state, get_object_info, get_selection, list_requirements, "
    "check_requirements, get_view, get_activity_log, new_document, create_plate, "
    "create_cylinder, create_box, set_parameters, set_placement, delete_object, "
    "add_requirement, remove_requirement, undo, redo, save_document, export, execute_code"
)
START_TIMEOUT = 12.0   # spawning `uv run` the first time
QUICK_TIMEOUT = 8.0    # status / list calls
CALL_TIMEOUT = 30.0    # modelling calls

NOT_RUNNING = ("FreeCAD isn't running or its bridge isn't on.", "Say 'open FreeCAD' first.")


def _bridge_port() -> int:
    port = os.environ.get("AIBRIDGE_PORT")
    if port and port.isdigit():
        return int(port)
    try:
        cfg = Path(os.environ.get("APPDATA", "")) / "FreeCAD" / "aibridge.json"
        return int(json.loads(cfg.read_text(encoding="utf-8")).get("port", 9890))
    except Exception:
        return 9890


async def _bridge_reachable() -> bool:
    """Fast check that FreeCAD's bridge accepts connections (avoids spawning for nothing)."""
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", _bridge_port()), 1.5)
    except (OSError, asyncio.TimeoutError):
        return False
    w.close()
    return True


class _Client:
    def __init__(self) -> None:
        self._session: Any = None
        self._runner: asyncio.Task | None = None
        self._stop: asyncio.Event | None = None
        self._lock = asyncio.Lock()

    def _command(self) -> tuple[str, list[str]]:
        if not SERVER_DIR.is_dir():
            raise ToolError("freecad_mcp_unavailable", "The FreeCAD connector isn't installed.",
                            "Check that the 01-freecad-mcp folder is next to this project.")
        uv = shutil.which("uv")
        if not uv:
            raise ToolError("freecad_mcp_unavailable", "I can't start the FreeCAD connector because uv is missing.",
                            "Install uv, then try again.")
        return uv, ["--directory", str(SERVER_DIR), "run", "freecad-ai-mcp"]

    async def _run(self, ready: asyncio.Future) -> None:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        try:
            cmd, args = self._command()
            async with stdio_client(StdioServerParameters(command=cmd, args=args)) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    self._stop = asyncio.Event()
                    self._session = session
                    if not ready.done():
                        ready.set_result(None)
                    await self._stop.wait()
        except BaseException as exc:  # noqa: BLE001 - surfaced through `ready`
            if not ready.done():
                ready.set_exception(exc if isinstance(exc, Exception) else RuntimeError(str(exc)))
            if not isinstance(exc, Exception):
                raise
        finally:
            self._session = None

    async def _ensure(self) -> Any:
        async with self._lock:
            if self._session is not None and self._runner and not self._runner.done():
                return self._session
            ready: asyncio.Future = asyncio.get_running_loop().create_future()
            self._runner = asyncio.create_task(self._run(ready))
            try:
                await asyncio.wait_for(asyncio.shield(ready), START_TIMEOUT)
            except ToolError:
                raise
            except Exception as exc:  # timeout or spawn failure
                self._runner.cancel()
                self._runner = None
                raise ToolError("freecad_mcp_unavailable", "I couldn't start the FreeCAD connector.",
                                "Try again, or check the logs.") from exc
            return self._session

    async def call(self, name: str, args: dict | None = None, timeout: float = QUICK_TIMEOUT) -> dict:
        if not await _bridge_reachable():
            raise ToolError("freecad_not_running", *NOT_RUNNING)
        session = await self._ensure()
        try:
            res = await asyncio.wait_for(session.call_tool(name, args or {}), timeout)
        except asyncio.TimeoutError as exc:
            raise ToolError("freecad_timeout", "FreeCAD took too long to answer.",
                            "Check FreeCAD isn't showing a dialog.") from exc
        except ToolError:
            raise
        except Exception as exc:
            self._session = None  # force a restart next time
            raise ToolError("freecad_mcp_unavailable", "I lost the connection to the FreeCAD connector.",
                            "Try again.") from exc
        text = " ".join(getattr(c, "text", "") for c in res.content if getattr(c, "type", "") == "text").strip()
        data = res.structured_content if isinstance(res.structured_content, dict) else None
        if res.is_error:
            code = ((data or {}).get("error") or {}).get("code", "")
            if code == "FREECAD_UNREACHABLE":
                raise ToolError("freecad_not_running", *NOT_RUNNING)
            first = text.lstrip("✗ ").splitlines()[0] if text else "FreeCAD reported an error."
            hint = ((data or {}).get("error") or {}).get("hint")
            raise ToolError("freecad_error", first, hint or "Check the request and try again.")
        return {"summary": text.split("\n✓")[0], "data": data}

    async def close(self) -> None:
        if self._stop:
            self._stop.set()
        if self._runner:
            try:
                await asyncio.wait_for(self._runner, 3)
            except Exception:
                self._runner.cancel()
        self._runner = None


_client = _Client()


async def close_client() -> None:
    await _client.close()


def _unwrap(data: dict | None) -> dict:
    """Tool results may nest the payload under 'data' or 'result'."""
    data = data or {}
    for key in ("data", "result"):
        if isinstance(data.get(key), dict):
            return data[key]
    return data


@tool(
    "freecad_status",
    "Check whether FreeCAD is running and connected, and which document is open. Use this to answer "
    "'which project is open in FreeCAD?'.",
    title="Checking FreeCAD",
)
async def freecad_status(ctx: ToolContext) -> dict:
    ping = _unwrap((await _client.call("ping")).get("data"))
    state = _unwrap((await _client.call("get_design_state")).get("data"))
    doc = state.get("document")
    if not doc:
        doc = ping.get("document")
    if isinstance(doc, str):
        doc = {"name": doc, "label": doc}
    return {
        "ok": True,
        "running": True,
        "freecad_version": ping.get("freecad_version"),
        "open_documents": [doc] if doc else [],
        "active_document": (doc or {}).get("label") or (doc or {}).get("name"),
        "file": (doc or {}).get("file"),
        "modified": (doc or {}).get("modified"),
    }


@tool(
    "freecad_list_objects",
    "List objects (name, type, label) in FreeCAD's active document. Returns at most 30.",
    title="Listing FreeCAD objects",
)
async def freecad_list_objects(ctx: ToolContext) -> dict:
    state = _unwrap((await _client.call("get_design_state")).get("data"))
    if not state.get("document"):
        raise ToolError("freecad_no_document", "No document is open in FreeCAD.",
                        "Ask me to create a new document.")
    items = [{"name": p.get("name"), "type": p.get("type"), "label": p.get("label") or p.get("name")}
             for p in (state.get("parts") or []) + (state.get("other_objects") or [])]
    return {"ok": True, "total": len(items), "objects": items[:30], "truncated": len(items) > 30}


@tool(
    "freecad_call",
    "Call any tool of the FreeCAD server by name with a JSON object of arguments. Available tools: "
    f"{SERVER_TOOLS}. Use freecad_status first. Changes are undoable (undo tool).",
    properties={
        "tool": {"type": "string", "description": "FreeCAD server tool name, e.g. create_box"},
        "arguments": {"type": "object", "description": "Arguments for that tool"},
    },
    required=["tool"],
    title=lambda a: f"FreeCAD: {a.get('tool', '')}",
)
async def freecad_call(ctx: ToolContext, tool: str, arguments: dict | None = None) -> dict:  # noqa: A002
    names = {n.strip() for n in SERVER_TOOLS.split(",")}
    if tool not in names:
        raise ToolError("freecad_unknown_tool", f"FreeCAD has no tool called {tool}.",
                        "Pick one from the list in the tool description.")
    res = await _client.call(tool, arguments or {}, timeout=CALL_TIMEOUT)
    return {"ok": True, "summary": res["summary"], "data": res["data"]}
