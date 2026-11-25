# Decision records

Format: context, decision, consequence. Product/taste decisions D1-D20 are in [PLAN.md](PLAN.md); these are the engineering decisions made while building and testing.

## ADR-01 Gemini Live native audio
- Decision: `gemini-3.8-live`; fallback `gemini-2.5-flash-native-audio-latest` via `JORVIS_MODEL`.
- Why: speech-to-speech, transcripts, tool calling and barge-in on one socket.
- Consequence: depends on a preview model and internet.

## ADR-02 API version v1beta
- Context: `google-genai` 3.6.1 defaulted to `v1`; Live connection returned HTTP 404. Found during testing.
- Decision: create the client with `api_version="v1beta"`.

## ADR-03 Push-to-talk with manual activity detection
- Decision: disable automatic VAD; send `activity_start` on key-down and `activity_end` on key-up. Use `START_OF_ACTIVITY_INTERRUPTS` so a new press interrupts the model (barge-in).
- Consequence: exact turn edges, no echo false triggers; user must hold a key or click.

## ADR-04 NON_BLOCKING tools, WHEN_IDLE scheduling
- Context: blocking tool calls freeze speech during long tasks. With `INTERRUPT` scheduling, the model produced off-topic speech in testing.
- Decision: declare tools `NON_BLOCKING`, reply immediately with "started", then send the result with `WHEN_IDLE`. Cancelled results are sent `SILENT`. `JORVIS_TOOL_MODE=blocking` remains as a fallback; `live_probe.py` showed both modes work on `gemini-3.8-live`.

## ADR-05 Two-phase ConfirmGate
- Decision: sensitive tools (delete, bulk move/organize) first return `needs_confirmation` and show a card. The model then calls `confirm_action`. That approval only counts if the user took a turn after the request, or if the on-screen button was pressed.
- Why: stops the model from approving its own request in the same breath.

## ADR-06 Fast-path voice "stop"
- Context: the model took about 3 s to react to "stop", by which time a 10-file move had finished.
- Decision: a regex over the streaming input transcription (`stop|cancel|abort|wait|hold on|never mind`, at turn start) cancels running tasks and pending confirmations immediately; the model is still told.
- Consequence: keyword-based; false positives possible only at the start of a turn.

## ADR-07 PathGuard allowlist
- Decision: every path is resolved and checked against `demo/sample-files`, Downloads, Documents, Desktop (known folders, OneDrive-aware). Aliases such as "Downloads" are accepted. Escapes (`..`, symlinks) are rejected.

## ADR-08 Never overwrite; delete to Recycle Bin
- Decision: saving to an existing name writes `name (2).md` and tells the user. Delete uses `send2trash`, never permanent deletion.

## ADR-09 Mic captured in Chromium
- Decision: `getUserMedia` with echoCancellation and noiseSuppression in the renderer, AudioWorklet to PCM16 16 kHz.
- Why: Chromium AEC stops Jorvis from hearing its own voice through speakers.

## ADR-10 API key stays in the backend
- Decision: key read from `.env` by Python only; the renderer talks to a local WebSocket. `.env` is git-ignored, `.env.example` is shipped.

## ADR-11 Click-through by main-process cursor polling
- Context: `setIgnoreMouseEvents(true, {forward: true})` with forwarded `mouseenter` was unreliable.
- Decision: the renderer reports the island rectangle; the main process polls the cursor position and toggles click-through when it is over the island.

## ADR-12 Preload gets the port via sendSync
- Context: in the sandboxed preload `process.env` is undefined, which crashed it.
- Decision: the preload asks the main process with `ipcRenderer.sendSync('config:port')`.

## ADR-13 Autoplay policy switch
- Decision: `autoplay-policy: no-user-gesture-required`, because the island is never clicked before Jorvis speaks and the AudioContext would stay suspended.

## ADR-14 uiohook-napi for global key-up
- Decision: use `uiohook-napi` for push-to-talk key-down/up (and Esc). Limitation: it observes keys but cannot suppress them.

## ADR-15 Step pacing
- Decision: `JORVIS_STEP_DELAY_MS=350` between steps of bulk operations so progress is visible and Stop can land mid-task.

## ADR-16 English transcription pinned
- Context: background noise was transcribed as Spanish.
- Decision: pin input transcription language to English (D6).

## ADR-17 Dev-only driver socket for the automated demo
- Context: a demo video was needed without a human speaking, and the island accepts only one client.
- Decision: `ws://127.0.0.1:8765/driver` lets a scripted client send push-to-talk turns and audio while the island stays connected and shows every state. Disabled unless `JORVIS_DEV_DRIVER=1`; localhost only. `backend/scripts/record_demo.py` records the screen with ffmpeg and rebuilds the soundtrack from the exchanged audio.

## ADR-18 Backend exits with its parent app
- Context: during recording the Electron app once disappeared (no crash event, no log), and its orphaned backend kept port 8765. The next backend failed to bind and the new island silently talked to the orphan.
- Decision: Electron passes `JORVIS_PARENT_PID`; a backend watchdog exits within 2 s once that process is gone. The main process now logs lifecycle breadcrumbs (start, window closed, will-quit, exit, uncaught errors, child-process-gone) to `logs/main.log`. The disappearance was not reproduced in later runs; root cause unknown.

