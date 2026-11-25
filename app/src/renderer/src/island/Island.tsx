/**
 * The island surface. Layers (back to front):
 *   glow   - 2D canvas: the liquid clipped to the outline, blurred outward by CSS
 *   liquid - WebGL canvas clipped to the outer outline -> visible only as the rim
 *   body   - black surface clipped to the inner outline (outer inset by the rim width)
 *   content- React children, clipped to the inner outline, laid out at the target width
 * Size, radius, shoulders and rim are springs; the outline is rebuilt every frame (see squircle.ts).
 * Everything per-frame bypasses React.
 */
import { useEffect, useRef, type JSX, type ReactNode } from 'react'
import { controller, type Phase } from '../controller'
import { Liquid, hexRgb } from './liquid'
import { PALETTES, settingsFor, type IslandSettings } from './settings'
import { Spring, islandPath } from './squircle'

const PILL_W = 148
const EXPANDED_W = 470
const PILL_H = 36

interface Props {
  phase: Phase
  pill: boolean
  /** Changes when a step completes -> a small bounce. */
  bump: number
  /** The panel is open (second pull stop). */
  panel?: boolean
  label: string
  children: ReactNode
}

interface Engine {
  setPhase(phase: Phase, pill: boolean): void
  setPanel(open: boolean): void
  bump(): void
  dispose(): void
}

export function Island({ phase, pill, bump, panel = false, label, children }: Props): JSX.Element {
  const root = useRef<HTMLDivElement>(null)
  const glow = useRef<HTMLCanvasElement>(null)
  const liquid = useRef<HTMLCanvasElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const card = useRef<HTMLDivElement>(null)
  const hint = useRef<HTMLDivElement>(null)
  const engine = useRef<Engine | null>(null)

  useEffect(() => {
    engine.current = createEngine({
      root: root.current!,
      glow: glow.current!,
      liquid: liquid.current!,
      body: body.current!,
      content: content.current!,
      card: card.current!,
      hint: hint.current!
    })
    return () => engine.current?.dispose()
  }, [])
  useEffect(() => engine.current?.setPhase(phase, pill), [phase, pill])
  useEffect(() => engine.current?.setPanel(panel), [panel])
  useEffect(() => {
    if (bump > 0) engine.current?.bump()
  }, [bump])

  return (
    <div ref={root} className="isl" role="status" aria-live="polite" aria-label={label}>
      <canvas ref={glow} className="isl-glow" aria-hidden />
      <canvas ref={liquid} className="isl-liquid" aria-hidden />
      <div ref={body} className="isl-body" aria-hidden />
      <div ref={hint} className="isl-pullhint" aria-hidden />
      <div ref={content} className="isl-content">
        <div ref={card} className="isl-card" style={{ width: pill ? PILL_W : EXPANDED_W }}>
          {children}
        </div>
      </div>
    </div>
  )
}

interface Els {
  root: HTMLDivElement
  glow: HTMLCanvasElement
  liquid: HTMLCanvasElement
  body: HTMLDivElement
  content: HTMLDivElement
  card: HTMLDivElement
  hint: HTMLDivElement
}

