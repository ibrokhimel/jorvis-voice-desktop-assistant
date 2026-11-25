# Testing and verification

## How to run

| What | Command | Notes |
|------|---------|-------|
| Unit tests | `cd backend; uv run pytest -q` | 106 tests (28 original, 73 added for the feature expansion and 5 for the panel on 2026-11-25, see below): PathGuard, file tools, never-overwrite naming, document reading, confirmation gate, cancellation mid-bulk-move, stop-word regex, FreeCAD error paths and tool registration. No network. |
| Model probe | `cd backend; uv run python scripts/live_probe.py` | Checks the Live model and both tool modes (NON_BLOCKING and blocking). Needs `GEMINI_API_KEY`. |
| End-to-end voice | `cd backend; uv run python scripts/e2e_voice.py` | Plays synthesized speech WAVs from `backend/tests/audio` into the real backend and Gemini, and records events and replies. Needs `GEMINI_API_KEY`. Resets the sample files as needed. |
| App input smoke test | `powershell -ExecutionPolicy Bypass -File app/scripts/smoke-input.ps1` | With the app running: injects hotkey presses and clicks and checks that events reach the backend. |

Event logs (JSONL) are written to `logs/`.

## Results (2026-11-24 / 2026-11-25)

| Scenario | Result | Pass |
|----------|--------|------|
| "List the sample files and find the most recent" | Found 10 items; said "Q3 field report PDF" | Pass |
| "Read it, two sentence summary" | Follow-up "it" resolved; read the PDF; spoken summary | Pass |
| "Delete the drafts" then "no" | Confirmation asked; declined; files kept | Pass |
| "Organize by type" then "yes" | Confirmation asked; 10 files moved with progress | Pass |
| "Stop! Cancel that." mid-organize | Cancelled after 8 of 10 files; said "Stopped." (after the fast-path fix; before it the model reacted too late and all 10 moved) | Pass |
| Barge-in with a new instruction while Jorvis spoke | `interrupted` event; the new request was answered | Pass |
| Missing file ("budget twenty thirty") | "I couldn't find a file named budget twenty thirty" | Pass |
| Tool modes (`live_probe.py`) | NON_BLOCKING and blocking both work on `gemini-3.8-live` | Pass |
| Real app input | F8 and Ctrl+Space hold reach the backend (`ptt_down` / `ptt_up`); click on the pill starts a turn; mic audio reaches Gemini; reply about 0.7 s after key release | Pass |
| FreeCAD | `freecad_status` fails fast (1.5 s) when FreeCAD is closed; with FreeCAD 1.1.4 running it reported active document "Design", created a box and listed it | Pass |

### Known issues found and fixed

- Live connection returned 404 on API `v1` (now `v1beta`).
- Sandboxed preload crashed (`process.env` undefined); port now via `sendSync`.
- Click-through unreliable with forwarded mouse events; now cursor polling.
- AudioContext suspended / errors; autoplay policy switch added.
- Background noise transcribed as Spanish; English pinned.
- Markup leaking into captions; stripped.
- Off-topic speech with `INTERRUPT` scheduling; switched to `WHEN_IDLE`, cancelled results `SILENT`.
- Stop reacted too late (about 3 s); regex fast-path added.

Additional e2e results: see below

### Additional e2e results (2026-11-25)

Full voice regression log: [`docs/evidence/e2e-run-2026-11-25.txt`](evidence/e2e-run-2026-11-25.txt). Documents Jorvis produced during these runs: [`docs/evidence/e2e-outputs/`](evidence/e2e-outputs/).

| Scenario | Result |
|---|---|
| "Open FreeCAD and tell me which project is currently open." | `launch_app` then `freecad_status`; spoken: "FreeCAD is open, and the current project is Plate Design." — pass |
| "Search the web for recent news about solid state batteries and save three key points to a document." | Google Search grounding, then `save_markdown` (3 bullets + Sources section) — pass. First run listed raw grounding-redirect URLs as sources; prompt fixed, second run lists article titles. |
| Full regression (01–05, research, organize → yes → "Stop. Cancel that.") after all fixes | All pass; voice stop cancelled the organize after 1/10 files. Missing file: Jorvis now also offers the closest match ("budget 2026"). |
| Real app, island attached to the top edge | Screenshot check: flat top flush with the screen edge, squircle bottom corners, glow only on sides/bottom — pass |
| Real app, audio contexts after the autoplay fix | `audio: mic=running@48000Hz speaker=running@24000Hz earcons=running` in `logs/renderer.log` — pass |
| Launcher `start.ps1` from a stopped state | uv sync, build, preview; backend logged `island connected` and `live session open` — pass |

### Automated demo recording (2026-11-25)

`backend/scripts/record_demo.py` against the real app (`JORVIS_DEV_DRIVER=1`). Output: `demo/jorvis-demo.mp4`, 147 s, 1920x1080, AAC soundtrack (mean volume −21.3 dB).
- All 11 commands ran. With steps slowed to 800 ms, "Stop. Cancel that." cancelled the organize after 6/11 files (`voice_stop` event, then task `cancelled`).
- In an earlier run with 350 ms steps, the real-time "Stop" arrived after all 11 files had moved. A real user can hit the same race on small jobs; the Stop button and Esc are instant.
- An earlier recording lost the Electron app mid-run, and its orphaned backend kept the port. The parent watchdog fixed the orphan (verified: killing Electron now ends the backend). The app's disappearance itself was not reproduced.
- Found in the video and fixed afterwards (the video predates the fix): while listening, the island still showed Jorvis's previous answer under "Listening…".

