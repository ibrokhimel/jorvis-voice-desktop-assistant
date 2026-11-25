import { nativeImage, type NativeImage } from 'electron'

/** Draws the tray icon (a Siri-style gradient orb on a black disc) as raw pixels — no image assets needed. */
export function makeTrayIcon(size = 32): NativeImage {
  const buf = Buffer.alloc(size * size * 4)
  const c = (size - 1) / 2
  const stops = [
    [59, 130, 246], // blue
    [168, 85, 247], // purple
    [236, 72, 153], // pink
    [249, 115, 22], // orange
    [59, 130, 246]
  ]
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = x - c
      const dy = y - c
      const r = Math.hypot(dx, dy) / c
      const i = (y * size + x) * 4
      if (r > 1) continue
      const edge = Math.min(1, (1 - r) * c) // anti-aliased rim
      let rgb = [0, 0, 0]
      if (r > 0.62) {
        const t = ((Math.atan2(dy, dx) / (2 * Math.PI) + 1) % 1) * (stops.length - 1)
        const a = stops[Math.floor(t)]
        const b = stops[Math.ceil(t)]
        const f = t - Math.floor(t)
        rgb = a.map((v, k) => Math.round(v + (b[k] - v) * f))
      } else if (r < 0.28) {
        rgb = [235, 235, 255]
      }
      // nativeImage bitmaps are BGRA
      buf[i] = rgb[2]
      buf[i + 1] = rgb[1]
      buf[i + 2] = rgb[0]
      buf[i + 3] = Math.round(255 * edge)
    }
  }
  return nativeImage.createFromBitmap(buf, { width: size, height: size })
}
