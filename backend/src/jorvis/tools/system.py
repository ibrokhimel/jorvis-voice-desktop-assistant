"""System & media tools: volume, media keys, status, theme, lock screen, timers/reminders."""

from __future__ import annotations

import asyncio
import ctypes
import re
import subprocess
import time
from datetime import datetime, timedelta

from ..timers import SERVICE
from . import ToolContext, ToolError, tool

# ---------------------------------------------------------------- volume


def _com_call(fn):
    """Run fn() with COM initialised on the current (worker) thread."""
    import comtypes

    comtypes.CoInitialize()
    try:
        return fn()
    finally:
        comtypes.CoUninitialize()


def _endpoint():
    from pycaw.pycaw import AudioUtilities

    try:
        return AudioUtilities.GetSpeakers().EndpointVolume
    except Exception as e:  # noqa: BLE001
        raise ToolError("no_audio", "I can't find an audio output device.",
                        "Check that speakers or headphones are connected.") from e


def read_volume() -> dict:
    def go():
        ep = _endpoint()
        return {"percent": round(ep.GetMasterVolumeLevelScalar() * 100), "muted": bool(ep.GetMute())}

    return _com_call(go)


def write_volume(percent: int | None = None, mute: bool | None = None) -> dict:
    def go():
        ep = _endpoint()
        if percent is not None:
            ep.SetMasterVolumeLevelScalar(max(0, min(100, percent)) / 100.0, None)
        if mute is not None:
            ep.SetMute(1 if mute else 0, None)
        return {"percent": round(ep.GetMasterVolumeLevelScalar() * 100), "muted": bool(ep.GetMute())}

    return _com_call(go)


@tool("get_volume", "Read the current speaker volume and whether it is muted.", title="Check volume")
async def get_volume(ctx: ToolContext) -> dict:
    return {"ok": True, **await asyncio.to_thread(read_volume)}


def _volume_title(a: dict) -> str:
    only_mute = a.get("percent") is None and a.get("change") is None
    if a.get("mute") is True and only_mute:
        return "Mute"
    if a.get("mute") is False and only_mute:
        return "Unmute"
    if a.get("percent") is not None:
        return f"Volume {round(a['percent'])}%"
    if a.get("change") is not None:
        return "Volume up" if a["change"] > 0 else "Volume down"
    return "Set volume"


@tool(
    "set_volume",
    "Change the speaker volume. Give an absolute percent (0-100), or a relative change "
    "(-100..100, e.g. -10 = quieter), and/or mute true/false.",
    {
        "percent": {"type": "number", "description": "Absolute volume 0-100."},
        "change": {"type": "number", "description": "Relative change -100..100."},
        "mute": {"type": "boolean", "description": "true to mute, false to unmute."},
    },
    title=_volume_title,
)
async def set_volume(ctx: ToolContext, percent: float | None = None, change: float | None = None,
                     mute: bool | None = None) -> dict:
    if percent is None and change is None and mute is None:
        raise ToolError("bad_args", "Tell me a volume level, a change, or mute.")
    if percent is not None and not 0 <= percent <= 100:
        raise ToolError("bad_args", "Volume must be between 0 and 100.")
    if change is not None and not -100 <= change <= 100:
        raise ToolError("bad_args", "Volume change must be between -100 and 100.")
    target = None
    if percent is not None:
        target = round(percent)
    elif change is not None:
        cur = (await asyncio.to_thread(read_volume))["percent"]
        target = max(0, min(100, cur + round(change)))
    state = await asyncio.to_thread(write_volume, target, mute)
    return {"ok": True, **state}


# ---------------------------------------------------------------- media keys

MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def media_vk(action: str) -> int:
    try:
        return MEDIA_KEYS[(action or "").strip().lower()]
    except KeyError:
        raise ToolError("bad_args", f"I don't know the media action '{action}'.",
                        "Use play_pause, next, previous or stop.") from None


def _press(vk: int) -> None:
    import win32api
    import win32con

    win32api.keybd_event(vk, 0, 0, 0)
    win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)


_MEDIA_TITLES = {"play_pause": "Play / pause", "next": "Next track", "previous": "Previous track",
                 "stop": "Stop media"}


