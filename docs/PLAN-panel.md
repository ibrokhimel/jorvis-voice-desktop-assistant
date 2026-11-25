# Pull-down panel — plan

Status: implemented 2026-11-25 (`Panel.tsx`, `Island.tsx`, `controller.ts`; backend: typed turns, new session, timers list, file cards, focus hand-back). Not yet verified: file drop, mic menu with several devices, hear-again replay.

## Decisions (2026-11-25)
- **Two stops.** A short pull opens the last reply (the "peek", already built). A long pull, or pulling again while
  peeking, opens the **panel**. A flick up always closes, one level at a time.
- Panel contents: **conversation history**, **text prompt bar**, **quick controls**, **timers & activity**.
- Extras: **file drop zone** and **one** contextual suggestion.
- History covers **this session only** (in memory). Nothing new is written to disk.

## Layout (expanded width 470 px, max height ≈ 440 px)
```
╭──────────────── island top edge ────────────────╮
│ ● Jorvis                     YOLO   [Stop]       │  header (same as the expanded island)
│ ┌ quick controls ─────────────────────────────┐  │
│ │ [New session] [Mic ▾ MicStream] [Mute] [YOLO]│  │
│ └──────────────────────────────────────────────┘  │
│ ⏱ tea · 0:42  [×]     📄 Created summary.md  ↗   │  timers & activity (hidden when empty)
│ ─────────────────────────────────────────────── │
│  you  Open Downloads and find the newest PDF      │  history (scrolls, newest at the bottom)
│  ✓ Listed Downloads  ✓ Found Q3-report.pdf        │  step chips
│ Jorvis The newest PDF is the Q3 field report…  ⧉ ↻ │  copy / hear again
│  …                                                │
│ ─────────────────────────────────────────────── │
│ 💡 Summarize this page                             │  one suggestion (click = send it)
│ [ Type to Jorvis…                     ] [🎙] [↑]  │  prompt bar
╰─────────── drop a file here to ask about it ──────╯
```

## Pieces
| Part | Renderer | Main / backend |
|---|---|---|
| Detents | `Island.tsx`: second threshold (`panelAt`, ≈ 1.6× `openAt` of mouse travel, or a pull while peeking) → `controller.openPanel()`; flick up → `closePanel()` then the pill | — |
| History | controller keeps `turns[]` = { user, reply, steps, audio? } for the session; a new `Panel.tsx` renders it; auto-scroll unless the user scrolled up | — |
| Hear again | keep the last N replies' PCM (≈ 5, in memory) and replay through `Player` | — |
| Text prompt | `<input>` gets focus when the panel opens; Enter = send `{type: "text", text}`, Esc = close | **main**: `win.setFocusable(true)` + `focus()` while the panel is open, then back to non-focusable (the island must never steal focus otherwise). **backend**: `"text"` message → `session.send_realtime_input(text=…)`, same turn/caption flow as voice |
| Quick controls | New session, mic picker (same list as the tray), mute, YOLO toggle | **backend**: `"new_session"` → close Live, clear resume handle, reopen. Mic + YOLO reuse the existing settings IPC |
| Timers & activity | live countdown chips with cancel; "created/moved" file chips from step results (click = open, through the existing `open_path` tool rules) | **backend**: `timers` list event (on change), `cancel_timer` message; steps already carry file paths |
| Suggestion | one chip, from the foreground app: browser → "Summarize this page", Explorer → "Organize this folder", FreeCAD → "Which project is open?", else "What's on my screen?" | **backend**: `"context"` event with the foreground window class/process (polled while the panel is open) |
| Drop zone | the panel accepts a dragged file → the prompt bar fills with "About <name>: " and the path is attached to the next turn | PathGuard decides whether the file is allowed; otherwise "Jorvis can only use files in …" |

## Window & input details
- `WIN_H` grows from 380 to about 520 (the window is transparent and click-through, so this costs nothing).
- While the panel is open, the click-through rect = the panel rect, and the hotkey still works (push-to-talk while the
  panel is open adds the voice turn to the history).
- Scroll: the mouse wheel scrolls the history; a pull gesture only starts on the header or empty areas, not inside
  the list or the input.
- Closes when you click outside, press Esc, or flick up. It does not close on its own while the input has text or focus.

## Steps
1. Controller history model + backend `text` / `new_session` / `timers` / `context` messages, with unit tests. (1.5 h)
2. Panel UI + detents + focus switching (main). Playground mock first for layout and feel. (2 h)
3. Timers/activity chips, suggestion, drop zone. (1.5 h)
4. Verify in the real app: typed prompt, voice while open, new session, timer countdown, drop a sample file,
   focus returns to the previous app. Docs (ux.md, decisions ADR). (1 h)

## Layout references and icons (revised 2026-11-25)
The first mock-up used a row of text buttons. Redone after common patterns:
- **Composer** after ChatGPT and Claude: "+" (attach) on the left, text field, then a talk button while the field is empty
  and a round send button once there is text.
- **Quick controls** after iOS Control Center: icon-only round buttons in the header (mute, YOLO, new session) with a
  filled state when on and a tooltip. The microphone picker is a small caption under the title, like a model picker.
- **Timer and file** after iOS Live Activity cards: two small cards with an icon, a large value and a caption.
- **History** after iMessage / ChatGPT: what you said is a right-aligned bubble, actions taken are one muted line with a
  check, Jorvis's reply is plain text, copy and hear-again icons appear on hover.
- **Icons:** [Lucide](https://lucide.dev) 0.516.0, ISC license (free for commercial use); inlined as SVG.
  Sources: [Lucide license](https://lucide.dev/license), [lucide-static on unpkg](https://unpkg.com/lucide-static@0.516.0/).
