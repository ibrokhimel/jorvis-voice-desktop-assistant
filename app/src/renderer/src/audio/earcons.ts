/** Subtle synthesized sound cues (no audio assets). */
const ctx = new AudioContext()
let enabled = true

export const earconState = (): string => ctx.state

export function setSounds(on: boolean): void {
  enabled = on
}

function tone(freqs: number[], { dur = 0.12, gap = 0.07, gain = 0.06, type = 'sine' as OscillatorType } = {}): void {
  if (!enabled) return
  if (ctx.state === 'suspended') void ctx.resume()
  const t0 = ctx.currentTime + 0.01
  freqs.forEach((f, i) => {
    const osc = ctx.createOscillator()
    const g = ctx.createGain()
    const t = t0 + i * gap
    osc.type = type
    osc.frequency.setValueAtTime(f, t)
    g.gain.setValueAtTime(0, t)
    g.gain.linearRampToValueAtTime(gain, t + 0.012)
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur)
    osc.connect(g).connect(ctx.destination)
    osc.start(t)
    osc.stop(t + dur + 0.02)
  })
}

export const earcon = {
  listen: () => tone([660, 990], { gap: 0.06 }),
  release: () => tone([880], { dur: 0.08, gain: 0.035 }),
  done: () => tone([784, 1175], { gap: 0.09, gain: 0.05 }),
  confirm: () => tone([587, 740], { gap: 0.1, gain: 0.05, type: 'triangle' }),
  error: () => tone([330, 247], { gap: 0.12, dur: 0.18, gain: 0.05, type: 'triangle' })
}
