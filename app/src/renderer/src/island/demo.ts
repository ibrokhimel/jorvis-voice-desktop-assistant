/**
 * UI demo (JORVIS_UI_DEMO=1 -> renderer URL #demo): cycles through every island state with sample
 * content so the shape, liquid and transitions can be reviewed and recorded without the backend.
 */
import type { Step, View } from '../controller'
import { clean, type Speech } from './captions'

const base: View = {
  phase: 'idle',
  expanded: false,
  panel: false,
  connection: 'online',
  userText: '',
  jorvisText: '',
  steps: [],
  confirm: null,
  error: null,
  offlineReason: null,
  hotkeyLabel: 'F8',
  clickMode: false,
  yolo: false,
  turns: [],
  timers: [],
  files: [],
  muted: false,
  mics: [{ id: 'a', label: 'MicStream' }, { id: 'b', label: 'Headset mic' }],
  micId: 'a',
  contextApp: 'chrome'
}

const step = (id: string, title: string, status: Step['status'], detail?: string): Step =>
  ({ id, title, status, detail }) as Step

const SCRIPT: [number, Partial<View>][] = [
  [2500, {}],
  [2600, { phase: 'listening', expanded: true, userText: 'Open Downloads and find the most recent PDF' }],
  [1400, { phase: 'thinking', expanded: true, userText: 'Open Downloads and find the most recent PDF' }],
  [9000, { phase: 'speaking', expanded: true, userText: 'Open Downloads and find the most recent PDF', jorvisText: 'The newest PDF in Downloads is the Q3 field report, saved yesterday at 4 p.m. It is twelve pages long. Want me to summarize it?' }],
  [4500, { phase: 'idle', expanded: true, userText: 'Open Downloads and find the most recent PDF', jorvisText: 'The newest PDF in Downloads is the Q3 field report, saved yesterday at 4 p.m. It is twelve pages long. Want me to summarize it?' }],
  [1100, { phase: 'acting', expanded: true, jorvisText: 'Okay, sorting the sample files into folders.', steps: [step('1', 'Find files', 'running')] }],
  [1100, { phase: 'acting', expanded: true, jorvisText: 'Okay, sorting the sample files into folders.', steps: [step('1', 'Find files', 'ok', '11 files'), step('2', 'Create folders', 'running')] }],
  [1600, { phase: 'acting', expanded: true, jorvisText: 'Okay, sorting the sample files into folders.', steps: [step('1', 'Find files', 'ok', '11 files'), step('2', 'Create folders', 'ok', 'Documents, Images, Data'), step('3', 'Organize Sample files', 'running', 'Moved 6/11')] }],
  [3200, { phase: 'confirm', expanded: true, confirm: { id: 'c1', question: 'Move 2 items to the Recycle Bin?', details: ['old-draft.txt', 'duplicate-photo.png'], more: 0 } }],
  [3000, { phase: 'error', expanded: true, error: 'I couldn’t find a file called budget-2025 in Documents.', steps: [step('9', 'Find files', 'failed', 'no match')] }],
  [2600, { phase: 'offline', expanded: true, connection: 'reconnecting', offlineReason: 'Connecting to Gemini Live…' }],
  [2400, { phase: 'offline', expanded: false, connection: 'offline' }]
]

export const isDemo = (): boolean => location.hash === '#demo' || location.hash === '#demopanel'

// JORVIS_UI_DEMO=panel: the open panel with sample data (no backend), for reviewing layout and hover text
const PANEL_VIEW: View = {
  ...base,
  expanded: true,
  panel: true,
  yolo: false,
  timers: [{ id: 't1', label: 'tea', due: Date.now() + 84000 }],
  files: [{ name: 'summary.md', path: 'samples/summary.md', action: 'Saved' }],
  turns: [
    { id: 1, user: 'Open Downloads and find the most recent PDF', reply: 'The newest PDF in Downloads is the Q3 field report, saved yesterday at 4 p.m.', steps: ['Listed Downloads', 'Found Q3-report.pdf'] },
    { id: 2, user: 'Summarize it and save the summary', reply: 'Done. It covers Q3 field results: output up twelve percent, two sites delayed. I saved it as summary.md.', steps: ['Read Q3-report.pdf', 'Saved summary.md'] }
  ]
}


// simulated speech for the karaoke caption: ~14 characters per second from when the reply appears
let speakText = ''
let speakStart = 0
export function demoSpeech(): Speech {
  const spoken = Math.min(speakText.length, ((performance.now() - speakStart) / 1000) * 14)
  return { text: speakText, spoken, cut: false }
}

export function startDemo(set: (v: View) => void): () => void {
  if (location.hash === '#demopanel') {
    set(PANEL_VIEW)
    return () => undefined
  }
  let i = 0
  let timer = 0
  const next = (): void => {
    const [ms, patch] = SCRIPT[i % SCRIPT.length]
    const reply = clean(patch.jorvisText ?? '')
    if (reply !== speakText) {
      speakText = reply
      speakStart = performance.now()
    }
    set({ ...base, ...patch })
    i++
    timer = window.setTimeout(next, ms)
  }
  next()
  return () => clearTimeout(timer)
}
