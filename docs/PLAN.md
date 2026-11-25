# Jorvis — Build Plan

Task 2: real-time voice-controlled desktop assistant.
Plan date: 2026-11-24. Deadline: 2026-11-29 23:59 (UTC+5).

---

## 1. Product summary

**Jorvis** is a Siri-style voice assistant for Windows 11. It lives in a black **Dynamic-Island pill** at the
top centre of the screen. Hold the push-to-talk key and speak. Jorvis answers out loud in a warm female voice
and performs real desktop actions: files, documents, Explorer, Notepad, the browser, web research and (later) FreeCAD.
While it works, the island expands and shows live captions and a step list.
Press the key again at any time to cut it off and give a new instruction.

## 2. Decisions log

All product/taste decisions below were made by the user on 2026-11-24.

| # | Topic | Decision |
|---|-------|----------|
| D1 | AI / voice engine | Gemini Live API (native audio), user's Gemini key |
| D2 | UI shell | Own Dynamic-Island overlay in Electron (not a fork) |
| D3 | Look | Solid black pill + animated Siri gradient glow on the rim + fluid voice orb |
| D4 | Name | **Jorvis** |
| D5 | Voice | Warm female: `Aoede` (default), `Kore` as alternative |
| D6 | Language | English only |
| D7 | Activation | Hotkey or click on the island |
| D8 | Turn mode | **Push-to-talk**: hold to speak, release to send |
| D9 | Barge-in | Pressing the key while Jorvis speaks/works stops its voice at once. Spoken "stop" / "do X instead" cancels or redirects the task. Esc and the Stop button also cancel. |
| D10 | Hotkey | Configurable from the tray; default **Right Alt** |
| D11 | Visibility | Always-visible small pill + system tray icon |
| D12 | Sounds | Subtle earcons (listen-start, done, error, confirm); mutable from the tray |
| D13 | Text on island | Live captions (last 1–2 lines, both sides) + action step list |
| D14 | Confirmation required | Delete files; move/rename many files (bulk / organize) |
| D15 | File scope | `demo/sample-files`, Downloads, Documents, Desktop. Everything else blocked. |
| D16 | Apps | File Explorer, Notepad (default text editor), default browser |
| D17 | Saved documents | Markdown (`.md`) |
| D18 | Memory | Session only (survives reconnects, reset on app restart) |
| D19 | FreeCAD | Included after task 01's MCP server exists (stretch) |
| D20 | Delivery | Run from source with one `start.ps1` script |

Engineering defaults chosen by me (can be changed):
- **Overwrite policy:** confirmation was not required for overwrites. To stay safe without asking,
  Jorvis never silently overwrites: it saves as `name (2).md` and says so.
- **Frontend:** Electron + Vite + React + TypeScript; Framer Motion for spring animations; Canvas/WebGL for the glow + orb.
- **Backend:** Python 3.13 with uv, asyncio, `google-genai` SDK.

## 3. Architecture

```
┌───────────────────── Electron main process (TS) ─────────────────────┐
│ • Island window: transparent, frameless, always-on-top, click-through │
│   outside the pill, top-centre of the primary display                 │
│ • Tray: hotkey picker, voice, mute sounds, open logs, quit            │
│ • Global key hook (uiohook-napi): key-down / key-up for push-to-talk  │
│ • Spawns + supervises the Python backend                               │
└──────────────┬─────────────────────────────────────────────────────────┘
               │ IPC
┌──────────────▼──────────── Renderer (React) ──────────────────────────┐
│ • State machine → island size, glow, orb, captions, steps, confirm card│
│ • Mic: getUserMedia (echoCancellation, noiseSuppression) → AudioWorklet│
│   → PCM16 mono 16 kHz frames (only while key held)                     │
│ • Speaker: PCM16 24 kHz playback queue, instant flush on barge-in      │
│ • Earcons: synthesized with WebAudio (no asset licensing)              │
└──────────────┬─────────────────────────────────────────────────────────┘
               │ WebSocket ws://127.0.0.1:<port>  (binary audio + JSON events)
┌──────────────▼──────────── Python backend (asyncio) ──────────────────┐
│ LiveSession    google-genai Live client; manual activity detection;    │
│                transcription on; session resumption + context window   │
│                compression; reconnect                                  │
│ TaskManager    each tool call = cancellable asyncio.Task with id,      │
│                progress events, timeout                                │
│ ConfirmGate    pauses sensitive tools until the user says yes/no       │
│ Tools          files · documents · apps · web · freecad (MCP client)   │
│ PathGuard      allowlist of roots, resolves + checks every path        │
│ Logger         JSONL event log → docs/evidence for testing proof       │
└────────────────────────────────────────────────────────────────────────┘
```

Key design points:
- **Push-to-talk with Gemini.** Turn automatic VAD off (`realtime_input_config.automatic_activity_detection.disabled = true`)
  and send `activity_start` on key-down and `activity_end` on key-up. This gives exact turn edges and no false triggers from echo.