@tool(
    "media",
    "Control whatever media is playing (music, video): play_pause, next, previous or stop.",
    {"action": {"type": "string", "enum": list(MEDIA_KEYS)}},
    ["action"],
    title=lambda a: _MEDIA_TITLES.get(a.get("action", ""), "Media key"),
)
async def media(ctx: ToolContext, action: str) -> dict:
    vk = media_vk(action)
    await asyncio.to_thread(_press, vk)
    return {"ok": True, "action": action.strip().lower(),
            "note": "Key sent. I can't see whether a player responded."}


# ---------------------------------------------------------------- status


def parse_wlan(text: str) -> dict:
    """Parse `netsh wlan show interfaces` output."""
    ssid = signal = None
    for line in text.splitlines():
        m = re.match(r"\s*([A-Za-z ]+?)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1).strip().lower(), m.group(2).strip()
        if key == "ssid" and val:
            ssid = val
        elif key == "signal" and val[:-1].isdigit() and val.endswith("%"):
            signal = int(val[:-1])
    if ssid:
        return {"connected": True, "ssid": ssid, "signal_percent": signal}
    return {"connected": False}


def _wifi() -> dict:
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                             timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001
        return {"connected": False, "note": "Couldn't check Wi-Fi."}
    if out.returncode != 0 or not out.stdout.strip():
        return {"connected": False, "note": "No Wi-Fi adapter found."}
    return parse_wlan(out.stdout)


def _status_sync() -> dict:
    import psutil

    bat = psutil.sensors_battery()
    battery = ({"present": True, "percent": round(bat.percent), "plugged_in": bool(bat.power_plugged)}
               if bat else {"present": False, "note": "no battery"})
    now = datetime.now()
    return {
        "ok": True,
        "battery": battery,
        "wifi": _wifi(),
        "time": now.strftime("%H:%M"),
        "date": now.strftime("%A %d %B %Y"),
        "cpu_percent": round(psutil.cpu_percent(interval=0.3)),
        "ram_used_percent": round(psutil.virtual_memory().percent),
    }


@tool("system_status", "Report battery, Wi-Fi, local time, CPU and memory use.", title="Check system status")
async def system_status(ctx: ToolContext) -> dict:
    return await asyncio.to_thread(_status_sync)


# ---------------------------------------------------------------- theme

THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def theme_value(mode: str) -> int:
    m = (mode or "").strip().lower()
    if m not in ("dark", "light"):
        raise ToolError("bad_args", "Theme must be dark or light.")
    return 0 if m == "dark" else 1


def _apply_theme(mode: str) -> str:
    import winreg

    value = theme_value(mode)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        try:
            prev = "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
        except FileNotFoundError:
            prev = "light"
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, value)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, value)
    hwnd_broadcast, wm_settingchange, smto_abortifhung = 0xFFFF, 0x001A, 0x0002
    res = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(hwnd_broadcast, wm_settingchange, 0, "ImmersiveColorSet",
                                             smto_abortifhung, 2000, ctypes.byref(res))
    return prev


@tool(
    "set_theme",
    "Switch Windows between dark mode and light mode.",
    {"mode": {"type": "string", "enum": ["dark", "light"]}},
    ["mode"],
    title=lambda a: f"{str(a.get('mode', '')).capitalize()} theme",
)
async def set_theme(ctx: ToolContext, mode: str) -> dict:
    theme_value(mode)
    prev = await asyncio.to_thread(_apply_theme, mode)
    return {"ok": True, "mode": mode.strip().lower(), "previous_mode": prev}


# ---------------------------------------------------------------- lock


@tool("lock_screen", "Lock the computer (asks the user to confirm first).", title="Lock screen")
async def lock_screen(ctx: ToolContext) -> dict:
    async def do() -> dict:
        ok = await asyncio.to_thread(ctypes.windll.user32.LockWorkStation)
        if not ok:
            raise ToolError("lock_failed", "Windows wouldn't lock the screen.")
        return {"ok": True, "locked": True}

    return await ctx.ask_confirmation("Lock the computer now?", [], do)


# ---------------------------------------------------------------- timers / reminders

MIN_SECONDS, MAX_SECONDS = 1, 24 * 3600


