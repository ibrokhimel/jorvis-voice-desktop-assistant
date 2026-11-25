"""Typing, keyboard shortcuts and clipboard tools (Windows, ctypes SendInput)."""

from __future__ import annotations

import asyncio
import ctypes
import time
from ctypes import wintypes

from . import ToolContext, ToolError, tool
from .apps import _visible_windows

MAX_TYPE_CHARS = 5000
CHUNK = 40
CHUNK_DELAY = 0.012
CLIP_CAP = 15_000

# ------------------------------------------------------------------ key table

VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN = 0x10, 0x11, 0x12, 0x5B
VK_RETURN, VK_TAB = 0x0D, 0x09

MODIFIERS = {"ctrl": VK_CONTROL, "control": VK_CONTROL, "shift": VK_SHIFT,
             "alt": VK_MENU, "win": VK_LWIN, "windows": VK_LWIN, "super": VK_LWIN}
NAMED = {
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
}
EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, VK_LWIN}
SUPPORTED_HELP = ("modifiers ctrl/shift/alt/win; letters a-z; digits 0-9; f1-f24; enter, esc, tab, "
                  "space, backspace, delete, home, end, pageup, pagedown, up/down/left/right")


def parse_keys(keys: str) -> list[int]:
    """'ctrl+shift+t' -> [VK_CONTROL, VK_SHIFT, 0x54]. Modifiers first, one main key last."""
    if not isinstance(keys, str) or not keys.strip():
        raise ToolError("bad_keys", "No keys given.", f"Supported: {SUPPORTED_HELP}.")
    mods: list[int] = []
    main: list[int] = []
    for raw in keys.lower().replace(" ", "").split("+"):
        if not raw:
            raise ToolError("bad_keys", f"Could not read '{keys}'.", f"Supported: {SUPPORTED_HELP}.")
        if raw in MODIFIERS:
            vk = MODIFIERS[raw]
            if vk not in mods:
                mods.append(vk)
        elif raw in NAMED:
            main.append(NAMED[raw])
        elif len(raw) == 1 and raw.isascii() and raw.isalpha():
            main.append(ord(raw.upper()))
        elif len(raw) == 1 and raw.isascii() and raw.isdigit():
            main.append(ord(raw))
        elif raw[0] == "f" and raw[1:].isdigit() and 1 <= int(raw[1:]) <= 24:
            main.append(0x70 + int(raw[1:]) - 1)
        else:
            raise ToolError("bad_keys", f"I don't know the key '{raw}'.", f"Supported: {SUPPORTED_HELP}.")
    if len(main) > 1:
        raise ToolError("bad_keys", "Only one non-modifier key per combo is supported.",
                        f"Supported: {SUPPORTED_HELP}.")
    if not main and not mods:
        raise ToolError("bad_keys", "No keys given.", f"Supported: {SUPPORTED_HELP}.")
    return mods + main


_RISKY = {
    frozenset({"alt", "f4"}): "close the active window or app",
    frozenset({"ctrl", "w"}): "close the current tab or document",
    frozenset({"ctrl", "shift", "w"}): "close the whole window",
    frozenset({"win", "l"}): "lock the computer",
}
_REFUSED = frozenset({"ctrl", "alt", "delete"})
_CANON = {"control": "ctrl", "windows": "win", "super": "win", "escape": "esc", "del": "delete"}


def classify_keys(keys: str) -> tuple[str, str | None]:
    """Return ('refuse'|'confirm'|'ok', reason)."""
    parts = frozenset(_CANON.get(p, p) for p in keys.lower().replace(" ", "").split("+"))
    if parts == _REFUSED:
        return "refuse", "Ctrl+Alt+Delete is handled by Windows itself and cannot be sent by software."
    if parts in _RISKY:
        return "confirm", _RISKY[parts]
    return "ok", None


# ------------------------------------------------------------------ SendInput

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x1
KEYEVENTF_KEYUP = 0x2
KEYEVENTF_UNICODE = 0x4
ULONG_PTR = ctypes.c_size_t


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _key_event(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    return _INPUT(INPUT_KEYBOARD, _INPUTUNION(ki=_KEYBDINPUT(vk, scan, flags, 0, 0)))


def _send(events: list[_INPUT]) -> None:
    if not events:
        return
    arr = (_INPUT * len(events))(*events)
    user32 = ctypes.windll.user32
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    sent = user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))
    if sent != len(events):
        raise ToolError("input_blocked",
                        "Windows blocked the keystrokes (the target app may be running as administrator).",
                        "Try a window that is not elevated.")


