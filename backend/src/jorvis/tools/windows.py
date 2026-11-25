"""Window management and launching of any installed app (Win32, no synthetic key presses)."""

from __future__ import annotations

import asyncio
import difflib
import json
import os
import subprocess
import threading
from pathlib import Path

from . import ToolContext, ToolError, tool
from .apps import _visible_windows

# ------------------------------------------------------------------ pure helpers
Rect = tuple[int, int, int, int]  # left, top, right, bottom


def half_rect(work: Rect, side: str) -> Rect:
    """Left or right half of a monitor work area, as (left, top, right, bottom)."""
    l, t, r, b = work
    mid = l + (r - l) // 2
    if side == "left":
        return (l, t, mid, b)
    if side == "right":
        return (mid, t, r, b)
    raise ValueError(f"side must be left or right, got {side!r}")


def _norm(s: str) -> str:
    return " ".join(s.lower().replace(".exe", "").split())


def rank_matches(query: str, names: list[str], min_ratio: float = 0.75) -> list[str]:
    """Names matching query, best first: exact > startswith > contains > fuzzy ratio."""
    q = _norm(query)
    if not q:
        return []
    scored: list[tuple[float, str]] = []
    seen: set[str] = set()
    for name in names:
        n = _norm(name)
        if n in seen:
            continue
        seen.add(n)
        if n == q:
            score = 4.0
        elif n.startswith(q):
            score = 3.0 - min(len(n) - len(q), 100) / 1000
        elif q in n:
            score = 2.0 - min(len(n) - len(q), 100) / 1000
        else:
            ratio = difflib.SequenceMatcher(None, q, n).ratio()
            if ratio < min_ratio:
                # also compare against single words ("chrome" vs "google chrome")
                ratio = max((difflib.SequenceMatcher(None, q, w).ratio() for w in n.split()), default=0.0)
            if ratio < min_ratio:
                continue
            score = ratio
        scored.append((score, name))
    scored.sort(key=lambda x: -x[0])
    return [n for _, n in scored]


def closest_names(query: str, names: list[str], n: int = 3) -> list[str]:
    q = _norm(query)
    uniq = list(dict.fromkeys(names))
    scored = sorted(((difflib.SequenceMatcher(None, q, _norm(x)).ratio(), x) for x in uniq), reverse=True)
    return [x for r, x in scored[:n] if r >= 0.3]


# ------------------------------------------------------------------ window lookup
def _find_windows(title: str) -> list[tuple[int, str, str]]:
    needle = title.lower().strip()
    stem = needle.removesuffix(".exe")
    out = []
    for hwnd, t, proc in _visible_windows():  # EnumWindows order = Z-order, top first
        if t.strip().lower() == "jorvis":
            continue
        if needle in t.lower() or (stem and stem in proc.lower().removesuffix(".exe")):
            out.append((hwnd, t, proc))
    return out


def _pick(title: str) -> tuple[int, str, str, int]:
    found = _find_windows(title)
    if not found:
        raise ToolError("not_found", f"I don't see a window called '{title}'.",
                        "Check what's open first, or open the app.")
    return (*found[0], len(found))


def _snap(hwnd: int, side: str) -> None:
    import win32api
    import win32con
    import win32gui

    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    mon = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
    work = win32api.GetMonitorInfo(mon)["Work"]
    l, t, r, b = half_rect(tuple(work), side)
    win32gui.SetWindowPos(hwnd, 0, l, t, r - l, b - t,
                          win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW)


def _apply(hwnd: int, action: str) -> None:
    import win32con
    import win32gui

    if action == "minimize":
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
    elif action == "maximize":
        win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    elif action == "restore":
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    elif action in ("snap_left", "snap_right"):
        _snap(hwnd, action.removeprefix("snap_"))
    elif action == "bring_to_front":
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass  # Windows may refuse focus stealing; the window is still restored.
    else:
        raise ToolError("bad_args", f"I don't know the window action '{action}'.")


ACTIONS = ["minimize", "maximize", "restore", "snap_left", "snap_right", "bring_to_front"]
_DONE = {
    "minimize": "Minimized", "maximize": "Maximized", "restore": "Restored",
    "snap_left": "Snapped to the left half", "snap_right": "Snapped to the right half",
    "bring_to_front": "Brought to the front",
}


