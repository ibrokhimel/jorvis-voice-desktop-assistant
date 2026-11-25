"""App and window tools: launch allow-listed apps, open URLs, inspect open windows."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from . import ToolContext, ToolError, tool

FREECAD_CANDIDATES = [
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
]


def _find_freecad() -> str | None:
    exe = shutil.which("FreeCAD") or shutil.which("freecad")
    if exe:
        return exe
    for base in FREECAD_CANDIDATES:
        if base.exists():
            for d in sorted(base.glob("FreeCAD*"), reverse=True):
                for name in ("bin/FreeCAD.exe", "bin/freecad.exe"):
                    if (d / name).exists():
                        return str(d / name)
    return None


APPS = {
    "explorer": lambda: subprocess.Popen(["explorer.exe"]),
    "notepad": lambda: subprocess.Popen(["notepad.exe"]),
    "browser": lambda: webbrowser.open("about:blank"),
    "calculator": lambda: subprocess.Popen(["calc.exe"]),
}


@tool(
    "launch_app",
    "Start a desktop application. Allowed: explorer, notepad, browser, calculator, freecad.",
    {"name": {"type": "string", "enum": ["explorer", "notepad", "browser", "calculator", "freecad"]}},
    ["name"],
    title=lambda a: f"Launch {a.get('name', 'app').capitalize()}",
)
async def launch_app(ctx: ToolContext, name: str) -> dict:
    key = name.lower().strip()
    if key == "freecad":
        from .freecad import _bridge_reachable

        if await _bridge_reachable():
            return {"ok": True, "launched": "FreeCAD", "note": "FreeCAD was already running and connected."}
        exe = _find_freecad()
        if not exe:
            raise ToolError("not_installed", "FreeCAD doesn't seem to be installed on this computer.",
                            "Install FreeCAD 1.x and try again.")
        subprocess.Popen([exe])
        # FreeCAD needs ~10-30 s before its AI bridge accepts connections; wait so the next
        # freecad_* call in the same request works. Cancellable (Stop) at every poll.
        for waited in range(0, 60, 2):
            await ctx.progress(f"Waiting for FreeCAD to start ({waited}s)")
            if await _bridge_reachable():
                return {"ok": True, "launched": "FreeCAD", "bridge": "connected"}
            await asyncio.sleep(2)
        return {"ok": True, "launched": "FreeCAD", "bridge": "not connected yet",
                "note": "FreeCAD opened but its AI bridge isn't reachable. Is the AI Bridge addon installed?"}
    if key not in APPS:
        raise ToolError("not_allowed", f"I'm not set up to launch '{name}'.",
                        "I can open Explorer, Notepad, the browser, Calculator or FreeCAD.")
    APPS[key]()
    return {"ok": True, "launched": key}


@tool(
    "open_url",
    "Open a web page in the default browser. Give either a full https URL or a search query.",
    {
        "url": {"type": "string", "description": "https:// URL to open."},
        "search_query": {"type": "string", "description": "Alternatively, a query to open as a web search."},
    },
    title=lambda a: "Open browser",
)
async def open_url(ctx: ToolContext, url: str | None = None, search_query: str | None = None) -> dict:
    if search_query and not url:
        url = f"https://www.google.com/search?q={quote_plus(search_query)}"
    if not url:
        raise ToolError("bad_args", "I need a link or something to search for.")
    if urlparse(url).scheme not in {"http", "https"}:
        raise ToolError("bad_url", "I only open http and https links.")
    webbrowser.open(url)
    return {"ok": True, "opened": url}


def _visible_windows() -> list[tuple[int, str, str]]:
    import psutil
    import win32gui
    import win32process

    out: list[tuple[int, str, str]] = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title and title not in {"Program Manager", "Jorvis"}:
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    proc = psutil.Process(pid).name()
                except Exception:
                    proc = "?"
                out.append((hwnd, title, proc))

    win32gui.EnumWindows(cb, None)
    return out


@tool(
    "list_windows",
    "List the application windows currently open on the desktop (title and program). Use this to tell the user what's open, e.g. which FreeCAD project.",
    title="Check open windows",
)
async def list_windows(ctx: ToolContext) -> dict:
    wins = _visible_windows()
    return {"ok": True, "windows": [{"title": t, "program": p} for _, t, p in wins[:40]]}


@tool(
    "focus_window",
    "Bring an open window to the front by (part of) its title.",
    {"title": {"type": "string"}},
    ["title"],
    title=lambda a: f"Switch to {a.get('title', 'window')}",
)
async def focus_window(ctx: ToolContext, title: str) -> dict:
    import win32con
    import win32gui

    needle = title.lower()
    for hwnd, t, _ in _visible_windows():
        if needle in t.lower():
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass  # Windows may refuse focus stealing; the window is still restored.
            return {"ok": True, "focused": t}
    raise ToolError("not_found", f"I don't see a window called '{title}'.")
