"""Screen understanding: let Jorvis look at the screen (vision) or read a window's text (UI Automation).

`look_at_screen` captures a screenshot in memory, downscales it and parks it here; the Live session
(live.py) attaches it to the conversation as an image right before the tool's answer, so the model
answers from what it sees. Screenshots are never written to disk or logs.
"""

from __future__ import annotations

import asyncio
import io

from . import ToolContext, ToolError, tool

MAX_SIDE = 1280
_PENDING: dict[str, bytes] = {}  # task_id -> JPEG, picked up by live.py


def take_image(task_id: str) -> bytes | None:
    return _PENDING.pop(task_id, None)


def _foreground_rect() -> tuple[tuple[int, int, int, int], str]:
    import win32gui

    hwnd = win32gui.GetForegroundWindow()
    title = win32gui.GetWindowText(hwnd) if hwnd else ""
    if not hwnd or title in ("", "Jorvis", "Program Manager"):
        raise ToolError("no_window", "There's no active window to look at.",
                        "Click the window you mean, or ask me to look at the whole screen.")
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    if right - left < 40 or bottom - top < 40:
        raise ToolError("no_window", "The active window is minimized or too small to see.")
    return (left, top, right, bottom), title


def _capture(target: str) -> tuple[bytes, str, tuple[int, int]]:
    import mss
    from PIL import Image

    with (mss.MSS() if hasattr(mss, "MSS") else mss.mss()) as sct:
        if target == "active_window":
            (l, t, r, b), label = _foreground_rect()
            mon = {"left": l, "top": t, "width": r - l, "height": b - t}
        else:
            mon = sct.monitors[1]  # primary screen
            label = "the whole screen"
        shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue(), label, img.size


@tool(
    "look_at_screen",
    "Take a screenshot and look at it (vision). Use for questions about what is visible: 'what's on my screen', "
    "'what does this chart show', 'which button should I press'. For reading text (errors, documents, dialogs) "
    "prefer read_window_text first. target: active_window (default) or screen.",
    {
        "target": {"type": "string", "enum": ["active_window", "screen"]},
        "question": {"type": "string", "description": "What the user wants to know about the screen."},
    },
    title="Looking at your screen",
)
async def look_at_screen(ctx: ToolContext, target: str = "active_window", question: str = "") -> dict:
    try:
        jpeg, label, size = await asyncio.to_thread(_capture, target)
    except ToolError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ToolError("capture_failed", "I couldn't take a screenshot.", str(e)[:120]) from e
    _PENDING[ctx.task_id] = jpeg
    return {
        "ok": True,
        "looked_at": label,
        "image": f"A {size[0]}x{size[1]} screenshot of {label} is attached to the conversation right before this "
                 "result. Answer the user's question from it in one or two spoken sentences.",
        "question": question,
    }


def _window_text(title: str | None, limit: int) -> tuple[str, str]:
    import uiautomation as auto
    import win32gui

    with auto.UIAutomationInitializerInThread():
        if title:
            needle = title.lower()
            hwnd = 0

            def cb(h, _):
                nonlocal hwnd
                if not hwnd and win32gui.IsWindowVisible(h):
                    t = win32gui.GetWindowText(h)
                    if t and t != "Jorvis" and needle in t.lower():
                        hwnd = h

            win32gui.EnumWindows(cb, None)
            if not hwnd:
                raise ToolError("not_found", f"I don't see a window called '{title}'.")
        else:
            hwnd = win32gui.GetForegroundWindow()
        name = win32gui.GetWindowText(hwnd)
        if name in ("", "Jorvis"):
            raise ToolError("no_window", "There's no active window to read.")
        root = auto.ControlFromHandle(hwnd)
        parts: list[str] = []
        seen: set[str] = set()
        size = 0
        for control, _depth in auto.WalkControl(root, includeTop=True, maxDepth=25):
            if size > limit:
                break
            if control.ControlTypeName in ("ButtonControl", "MenuItemControl", "ScrollBarControl", "ThumbControl"):
                continue
            text = ""
            try:
                if control.ControlTypeName in ("EditControl", "DocumentControl"):
                    vp = control.GetValuePattern()
                    text = vp.Value if vp else ""
                    if not text:
                        tp = control.GetTextPattern()
                        text = tp.DocumentRange.GetText(limit) if tp else ""
            except Exception:  # noqa: BLE001
                text = ""
            text = (text or control.Name or "").strip()
            if text and text not in seen and len(text) > 1:
                seen.add(text)
                parts.append(text)
                size += len(text)
        return name, "\n".join(parts)[:limit]


@tool(
    "read_window_text",
    "Read the text shown in a window (the active one by default, or one whose title contains `title`) using "
    "accessibility APIs. Best for error messages, dialogs, documents and web pages. Exact text, no screenshot.",
    {"title": {"type": "string", "description": "Part of the window title; omit for the active window."}},
    title=lambda a: f"Reading {a.get('title') or 'the active window'}",
)
async def read_window_text(ctx: ToolContext, title: str | None = None) -> dict:
    name, text = await asyncio.wait_for(asyncio.to_thread(_window_text, title, 15000), timeout=8)
    if not text.strip():
        raise ToolError("no_text", f"I can't read any text in {name}.",
                        "I can look at it as a screenshot instead.")
    return {"ok": True, "window": name, "text": text, "truncated": len(text) >= 15000}
