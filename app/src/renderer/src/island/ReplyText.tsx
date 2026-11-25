/**
 * Jorvis's reply, one sentence (or clause page) at a time, words lit as they are spoken.
 * Runs its own animation frame loop against `speech()` and touches the DOM directly (no React per frame).
 */
import { useEffect, useRef, type JSX } from 'react'
import { CAPTIONS, unitsOf, type Speech } from './captions'

export function ReplyText({ speech }: { speech: () => Speech }): JSX.Element {
  const ref = useRef<HTMLDivElement>(null)
  const source = useRef(speech)
  source.current = speech

  useEffect(() => {
    const box = ref.current!
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    const probe = document.createElement('div')
    probe.className = 'cmain'
    probe.style.cssText = 'position:absolute;visibility:hidden;left:-9999px;top:0'
    document.body.appendChild(probe)
    const memo = new Map<string, boolean>()
    const fits = (t: string): boolean => {
      const w = box.clientWidth
      const key = `${w}|${t}`
      let ok = memo.get(key)
      if (ok === undefined) {
        probe.style.width = `${w}px`
        probe.textContent = t
        const lh = parseFloat(getComputedStyle(probe).lineHeight) || 20
        ok = probe.offsetHeight <= lh * CAPTIONS.maxLines + 1
        memo.set(key, ok)
      }
      return ok
    }

    let text = ''
    let curKey = -1
    let curEnd = -1
    let cur: HTMLSpanElement | null = null
    let locked = new Map<number, number>()

    const fill = (el: HTMLSpanElement, from: number, to: number): void => {
      el.replaceChildren()
      // a page that starts mid-sentence gets a leading ellipsis, so it does not read like a new sentence
      if (from > 0 && !/[.!?]["”’)]?\s*$/.test(text.slice(0, from))) {
        const dots = document.createElement('span')
        dots.className = 'cont'
        dots.textContent = '…'
        el.appendChild(dots)
      }
      const re = /\S+\s*/g
      const part = text.slice(from, to)
      let m: RegExpExecArray | null
      while ((m = re.exec(part))) {
        const w = document.createElement('span')
        w.className = 'w'
        w.textContent = m[0]
        w.dataset.s = String(from + m.index)
        w.dataset.e = String(from + m.index + m[0].trimEnd().length)
        el.appendChild(w)
      }
    }

    let raf = 0
    const tick = (): void => {
      raf = requestAnimationFrame(tick)
      const sp = source.current()
      // a different reply (not a continuation of the one shown): start over
      if (sp.text.length < text.length || !sp.text.startsWith(text.slice(0, 24))) {
        box.replaceChildren()
        cur = null
        curKey = -1
        locked = new Map()
      }
      text = sp.text
      if (!text) return
      const units = unitsOf(text, fits, locked)
      let u = units[0]
      for (const x of units) if (x.s <= sp.spoken) u = x
      // Pages only move forward within a reply. Paging can briefly disagree while the card is resizing
      // (width animates 148 -> 470), and flipping back and forth left the text stuck mid blur-transition.
      if (cur && u.s < curKey) u = units.find((x) => x.s === curKey) ?? { s: curKey, e: curEnd }
      if (u.s !== curKey) {
        for (const old of Array.from(box.children)) {
          old.classList.add('out')
          setTimeout(() => old.remove(), CAPTIONS.sentFade + 40)
        }
        const el = document.createElement('span')
        el.className = 'unit in'
        fill(el, u.s, u.e)
        box.appendChild(el)
        void el.offsetWidth // commit the 'in' style now, so the transition always starts (timers can be throttled)
        el.classList.remove('in')
        cur = el
        curKey = u.s
        curEnd = u.e
      } else if (u.e !== curEnd && cur) {
        fill(cur, u.s, u.e) // the sentence is still streaming in
        curEnd = u.e
      }
      locked.set(u.s, Math.max(locked.get(u.s) ?? 0, u.e))
      if (!cur) return
      // Fully heard (or the cut came after the last word): nothing to dim or blur.
      const heard = sp.spoken >= text.length
      cur.classList.toggle('cut', sp.cut && !heard)
      const karaoke = !reduced.matches && !heard
      for (const w of Array.from(cur.children) as HTMLElement[]) {
        if (!w.dataset.s) continue // the ellipsis
        const s = Number(w.dataset.s)
        const e = Number(w.dataset.e)
        const prog = karaoke ? Math.max(0, Math.min(1, (sp.spoken - s) / Math.max(1, e - s + CAPTIONS.softEdge))) : 1
        w.style.opacity = (CAPTIONS.dimText + (1 - CAPTIONS.dimText) * prog).toFixed(3)
      }
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      probe.remove()
    }
  }, [])

  return <div ref={ref} className="cmain reply" />
}