@tool(
    "window_action",
    "Minimize, maximize, restore, snap to the left or right half of the screen, or bring to the front "
    "an open window. Find it by part of its title or its program name (e.g. 'chrome', 'notepad').",
    {
        "title": {"type": "string", "description": "Part of the window title or program name."},
        "action": {"type": "string", "enum": ACTIONS},
    },
    ["title", "action"],
    title=lambda a: f"{str(a.get('action', 'move')).replace('_', ' ').capitalize()} {a.get('title', 'window')}",
)
async def window_action(ctx: ToolContext, title: str, action: str) -> dict:
    if action not in ACTIONS:
        raise ToolError("bad_args", f"I don't know the window action '{action}'.",
                        "Use minimize, maximize, restore, snap_left, snap_right or bring_to_front.")
    hwnd, t, proc, count = await asyncio.to_thread(_pick, title)
    try:
        await asyncio.to_thread(_apply, hwnd, action)
    except ToolError:
        raise
    except Exception as e:
        raise ToolError("window_failed", f"I couldn't change that window: {e}",
                        "The window may belong to a program running with higher rights.")
    out = {"ok": True, "window": t, "program": proc, "action": action, "summary": f"{_DONE[action]}: {t}"}
    if count > 1:
        out["note"] = f"{count} windows matched; I used the most recently active one."
    return out


@tool(
    "close_window",
    "Close an open window by part of its title. Always asks the user to confirm first.",
    {"title": {"type": "string", "description": "Part of the window title or program name."}},
    ["title"],
    title=lambda a: f"Close {a.get('title', 'window')}",
)
async def close_window(ctx: ToolContext, title: str) -> dict:
    hwnd, t, proc, count = await asyncio.to_thread(_pick, title)

    async def do_close() -> dict:
        import win32con
        import win32gui

        if not win32gui.IsWindow(hwnd):
            return {"ok": True, "closed": t, "note": "It was already closed."}
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return {"ok": True, "closed": t, "note": "Asked it to close; it may still ask to save."}

    return await ctx.ask_confirmation(
        f"Close {t}? Unsaved work may be lost or the app may ask to save.",
        [f"Window: {t}", f"Program: {proc}"],
        do_close,
    )


# ------------------------------------------------------------------ installed apps index
_index: list[tuple[str, str, str]] | None = None  # (name, kind, target)
_index_lock = threading.Lock()


def _start_menu_dirs() -> list[Path]:
    dirs = []
    for var in ("ProgramData", "APPDATA"):
        base = os.environ.get(var)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def _build_index() -> list[tuple[str, str, str]]:
    entries: dict[str, tuple[str, str, str]] = {}
    for d in _start_menu_dirs():
        if not d.exists():
            continue
        for lnk in d.rglob("*.lnk"):
            name = lnk.stem
            if "uninstall" in name.lower():
                continue
            entries.setdefault(name.lower(), (name, "lnk", str(lnk)))
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = json.loads(proc.stdout) if proc.stdout.strip() else []
        if isinstance(data, dict):
            data = [data]
        for item in data:
            name, appid = item.get("Name"), item.get("AppID")
            if not name or not appid or "uninstall" in name.lower():
                continue
            entries.setdefault(name.lower(), (name, "store", appid))
    except Exception:
        pass  # Start Menu shortcuts alone are still useful.
    return sorted(entries.values(), key=lambda e: e[0].lower())


def _get_index() -> list[tuple[str, str, str]]:
    global _index
    with _index_lock:
        if _index is None:
            _index = _build_index()
        return _index


def _launch_entry(entry: tuple[str, str, str]) -> None:
    _, kind, target = entry
    if kind == "lnk":
        os.startfile(target)  # noqa: S606
    else:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"])


@tool(
    "launch_installed_app",
    "Open any app installed on this computer by name (e.g. 'Spotify', 'Word', 'Paint', 'Chrome'). "
    "The name can be approximate.",
    {"name": {"type": "string", "description": "App name, approximate is fine."}},
    ["name"],
    title=lambda a: f"Open {a.get('name', 'app')}",
)
async def launch_installed_app(ctx: ToolContext, name: str) -> dict:
    index = await asyncio.to_thread(_get_index)
    names = [e[0] for e in index]
    hits = rank_matches(name, names)
    if not hits:
        close = closest_names(name, names)
        raise ToolError("not_found", f"I couldn't find an installed app called '{name}'.",
                        ("Did you mean " + ", ".join(close) + "?") if close else None)
    entry = next(e for e in index if e[0] == hits[0])
    try:
        await asyncio.to_thread(_launch_entry, entry)
    except Exception as e:
        raise ToolError("launch_failed", f"I found {entry[0]} but couldn't start it: {e}")
    return {"ok": True, "launched": entry[0]}


@tool(
    "list_installed_apps",
    "Search the apps installed on this computer by name. Returns up to 15 names.",
    {"query": {"type": "string", "description": "Part of an app name. Empty lists a sample."}},
    title=lambda a: f"Search apps: {a.get('query', '')}".rstrip(": "),
)
async def list_installed_apps(ctx: ToolContext, query: str = "") -> dict:
    index = await asyncio.to_thread(_get_index)
    names = [e[0] for e in index]
    matches = rank_matches(query, names) if query.strip() else names
    return {"ok": True, "apps": matches[:15], "total_matches": len(matches)}