def _vk_events(vk: int, up: bool) -> _INPUT:
    flags = (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0) | (KEYEVENTF_KEYUP if up else 0)
    return _key_event(vk=vk, flags=flags)


def _text_events(text: str) -> list[_INPUT]:
    out: list[_INPUT] = []
    data = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-16-le")
    units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
    for u in units:
        if u == 0x0A:
            out += [_vk_events(VK_RETURN, False), _vk_events(VK_RETURN, True)]
        elif u == 0x09:
            out += [_vk_events(VK_TAB, False), _vk_events(VK_TAB, True)]
        else:
            out += [_key_event(scan=u, flags=KEYEVENTF_UNICODE),
                    _key_event(scan=u, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    return out


# ------------------------------------------------------------------ windows / safety

def _fg_title() -> tuple[int, str]:
    import win32gui

    hwnd = win32gui.GetForegroundWindow()
    return hwnd, (win32gui.GetWindowText(hwnd) if hwnd else "")


def _same_root(a: int, b: int) -> bool:
    if a == b:
        return True
    ga = ctypes.windll.user32.GetAncestor
    ga.restype = wintypes.HWND
    return bool(a and b and ga(a, 2) == ga(b, 2))


def _focus_hwnd(hwnd: int) -> bool:
    import win32con
    import win32gui
    import win32process

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.05)
    if _same_root(win32gui.GetForegroundWindow(), hwnd):
        return True
    # Windows refused: attach to the foreground thread's input queue and retry.
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    fg = win32gui.GetForegroundWindow()
    cur = k32.GetCurrentThreadId()
    fg_tid = win32process.GetWindowThreadProcessId(fg)[0] if fg else 0
    tgt_tid = win32process.GetWindowThreadProcessId(hwnd)[0]
    attached = []
    try:
        for tid in {fg_tid, tgt_tid}:
            if tid and tid != cur and u32.AttachThreadInput(cur, tid, True):
                attached.append(tid)
        try:
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
    finally:
        for tid in attached:
            u32.AttachThreadInput(cur, tid, False)
    time.sleep(0.1)
    return _same_root(win32gui.GetForegroundWindow(), hwnd)


async def _focus_by_title(window: str) -> str:
    needle = window.lower()
    for hwnd, title, _ in _visible_windows():
        if needle in title.lower():
            if not await asyncio.to_thread(_focus_hwnd, hwnd):
                raise ToolError("focus_failed", f"Windows would not let me switch to '{title}'.",
                                "Ask the user to click that window, then try again.")
            return title
    raise ToolError("not_found", f"I don't see a window called '{window}'.",
                    "Call list_windows to see what is open.")


def _is_password_focused() -> bool:
    """True only if we positively detect a password field; any error means unknown (allow)."""
    try:
        import uiautomation as auto

        ctl = auto.GetFocusedControl()
        if ctl is None:
            return False
        try:
            if ctl.Element.CurrentIsPassword:
                return True
        except Exception:
            pass
        try:
            state = ctl.GetLegacyIAccessiblePattern().State
            if state & 0x20000000:  # STATE_SYSTEM_PROTECTED
                return True
        except Exception:
            pass
    except Exception:
        return False
    return False


def _check_target(window_title: str | None) -> str:
    """Refuse unsafe targets; return the foreground window title."""
    _, title = _fg_title()
    if title.strip().lower() == "jorvis":
        raise ToolError("wrong_target", "Jorvis itself has focus, so keys would go nowhere useful.",
                        "Pass the window parameter, or ask the user to click the target app.")
    if _is_password_focused():
        raise ToolError("password_field", "The focused field is a password box, so I won't type there.",
                        "Ask the user to type the password themselves.")
    return title


# ------------------------------------------------------------------ tools

@tool(
    "type_text",
    "Type text into the focused app as if on the keyboard (works in any app). Use window to focus a "
    "window first by part of its title. Newlines press Enter. Never types into password fields.",
    {"text": {"type": "string", "description": "Text to type (max 5000 characters)."},
     "window": {"type": "string", "description": "Optional part of the target window's title."}},
    ["text"],
    title=lambda a: "Typing text" + (f" in {a['window']}" if a.get("window") else ""),
)
async def type_text(ctx: ToolContext, text: str, window: str | None = None) -> dict:
    if not text:
        raise ToolError("empty", "There is no text to type.")
    if len(text) > MAX_TYPE_CHARS:
        raise ToolError("too_long", f"That is {len(text)} characters; the limit is {MAX_TYPE_CHARS}.",
                        "Split it into smaller pieces.")
    if window:
        await _focus_by_title(window)
    title = _check_target(window)
    events = _text_events(text)
    per = CHUNK * 2 * 2  # events per chunk (down+up per char; newline/tab are also 2)
    for i in range(0, len(events), per):
        _send(events[i:i + per])
        await asyncio.sleep(CHUNK_DELAY)  # cancellation point
    return {"ok": True, "typed_chars": len(text), "window": title}


async def _press(vks: list[int]) -> None:
    mods, main = vks[:-1], vks[-1:]
    if vks and vks[-1] in MODIFIERS.values():  # modifiers only, e.g. "win"
        mods, main = vks, []
    ev = [_vk_events(v, False) for v in mods]
    for v in main:
        ev += [_vk_events(v, False), _vk_events(v, True)]
    ev += [_vk_events(v, True) for v in reversed(mods)]
    _send(ev)


@tool(
    "press_keys",
    "Press a keyboard shortcut or key, e.g. 'ctrl+s', 'ctrl+shift+t', 'alt+tab', 'win+d', 'f5', "
    "'enter', 'esc'. Closing shortcuts (alt+f4, ctrl+w) and locking ask the user first. "
    "Optional window focuses a window by title first.",
    {"keys": {"type": "string", "description": "Combo joined by '+'."},
     "window": {"type": "string", "description": "Optional part of the target window's title."}},
    ["keys"],
    title=lambda a: f"Pressing {a.get('keys', 'keys')}",
)
async def press_keys(ctx: ToolContext, keys: str, window: str | None = None) -> dict:
    verdict, reason = classify_keys(keys)
    if verdict == "refuse":
        raise ToolError("not_allowed", reason or "That combo cannot be sent.")
    vks = parse_keys(keys)

    async def do() -> dict:
        if window:
            await _focus_by_title(window)
        title = _check_target(window)
        await _press(vks)
        return {"ok": True, "pressed": keys, "window": title}

    if verdict == "confirm":
        target = window or _fg_title()[1] or "the active window"
        return await ctx.ask_confirmation(
            f"Press {keys}? This will {reason}.", [f"Keys: {keys}", f"Target: {target}"], do)
    return await do()


def _open_clipboard(retries: int = 8):
    import win32clipboard

    for i in range(retries):
        try:
            win32clipboard.OpenClipboard()
            return win32clipboard
        except Exception:
            time.sleep(0.05 * (i + 1))
    raise ToolError("clipboard_busy", "The clipboard is locked by another program.", "Try again in a moment.")


@tool("read_clipboard", "Read the text currently on the clipboard.", title="Reading clipboard")
async def read_clipboard(ctx: ToolContext) -> dict:
    def read() -> dict:
        wc = _open_clipboard()
        try:
            if wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT):
                text = wc.GetClipboardData(wc.CF_UNICODETEXT)
            elif not wc.EnumClipboardFormats(0):
                return {"ok": True, "empty": True, "text": "", "note": "The clipboard is empty."}
            else:
                return {"ok": True, "empty": False, "text": "",
                        "note": "The clipboard holds something that is not text (image or files)."}
        finally:
            wc.CloseClipboard()
        out = {"ok": True, "empty": not text, "text": text[:CLIP_CAP]}
        if len(text) > CLIP_CAP:
            out.update(truncated=True, total_chars=len(text))
        return out

    return await asyncio.to_thread(read)


@tool("write_clipboard", "Put text on the clipboard (replaces what was there).",
      {"text": {"type": "string"}}, ["text"], title="Copying to clipboard")
async def write_clipboard(ctx: ToolContext, text: str) -> dict:
    def write() -> None:
        wc = _open_clipboard()
        try:
            wc.EmptyClipboard()
            wc.SetClipboardData(wc.CF_UNICODETEXT, text)
        finally:
            wc.CloseClipboard()

    await asyncio.to_thread(write)
    return {"ok": True, "chars": len(text)}
