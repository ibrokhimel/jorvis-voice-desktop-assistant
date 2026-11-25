# Research notes

## 1. Voice engine

| Option | Latency | Barge-in | Tool calling | Cost/complexity | Verdict |
|--------|---------|----------|--------------|-----------------|---------|
| **Speech-to-speech: Gemini Live** (native audio) | Low (about 0.7 s after key release in our tests) | Built in (`START_OF_ACTIVITY_INTERRUPTS`) | Yes, incl. `NON_BLOCKING` async calls; Google Search grounding | One socket, one SDK, user already has a key | **Chosen** |
| Speech-to-speech: OpenAI Realtime | Low | Built in | Yes | Comparable; needs a second vendor key | Viable alternative, not needed |
| Pipeline: STT + LLM + TTS | Higher (three hops), harder to interrupt cleanly | Must be built by hand | Yes | More moving parts, more keys | Rejected for latency and effort |
| Local: faster-whisper + local LLM + Piper | Depends on GPU; robotic voice | Hand-built | Weak for small local models | No cloud, but heavy setup | Rejected; listed as a future offline mode |

Why Gemini Live: native audio gives natural prosody, input/output transcripts (for captions), interruption signalling and function calling in one stream. The brief rewards "natural, responsive" interaction, and a hand-built pipeline would spend the time budget on plumbing.

## 2. UI shell

| Option | Notes |
|--------|-------|
| **Electron** | Transparent, frameless, always-on-top windows; Chromium gives `getUserMedia` with echo cancellation, AudioWorklet, WebAudio, CSS `corner-shape`; React ecosystem. Larger footprint. **Chosen.** |
| Tauri | Small binaries, but WebView2 audio/echo-cancel behaviour and transparent-window quirks add risk; Rust toolchain. |
| pywebview | Simple, but weak control of transparency, click-through and global hotkeys. |
| WinUI 3 / WPF | Native look, but audio processing (AEC) and animation work are far heavier. |

### Open-source Dynamic-Island apps reviewed

| Project | Stack | Licence / notes | Why not used |
|---------|-------|-----------------|--------------|
| eIsland | Electron + TypeScript, about 359 stars | GPL-3.0 | Closest stack, but GPL would constrain our code, and it is a notification/widget island, not a voice shell. Studied for window behaviour only. |
| HeyyCzer/windows-dynamic-island | Tauri / Rust | Media/notification island | Different stack; no audio pipeline. |
| Ripple | MIT | Island-style overlay | No voice features; fork would still need most UI rewritten. |
| WinLand | C# WinUI 3 | Native island | Native stack; hard to integrate web audio and animation. |
| DynamicWin | Release-only | No source to build on | Cannot be extended. |

Conclusion: none provides push-to-talk, audio streaming, confirmation cards or a step list. Forking would have cost more than a purpose-built island (about a few hundred lines of window code), and the licence mix was unattractive. We built our own and kept the design inspiration (black pill, squircle corners, concave shoulders).

### Pull gesture, panel and icons (added 2026-11-25)
- **Corners:** Apple uses continuous (G2) corners, not circular arcs. We implemented the published Figma corner-smoothing construction (figma-squircle) with 60 to 100 percent smoothing; checked against a side-by-side comparison board in Vellum.
- **Spring feel:** semi-implicit Euler springs with sub-steps; the pull uses an iOS-style rubber band (`(1 - 1/(d*c/L + 1)) * L`, c = 0.55) while dragging and an underdamped spring on release, with the pointer speed as the starting velocity.
- **Panel layout:** after common chat composers (ChatGPT: plus on the left, field, talk button that turns into send; Claude: icon-only ghost buttons; Flutter AI toolkit: talk button shown while the field is empty), iOS Control Center (round icon toggles) and iOS Live Activities (cards for timers). Sources: [ChatGPT composer breakdown](https://aiuxplayground.com/teardowns/chatgpt/composer), [shadcn AI input with voice](https://www.shadcn.io/examples/input-group-ai-with-voice), [Flutter AI toolkit](https://docs.flutter.dev/ai/ai-toolkit/user-experience).
- **Icons:** [Lucide](https://lucide.dev), ISC licence, free for commercial use ([licence](https://lucide.dev/license), [lucide-static](https://unpkg.com/lucide-static@0.516.0/)). The app uses `lucide-react` 0.516.0.

## 3. Turn-taking: push-to-talk vs VAD

- Automatic VAD: hands-free, but false triggers from speaker echo, noise and TV; the assistant can cut itself off. Needs echo cancellation to be perfect.
- **Push-to-talk (chosen)**: exact turn edges, no accidental activation, privacy (mic is closed unless the key is held), and barge-in is just "press the key". Cost: one hand needed. Mitigated by clicking the island, and by a planned wake-word / open-mic toggle.
- Gemini supports both: with `automatic_activity_detection.disabled = true` we send `activity_start` / `activity_end` ourselves.

## 4. FreeCAD through MCP

Task 01 already provides an MCP server (`freecad-ai-mcp`, stdio) talking to a FreeCAD AI Bridge addon. Jorvis acts as an MCP client (`mcp` Python SDK), spawning the server with `uv --directory ../01-freecad-mcp/mcp_server run freecad-ai-mcp`. Three voice-friendly tools wrap it: `freecad_status` (fails fast in 1.5 s if FreeCAD is closed), `freecad_list_objects`, and a generic `freecad_call`. This reuses task 01 instead of re-implementing FreeCAD control.

## 5. Other findings

- `google-genai` 3.6.1 must be created with `api_version="v1beta"` for Live; `v1` returns HTTP 404.
- Chromium (renderer) should own the microphone, because its built-in AEC prevents Jorvis hearing itself.
- A global key-up hook on Windows needs a native hook (`uiohook-napi`); Electron's `globalShortcut` only reports key-down.
