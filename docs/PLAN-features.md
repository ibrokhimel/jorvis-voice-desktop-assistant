# More capabilities — plan

Status: implemented 2026-11-25 (42 tools, 101 unit tests at the time; 106 with the panel, 9 voice scenarios passed; see [testing.md](testing.md)). Deadline 2026-11-29 23:59 UTC+5.

## Decisions (2026-11-25)
- Add **all five groups**: screen understanding, window & app control, system & media, typing & shortcuts, web reading.
- Safety: **confirm risky actions** by default + a **YOLO mode** switch (tray, off by default) that skips confirmations.
- Scope: **everything selected**, built in the order below so each step is usable on its own.

## Today
19 tools + Google Search: files (open/find/create/rename/move/organize/delete), documents (read PDF/DOCX/TXT/MD, save Markdown),
apps (5 allow-listed apps, open URL, list/focus windows), FreeCAD (status/list/~20 commands), control (cancel, confirm).

## New tools

### 1. Window & app control (`tools/windows.py`)
| Tool | What | Confirm |
|---|---|---|
| `window_action(title, action)` | minimize, maximize, restore, snap_left, snap_right, bring_to_front | no |
| `close_window(title)` | graceful close (WM_CLOSE) — the app may still ask to save | **yes** (unsaved work) |
| `launch_app(name)` | any installed app: Start-menu shortcuts + Store apps (`Get-StartApps`), fuzzy match ("open spotify", "start word") | no |
| `list_apps(query)` | which installed apps match | no |
- Win32 (`win32gui`) for window ops; snapping = `ShowWindow` + `SetWindowPos` to half of the monitor work area (no synthetic Win-key presses).

### 2. System & media (`tools/system.py`)
| Tool | What | Confirm |
|---|---|---|
| `set_volume(percent \| change, mute)` / `get_volume` | master volume via Core Audio (`pycaw`) | no |
| `media(action)` | play_pause, next, previous, stop (media virtual keys) | no |
| `system_status()` | battery %, charging, Wi-Fi name/signal, time, CPU/RAM | no |
| `set_theme(dark\|light)` | Windows app/system theme (registry + broadcast) | no |
| `set_timer(seconds, label)` / `set_reminder(at, text)` / `list_timers` / `cancel_timer` | session timers; when due: island expands with a bell, earcon, Jorvis says it | no |
| `lock_screen()` | `LockWorkStation` | **yes** |

### 3. Typing, shortcuts & clipboard (`tools/input.py`)
| Tool | What | Confirm |
|---|---|---|
| `type_text(text, window?)` | types into the focused (or named) window with Unicode `SendInput`; the island never takes focus, so the user's app stays the target | no (dictation) |
| `press_keys(keys)` | shortcuts like `ctrl+s`, `ctrl+t`, `alt+tab`; Alt+F4/Ctrl+W go through `close_window` rules | risky combos only |
| `read_clipboard()` / `write_clipboard(text)` | text clipboard | no |
- Refuses to type into password fields (UI Automation `IsPassword`) and into Jorvis itself.

### 4. Web reading (`tools/web.py`)
| Tool | What |
|---|---|
| `read_web_page(url)` | fetch + main-text extraction (`trafilatura`), capped ~15 000 chars, returns title + text + source |
| `read_browser_page()` | URL of the active Edge/Chrome tab (UI Automation address bar) → `read_web_page` |
| `open_tabs(urls \| queries)` | open several results at once |
- Combines with existing tools: "summarize this page and save it" = `read_browser_page` → `save_markdown`.

### 5. Screen understanding (`tools/screen.py`)
| Tool | What |
|---|---|
| `look_at_screen(target: active_window \| screen, question?)` | screenshot (Jorvis's own window excluded), downscaled to ≤1280 px JPEG, sent to the Live session as an image; the model answers from it |
| `read_window_text(title?)` | text of a window via UI Automation (exact text for errors, dialogs, documents) — preferred when the question is about text |
- Privacy: only on request, visible step "Looking at your screen", image never written to disk or logs.
- Risk: confirm with a probe that `gemini-3.8-live` accepts images over the Live socket (realtime `video` blob or client content); fallback = one `generateContent` call with the image (gemini-flash) and the answer returned as the tool result.

## YOLO mode
- Tray: **YOLO mode (skip confirmations)** checkbox, off by default, remembered.
- Island: small amber "YOLO" tag on the pill/expanded header while on, so it is never on by accident.
- ConfirmGate auto-approves (`source: "yolo"`, logged). Deletes still go to the Recycle Bin (reversible).
- Prompt tells the model it may act without asking when YOLO is on; the step list still shows every action.

## UI
- New step titles/icons per tool (e.g. "Snapping Chrome left", "Volume 40 %", "Typing into Notepad", "Reading example.com").
- Timer/reminder due: island expands with a bell glyph + amber rim pulse, Jorvis speaks, Stop dismisses.
- Screen look: step "Looking at your screen" while capturing.

## Prompt & safety
- System instruction: when to use each group; prefer `read_window_text` over screenshots for text; announce before typing;
  never type passwords; ask before closing windows, locking, or anything sent outside the PC.
- PathGuard unchanged; web fetch only http/https, size/time limits, no file:// or local network addresses.

## Tests & verification
- Unit tests per tool (Win32/COM calls behind thin wrappers; real calls where harmless: volume get/set-restore, clipboard round-trip, window snap of a test Notepad).
- Live probe for image input.
- New synthesized-speech e2e clips: snap/minimize, volume + media, timer, dictation into Notepad, read web page + save, "what's on my screen".
- Real-app smoke, demo-mode states for timer/reminder, docs (README tool table, decisions ADR, testing evidence).

## Order & effort (≈ 2 days of work)
1. YOLO mode + confirmation tiers (0.5 h)
2. Window & app control (2 h)
3. System & media + timers/reminders (3 h)
4. Typing, shortcuts, clipboard (2 h)
5. Web reading (1.5 h)
6. Screen understanding incl. probe/fallback (3 h)
7. Prompt, UI states, tests, e2e clips, docs (4 h)

Steps 2–5 are independent and can be built in parallel by Sonnet subagents against a shared spec (tool registry API,
ToolError, confirmation helper), then integrated and reviewed here.

## New dependencies
`pycaw` + `comtypes` (volume), `uiautomation` (window text, password check, browser URL), `trafilatura` (web text),
`mss` (fast screenshots), `httpx` (fetch). All permissive licences; listed in README.
