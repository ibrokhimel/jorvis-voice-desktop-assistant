/**
 * Reply captions: one sentence at a time, words lit as Jorvis speaks them (karaoke).
 * Tuned in app/playground/island.html (see docs/PLAN-captions.md).
 *
 * Timing: Gemini Live sends the transcript as untimed text, interleaved with audio. Every time an audio chunk
 * arrives we store an anchor (seconds of audio received so far, characters of text received so far). The spoken
 * position is the anchor curve read at the seconds actually played, so text without audio yet is never lit.
 */
import raw from './settings.json'

export interface CaptionSettings {
  softEdge: number // chars over which a word fades from dim to lit
  dimText: number // opacity of words not spoken yet
  maxLines: number // reply lines before a sentence is paged
  sentFade: number // ms for the sentence change
  lingerBase: number // s the island stays open after the reply
  lingerCps: number // + reading time: characters per second
  lingerMax: number // s cap
}

export const CAPTIONS: CaptionSettings = {
  softEdge: 6,
  dimText: 0.35,
  maxLines: 3,
  sentFade: 160,
  lingerBase: 3,
  lingerCps: 15,
  lingerMax: 12,
  ...((raw as { captions?: Partial<CaptionSettings> }).captions ?? {})
}

/** The Live model occasionally leaks markup (e.g. <audio>…</audio>) into its transcript; never show it. */
export const clean = (text: string): string =>
  text
    .replace(/<(\w+)>[\s\S]*?<\/\1>/g, '') // complete tag blocks
    .replace(/<[^>]*>?/g, '') // stray or half-streamed tags
    .replace(/([.!?])(?=[A-Z])/g, '$1 ') // "done.The" -> "done. The" (two replies glued together)
    .replace(/\s+/g, ' ')
    .trim()

/** What the reply caption needs each frame. */
export interface Speech {
  text: string // cleaned reply text received so far
  spoken: number // characters the user has heard
  cut: boolean // barge-in / Stop: the rest will never be spoken
}

export interface Span {
  s: number
  e: number
}

const ABBREV = /^(e\.g|i\.e|p\.m|a\.m|dr|mr|mrs|ms|vs|etc|no)\.$/i

/** Sentences as [s, e) offsets; keeps "e.g. in", "3.5" and similar together. */
export function splitSentences(text: string): Span[] {
  const out: Span[] = []
  const re = /[.!?]+["”’)]?(\s+|$)/g
  let s = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    const end = m.index + m[0].length
    if (end === m.index) break
    const prevWord = text.slice(s, m.index + 1).split(/\s+/).pop() ?? ''
    const next = text[end] ?? ''
    if (ABBREV.test(prevWord) && next && !/[A-Z]/.test(next)) continue
    out.push({ s, e: end })
    s = end
  }
  if (s < text.length) out.push({ s, e: text.length })
  return out
}

/**
 * Display units: sentences, paged when longer than maxLines (prefer a clause boundary). `locked` holds the end
 * already shown for a unit start, so streamed words never move to the next page after appearing.
 */
export function unitsOf(
  text: string,
  fits: (t: string) => boolean,
  locked: Map<number, number>
): Span[] {
  const units: Span[] = []
  for (const sen of splitSentences(text)) {
    let start = sen.s
    while (start < sen.e) {
      const rest = text.slice(start, sen.e)
      if (fits(rest)) {
        units.push({ s: start, e: sen.e })
        break
      }
      const lock = (locked.get(start) ?? 0) - start
      let bestClause = -1
      let bestWord = -1
      const re = /\s+/g
      let m: RegExpExecArray | null
      while ((m = re.exec(rest))) {
        const head = rest.slice(0, m.index)
        if (!fits(head)) break
        bestWord = m.index + m[0].length
        if (/[,;:]$/.test(head)) bestClause = bestWord
      }
      let cut = bestClause > 0 && bestClause >= lock ? bestClause : bestWord
      if (cut <= 0) cut = rest.length
      units.push({ s: start, e: start + cut })
      start += cut
    }
    // A long sentence can end on a tiny orphan page ("active services or testing."). Once the sentence is
    // complete, and before that page has been shown, start it earlier so it carries some context
    // ("…shouldn't be used for active services or testing."). Pages may overlap; the karaoke keeps the
    // already-spoken words lit.
    const n = units.length
    const complete = /[.!?]["”’)]?\s*$/.test(text.slice(sen.s, sen.e))
    if (complete && n >= 2 && units[n - 2].s >= sen.s && !locked.has(units[n - 1].s)) {
      const lastPage = units[n - 1]
      const prev = units[n - 2]
      if (lastPage.e - lastPage.s < 0.45 * (prev.e - prev.s)) {
        let s = lastPage.s
        const floor = prev.s + Math.floor((prev.e - prev.s) / 2)
        const re = /\S+\s+$/
        while (s > floor) {
          const m = re.exec(text.slice(0, s))
          if (!m || m.index < floor || !fits(text.slice(m.index, lastPage.e))) break
          s = m.index
        }
        lastPage.s = s
      }
    }
  }
  return units
}

/** Characters spoken after `played` seconds, from (seconds received, chars received) anchors. */
export function spokenChars(anchors: { t: number; c: number }[], played: number): number {
  let prev = { t: 0, c: 0 }
  for (const a of anchors) {
    if (a.t >= played) {
      const span = a.t - prev.t
      return span > 0 ? prev.c + ((a.c - prev.c) * (played - prev.t)) / span : a.c
    }
    prev = a
  }
  return prev.c
}

/** How long to keep the expanded island after the reply: base + reading time of the last sentence. */
export function lingerMs(text: string): number {
  const units = splitSentences(text)
  const last = units.length ? text.slice(units[units.length - 1].s).trim().length : 0
  return Math.min(CAPTIONS.lingerMax, CAPTIONS.lingerBase + last / CAPTIONS.lingerCps) * 1000
}
