/**
 * Island look & feel, tuned in the browser playground (app/playground/island.html).
 * `settings.json` = the "Copy settings JSON" output: one default group + per-state overrides.
 */
import type { Phase } from '../controller'
import raw from './settings.json'

export type Palette = 'siri' | 'amber' | 'red' | 'grey'

export interface IslandSettings {
  radius: number // expanded bottom-corner radius (px)
  pillRadius: number // collapsed pill bottom-corner radius (px)
  smoothing: number // Figma corner smoothing 0..1 (0.6 = iOS)
  shoulder: number // concave fillet where the island meets the screen edge (px)
  stiffness: number // size spring
  damping: number
  jelly: number // bottom-edge bulge per px/s of height velocity
  pinch: number // side pinch per px/s of width velocity
  rim: number // liquid rim width (px)
  rimLevel: number // extra rim width at full voice level
  glow: number // outer glow opacity 0..1
  glowBlur: number // px
  brightness: number // liquid brightness
  flow: number // liquid flow speed
  levelBoost: number // voice reactivity
  palette: Palette
  hoverSwell: number // px wider on hover
  pressSquish: number // px wider / shorter while pressed or hotkey held
  follow: number // how strongly the liquid is pulled toward the cursor
  // pull (drag the island; see docs/PLAN-pull.md)
  pullLimitY: number // max px down (rubber band asymptote)
  pullLimitX: number // max px sideways
  pullUp: number // max px up
  rubber: number // resistance (iOS uses 0.55)
  pullStiffness: number // spring back after release
  pullDamping: number // low = wobbly
  neck: number // px narrower per px pulled down (each side)
  stretchX: number // px wider on each side per px pulled sideways
  contentFollow: number // content moves with the pull by this much
  openAt: number // fraction of pullLimitY that opens the island on release
  fling: number // px/s release speed that counts as a flick
  panelAt: number // px of mouse travel for the second stop (the panel)
}

const all = raw as { default: IslandSettings; states: Partial<Record<Phase, Partial<IslandSettings>>> }

export function settingsFor(phase: Phase): IslandSettings {
  return { ...all.default, ...(all.states[phase] ?? {}) }
}

export const PALETTES: Record<Palette, [string, string, string, string]> = {
  siri: ['#3b82f6', '#8b5cf6', '#ec4899', '#f97316'],
  amber: ['#f59e0b', '#fbbf24', '#f97316', '#fb923c'],
  red: ['#ef4444', '#f97316', '#e11d48', '#f43f5e'],
  grey: ['#52525b', '#71717a', '#3f3f46', '#a1a1aa']
}
