# UI/UX notes

## The island

A black Dynamic-Island pill attached to the top edge of the primary screen: flat top, concave "shoulders" where it meets the edge and bottom corners with Figma-style corner smoothing (G² continuous, like Apple's). The outline is an SVG path rebuilt every frame (`island/squircle.ts`), so size, radius and shoulders animate as springs with a little "jelly" (the bottom bulges while growing, the sides pinch). A thin rim of flowing "liquid" colour (a WebGL shader, `island/liquid.ts`) breathes with the voice level; Siri colours by default, amber for confirmation, red for errors, grey offline. Hover swells the island and pulls the liquid toward the cursor; pressing it or holding the hotkey squishes it. Content blurs out and in between states (iOS style). Every value is per-state and was tuned in the browser playground `app/playground/island.html`; the result lives in `island/settings.json`. A reactive orb shows microphone level while listening and output level while speaking. The window is transparent, always on top, takes the keyboard only while the panel is open, and is click-through everywhere except over the island.

It starts as a small idle pill and expands only when there is something to show, then collapses.

## States

| State | Visual | Label | Sound |
|-------|--------|-------|-------|
| Idle | Small pill, breathing dot; hover shows the hotkey hint | "Hold Ctrl+Space to talk" (on hover) | none |
| Listening | Expanded; rim glow follows mic level; orb pulses; your words appear live | "Listening" | start cue |
| Thinking | Glow swirls slowly; shimmer | "Thinking" | none |
| Speaking | Orb waveform follows output level; Jorvis caption streams | "Speaking" | none |
| Acting | Card with step list (spinner, then check or cross) and a Stop button | current step text | done cue when finished |
| Confirm | Amber accent; question, preview of affected files, Yes / No | "Waiting for you" plus "or say yes / no" | confirm tick |
| Error | Red accent; short plain-language reason; auto-collapses | error text | error tone |
| Offline | Grey dot, small pill | "Reconnecting" | none |

Every state has a text label, so state is never conveyed by colour alone.

## Captions and steps

- Captions show the last one or two lines for both sides (you and Jorvis), so users can verify what was understood. Markup that the model occasionally leaks is stripped before display.
- The step list shows each tool call as a row: spinner while running, check on success, cross on failure, with a short human title ("Moving files 8 of 10").

## YOLO badge, timers, microphone menu (2026-11-25)

- **YOLO mode** (tray, off by default): an amber "YOLO" badge in the expanded header and an amber dot on the pill show that confirmations are skipped.
- **Timers and reminders:** when due, the island shows a bell step and Jorvis announces it.
- **Microphone menu** in the tray lists all inputs and falls back to the Windows default if the chosen one disappears.
- **No-speech feedback:** if a turn's audio peak is below 300/32767, Jorvis says "I didn't hear anything..." at once. If no reply arrives in 15 s the backend reconnects and says so; the island has a 25 s backstop out of "Thinking".

## Pull the island (2026-11-25)

The island can be dragged with the mouse like a physical object (details: [PLAN-pull.md](PLAN-pull.md)).

- **Feel:** iOS-style rubber band (resistance grows with distance), at most about 40 px down, 30 px sideways and 12 px up. It follows the pointer through a stiff spring and, on release, returns through an underdamped spring (two or three small wobbles); a fast fling overshoots more. The liquid rim is pulled harder toward the cursor while dragging. It stretches along **one axis only** (chosen by the first movement): down makes it taller and slightly narrower, sideways makes it wider on both sides. It never leans or rotates.
- **Two stops:** a short pull shows "Release to open" and then the last reply. A long pull (about 150 px), or pulling an island that is already open, shows "Release for panel" and opens the panel. A small jelly pulse tells you when a threshold is crossed. A flick up (or a short pull up) closes one level; while Jorvis is busy it stops the work ("Release to stop").
- **Hint label:** a solid black capsule under the island (an earlier version used a blurred text shadow that looked clipped on the transparent window).
- Reduced motion: the return is critically damped (no wobble); gestures still work.

## Panel (2026-11-25)

Opened by the long pull ([PLAN-panel.md](PLAN-panel.md)). Layout after common patterns, with icons from [Lucide](https://lucide.dev) (ISC licence):

- **Header:** orb and "Jorvis" (with an amber YOLO badge and the current state), the microphone as a small menu under the title, and round icon-only buttons (as in iOS Control Center): Stop (only while busy), Mute microphone, YOLO, New session. A button that is on fills in (white, or amber for YOLO).
- **Cards:** running timers (live countdown, cancel) and files Jorvis just saved or renamed (open), like iOS Live Activities. Hidden when empty.
- **Confirmation and errors** appear in the panel too, so a question is never hidden.
- **History:** what you said as a right-aligned bubble, the actions taken as one muted line with a check, Jorvis's reply as plain text; copy and "hear again" icons under each reply. It scrolls and sticks to the newest message unless you scroll up. Session only, in memory.
- **Suggestion:** one outlined pill chosen from the app in front (browser: summarize this page; Explorer: what is new in Downloads; FreeCAD: which project is open; otherwise: what is on my screen).
- **Message bar** (as in ChatGPT and Claude): **+** attaches a file (or drop a file on the panel), the field sends with Enter, and the talk button is shown while the field is empty and replaced by a round send button once there is text.
- **Hover text** is drawn by script from mouse positions, not by CSS `:hover`. The island window is click-through, so the page gets no `mouseleave` when the pointer leaves it, and CSS hover text stayed on screen. Now it is recomputed on every mouse move, dropped on press, blur and scroll, and the main process tells the page when the pointer leaves the island. Text for buttons at the bottom is shown above them so the island edge never cuts it.
- **Keyboard:** the island takes focus when the panel opens (the text field is focused); Esc closes the panel; focus returns to the window that had it before.

## Captions (2026-11-25)

Your words show as a dim quote line. Jorvis's reply appears sentence by sentence with the current word lit karaoke style, timed from the audio actually played; long replies page by clause, up to 3 lines. The card collapses 3 s plus reading time (max 12 s) after speech ends, and never while the pointer is over it.

## Confirmation card

Used for delete, bulk move and organize. It states the action, lists affected items (preview), and offers Yes / No buttons (instant) or voice yes/no (about 2-3 s). Declining leaves everything untouched and Jorvis says so.

## Control

- **Stop** button on the acting card and **Esc** cancel running work.
- Saying "stop" cancels through the fast path.
- Pressing the push-to-talk key while Jorvis speaks cuts speech immediately (audio queue flushed) and starts a new turn.
- Clicking the island is an alternative to the hotkey. Typing in the panel is an alternative to speaking.

## Sounds

Short synthesized earcons (WebAudio, no licensed assets): listen start, done, error, confirm. Can be muted from the tray.

## Tray menu

Hotkey line, "Microphone" submenu, "YOLO mode (skip confirmations)" checkbox, "Push-to-talk key" submenu (Ctrl+Space, Right Alt, Right Ctrl, F8, F9, Insert, Scroll Lock), "Sound cues" toggle, open sample files, open logs, restart backend, reload island, quit. Clicking the tray icon summons the island.

## Accessibility

- Text labels for all states; high-contrast light text on black.
- `prefers-reduced-motion` reduces the glow and orb animation.
- The island is a `role="status"` region with `aria-live="polite"`, so screen readers announce state changes; the talk button has an `aria-label`.
- Keyboard: Esc cancels (and closes the panel); confirmation buttons are focusable; the panel has a text field, so Jorvis can be used without a microphone.
- The hotkey is configurable, for keyboards lacking a Right Alt.

## Why push-to-talk

Exact turn edges, no false activation from echo or room noise, mic is physically closed unless the key is held (privacy), and interruption is natural: pressing the key is the barge-in. The cost (one hand) is reduced by click-to-talk and a planned open-mic/wake-word mode.
