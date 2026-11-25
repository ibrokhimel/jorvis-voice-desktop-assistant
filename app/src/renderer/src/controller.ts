/**
 * Island controller: owns the backend WebSocket, mic, speaker and the visible state machine.
 * React subscribes with useSyncExternalStore; audio levels bypass React (CSS variables).
 */
import { earcon, earconState, setSounds } from './audio/earcons'
import { Mic } from './audio/mic'
import { Player } from './audio/player'
import { clean, lingerMs, spokenChars, type Speech } from './island/captions'

export type Phase = 'idle' | 'listening' | 'thinking' | 'speaking' | 'acting' | 'confirm' | 'error' | 'offline'
export type StepStatus = 'running' | 'ok' | 'failed' | 'cancelled' | 'awaiting' | 'declined'

export interface Step {
  id: string
  title: string
  status: StepStatus
  detail?: string
}

export interface ConfirmReq {
  id: string
  question: string
  details: string[]
  more: number
}

/** One exchange of this session, for the panel's history (kept in memory only). */
export interface Turn {
  id: number
  user: string
  reply: string
  steps: string[]
}

export interface TimerItem {
  id: string
  label: string
  due: number // epoch ms
}

export interface FileItem {
  name: string
  path: string
  action: string
}

export interface View {
  phase: Phase
  expanded: boolean
  panel: boolean // the pull-down panel is open (docs/PLAN-panel.md)
  connection: 'connecting' | 'online' | 'reconnecting' | 'offline'
  userText: string
  jorvisText: string
  steps: Step[]
  confirm: ConfirmReq | null
  error: string | null
  offlineReason: string | null
  hotkeyLabel: string
  clickMode: boolean
  yolo: boolean // confirmations are skipped (tray setting)
  turns: Turn[]
  timers: TimerItem[]
  files: FileItem[]
  muted: boolean
  mics: { id: string; label: string }[]
  micId: string
  contextApp: string // foreground app, for the panel's suggestion
}

const COLLAPSE_MS = 6000
const ERROR_MS = 6000
const THINK_TIMEOUT_MS = 25000

export class Controller {
  private ws: WebSocket | null = null
  private mic = new Mic()
  private player = new Player()
  private listeners = new Set<() => void>()
  private snapshot: View
  private s = {
    connection: 'connecting' as View['connection'],
    ptt: false,
    remoteListening: false, // a turn opened by the dev driver (automated demo)
    clickMode: false,
    thinking: false,
    speaking: false,
    userText: '',
    jorvisText: '',
    userTurn: -1,
    jorvisTurn: -1,
    turn: 0,
    steps: [] as Step[],
    confirm: null as ConfirmReq | null,
    error: null as string | null,
    offlineReason: null as string | null,
    hotkeyLabel: 'Ctrl+Space',
    yolo: false,
    lastActive: 0,
    panel: false,
    muted: false,
    turns: [] as Turn[],
    timers: [] as TimerItem[],
    files: [] as FileItem[],
    mics: [] as { id: string; label: string }[],
    contextApp: ''
  }
  // spoken replies of the last turns, for "hear again" in the panel
  private audioByTurn = new Map<number, ArrayBuffer[]>()
  private errorTimer = 0
  private thinkTimer = 0
  private turnPeak = 0
  // caption timing (see island/captions.ts)
  private anchors: { t: number; c: number }[] = []
  private replyDone = false
  private cutAt: number | null = null
  private hovering = false
  // the conversation shown before the island tidied itself up, for a pull-down "peek"
  private last: { userText: string; jorvisText: string; steps: Step[] } | null = null
  private collapseTimer = 0

  constructor() {
    this.snapshot = this.compute()
    this.player.onPlayingChange = (p) => {
      this.s.speaking = p
      if (p) this.s.thinking = false
      this.touch()
    }
    this.mic.onFrame = (pcm) => {
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(pcm)
    }
  }