- **Barge-in.** On key-down while Jorvis is speaking: (1) the renderer flushes the playback queue at once, (2) the backend
  sends `activity_start`, so the server stops generating (`server_content.interrupted`). A running tool keeps going
  unless the user says stop or presses Esc. "Interrupt speech" and "cancel work" are deliberately separate.
- **API key** stays in the backend `.env`, never in the renderer.
- **Tool-calling mode.** Some Live models only support `NON_BLOCKING` (async) function calls. The backend supports both:
  it sends an immediate "started" response, then a final result with `scheduling` (`WHEN_IDLE` / `INTERRUPT`) when the task ends.
  Verify on day 1.

## 4. Island states and visuals

| State | Size | Visual | Label | Sound |
|-------|------|--------|-------|-------|
| Idle | pill ~126×34 | black, tiny breathing dot | — (hover: "Hold Right Alt to talk") | — |
| Listening | ~460×76 | rim glow reacts to mic level; orb pulses | "Listening…" + live user caption | start chime |
| Thinking | ~460×76 | glow swirls slowly | "Thinking…" shimmer | — |
| Speaking | ~460×76 | orb waveform from output level | Jorvis caption streams | — |
| Acting | card ~460×(76+steps) | glow steady; step list with spinner → ✓ / ✕ | current step + **Stop** button | done chime at end |
| Confirm | card | amber accent | question + **Yes / No**, "or say yes / no" | confirm tick |
| Error | ~460×76 | red accent | short reason, auto-collapse after 5 s | error tone |
| Offline | pill | grey dot | "Reconnecting…" | — |

Accessibility: every state has a text label (not colour only), high-contrast text on black,
`prefers-reduced-motion` reduces the animation, and the island is keyboard-operable (Esc, Enter = Yes).

## 5. Tools

| Tool | Behaviour | Confirm |
|------|-----------|---------|
| `open_folder(path)` | Opens Explorer; optionally selects a file (`explorer /select,`) | — |
| `find_files(root, pattern, sort_by, limit)` | Search/sort, e.g. most recent PDF in Downloads | — |
| `open_file(path)` | Opens with the default app (Notepad for .md/.txt) | — |
| `read_document(path)` | Text from .pdf (pypdf), .docx (python-docx), .txt/.md; truncates long text | — |
| `save_markdown(path, title, content)` | Writes .md; never overwrites (auto `(2)`) | — |
| `create_folder(path)` | mkdir | — |
| `move_files(files[], dest)` | Moves; 1 file = no confirm, >1 = confirm | ✔ bulk |
| `rename_file(path, new_name)` | Renames one file | — |
| `organize_folder(path, by)` | Groups by type/date into subfolders; preview list in the card | ✔ |
| `delete_files(files[])` | To Recycle Bin (send2trash), never permanent | ✔ always |
| `open_url(url)` / `web_search` | Default browser; Gemini built-in Google Search grounding | — |
| `launch_app(name)` | Allowlist: explorer, notepad, browser, freecad | — |
| `list_windows()` | What's open (pywinauto / win32) | — |
| `cancel_task(id \| all)` | Cancels running tasks | — |
| `freecad_*` | Via MCP (stdio) to `../01-freecad-mcp`: open, active document, list objects | — (stretch) |

Error handling: each tool returns `{ok, result | error_code, message, suggestion}`. Jorvis reads the message
in plain language ("I couldn't find any PDFs in Downloads — want me to check Desktop?"), and the step shows ✕.

## 6. Requirements → how they are met

| Brief requirement | Mechanism |
|-------------------|-----------|
| Natural voice interaction | Gemini native audio, push-to-talk |
| Understands spoken instructions | Gemini Live + input transcription shown as a caption |
| Spoken responses | Native audio output (Aoede) + output transcription caption |
| Real desktop actions | Tools in section 5 |
| Multiple actions from one instruction | Model chains tool calls; the step list shows each one |
| Retains context / follow-ups | One Live session + resumption; the backend keeps "last results" (paths found) so "summarise it" resolves |
| Interrupt while speaking | Key-down → flush audio + `activity_start` |
| Cancel / redirect work | "Stop" → `cancel_task`; Esc / Stop button; new instruction after cancel |
| Unsuccessful actions | Structured errors, ✕ step, spoken explanation + suggestion |
| Confirmation before irreversible actions | ConfirmGate: delete, bulk move/rename/organize |
| Visible states | Section 4 state machine |

## 7. Repository layout

