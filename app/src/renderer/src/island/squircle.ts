/**
 * Island outline as an SVG path: flat top on the screen edge, concave "shoulders" joining the edge,
 * bottom corners with Figma-style corner smoothing (G2-continuous, same maths as the figma-squircle
 * library), plus optional jelly deformation (bottom bulge, side pinch) driven by spring velocity.
 */

export interface Corner {
  p: number // distance from the corner where the curve starts
  R: number // arc radius
  arc: number
  a: number
  b: number
  c: number
  d: number
}

/** Corner parameters; `budget` is the longest straight run the corner may consume. */
export function corner(radius: number, smoothing: number, budget: number): Corner {
  let R = radius
  let sm = smoothing
  let p = (1 + sm) * R
  if (p > budget) {
    sm = Math.max(0, Math.min(budget / R - 1, 1))
    p = Math.min(p, budget)
    R = Math.min(R, budget)
  }
  const rad = Math.PI / 180
  const am = 90 * (1 - sm)
  const arc = Math.sin((am / 2) * rad) * R * Math.SQRT2
  const al = (90 - am) / 2
  const p34 = R * Math.tan((al / 2) * rad)
  const be = 45 * sm
  const c = p34 * Math.cos(be * rad)
  const d = c * Math.tan(be * rad)
  const b = (p - arc - c - d) / 3
  const a = 2 * b
  return { p, R, arc, a, b, c, d }
}

const f = (n: number): number => Math.round(n * 100) / 100

/**
 * @param ox left edge of the whole shape (left shoulder start)
 * @param w island width (between the shoulders)
 * @param h island height
 * @param r bottom corner radius
 * @param sm corner smoothing 0..1
 * @param sh shoulder radius
 * @param bulge px the bottom edge bows down (negative = up)
 * @param pinch px the sides bow inward
 * @param lean px the bottom edge is shifted sideways (pull toward the cursor)
 */
export function islandPath(
  ox: number,
  w: number,
  h: number,
  r: number,
  sm: number,
  sh: number,
  bulge = 0,
  pinch = 0,
  lean = 0
): string {
  w = Math.max(w, 4)
  h = Math.max(h, sh + 4)
  const { p, R, arc, a, b, c, d } = corner(Math.max(r, 0.5), sm, Math.max(1, Math.min(w / 2, h - sh)))
  const x0 = ox + sh
  const x1 = ox + sh + w
  const right = ox + w + 2 * sh
  const yS = sh
  const yC = h - p
  const third = (yC - yS) / 3
  const L = x1 - p - (x0 + p)
  // lean: points move sideways in proportion to their depth, so the top stays on the screen edge
  const P = (x: number, y: number): string => `${f(x + (lean * Math.max(0, y)) / h)} ${f(y)}`
  return [
    `M ${f(ox)} 0 L ${f(right)} 0`,
    `A ${f(sh)} ${f(sh)} 0 0 0 ${P(x1, yS)}`,
    `C ${P(x1 - pinch, yS + third)} ${P(x1 - pinch, yS + 2 * third)} ${P(x1, yC)}`,
    `C ${P(x1, h - p + a)} ${P(x1, h - p + a + b)} ${P(x1 - d, h - p + a + b + c)}`,
    `A ${f(R)} ${f(R)} 0 0 1 ${P(x1 - d - arc, h - p + a + b + c + arc)}`,
    `C ${P(x1 - d - arc - c, h)} ${P(x1 - p + a, h)} ${P(x1 - p, h)}`,
    `C ${P(x1 - p - L / 3, h + bulge)} ${P(x0 + p + L / 3, h + bulge)} ${P(x0 + p, h)}`,
    `C ${P(x0 + p - a, h)} ${P(x0 + p - a - b, h)} ${P(x0 + d + arc, h - d)}`,
    `A ${f(R)} ${f(R)} 0 0 1 ${P(x0 + d, h - d - arc)}`,
    `C ${P(x0, h - p + a + b)} ${P(x0, h - p + a)} ${P(x0, yC)}`,
    `C ${P(x0 + pinch, yS + 2 * third)} ${P(x0 + pinch, yS + third)} ${P(x0, yS)}`,
    `A ${f(sh)} ${f(sh)} 0 0 0 ${f(ox)} 0 Z`
  ].join(' ')
}

/** Critically-safe spring integrated with sub-steps (stable for stiff settings). */
export class Spring {
  v = 0
  target: number
  constructor(public x: number) {
    this.target = x
  }
  step(dt: number, k: number, c: number): void {
    const n = Math.max(1, Math.ceil(dt * 240))
    const h = dt / n
    for (let i = 0; i < n; i++) {
      this.v += (-k * (this.x - this.target) - c * this.v) * h
      this.x += this.v * h
    }
  }
}