  // ------------------------------------------------------------ store API
  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }
  getSnapshot = (): View => this.snapshot

  private touch(): void {
    this.s.lastActive = Date.now()
    this.snapshot = this.compute()
    window.jorvis?.setStatus(this.snapshot.phase)
    this.listeners.forEach((fn) => fn())
    clearTimeout(this.collapseTimer)
    this.collapseTimer = window.setTimeout(() => this.maybeCollapse(), this.lingerDelay())
  }

  /** After a reply: base + reading time of the last sentence; otherwise the fixed delay. */
  private lingerDelay(): number {
    const reply = clean(this.s.jorvisText)
    return reply ? lingerMs(reply) : COLLAPSE_MS
  }

  /** The island reports hover; never collapse while the pointer is on it. */
  setHover(on: boolean): void {
    this.hovering = on
    if (!on && this.snapshot.expanded) {
      clearTimeout(this.collapseTimer)
      this.collapseTimer = window.setTimeout(() => this.maybeCollapse(), 1500)
    }
  }

  /** Reply text + how much of it has been heard, for the karaoke caption. */
  speech(): Speech {
    const text = clean(this.s.jorvisText)
    if (this.cutAt !== null) return { text, spoken: this.cutAt, cut: true }
    const done = this.replyDone && !this.player.playing
    return { text, spoken: done ? text.length : spokenChars(this.anchors, this.player.playedSeconds), cut: false }
  }

  private resetSpeech(): void {
    this.player.resetTurn()
    this.anchors = []
    this.replyDone = false
    this.cutAt = null
  }

  private maybeCollapse(): void {
    if (this.s.panel) return
    const phase = this.compute().phase
    if (phase !== 'idle' && phase !== 'offline') return
    if (this.hovering) {
      this.collapseTimer = window.setTimeout(() => this.maybeCollapse(), 1000)
      return
    }
    // Idle long enough: tidy up so the island returns to the small pill.
    if (this.s.jorvisText || this.s.userText || this.s.steps.length)
      this.last = { userText: this.s.userText, jorvisText: this.s.jorvisText, steps: this.s.steps.filter((st) => st.status !== 'running') }
    this.s.steps = this.s.steps.filter((st) => st.status === 'running' || st.status === 'awaiting')
    this.s.userText = ''
    this.s.jorvisText = ''
    this.snapshot = { ...this.compute(), expanded: false }
    this.listeners.forEach((fn) => fn())
  }

  private compute(): View {
    const s = this.s
    const running = s.steps.some((st) => st.status === 'running')
    let phase: Phase
    if (s.connection !== 'online' && !s.error) phase = 'offline'
    else if (s.ptt || s.remoteListening) phase = 'listening'
    else if (s.confirm) phase = 'confirm'
    else if (s.error) phase = 'error'
    else if (s.speaking) phase = 'speaking'
    else if (running) phase = 'acting'
    else if (s.thinking) phase = 'thinking'
    else phase = 'idle'
    const recent = Date.now() - s.lastActive < this.lingerDelay() || this.hovering
    const lingering = phase === 'idle' || phase === 'offline'
    return {
      phase,
      panel: s.panel,
      expanded: s.panel || !lingering || (recent && (phase === 'offline' || s.steps.length > 0 || !!s.jorvisText || !!s.userText)),
      offlineReason: s.offlineReason,
      connection: s.connection,
      userText: s.userText,
      jorvisText: s.jorvisText,
      steps: s.steps.slice(-5),
      confirm: s.confirm,
      error: s.error,
      hotkeyLabel: s.hotkeyLabel,
      clickMode: s.clickMode,
      yolo: s.yolo,
      turns: s.turns.slice(-30),
      timers: s.timers,
      files: s.files,
      muted: s.muted,
      mics: s.mics,
      micId: this.micId,
      contextApp: s.contextApp
    }
  }

  // ------------------------------------------------------------ lifecycle
  async start(): Promise<void> {
    const api = window.jorvis
    api.onPtt((down) => this.ptt(down))
    api.onEscape(() => this.escape())
    api.onSummon(() => this.toggleClickTalk())
    const applySettings = (st: { hotkeyLabel: string; sounds: boolean; mic?: string; yolo?: boolean }): void => {
      this.s.yolo = !!st.yolo
      this.sendJson({ type: 'yolo', on: this.s.yolo })
      this.s.hotkeyLabel = st.hotkeyLabel
      setSounds(st.sounds)
      if (st.mic !== undefined && st.mic !== this.micId && this.started) void this.openMic(st.mic)
      this.micId = st.mic ?? ''
      this.touch()
    }
    api.onSettings(applySettings)
    applySettings(await api.getSettings())
    this.started = true
    await this.openMic(this.micId)
    // Tell the tray which microphones exist (MicStream, headsets, …) and keep the list fresh.
    navigator.mediaDevices.addEventListener('devicechange', () => void this.reportMics())
    this.connect()
    this.levelLoop()
    setTimeout(() => {
      console.info(`audio: mic=${this.mic.state} speaker=${this.player.state} earcons=${earconState()}`)
    }, 3000)
  }

  private micId = ''
  private started = false

  private async openMic(id: string): Promise<void> {
    try {
      await this.mic.init(id)
      console.info(`mic: using "${this.mic.label}" (${this.mic.state})`)
    } catch (e) {
      console.error(`mic: could not open ${id || 'default'}: ${String(e)}`)
      if (id) {
        // the chosen device is gone (e.g. MicStream disconnected): fall back to the Windows default
        this.showError('That microphone isn’t available — using the Windows default.')
        try {
          await this.mic.init('')
        } catch {
          /* handled below */
        }
      }
      if (!this.mic.ready) this.showError('I can’t access the microphone. Check Windows privacy settings.')
    }
    await this.reportMics()
  }

  private async reportMics(): Promise<void> {
    try {
      const list = await Mic.devices()
      window.jorvis.setMics(list)
      this.s.mics = list
      this.touch()
    } catch {
      /* enumerateDevices unavailable */
    }
  }

  private connect(): void {
    const ws = new WebSocket(window.jorvis.backendUrl)
    ws.binaryType = 'arraybuffer'
    ws.onmessage = (e) => {
      if (typeof e.data === 'string') this.onEvent(JSON.parse(e.data))
      else {
        this.player.enqueue(e.data as ArrayBuffer)
        this.keepAudio(this.s.turn, e.data as ArrayBuffer)
        // caption timing anchor: this much audio carries (about) this much text
        this.anchors.push({ t: this.player.receivedSeconds, c: clean(this.s.jorvisText).length })
        this.s.thinking = false
      }
    }
    ws.onopen = () => this.sendJson({ type: 'yolo', on: this.s.yolo }) // the backend starts with YOLO off
    ws.onclose = () => {
      this.ws = null
      this.s.connection = 'reconnecting'
      this.touch()
      setTimeout(() => this.connect(), 1000)
    }
    this.ws = ws
  }

  private sendJson(msg: object): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg))
  }

  // ------------------------------------------------------------ user input
  ptt(down: boolean): void {
    if (down === this.s.ptt) return
    if (down) {
      if (this.s.connection !== 'online') {
        this.showError('Jorvis is offline — reconnecting to Gemini.')
        return
      }
      if (this.s.muted) {
        this.showError('The microphone is muted. Unmute it in the panel (pull the island down).')
        return
      }
      if (!this.mic.ready) {
        this.showError('No microphone available.')
        return
      }
      this.player.flush() // barge-in: silence Jorvis immediately
      this.resetSpeech()
      this.turnPeak = 0
      this.s.ptt = true
      this.s.error = null
      this.s.userText = ''
      earcon.listen()
      this.mic.setCapture(true)
      this.sendJson({ type: 'ptt_down' })
    } else {
      this.s.ptt = false
      this.s.clickMode = false
      this.mic.setCapture(false)
      earcon.release()
      // let the worklet flush its last frame before closing the turn
      setTimeout(() => this.sendJson({ type: 'ptt_up' }), 90)
      console.info(`turn: mic "${this.mic.label}" peak=${this.turnPeak.toFixed(3)}`)
      this.s.thinking = true
      // Backstop: the backend gives up after 15 s; if even that never arrives, don't stay on "Thinking…".
      clearTimeout(this.thinkTimer)
      this.thinkTimer = window.setTimeout(() => {
        if (this.s.thinking && !this.s.speaking) {
          this.s.thinking = false
          this.showError('No answer from Jorvis. Please try again.')
        }
      }, THINK_TIMEOUT_MS)
    }
    this.touch()
  }

  /** Click on the island (or tray icon): tap to start talking, tap again to send. */
  /** Something is going on that "Stop" would end. */
  get busy(): boolean {
    return this.s.speaking || this.s.thinking || this.s.steps.some((st) => st.status === 'running')
  }

  /** Pull down: open the island again with the last exchange (fully lit, nothing replayed). */
  peek(): void {
    if (this.snapshot.expanded) {
      this.touch() // already open: just keep it open a little longer
      return
    }
    this.showLast()
  }

  private showLast(): void {
    if (!this.last) return
    this.s.userText = this.last.userText
    this.s.jorvisText = this.last.jorvisText
    this.s.steps = this.last.steps
    this.anchors = []
    this.cutAt = null
    this.replyDone = true // the whole reply counts as heard
    this.touch()
  }

  /** Second pull stop: the panel (history, typed prompt, quick controls). The window may take keyboard focus now. */
  openPanel(): void {
    if (this.s.panel) return
    this.s.panel = true
    // the backend notes which window has the keyboard, so it can be handed back on close; only then take focus
    this.sendJson({ type: 'focus_remember' })
    setTimeout(() => window.jorvis.setFocusable(true), 120)
    this.sendJson({ type: 'context' })
    void this.reportMics()
    this.touch()
  }

  /** Close one level: panel -> the last exchange (which then folds into the pill on its own). */
  closePanel(): void {
    if (!this.s.panel) return
    this.s.panel = false
    // the island lets go of the keyboard first, then the backend hands it back to the app that had it (the other order
    // let Windows pick whatever window was next in line)
    window.jorvis.setFocusable(false)
    setTimeout(() => this.sendJson({ type: 'focus_restore' }), 150)
    if (!this.s.jorvisText && !this.s.userText) this.showLast()
    else this.touch()
  }

  /** A message typed in the panel; `shown` is what the history displays when the sent text carries extra (a file path). */
  sendText(text: string, shown?: string): void {
    text = text.trim()
    if (!text) return
    if (this.s.connection !== 'online') {
      this.showError('Jorvis is offline — reconnecting to Gemini.')
      return
    }
    this.player.flush()
    this.resetSpeech()
    this.s.error = null
    this.s.userText = ''
    this.s.jorvisText = ''
    this.s.thinking = true
    clearTimeout(this.thinkTimer)
    this.thinkTimer = window.setTimeout(() => {
      if (this.s.thinking && !this.s.speaking) {
        this.s.thinking = false
        this.showError('No answer from Jorvis. Please try again.')
      }
    }, THINK_TIMEOUT_MS)
    this.sendJson({ type: 'text', text, display: shown })
    this.touch()
  }

  /** Forget the conversation (history, running work, Gemini's context). */
  newSession(): void {
    this.sendJson({ type: 'new_session' })
    this.resetSession()
    this.touch()
  }

  private resetSession(): void {
    this.player.flush()
    this.resetSpeech()
    const s = this.s
    s.turns = []
    s.steps = []
    s.userText = ''
    s.jorvisText = ''
    s.files = []
    s.thinking = false
    this.last = null
    this.audioByTurn.clear()
  }

  setMuted(on: boolean): void {
    this.s.muted = on
    this.touch()
  }

  setYolo(on: boolean): void {
    this.s.yolo = on
    window.jorvis.setYolo(on) // the tray checkbox and the saved setting follow; the backend is told from the settings push
    this.touch()
  }

  chooseMic(id: string): void {
    window.jorvis.setMic(id)
  }

  cancelTimer(id: string): void {
    this.s.timers = this.s.timers.filter((t) => t.id !== id)
    this.sendJson({ type: 'cancel_timer', id })
    this.touch()
  }

  openFile(path: string): void {
    this.sendJson({ type: 'open_file', path })
  }

  private keepAudio(turn: number, chunk: ArrayBuffer): void {
    let list = this.audioByTurn.get(turn)
    if (!list) {
      list = []
      this.audioByTurn.set(turn, list)
      for (const k of Array.from(this.audioByTurn.keys())) if (k < turn - 5) this.audioByTurn.delete(k)
    }
    list.push(chunk.slice(0))
  }

  canHear(turn: number): boolean {
    return !!this.audioByTurn.get(turn)?.length
  }

  /** "Hear again": play the stored voice of a past reply. */
  hearAgain(turn: number): void {
    const chunks = this.audioByTurn.get(turn)
    if (!chunks?.length) return
    this.player.flush()
    for (const c of chunks) this.player.enqueue(c.slice(0))
  }

  /** Flick up: stop whatever runs, otherwise fold the island back into the pill. */
  dismiss(): void {
    if (this.s.panel) {
      this.closePanel()
      return
    }
    if (this.busy) {
      this.stop()
      return
    }
    if (this.s.ptt) return
    this.hovering = false
    clearTimeout(this.collapseTimer)
    this.maybeCollapse()
  }

  toggleClickTalk(): void {
    if (this.s.ptt) {
      this.ptt(false)
    } else {
      this.s.clickMode = true
      this.ptt(true)
    }
  }

  escape(): void {
    if (this.s.panel && !this.busy) {
      this.closePanel()
      return
    }
    const busy = this.s.speaking || this.s.confirm || this.s.steps.some((st) => st.status === 'running')
    if (this.s.ptt) {
      this.ptt(false)
      return
    }
    if (busy) this.stop()
  }

  stop(): void {
    if (this.player.playing) this.cutAt = this.speech().spoken
    this.player.flush()
    this.s.thinking = false
    this.sendJson({ type: 'cancel', task_id: 'all' })
    this.touch()
  }

  answerConfirm(approved: boolean): void {
    if (!this.s.confirm) return
    this.sendJson({ type: 'confirm', id: this.s.confirm.id, approved })
  }

  // ------------------------------------------------------------ backend events
  private onEvent(ev: any): void {
    const s = this.s
    switch (ev.type) {
      case 'connection':
        s.connection = ev.status
        s.offlineReason = ev.status === 'offline' ? ev.message ?? 'Offline' : null
        break
      case 'state':
        s.turn = ev.turn ?? s.turn
        if (ev.state === 'listening' && !s.ptt) {
          // turn started elsewhere (dev driver): same barge-in behaviour as a local key press
          this.player.flush()
          this.resetSpeech()
          s.remoteListening = true
          s.userText = ''
        } else if (ev.state !== 'listening') {
          s.remoteListening = false
        }
        if (ev.state === 'thinking') s.thinking = true
        if (ev.state === 'idle') s.thinking = false
        break
      case 'caption':
        if (ev.who === 'user') {
          if (s.userTurn !== ev.turn) {
            s.userTurn = ev.turn
            s.userText = ''
          }
          s.userText += ev.delta
          this.turnEntry(ev.turn).user += ev.delta
        } else {
          this.turnEntry(ev.turn).reply += ev.delta
          if (s.jorvisTurn !== ev.turn) {
            s.jorvisTurn = ev.turn
            s.jorvisText = ''
          }
          s.jorvisText += ev.delta
          s.thinking = false
        }
        break
      case 'interrupted':
        // freeze: what was not heard is never shown as said (only if audio was still playing)
        if (this.player.playing) this.cutAt = this.speech().spoken
        this.player.flush()
        break
      case 'turn_complete':
        s.thinking = false
        this.replyDone = true
        break
      case 'task_started': {
        s.thinking = false
        const existing = s.steps.find((st) => st.id === ev.id)
        if (existing) Object.assign(existing, { status: 'running', title: ev.title ?? existing.title })
        else s.steps.push({ id: ev.id, title: ev.title, status: 'running' })
        break
      }
      case 'task_progress': {
        const st = s.steps.find((x) => x.id === ev.id)
        if (st) st.detail = ev.text
        break
      }
      case 'task_done': {
        const st = s.steps.find((x) => x.id === ev.id)
        if (st) {
          st.status = ev.status
          if (ev.status === 'failed') st.detail = ev.summary
          else if (ev.status !== 'ok') st.detail = ev.summary
        }
        if (st && ev.status === 'ok') this.turnEntry(s.turn).steps.push(st.title)
        if (ev.status === 'failed') earcon.error()
        else if (ev.status === 'ok' && !s.steps.some((x) => x.status === 'running')) earcon.done()
        break
      }
      case 'timer_due':
        // shown as a finished step with a bell; Jorvis announces it by voice right after
        s.steps.push({ id: `timer-${ev.id}-${Date.now()}`, title: `🔔 ${ev.label}`, status: 'ok', detail: ev.kind === 'reminder' ? 'Reminder' : 'Timer done' })
        earcon.confirm()
        break
      case 'timers':
        s.timers = (ev.items as { id: string; label: string; due: number }[]).map((t) => ({ id: t.id, label: t.label, due: t.due * 1000 }))
        break
      case 'file':
        s.files = [{ name: ev.name, path: ev.path, action: ev.action }, ...s.files.filter((f) => f.path !== ev.path)].slice(0, 2)
        break
      case 'context':
        s.contextApp = ev.app ?? ''
        break
      case 'session_reset':
        break // the panel already cleared itself when the button was pressed
      case 'confirm_request':
        s.confirm = { id: ev.id, question: ev.question, details: ev.details ?? [], more: ev.more ?? 0 }
        earcon.confirm()
        break
      case 'confirm_resolved':
        if (s.confirm?.id === ev.id) s.confirm = null
        break
      case 'error':
        s.thinking = false
        this.showError(ev.message)
        if (/API key|GEMINI_API_KEY|isn't available/.test(ev.message)) s.connection = 'offline'
        return
    }
    this.touch()
  }

  private turnEntry(id: number): Turn {
    let t = this.s.turns.find((x) => x.id === id)
    if (!t) {
      t = { id, user: '', reply: '', steps: [] }
      this.s.turns.push(t)
      if (this.s.turns.length > 40) this.s.turns.shift()
    }
    return t
  }

  private showError(message: string): void {
    this.s.error = message
    earcon.error()
    clearTimeout(this.errorTimer)
    this.errorTimer = window.setTimeout(() => {
      this.s.error = null
      this.touch()
    }, ERROR_MS)
    this.touch()
  }

  // ------------------------------------------------------------ visuals
  private smoothLevel = 0

  /** Smoothed voice level 0..1: the user's mic while the hotkey is held, otherwise Jorvis's voice. */
  get level(): number {
    return this.smoothLevel
  }

  /** True while push-to-talk is held (hotkey or click mode) — the island squishes like a press. */
  get pttHeld(): boolean {
    return this.s.ptt
  }

  private levelLoop(): void {
    const root = document.documentElement
    const tick = (): void => {
      const raw = this.s.ptt ? this.mic.level() : this.player.level()
      if (this.s.ptt) this.turnPeak = Math.max(this.turnPeak, raw)
      this.smoothLevel += (raw - this.smoothLevel) * 0.25
      root.style.setProperty('--level', this.smoothLevel.toFixed(3))
      requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  }
}

export const controller = new Controller()