def _fmt_duration(sec: float) -> str:
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m != 1 else ''}")
    if s and not h:
        parts.append(f"{s} second{'s' if s != 1 else ''}")
    return " ".join(parts) or "0 seconds"


def describe_due(due: float, now: float | None = None) -> str:
    now = time.time() if now is None else now
    clock = datetime.fromtimestamp(due).strftime("%H:%M:%S" if due - now < 120 else "%H:%M")
    return f"in {_fmt_duration(due - now)}, at {clock}"


_CLOCK_RE = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?\s*$|^\s*(\d{1,2}):(\d{2})\s*$", re.I)


def parse_clock(text: str, now: datetime | None = None) -> datetime:
    """'14:35', '2:35 pm', '9 am' -> next such local time (tomorrow if already past)."""
    now = now or datetime.now()
    m = _CLOCK_RE.match(text or "")
    bad = ToolError("bad_time", f"I couldn't understand the time '{text}'.", "Say it like 14:30 or 2:30 pm.")
    if not m:
        raise bad
    if m.group(4) is not None:
        hour, minute = int(m.group(4)), int(m.group(5))
        if hour > 23 or minute > 59:
            raise bad
    else:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= hour <= 12 or minute > 59:
            raise bad
        hour = hour % 12 + (12 if m.group(3).lower() == "p" else 0)
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    return due


def _check_duration(seconds: float) -> None:
    if seconds < MIN_SECONDS:
        raise ToolError("bad_duration", "A timer must be at least one second.")
    if seconds > MAX_SECONDS:
        raise ToolError("bad_duration", "A timer can be at most 24 hours.")


@tool(
    "set_timer",
    "Start a countdown timer. Give minutes and/or seconds, and an optional label.",
    {"minutes": {"type": "number"}, "seconds": {"type": "number"}, "label": {"type": "string"}},
    title="Set timer",
)
async def set_timer(ctx: ToolContext, minutes: float | None = None, seconds: float | None = None,
                    label: str | None = None) -> dict:
    total = (minutes or 0) * 60 + (seconds or 0)
    _check_duration(total)
    due = time.time() + total
    t = SERVICE.add(label or "Timer", due, "timer")
    return {"ok": True, "id": t["id"], "label": t["label"], "due": describe_due(due)}


@tool(
    "set_reminder",
    "Remind the user of something. Give either 'at' (24h 'HH:MM' or 'h:mm am/pm', local time; "
    "tomorrow if already past) or 'in_minutes'.",
    {"text": {"type": "string"}, "at": {"type": "string"}, "in_minutes": {"type": "number"}},
    ["text"],
    title="Set reminder",
)
async def set_reminder(ctx: ToolContext, text: str, at: str | None = None,
                       in_minutes: float | None = None) -> dict:
    if not (text or "").strip():
        raise ToolError("bad_args", "What should I remind you about?")
    if at:
        due = parse_clock(at).timestamp()
    elif in_minutes is not None:
        due = time.time() + in_minutes * 60
    else:
        raise ToolError("bad_args", "When should I remind you?", "Give a clock time or a number of minutes.")
    _check_duration(due - time.time())
    t = SERVICE.add(text.strip(), due, "reminder")
    return {"ok": True, "id": t["id"], "text": t["label"], "due": describe_due(due)}


@tool("list_timers", "List active timers and reminders.", title="List timers")
async def list_timers(ctx: ToolContext) -> dict:
    items = [{"id": t["id"], "kind": t["kind"], "label": t["label"],
              "remaining": _fmt_duration(t["remaining"]),
              "at": datetime.fromtimestamp(t["due"]).strftime("%H:%M")}
             for t in SERVICE.list()]
    return {"ok": True, "count": len(items), "timers": items}


@tool(
    "cancel_timer",
    "Cancel a timer or reminder by its id (like t1) or label.",
    {"which": {"type": "string"}},
    ["which"],
    title="Cancel timer",
)
async def cancel_timer(ctx: ToolContext, which: str) -> dict:
    t = SERVICE.cancel(which)
    if not t:
        raise ToolError("not_found", f"I couldn't find a timer called '{which}'.",
                        "Use list_timers to see them.")
    return {"ok": True, "cancelled": t["label"], "id": t["id"]}
