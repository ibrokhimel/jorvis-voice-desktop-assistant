# Jorvis — Voice-Controlled Desktop Assistant (Task 2)

**Status:** working end-to-end on Windows 11 (voice loop, 42 desktop/system/web/screen/FreeCAD tools plus Google Search grounding, confirmations, optional YOLO mode, barge-in, cancellation, a pull-down panel with typed prompts and session history). 106 unit tests pass; 9 synthesized-speech scenarios passed on 2026-11-25, and the panel was checked in the real app with real mouse and keyboard input. Run from source; no installer. Presentation video: `demo/jorvis-presentation.mp4` (embedded below); automated screen recording: `demo/jorvis-demo.mp4`; a live demo with a human voice is still to be recorded.

## What it is

Jorvis is a push-to-talk voice assistant that lives in a black, Dynamic-Island-style pill at the top of the screen. You hold a key, speak, and Jorvis answers out loud while performing real actions on the PC: finding, reading, summarizing, saving, organizing and deleting files, opening folders, apps and web pages, researching the web, and querying FreeCAD. It chains several actions from one instruction, keeps conversational context for follow-ups ("read it"), can be interrupted mid-sentence or mid-task, asks for confirmation before sensitive operations, and explains failures in plain language. The island always shows whether it is listening, thinking, speaking, acting or waiting for you. The island can also be pulled with the mouse like a physical object (rubber band and springs): a short pull shows the last reply, and a long pull opens a panel with the session history, a text field for typing instead of talking, quick controls, running timers and files Jorvis just made.

## Demo

**Presentation video** (1 min 39 s): what Jorvis is, how it shows its state, the tools, confirmations, the pull-down panel and the testing. Narration by Gemini text-to-speech, background music "Meditating Beat" (FreePD, CC0), built with Remotion ([`demo/presentation/`](demo/presentation/)).

<video src="demo/jorvis-presentation.mp4" controls muted width="100%"></video>

*If the player does not load, open [`demo/jorvis-presentation.mp4`](demo/jorvis-presentation.mp4) directly.*

- Script: [demo/DEMO_SCRIPT.md](demo/DEMO_SCRIPT.md) (3-5 minutes, covers every brief requirement).
- Full screen-recorded run: [`demo/jorvis-demo.mp4`](demo/jorvis-demo.mp4) (2 min 27 s, automated). The real app on a real desktop, driven by **synthesized** voice commands through the dev-only `/driver` socket (`backend/scripts/record_demo.py`). The soundtrack holds the actual audio exchanged: the synthesized commands and Jorvis's Gemini voice, placed as the island plays them. For this recording, file steps were slowed to 800 ms so the spoken "Stop" visibly lands mid-task. It shows: most recent file, follow-up summary, saving a document, organize → confirm card → "yes" → "Stop" (cancelled after 6/11 files), barge-in + redirect, declining a delete (that run also showed a failed step: the drafts had already been moved), and a missing-file answer.
- A narrated live demo with a human voice is still to be recorded.
- Sample files: `demo/sample-files/` (regenerate with `demo/make_samples.py`).

## Setup and run