## Feature expansion (2026-11-25)

42 tools now (23 new). Unit tests: `cd backend; uv run pytest -q` gives **101 passed** (was 28).

| New test file | Tests |
|---------------|-------|
| `test_windows.py` | 9 |
| `test_system.py` | 22 |
| `test_input.py` | 15 |
| `test_web.py` | 21 |
| `test_screen.py` | 3 |
| `test_yolo.py` | 3 |

Image probe (`backend/scripts/image_probe.py`): `gemini-3.8-live` recognised a test image ("red", "BANANA") both as a realtime video blob and as client content.

Synthesized-speech e2e against the real backend and Gemini (clips from `backend/scripts/make_clips.py`, Windows SAPI). Log: [`docs/evidence/e2e-run-2026-11-25-features.txt`](evidence/e2e-run-2026-11-25-features.txt).

| Clip | Spoken request | Tool call and reply | Result |
|------|----------------|---------------------|--------|
| 15-snap | "Put Notepad on the left side of the screen." | `window_action` snap_left; "I've snapped Notepad to the left side of your screen." | Pass |
| 16-volume | "Set the volume to thirty percent." | `set_volume` 30; "The volume has been set to 30%." (volume restored afterwards) | Pass |
| 17-status | "How much battery do I have, and which Wi-Fi am I connected to?" | `system_status`; "You don't have a battery, and your computer is not connected to Wi Fi." (desktop PC on Ethernet) | Pass |
| 18-timer | "Set a timer for ten seconds called tea." | `set_timer` 10 s (label transcribed as "T"); `timer_due` event fired 10 s later | Pass |
| 19-type | "Type this into Notepad: Meeting notes for Thursday." | `type_text` window Notepad; "I've typed that into Notepad." | Pass |
| 20-web | "Read the web page example dot com and tell me what it says." | `read_web_page`; correct summary of example.com | Pass |
| 21-screen | "Look at the active window and tell me what it shows." | `look_at_screen` + `read_window_text`; described the Notepad test file correctly | Pass |
| 22-clipboard | "What's in my clipboard right now?" | `read_clipboard`; read the test text back (clipboard restored afterwards) | Pass |
| 23-app | "Open the Paint app." | `launch_installed_app` "Paint" | Pass |
| 14-silence | silent clip | Immediate "I didn't hear anything. Check the microphone..." (peak 0) | Pass |

Real app: the YOLO amber dot is visible on the pill and centred; the pill dot and hover text are centred after fixing a box-sizing bug. Demo-mode recordings (`JORVIS_UI_DEMO=1`) show every state, the karaoke captions and the squircle/liquid island.

Not yet verified live: karaoke timing against real Gemini speech; hover-pause of caption collapse; `read_browser_page` against a live browser; YOLO end-to-end by voice (unit-tested only).

### Reconnect loop after an expired Live session (2026-11-25)
Found while checking the running app: after Gemini answered "session not found or expired" (WebSocket close 1008), the backend kept reconnecting with the same dead resumption handle, 573 times in the log, and Jorvis stayed offline. Fix in `live.py`: that error clears the handle so the next connection starts a fresh session. Confirmed on a real expiry at 10:16:56 (a new session opened 3 s later). The service also closes idle sessions after about 2 minutes ("client inactivity"); the backend reconnects with resumption, as designed.

### Caption fixes after review (2026-11-25)
- Text could look stuck blurred while Jorvis spoke: sentence paging could flip back and forth while the card was resizing, restarting the blur-in each time. Paging now only moves forward within a reply, and the blur-in no longer depends on a timer.
- The last word stayed slightly dim and an interruption reported after the audio ended blurred the whole sentence. Fully heard text is now fully lit, and a "cut" is only applied while audio was still playing.
- A long sentence could end on a tiny leftover page ("active services or testing."). The last page now starts a few words earlier when the sentence has fully arrived, and pages that start mid-sentence begin with an ellipsis. Not covered when the sentence is still arriving.
- Checked with a spoken request to the real app and screen captures of the island (karaoke order, paging, tail text).

## Pull-down panel (2026-11-25)
Checked in the real app with real mouse and keyboard input (scripted with `mouse_event` / `SendKeys`, screen captured with ffmpeg):
- Long pull opens the panel; the island window takes the keyboard (`Jorvis` is the foreground window) and typing reaches the text field.
- Typed turns reach Gemini and are answered ("what is two plus two?" -> "Two plus two is four."); a typed "set a timer for 25 seconds called tea" created a timer that shows as a live countdown card.
- New session clears the history and reconnects the Live session without the resumption handle.
- Esc closes the panel and the keyboard returns to the window that had it before (checked against a visible window).
- Hover text ("Talk instead", "New session") appears next to the button and is gone when the pointer leaves the island (previous version left it behind).
- Backend: `tests/test_panel.py` (typed turns, new session, timer list changes, file cards). 106 tests pass.
Not verified: dropping a file on the panel and the microphone menu with several devices; "hear again" audio replay.