```
02-voice-desktop-assistant/
├─ README.md
├─ start.ps1                 # installs deps (uv sync, npm ci) and launches
├─ .env.example              # GEMINI_API_KEY=, JORVIS_MODEL=, JORVIS_VOICE=
├─ backend/
│  ├─ pyproject.toml
│  ├─ jorvis/
│  │  ├─ server.py           # ws server, UI protocol
│  │  ├─ live.py             # Gemini Live session, audio relay, resumption
│  │  ├─ tasks.py            # TaskManager, cancellation
│  │  ├─ confirm.py          # ConfirmGate
│  │  ├─ paths.py            # PathGuard allowlist
│  │  ├─ prompts.py          # system instruction (persona, rules)
│  │  └─ tools/ files.py docs.py apps.py web.py freecad.py
│  └─ tests/
├─ app/                      # Electron + Vite + React
│  ├─ src/main/              # window, tray, key hook, backend spawn
│  ├─ src/preload/
│  └─ src/renderer/          # Island, Glow, Orb, Captions, Steps, ConfirmCard, audio worklets
├─ demo/
│  ├─ sample-files/          # PDFs, docx, txt, images, mixed for "organize"
│  └─ DEMO_SCRIPT.md
└─ docs/ PLAN.md, research.md, decisions.md, ux.md, evidence/
```

## 8. UI ↔ backend protocol (draft)

- Binary frames: mic PCM16 16 kHz (UI→BE), speech PCM16 24 kHz (BE→UI).
- JSON UI→BE: `ptt_down`, `ptt_up`, `cancel {task_id|all}`, `confirm {id, answer}`, `settings {voice, …}`.
- JSON BE→UI: `state {name}`, `caption {who, text, final}`, `interrupted`, `task_started {id, title}`,
  `task_progress {id, text}`, `task_done {id, ok, summary}`, `confirm_request {id, question, details[]}`,
  `error {message}`, `level {in|out, rms}` (optional; levels can be computed in the renderer).

## 9. Milestones

| # | Milestone | Done when | Est. |
|---|-----------|-----------|------|
| M0 | Setup | uv + Electron scaffold; `.env.example`; `start.ps1`; key works | 1 h |
| M1 | Voice loop | Hold key → speak → Jorvis answers out loud; captions; barge-in flush works | 4 h |
| M2 | Core tools | Explorer, find/read/save files, open app/URL, web search; multi-step works | 4 h |
| M3 | Control | TaskManager cancel, ConfirmGate (voice + buttons), structured errors, PathGuard | 3 h |
| M4 | Island UI | All states, glow, orb, captions, steps, confirm card, tray, earcons, hotkey picker | 5 h |
| M5 | Demo prep | Sample files, demo script, dry runs, bug fixes | 2 h |
| M6 | FreeCAD | MCP client to task 01 (after task 01) | 2 h |
| M7 | Docs | README sections, research, decisions, UX, evidence, limitations | 2 h |

Critical path: M1 (voice + push-to-talk + interruption) is the riskiest part, so it goes first.

## 10. Demo script (draft)

1. Hold key: "Open my Downloads folder and find the most recent PDF." → Explorer opens with it selected; Jorvis names it.
2. "Read it and give me a short summary." → follow-up resolved from context; spoken summary.
3. "Save that summary to my Documents." → `.md` created, opened in Notepad.
4. "Create a folder called Sorted in sample files and organize the files by type." → confirm card with a preview → "yes" → step list.
5. While Jorvis is explaining: press the key → speech stops → "Stop. Instead, search the web for solid-state batteries and save the key points to a document." → redirect, multi-step.
6. "Delete the old drafts." → confirmation → "no" → cancelled, nothing deleted.
7. "Open report-final.pdf" (doesn't exist) → graceful failure + suggestion.
8. (Stretch) "Open FreeCAD and tell me which project is open."

## 11. Testing and evidence

- **pytest:** PathGuard (escape attempts, symlinks, `..`), each file tool in a tmp dir, ConfirmGate yes/no/timeout, TaskManager cancellation, never-overwrite naming, document reading.
- **Protocol test:** fake Live session → check the UI event sequence.
- **Live smoke test:** a recorded WAV prompt pushed through the real API; assert a tool call happens.
- **Manual checklist:** every brief requirement × pass/fail, with screenshots / GIFs in `docs/evidence/`.
- The JSONL event log from demo runs is kept as evidence.

## 12. Risks

| Risk | Mitigation |
|------|-----------|
| Model ID / NON_BLOCKING tool behaviour differs between Live models | Model in `.env`; support both response styles; test on day 1 |
| Global key-up detection on Windows | `uiohook-napi`; fallback: toggle mode (press = start, press = stop) |
| Transparent always-on-top window quirks (focus stealing, click-through) | `setIgnoreMouseEvents(true, {forward:true})` outside the pill; `focusable:false` |
| 15-min session cap | Session resumption handle + context window compression |
| FreeCAD / task 01 not ready | Stretch; document as a limitation |
| Gemini API quota or latency during the live demo | Record the demo video in advance; keep a cached run |

## 13. Needed from the user

- [ ] `GEMINI_API_KEY` in `02-voice-desktop-assistant/.env`.
- [ ] Approve or edit this plan.
- [ ] Later: install FreeCAD 1.x (for M6).
- [ ] Later: microphone/headset for recording the demo.
