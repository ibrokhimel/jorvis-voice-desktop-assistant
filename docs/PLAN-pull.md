# Pull the island — plan

Status: implemented 2026-11-25 (`Island.tsx`, playground). Changed after review: the pull stretches along **one axis only**
(chosen by the first movement): down = taller and slightly narrower, sideways = wider on both sides and slightly shorter.
No lean or rotation. The "Release to …" hint is a solid black capsule (a blurred text shadow looked clipped on the transparent window).

## Decisions (2026-11-25)
- **Gestures**: a short pull springs back. A long pull down (or a downward fling) expands the island / shows the last reply.
  A flick up collapses it, or stops Jorvis while it is busy.
- **Medium** stretch: up to about 40 px down and 30 px sideways (12 px up). Resistance grows with distance.
  The release wobbles 2–3 times.
- Tune in the playground (new "Pull" slider group), then copy the values to `settings.json`.

## Feel (physics)
- **Rubber band** (iOS formula): `shown = (1 − 1 / (|d|·c / L + 1)) · L · sign(d)`, `c = 0.55`, `L` = limit per axis.
  The island follows the pointer closely at first and resists more as `|d|` grows, never passing `L`.
- **Two springs** `pullX`, `pullY`. While dragging, they track the rubber-banded target with a stiff spring (1200/60), so the
  island feels attached to the pointer. When released, the target is 0 with an underdamped spring (k 260, c 11,
  ζ ≈ 0.34 → 2–3 visible wobbles). The pointer's speed at release is the starting velocity, so a fling overshoots more.
- **The shape stays attached to the top edge** (the top stays flat on the screen edge):
  - down: height grows by `pullY`, width narrows by `neck·pullY` (keeps it looking like one volume), bottom jelly
    bulge driven by `pullY` velocity.
  - sideways: the island gets wider on both sides by `stretchX·|pullX|` and a little shorter (superseded the first
    "lean" version). The liquid's pull towards the cursor gets stronger while dragging.
  - content moves with the bottom edge by `contentFollow` (0.5) of the pull, so text does not slide out of the clip.
- **Threshold feedback**: when the pull crosses the "open" threshold, a small jelly pulse plays and the pill hint
  changes to "Release to open" (and to "Release to stop" for an upward pull while busy). Going back below it
  undoes the change.

## Gesture rules (on release)
| Condition | Action |
|---|---|
| moved < 4 px | normal click (unchanged) |
| `pullY ≥ openAt·L` (about 75 px of mouse travel) or `vy > fling` (700 px/s) | expand: show last reply / steps (pill: open the card for the linger time) |
| `vy < −fling` or upward pull past half of `pullUp` | collapse; if busy (speaking/thinking/acting): Stop |
| otherwise | spring back only |
During push-to-talk (hotkey held), the island does not respond to drags.

## Electron specifics
- The window ignores the mouse except over the island rect (`setIgnoreMouseEvents` + forward). On `pointerdown`, the
  renderer tells main `drag: true` so the window keeps mouse events until `pointerup`, and the renderer uses
  `setPointerCapture`, so a pointer outside the window still sends events.
- The window must fit the stretched island (+40 px height, ±30 px lean), so check `WIN_H`/`WIN_W` margins.
- The reported island rect includes the pull, so hover/click-through stay correct while it wobbles.
- Reduced motion: no wobble (critically damped return), gestures still work.

## Settings (new, per state like the rest)
`pullLimitY 40, pullLimitX 30, pullUp 12, rubber 0.55, pullStiffness 260, pullDamping 11, neck 0.25, stretchX 0.7,
contentFollow 0.5, openAt 0.5, fling 700`

## Steps
1. Playground: springs, rubber band, lean/neck/bulge in `islandPath`, gesture detection, threshold feedback, sliders. (1 h)
2. Visual check (recorded drag sequence via scripted pointer events, frames captured). (0.5 h)
3. User tunes; values to `settings.json`.
4. App: `squircle.ts` lean, `Island.tsx` drag + gestures, controller `expand()` / `collapse()`, main `drag` IPC. (1.5 h)
5. Verify in the real window (real mouse drag via script), docs (ux.md, decisions ADR). (0.5 h)