Prerequisites: Windows 11, [uv](https://docs.astral.sh/uv/), Node.js 20+, a microphone and speakers/headset, a Gemini API key (Google AI Studio). Internet is required.

```powershell
copy .env.example .env
# edit .env and set GEMINI_API_KEY=<your key>   (.env is git-ignored)
powershell -ExecutionPolicy Bypass -File start.ps1
```

`start.ps1` runs `uv sync`, `npm ci` and the Electron build on first run, then starts the island, which spawns the Python backend.

Optional: reset or regenerate the sample files.

```powershell
cd backend; uv run python ../demo/make_samples.py
```

Usage:
- **Hold Ctrl+Space** (default) and speak; release to send. Or **click the island** to talk, click again to send.
- Change the key from the tray icon: Ctrl+Space, Right Alt, Right Ctrl, F8, F9, Insert, Scroll Lock.
- **Esc** or the on-screen **Stop** button cancels running work. Saying "stop" does the same.
- Pressing the key while Jorvis speaks cuts it off so you can give a new instruction.
- Confirmation: say "yes"/"no", or press the Yes/No buttons on the card.
- **Pull the island down** with the mouse (hold on the pill or the header and drag). A short pull (about 20 px) shows "Release to open" and then the last reply. A long pull (about 150 px), or pulling again while the reply is open, shows "Release for panel" and opens the panel. **Flick up** to close one level; **Esc** also closes the panel. A drag stretches the island along one axis only (down: taller, sideways: wider) and springs back with a small wobble.
- **Panel:** history of this session (what you said, the actions taken, Jorvis's reply; copy and "hear again" buttons on each reply); a "Message Jorvis" field (Enter sends, the talk button starts a voice turn instead, **+** or drag and drop attaches a file by path); round header buttons for **Stop**, **Mute microphone**, **YOLO** and **New session** (forgets the conversation and starts a fresh Gemini session); a microphone menu; cards for running timers (live countdown, cancel) and for files Jorvis saved or renamed (open); and one suggestion based on the app in front. History is kept in memory only. The window takes the keyboard only while the panel is open and hands it back to the previous window when it closes.
- **Tray, "YOLO mode (skip confirmations)"**: off by default, persisted. When on, an amber "YOLO" badge shows in the expanded header and an amber dot on the pill; actions that would ask first run at once. Deletes still go to the Recycle Bin.
- **Tray, Microphone menu**: lists all inputs (including virtual mics such as MicStream or AudioRelay); falls back to the Windows default if the chosen one disappears.

Configuration (all optional, in `.env`): `JORVIS_MODEL`, `JORVIS_VOICE` (Aoede or Kore), `JORVIS_TOOL_MODE`, `JORVIS_STEP_DELAY_MS`, `JORVIS_PORT`.

FreeCAD demo: needs FreeCAD 1.x running with the AI Bridge addon from `../01-freecad-mcp`.

## Architecture

```
 ┌──────────── Electron island (TypeScript + React) ────────────┐
 │ main: transparent always-on-top window, tray, global hotkey   │
 │       (uiohook-napi), click-through, spawns backend           │
 │ renderer: state machine, orb/glow, captions, steps, confirm,  │
 │       pull gesture + panel (history, typed prompt, controls)  │
 │       mic capture (echo cancel) -> PCM16 16 kHz               │
 │       speaker queue PCM16 24 kHz (instant flush on barge-in)  │
 └──────────────────────────────┬────────────────────────────────┘
                                │ ws://127.0.0.1:8765
                                │ binary audio + JSON events
 ┌──────────────────────────────▼────────────────────────────────┐
 │ Python asyncio backend (jorvis)                               │
 │  live.py     Gemini Live session, voice and typed turns       │
 │  tasks.py    cancellable tool tasks                           │
 │  confirm.py  two-phase ConfirmGate                            │
 │  paths.py    PathGuard allowlist                              │
 │  tools/      files, docs, apps, control, freecad              │
 └───────┬───────────────────────────┬───────────────┬───────────┘
         │ WebSocket (TLS)           │ Win32 / shell │ MCP stdio
 ┌───────▼────────┐        ┌─────────▼──────┐   ┌────▼──────────────────┐
 │ Gemini Live API│        │ Explorer,      │   │ ../01-freecad-mcp     │
 │ (native audio, │        │ Notepad,       │   │ freecad-ai-mcp server │
 │ Google Search) │        │ browser, files │   │ -> FreeCAD AI Bridge  │
 └────────────────┘        └────────────────┘   └───────────────────────┘
```

Tools exposed to the model: 42, plus Gemini's built-in Google Search for web research. The API key never leaves the backend.

| Group | Tools |
|-------|-------|
| Files and documents | `find_files`, `open_folder`, `open_file`, `read_document`, `save_markdown`, `create_folder`, `rename_file`, `move_files`, `organize_folder`, `delete_files` |
| Apps and windows | `launch_app`, `open_url`, `list_windows`, `focus_window`, `window_action` (minimize, maximize, restore, snap left/right, bring to front), `close_window` (asks first), `launch_installed_app` (any Start-menu or Store app, fuzzy name; index of about 156 apps warmed at startup), `list_installed_apps` |
| System and media | `get_volume`, `set_volume`, `media` (play/pause, next, previous, stop), `system_status` (battery, Wi-Fi, time, CPU, RAM), `set_theme` (dark/light), `lock_screen` (asks first), `set_timer`, `set_reminder`, `list_timers`, `cancel_timer` |
| Typing and clipboard | `type_text` (Unicode into the active or named window; refuses password fields and Jorvis itself), `press_keys` (shortcuts; Alt+F4, Ctrl+W, Ctrl+Shift+W, Win+L ask first; Ctrl+Alt+Del refused), `read_clipboard`, `write_clipboard` |
| Web | `read_web_page` (blocks private/loopback IPs, 15k character cap), `read_browser_page` (URL of the active Edge/Chrome tab), `open_tabs` (at most 6) |
| Screen | `look_at_screen` (in-memory screenshot of the active window or screen, at most 1280 px JPEG, never written to disk), `read_window_text` (UI Automation text of a window) |
| FreeCAD | `freecad_status`, `freecad_list_objects`, `freecad_call` |
| Control | `cancel_task`, `confirm_action` |

When a timer or reminder is due, the island shows a bell step and Jorvis announces it.

## Research summary

Full notes: [docs/research.md](docs/research.md). We compared speech-to-speech models (Gemini Live, OpenAI Realtime), a classic STT + LLM + TTS pipeline, and local models (faster-whisper, Piper). Gemini Live was chosen: one low-latency socket gives audio in/out, transcripts, barge-in and tool calling. For the UI we reviewed several open-source Dynamic-Island apps (eIsland, windows-dynamic-island, Ripple, WinLand, DynamicWin); none is a voice-assistant shell, and the closest are GPL or release-only, so we built our own Electron island. FreeCAD is reached through the MCP server built in task 01.

## Technical decisions

Full ADR list: [docs/decisions.md](docs/decisions.md). Highlights:
- Gemini Live native audio (`gemini-3.8-live`), `v1beta` API version required for Live.
- Push-to-talk with manual activity start/end; `START_OF_ACTIVITY_INTERRUPTS` gives barge-in.
- Tool calls are `NON_BLOCKING` with `WHEN_IDLE` scheduling, so Jorvis keeps talking while tools run.
- Two-phase ConfirmGate: a sensitive tool first returns `needs_confirmation`; approval only counts after the user takes a new turn, or via the on-screen button.
- Fast-path voice "stop": a regex on the live transcript cancels tasks immediately (the model alone took about 3 s).
- PathGuard allowlist (samples, Downloads, Documents, Desktop); files are never overwritten; delete goes to the Recycle Bin.
- Mic is captured in Chromium to get echo cancellation; the island is click-through outside the pill.

## UI/UX decisions

Full notes: [docs/ux.md](docs/ux.md). A black pill attached to the top screen edge with a Siri-style gradient rim, a reactive orb, live captions, a step list with spinner/check/cross, an amber confirmation card, a Stop button, subtle earcons, a tray menu, text labels for every state (not colour alone), reduced-motion support and `aria-live` status. Interaction design: the island follows the pointer like an object (iOS-style rubber band, underdamped spring-back, a Dynamic-Island squircle outline with Apple-style continuous corners, a liquid rim that is pulled toward the cursor), captions are shown sentence by sentence with the spoken words lit, and a pull-down panel (layout after the ChatGPT/Claude composer, iOS Control Center toggles and Live Activity cards, icons from Lucide) gives a keyboard path and session history without leaving the island. Push-to-talk was chosen over always-listening for exact turn edges, no echo false-triggers and privacy.

## Testing and verification

Full evidence: [docs/testing.md](docs/testing.md). 106 unit tests (`cd backend; uv run pytest -q`; was 28 before the 2026-11-25 feature expansion), a model probe, a synthesized-speech end-to-end run against the real backend and Gemini, an image probe, and an input smoke test for the Electron app. The feature expansion added 9 passing voice scenarios (snap window, volume, system status, timer, type text, read web page, look at screen, clipboard, open Paint) and a silent-clip check; see [docs/testing.md](docs/testing.md) and `docs/evidence/e2e-run-2026-11-25-features.txt`. The pull-down panel was checked in the real app with real mouse drags and keyboard input (open by pull, typed prompt answered, typed timer created, New session, Esc returns the keyboard to the previous window, hover text appears and disappears); see the "Pull-down panel" section of [docs/testing.md](docs/testing.md). Verified scenarios: list/summarize follow-up, decline delete, confirm and organize 10 files, stop mid-organize, barge-in redirect, missing-file failure, real hotkey/click turns, and FreeCAD status/create/list.

## Existing software, libraries and services

| Name | Version | Role | Own or external |
|------|---------|------|-----------------|
| Gemini Live API (`gemini-3.8-live`) | preview | Speech-to-speech model, transcription, tool calling, Google Search | External service |
| google-genai | 3.6.1 | Python SDK for Gemini Live | External |
| mcp (Python SDK) | 2.3.0 | MCP stdio client to the FreeCAD server | External |
| websockets | 17.4 | UI to backend socket | External |
| pypdf | 7.1.1 | PDF text extraction | External |
| python-docx | 1.2.0 | DOCX text extraction | External |
| send2trash | 2.2.0 | Delete to Recycle Bin | External |
| python-dotenv | 1.2.4 | Load `.env` | External |
| psutil, pywin32 | 7.2.2, 312 | Process/window control, known folders | External |
| pytest, pytest-asyncio | 9.2.0, 1.5.0 | Tests | External (dev) |
| fpdf2 | 2.9.0+ | Generate sample files (dev) | External (dev) |
| pillow | 13.0.0+ | Screenshot downscale/JPEG encode (runtime now) | External (HPND) |
| pycaw, comtypes | latest at install | Windows volume control (Core Audio) | External (permissive) |
| uiautomation | latest at install | UI Automation: window text, browser URL | External (permissive) |
| trafilatura | latest at install | Web page text extraction | External (permissive) |
| mss | latest at install | In-memory screen capture | External (permissive) |
| httpx | latest at install | HTTP client for `read_web_page` | External (BSD) |
| Electron | ^45.4.1 | Desktop shell | External |
| electron-vite / Vite | ^6.0.0 / ^8.3.8 | Build tooling | External |
| React / React DOM | ^19.3.1 | Renderer UI | External |
| motion | ^14.14.0 | Spring animations (content swaps) | External |
| lucide-react ([Lucide](https://lucide.dev) icons) | 0.516.0 | Icons in the panel (ISC licence, free for commercial use) | External |
| uiohook-napi | ^1.5.5 | Global key down/up for push-to-talk | External |
| TypeScript | ^5.9.3 | Language | External |
| uv, Node.js | n/a | Tooling | External |
| FreeCAD + AI Bridge addon, freecad-ai-mcp | 1.1.4 (tested) | CAD target, from task 01 | Own (task 01) + external FreeCAD |
| Jorvis backend, island UI (shape, springs, WebGL liquid, captions, pull gesture, panel), protocol, tools, prompts, tests, demo scripts, browser playground (`app/playground/island.html`) | 0.1.0 | Everything else in this folder | Own work |

All new libraries use permissive licences. Exact versions are in `backend/uv.lock`. Versions are from `backend/pyproject.toml`, `backend/uv.lock` and `app/package.json`; `^` ranges resolve via `app/package-lock.json`.

## Own work vs external

Own work: the architecture, the Electron island (window handling, state machine, squircle shape and spring physics, WebGL liquid rim, captions, pull gesture, panel, steps, confirm card, earcons, tray, click-through), the Python backend (Live session handling, task manager, ConfirmGate, PathGuard, all tools, FreeCAD MCP client, prompts), the protocol, tests, demo files and docs. External: the libraries and services in the table; model weights and speech come from Gemini. No code was copied from the reviewed Dynamic-Island projects; they were studied for ideas only. The corner-smoothing maths follows the published Figma/figma-squircle algorithm; the panel layout follows common chat-composer patterns (ChatGPT, Claude) and iOS conventions; icons are Lucide. AI-assisted development (Claude Code) was used; the author is expected to explain every part.

## Limitations

- Windows-only; English-only.
- Needs internet and a Gemini API key; the Live model is a preview.
- Spoken "yes"/"no" takes about 2-3 s to resolve (the button is instant).
- Occasional model quirks: markup leaking into transcripts, replies glued together.
- The stop fast-path is keyword-based (stop, cancel, abort, wait, hold on, never mind).
- Tool steps are paced at 350 ms so Stop can land mid-task; bulk operations are slightly slower than necessary.
- FreeCAD requires FreeCAD running plus the task-01 AI Bridge addon.
- Session memory is not persisted across restarts (by design).
- No installer; run from source.
- The global hook cannot suppress the hotkey: Right Alt may toggle app menus, Ctrl+Space may toggle an IME.
- Not yet a git repository. The demo video is automated (synthesized voice) and predates the pull gesture and the panel; a narrated live demo is still to be recorded.
- Single (primary) monitor only.
- Timers and reminders are in memory only; they are lost when the backend restarts.
- Wi-Fi status parses `netsh` output, which works on English Windows only.
- `type_text` and `press_keys` use SendInput, which cannot reach elevated (administrator) apps.
- When you ask Jorvis to look at the screen, the screenshot is sent to Google's Gemini API (kept in memory, never saved locally). `read_window_text` avoids this for text.
- YOLO mode skips confirmations; use it only on a controlled machine.
- Caption karaoke timing is estimated from audio and text arrival, not from word timestamps.
- Panel limits: history is this session only (memory); an attached file is sent to the model as a path, so Jorvis can only act on it inside the allowed folders; "hear again" keeps the audio of the last six replies in memory; the pull gesture and the panel need a mouse (no touch or keyboard shortcut to open the panel yet).
- The island window must take keyboard focus while the panel is open; the previous window gets it back through a synthetic Alt tap and `SetForegroundWindow`, which Windows can refuse in rare cases.
- Not yet verified live: karaoke timing against real Gemini speech, hover-pause of caption collapse, `read_browser_page` against a live browser, YOLO end-to-end by voice (unit-tested only), dropping a file on the panel, the microphone menu with several devices, and "hear again" playback.

## Next steps

- Local wake word and an open-mic mode toggle.
- Faster yes/no fast-path (like the stop fast-path).
- More apps: Office, mail with confirmation.
- Installer: electron-builder + PyInstaller.
- Multi-monitor placement.
- Persist timers across restarts.
- Locale-independent Wi-Fi status.
- Verify the not-yet-live items above in a narrated demo.
- Opt-in persistent history (past sessions list in the panel).
- A keyboard shortcut and touch support for opening the panel.
- Proactive screen context (the screenshot tool exists; suggestions could use it).