function createEngine(el: Els): Engine {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  const dpr = Math.min(2, window.devicePixelRatio || 1)
  const lq = new Liquid(el.liquid, dpr)
  const gctx = el.glow.getContext('2d')!
  if (!lq.ok) el.liquid.classList.add('fallback')

  let stageW = 0
  let stageH = 0
  const resize = (): void => {
    stageW = el.root.clientWidth
    stageH = el.root.clientHeight
    lq.resize(stageW, stageH)
    el.glow.width = Math.round(stageW * dpr)
    el.glow.height = Math.round(stageH * dpr)
  }
  resize()
  window.addEventListener('resize', resize)

  // --- state
  let phase: Phase = 'idle'
  let pill = true
  let S: IslandSettings = settingsFor('idle')
  let contentH = PILL_H
  const w = new Spring(PILL_W)
  const h = new Spring(PILL_H)
  const r = new Spring(S.pillRadius)
  const sh = new Spring(S.shoulder)
  const sm = new Spring(S.smoothing)
  const rim = new Spring(S.rim)
  const x = new Spring(0)
  const hoverS = new Spring(0)
  const press = new Spring(0)
  const dim = new Spring(S.brightness)
  const glowS = new Spring(0)
  const speed = new Spring(S.flow)
  let pal = PALETTES[S.palette].map(hexRgb)
  let palTarget = pal
  let level = 0
  let liquidT = 0
  let pourT = 1
  let mouse: [number, number] = [-999, -999]
  let hover = 0
  let pointerDown = false
  // pull: rubber-banded drag, underdamped spring back, gestures on release (docs/PLAN-pull.md)
  const pullX = new Spring(0)
  const pullY = new Spring(0)
  // axis: a pull stretches along one axis only (chosen by the first movement), never leans or rotates
  let drag: {
    x0: number
    y0: number
    dx: number
    dy: number
    moved: boolean
    axis: 'x' | 'y'
    samples: [number, number, number][]
  } | null = null
  let armed: '' | 'peek' | 'panel' | 'close' = ''
  let panelOpen = false
  let lastRect = ''
  let lastOuter = ''
  let blank = false

  // --- content height follows the card's natural layout
  const ro = new ResizeObserver(() => {
    contentH = pill ? PILL_H : Math.max(PILL_H, el.card.offsetHeight)
  })
  ro.observe(el.card)

  // --- pointer: the main process forwards mouse moves even while the window is click-through
  const inside = (px: number, py: number): boolean =>
    Math.abs(px - (stageW / 2 + x.x)) <= w.x / 2 + Math.abs(pullX.x) * S.stretchX + 4 && py >= 0 && py <= h.x + Math.max(0, pullY.x) + 4
  const onMove = (e: MouseEvent): void => {
    mouse = [e.clientX, e.clientY]
    setHover(inside(e.clientX, e.clientY))
  }
  const onLeave = (): void => setHover(false)
  // CSS :hover is unreliable in the click-through window, so hover is a class driven from here.
  const setHover = (on: boolean): void => {
    if ((hover === 1) !== on) controller.setHover(on)
    hover = on ? 1 : 0
    el.root.classList.toggle('isl-hover', on)
  }
  const rubberBand = (d: number, L: number): number =>
    L <= 0 ? 0 : Math.sign(d) * (1 - 1 / ((Math.abs(d) * S.rubber) / L + 1)) * L
  const upAt = (): number => S.pullUp * 0.3
  const openAt = (): number => S.openAt * S.pullLimitY
  const setArmed = (a: typeof armed): void => {
    if (a === armed) return
    if (a && !reduced.matches) h.v += 160 // little jelly pulse when the threshold is crossed
    armed = a
    if (a)
      el.hint.textContent =
        a === 'peek' ? 'Release to open' : a === 'panel' ? 'Release for panel' : panelOpen ? 'Release to close' : controller.busy ? 'Release to stop' : 'Release to close'
    el.hint.classList.toggle('on', !!a)
  }
  // What a release would do now. Two stops: a short pull peeks at the last reply, a long pull (or pulling an already
  // open island) opens the panel; up closes one level at a time.
  const intent = (raw: number, py: number, vy: number): typeof armed => {
    if (py <= -upAt() || vy < -S.fling) return 'close'
    if (panelOpen) return ''
    if (!(py >= openAt() || vy > S.fling)) return ''
    if (pill) return raw >= S.panelAt || vy > S.fling * 2 ? 'panel' : 'peek'
    return 'panel'
  }
  const onDown = (e: PointerEvent): void => {
    // inside the panel only the header and empty areas start a pull; lists, fields and buttons keep their own clicks
    if ((e.target as Element).closest?.('.sheet input, .sheet button, .sheet .sheet-list, .sheet .menu')) return
    pointerDown = true
    if (e.button !== 0 || controller.pttHeld) return
    drag = { x0: e.screenX, y0: e.screenY, dx: 0, dy: 0, moved: false, axis: 'y', samples: [[performance.now(), e.screenX, e.screenY]] }
    window.jorvis.setDragging(true)
    try {
      el.card.setPointerCapture(e.pointerId)
    } catch {
      /* capture is best effort */
    }
  }
  const onDragMove = (e: PointerEvent): void => {
    if (!drag) return
    drag.dx = e.screenX - drag.x0
    drag.dy = e.screenY - drag.y0
    if (!drag.moved && Math.hypot(drag.dx, drag.dy) > 4) {
      drag.moved = true
      drag.axis = Math.abs(drag.dx) > Math.abs(drag.dy) ? 'x' : 'y'
      pointerDown = false
    }
    const now = performance.now()
    drag.samples.push([now, e.screenX, e.screenY])
    while (drag.samples.length > 2 && now - drag.samples[0][0] > 90) drag.samples.shift()
  }
  // a drag must not also count as a click on the pill / buttons underneath
  const swallowClick = (e: MouseEvent): void => {
    e.stopPropagation()
    e.preventDefault()
  }
  const onUp = (e: PointerEvent): void => {
    pointerDown = false
    if (!drag) return
    const d = drag
    drag = null
    window.jorvis.setDragging(false)
    setArmed('')
    if (!d.moved) return
    window.addEventListener('click', swallowClick, { capture: true, once: true })
    setTimeout(() => window.removeEventListener('click', swallowClick, { capture: true }), 50)
    d.samples.push([performance.now(), e.screenX, e.screenY])
    const a = d.samples[0]
    const b = d.samples[d.samples.length - 1]
    const secs = Math.max(0.016, (b[0] - a[0]) / 1000)
    const vx = (b[1] - a[1]) / secs
    const vy = (b[2] - a[2]) / secs
    // the pointer's speed carries into the spring: a fling overshoots more
    if (!reduced.matches) {
      pullX.v += Math.max(-1500, Math.min(1500, vx * 0.35))
      pullY.v += Math.max(-1500, Math.min(1500, vy * 0.35))
    }
    const it = intent(d.dy, pullY.x, vy)
    console.info(`pull: ${it || 'back'} (drag ${d.dy.toFixed(0)}px, stretch ${pullY.x.toFixed(1)}, speed ${vy.toFixed(0)}px/s)`)
    if (it === 'peek') controller.peek()
    else if (it === 'panel') controller.openPanel()
    else if (it === 'close') controller.dismiss()
  }
  window.addEventListener('mousemove', onMove)
  document.addEventListener('mouseleave', onLeave)
  el.card.addEventListener('pointerdown', onDown)
  window.addEventListener('pointermove', onDragMove)
  window.addEventListener('pointerup', onUp)
  window.addEventListener('pointercancel', onUp)

  const heartbeat = (now: number): number => {
    const b = (now / 1000) % 1.1
    return Math.exp(-b * 9) + (b > 0.22 ? 0.6 * Math.exp(-(b - 0.22) * 9) : 0)
  }

  let raf = 0
  let last = performance.now()
  const frame = (now: number): void => {
    raf = requestAnimationFrame(frame)
    const dt = Math.min(0.05, (now - last) / 1000)
    last = now
    const still = reduced.matches

    // voice level for this state
    const want =
      phase === 'listening' || phase === 'speaking'
        ? controller.level
        : phase === 'confirm' && !still
          ? heartbeat(now) * 0.6
          : 0
    const target = Math.min(1, want) * S.levelBoost
    level += (target - level) * (target > level ? 0.45 : 0.12)

    // springs
    const k = S.stiffness
    const c = still ? 2 * Math.sqrt(k) : S.damping
    hoverS.target = hover
    press.target = pointerDown || controller.pttHeld ? 1 : 0
    hoverS.step(dt, 300, 26)
    press.step(dt, 700, 30)
    w.target = (pill ? PILL_W : EXPANDED_W) + hoverS.x * S.hoverSwell + press.x * S.pressSquish
    h.target = contentH + hoverS.x * S.hoverSwell * 0.33 - press.x * S.pressSquish * 0.4
    r.target = pill ? S.pillRadius : S.radius
    sh.target = S.shoulder
    sm.target = S.smoothing
    rim.target = S.rim
    for (const s of [w, h, r, sh, sm, rim]) s.step(dt, k, c)
    x.step(dt, 900, 14)
    if (drag && drag.moved) {
      pullX.target = drag.axis === 'x' ? rubberBand(drag.dx, S.pullLimitX) : 0
      pullY.target = drag.axis === 'x' ? 0 : drag.dy >= 0 ? rubberBand(drag.dy, S.pullLimitY) : rubberBand(drag.dy, S.pullUp)
      pullX.step(dt, 1200, 60) // attached to the pointer
      pullY.step(dt, 1200, 60)
      setArmed(intent(drag.dy, pullY.target, 0))
    } else {
      pullX.target = 0
      pullY.target = 0
      const pk = S.pullStiffness
      const pc = still ? 2 * Math.sqrt(pk) : S.pullDamping
      pullX.step(dt, pk, pc)
      pullY.step(dt, pk, pc)
    }
    dim.target = S.brightness
    glowS.target = S.glow * (1 + level * 0.8)
    speed.target = S.flow
    dim.step(dt, 120, 22)
    glowS.step(dt, 120, 22)
    speed.step(dt, 60, 16)
    pal = pal.map((col, i) => col.map((v, j) => v + (palTarget[i][j] - v) * Math.min(1, dt * 6)))
    pourT = Math.min(1, pourT + dt * 2.6)

    // outline
    const jelly = still ? 0 : S.jelly
    const pinchK = still ? 0 : S.pinch
    const py = pullY.x
    const sx = Math.abs(pullX.x) // sideways pull = wider (both sides), a little shorter
    const W = Math.max(40, w.x + sx * S.stretchX * 2 - Math.max(0, py) * S.neck * 2)
    const H = Math.max(20, h.x + py - sx * S.neck)
    const bulge = Math.max(-18, Math.min(18, (h.v + pullY.v * 0.6) * jelly))
    const pinch = Math.max(-6, Math.min(6, w.v * pinchK))
    const shoulder = Math.max(0, sh.x)
    const rimW = Math.max(0, rim.x + level * S.rimLevel)
    const total = W + 2 * shoulder
    const ox = stageW / 2 - total / 2 + x.x
    const smooth = Math.max(0, Math.min(1, sm.x))
    const outer = islandPath(ox, W, H, r.x, smooth, shoulder, bulge, pinch)
    if (outer !== lastOuter) {
      lastOuter = outer
      const inner = islandPath(ox, W - 2 * rimW, H - rimW, Math.max(0.5, r.x - rimW), smooth, shoulder + rimW, bulge, pinch)
      el.liquid.style.clipPath = `path('${outer}')`
      el.body.style.clipPath = `path('${inner}')`
      el.content.style.clipPath = `path('${inner}')`
      el.card.style.left = `${stageW / 2 + x.x}px`
      el.card.style.translate = `0 ${(Math.max(0, py) * S.contentFollow).toFixed(1)}px`
      el.hint.style.left = `${(stageW / 2 + x.x).toFixed(1)}px`
      el.hint.style.top = `${(H + 10).toFixed(1)}px`
    }

    // clickable area for the main process
    const rect = `${Math.round(stageW / 2 - W / 2 + x.x)},${Math.round(W)},${Math.round(H)}`
    if (rect !== lastRect) {
      lastRect = rect
      window.jorvis.setIslandRect({ x: stageW / 2 - W / 2 + x.x, y: 0, width: W, height: H })
    }

    // liquid (skipped while invisible, e.g. the idle pill)
    liquidT += dt * speed.x * (1 + level * 1.5)
    const visible = dim.x > 0.01 || glowS.x > 0.01
    if (lq.ok && (visible || !blank)) {
      lq.draw({
        t: liquidT,
        level,
        dim: Math.max(0, dim.x),
        reveal: still ? 2 : (1 - (1 - pourT) ** 3) * 1.3,
        palette: pal,
        mouse,
        hover: still ? 0 : Math.min(1.6, hoverS.x + Math.hypot(sx, py) / 30) * S.follow
      })
      blank = !visible
    }
    const g = Math.max(0, Math.min(1, glowS.x))
    el.glow.style.opacity = g.toFixed(3)
    if (g > 0.005 && lq.ok) {
      gctx.setTransform(1, 0, 0, 1, 0, 0)
      gctx.clearRect(0, 0, el.glow.width, el.glow.height)
      gctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      gctx.save()
      gctx.clip(new Path2D(outer))
      gctx.drawImage(el.liquid, 0, 0, stageW, stageH)
      gctx.restore()
    }
  }
  raf = requestAnimationFrame(frame)

  return {
    setPhase(next, nextPill) {
      const prev = phase
      phase = next
      pill = nextPill
      S = settingsFor(next)
      palTarget = PALETTES[S.palette].map(hexRgb)
      el.glow.style.filter = `blur(${S.glowBlur}px)`
      contentH = pill ? PILL_H : Math.max(PILL_H, el.card.offsetHeight)
      if (prev !== next && !reduced.matches) {
        pourT = 0
        if (next === 'error') x.v = -520 // one quick head-shake
      }
    },
    setPanel(open) {
      panelOpen = open
    },
    bump() {
      if (!reduced.matches) h.v += 120
    },
    dispose() {
      cancelAnimationFrame(raf)
      ro.disconnect()
      window.removeEventListener('resize', resize)
      window.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseleave', onLeave)
      el.card.removeEventListener('pointerdown', onDown)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
      window.removeEventListener('pointermove', onDragMove)
    }
  }
}