## ADR-19 Island shape as a per-frame SVG path + WebGL liquid rim
- **Context:** the design (Vellum) uses Figma 60 %+ corner smoothing and concave shoulders, and the island should morph like a liquid. CSS `corner-shape: squircle` is a different, rounder curve, and `motion` layout animations scale (distort) the shape.
- **Decision:** compute the outline with the figma-squircle maths every frame from spring-driven width, height, radius and shoulder; apply it as `clip-path: path()` to a WebGL "liquid" canvas (visible only as the rim), a black body (outline inset by the rim width) and the content. Glow = the liquid copied into a 2D canvas and blurred. All tunables are per state in `island/settings.json`, tuned first in a standalone playground.
- **Alternatives:** SVG `<path>` with gradients (no conic gradient, no flowing colour); canvas-only rendering of the whole island (text would need its own layer anyway); Lottie/Rive (needs authored assets, not voice-reactive).
- **Consequences:** ~4 small modules, no new dependencies; one shader at window size; reduced motion turns off jelly, wobble, pour and cursor pull. WebGL failure falls back to a static gradient rim.

## ADR-20 YOLO mode as an opt-in tray setting with a visible badge
- **Context:** with 42 tools, confirming every sensitive action slows down a controlled demo or a trusted machine.
- **Decision:** a tray checkbox "YOLO mode (skip confirmations)", off by default and persisted. `ConfirmGate.yolo` makes `ask_confirmation` run the action at once and return `auto_approved`. An amber "YOLO" badge in the expanded header and an amber dot on the pill keep the mode visible. Deletes still go to the Recycle Bin; Ctrl+Alt+Del stays refused.
- **Alternatives:** a voice-toggled mode (could be triggered by accident or by speech picked up from a room); removing confirmations altogether (violates the brief).
- **Consequences:** unit-tested (`test_yolo.py`); not yet verified end-to-end by voice.

## ADR-21 Screenshots as realtime image input, in memory only
- **Context:** "look at my screen" needs the model to see pixels, but screenshots are sensitive.
- **Decision:** `look_at_screen` captures the active window or screen with mss, downscales to at most 1280 px JPEG and sends it into the Live session as an image right before the tool result. It is never written to disk. `read_window_text` (UI Automation) is preferred for text, so pixels leave the machine only when the user asks Jorvis to look. The image probe confirmed `gemini-3.8-live` reads such images.
- **Alternatives:** local OCR (heavy dependency, worse than the model); saving screenshots to disk (privacy and cleanup cost).
- **Consequences:** the screenshot goes to Google's Gemini API; documented in the README limitations.

## ADR-22 Caption timing from audio and text anchors
- **Context:** the Live API gives no word timestamps, but captions should highlight the word being spoken.
- **Decision:** the island keeps anchors of audio received versus text received and lights words karaoke style from the audio actually played. Replies show sentence by sentence, with clause paging up to 3 lines; the card collapses 3 s plus reading time (max 12 s) after speech ends, never while hovered. Files: `island/captions.ts`, `ReplyText.tsx`.
- **Alternatives:** whole reply at once (hard to follow while listening); a separate TTS with timings (loses native audio).
- **Consequences:** timing is estimated; not yet verified live against real Gemini speech.

## ADR-23 Parallel build of tool groups against a shared tool API
- **Context:** 23 new tools in five groups had to be built in one day.
- **Decision:** the groups (windows, system, input, web, screen) were built in parallel by subagents against the existing tool registry API, each in its own module with its own tests. The result was integrated and reviewed centrally; the shared pieces (YOLO in `confirm.py`, registration in `tools/__init__.py`, `server.py`) were done once.
- **Alternatives:** sequential build (slower for the same scope).
- **Consequences:** consistent confirmation and error behaviour; 73 new unit tests and 9 voice scenarios verify the result.

## ADR-24 Pull the island: two stops, one axis, and a panel
- **Context:** the island was voice-only. Reviewers should also be able to type, see the session, and control the assistant without the tray.
- **Decision:** the island can be pulled with the mouse like a physical object (rubber band, springs). A short pull down shows the last reply, a long pull (or pulling again) opens a panel with history, a text field, quick controls, running timers and files Jorvis made. A flick up closes one level. The pull stretches along one axis only.
- **Details:** the island window is not focusable; it takes the keyboard only while the panel is open, and the backend remembers and restores the previously focused window. Hover text is drawn by script from mouse positions because the click-through window gets no mouseleave; the main process also tells the page when the pointer leaves the island.
- **Alternatives:** a separate settings window (loses the island-only design); CSS `:hover` tooltips (stuck on screen, found in review).
- **Consequences:** history is in memory only (nothing new on disk). Typed turns use the same Live session as voice. See [PLAN-pull.md](PLAN-pull.md) and [PLAN-panel.md](PLAN-panel.md).
