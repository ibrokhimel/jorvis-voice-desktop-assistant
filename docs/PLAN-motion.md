# Island shape & liquid motion — plan

Status: **implemented** 2026-11-25 (tuned values in `app/src/renderer/src/island/settings.json`; verified with `JORVIS_UI_DEMO=1` recording). Design reference: Vellum `dynamicisland.pen` (10 state boards + corner comparison).

## Decisions (2026-11-25)
- Glow: **subtle** — thin rim, soft low-opacity glow, colour mainly on activity.
- Jelly: **medium** — visible overshoot + bottom bulge, settles in ~450 ms.
- Cursor: **swell + liquid follows** on hover, squish on press.
- Process: **prototype first** in a standalone browser playground (`app/playground/island.html`) with sliders; port the
  tuned values to the app only after review.

## Goal
1. The app island uses the exact shape from the Vellum design: flat top, concave 14 px shoulders, bottom corners with
   Figma-style 60 % corner smoothing (G² continuous), r = 32 expanded / 18 pill.
2. Motion feels like iOS Siri: liquid, springy, reacting to voice and to the cursor — never decorative noise.

## Why the current approach can't do it
- CSS `corner-shape: squircle` is `superellipse(2)`, a different (rounder) curve than Figma 60 %, and has no shoulders.
- `motion` `layout` animates size with `transform: scale`, which would stretch a clip path, text and the glow.

## Architecture
Render the island as layers inside one absolutely positioned `Island` component. Size is driven explicitly, not by CSS layout.

| Layer | What | Tech |
|---|---|---|
| 0 Glow | Soft coloured light outside the shape | 2D canvas copy of the liquid layer, CSS `blur()`, opacity by phase |
| 1 Liquid | Flowing Siri colours (the "fluid") | One WebGL fragment shader, ~60 fps, canvas = island bounds + glow margin |
| 2 Rim | 1.5–3.5 px band of liquid colour along sides/bottom/shoulders | Liquid canvas clipped with `clip-path: path(outer)` |
| 3 Body | Black surface | `div` with `clip-path: path(inner)` (outer inset by rim width) |
| 4 Content | Orb, captions, steps, buttons | Normal DOM, laid out at the *target* width |

- `squircle.ts`: pure function `islandPath(w, h, r, smoothing, shoulder, bulge)` → SVG path string (same maths as the
  Vellum boards, figma-squircle algorithm). Unit-tested against the Vellum geometry.
- Size loop: content is measured (ResizeObserver) → target `w,h` → two springs (`motion` `animate`/`useSpring`) → each
  frame recompute `outer`/`inner` paths and update the clip paths + shader uniforms. No React re-render per frame.
- Click-through rect reported from the animated size (unchanged IPC).

## Liquid feel (the satisfying part)
1. **Jelly resize** — springs with slight overshoot (stiffness ≈ 380, damping ≈ 24). Velocity deforms the path:
   the bottom edge bows down when growing, up when shrinking (`bulge = clamp(vh · k)`), sides pinch slightly. Settles in ~450 ms.
2. **Liquid colour** — shader: domain-warped FBM noise flowing along the rim, palette per phase
   (Siri blue-violet-pink-orange; amber = confirm; red = error; grey = offline). Speed, brightness and rim width follow `--level`
   (mic while listening, Jorvis voice while speaking), so the edge *breathes* with speech like iOS 18 Siri.
3. **Phase motion**
   - idle pill: glow almost off, slow drift; online dot.
   - listening: rim lights up from the top shoulders down (wipe, 250 ms), pulses with your voice.
   - thinking: colours swirl faster around the rim (loop), no level.
   - speaking: waves driven by Jorvis's voice.
   - acting: steady flow + per-step tick (small bounce when a step completes).
   - confirm: amber, slow "heartbeat" pulse until answered.
   - error: red flash + quick horizontal wobble (spring shake, 1 time).
   - offline/reconnecting: grey, desaturated, slow.
4. **Interactive**
   - hover: island swells (+6 px w, +2 px h) and glow brightens; liquid pulled toward the cursor (shader uniform).
   - press: squish (−3 px h, +8 px w), release springs back and starts talking (as now).
   - hotkey hold: same squish as press, so keyboard and mouse feel identical.
5. **Content transitions** — iOS style: old content blurs out (6 px, 120 ms), new content fades/blurs in after the shape
   has mostly morphed; step rows slide in with stagger 40 ms.
6. **Accessibility** — `prefers-reduced-motion`: no wobble/bulge/shader flow, plain cross-fades; colours and states unchanged.
   Shader falls back to a static CSS conic gradient if WebGL is unavailable.

## Verification
- Unit test `islandPath` (vitest): path closes, corner budget clamping, matches Vellum geometry for 470×68 r32.
- UI demo mode: `JORVIS_UI_DEMO=1` cycles every phase with a fake level, no backend needed.
- Record the demo mode with ffmpeg (gdigrab) → `docs/evidence/motion-*.mp4`, plus PNG frames per state; compare with Vellum boards.
- Check frame time in DevTools (target < 4 ms/frame; island canvas ≤ 560×380).
- Real-app smoke: hotkey, click, Stop, confirm buttons, click-through still correct.

## Files
- new: `app/src/renderer/src/island/squircle.ts`, `Island.tsx`, `liquid.ts` (WebGL), `useIslandSize.ts`, `demo.ts`
- change: `App.tsx` (use `Island`), `styles.css` (remove old glow/rim/shoulder CSS), `main/index.ts` (demo flag),
  `docs/ux.md` + `docs/decisions.md` (new ADR), README limitations.

## Effort / risk
~3–4 h. Risks: WebGL in a transparent always-on-top window (fallback ready); clip-path updates per frame
(cheap in Chromium 140 / Electron 45, measured during build).
