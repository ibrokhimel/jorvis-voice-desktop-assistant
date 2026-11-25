/**
 * Gapless playback of Jorvis's PCM16 24 kHz speech chunks, with instant flush for barge-in.
 */
export class Player {
  private ctx!: AudioContext
  private analyser!: AnalyserNode
  private nextTime = 0
  private sources = new Set<AudioBufferSourceNode>()
  private buf = new Float32Array(512)
  private carry: Uint8Array | null = null
  onPlayingChange: (playing: boolean) => void = () => {}

  constructor() {
    this.build()
  }

  /** (Re)create the output graph. Called again if the audio device fails or is switched. */
  private build(): void {
    this.ctx = new AudioContext({ sampleRate: 24000 })
    this.analyser = this.ctx.createAnalyser()
    this.analyser.fftSize = 512
    this.analyser.connect(this.ctx.destination)
    // Chromium fires 'error' on AudioContext when the output device breaks (e.g. virtual devices).
    this.ctx.addEventListener('error', () => {
      console.warn('speaker AudioContext failed; rebuilding')
      this.flush()
      void this.ctx.close().catch(() => {})
      this.build()
    })
  }

  /** For diagnostics in logs/renderer.log. */
  get state(): string {
    return `${this.ctx.state}@${this.ctx.sampleRate}Hz`
  }

  get playing(): boolean {
    return this.sources.size > 0
  }

  enqueue(chunk: ArrayBuffer): void {
    if (this.ctx.state === 'closed') this.build()
    if (this.ctx.state === 'suspended') void this.ctx.resume()
    let bytes = new Uint8Array(chunk)
    if (this.carry) {
      const merged = new Uint8Array(this.carry.length + bytes.length)
      merged.set(this.carry)
      merged.set(bytes, this.carry.length)
      bytes = merged
      this.carry = null
    }
    if (bytes.length % 2) {
      // keep an odd trailing byte for the next chunk
      this.carry = bytes.slice(-1)
      bytes = bytes.slice(0, -1)
    }
    const samples = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.length / 2)
    if (!samples.length) return
    const audio = this.ctx.createBuffer(1, samples.length, 24000)
    const data = audio.getChannelData(0)
    for (let i = 0; i < samples.length; i++) data[i] = samples[i] / 0x8000

    const src = this.ctx.createBufferSource()
    src.buffer = audio
    src.connect(this.analyser)
    const now = this.ctx.currentTime
    // Small jitter buffer at the start of an utterance; gapless afterwards.
    const start = Math.max(now + (this.sources.size ? 0 : 0.05), this.nextTime)
    src.start(start)
    this.nextTime = start + audio.duration
    this.segments.push([start, start + audio.duration])
    this.received += audio.duration
    const wasPlaying = this.playing
    this.sources.add(src)
    src.onended = () => {
      this.sources.delete(src)
      if (!this.playing) this.onPlayingChange(false)
    }
    if (!wasPlaying) this.onPlayingChange(true)
  }

  // --- caption timing: audio received vs actually played since resetTurn()
  private segments: [number, number][] = []
  private received = 0

  resetTurn(): void {
    this.segments = []
    this.received = 0
  }

  /** Seconds of this turn's audio queued so far. */
  get receivedSeconds(): number {
    return this.received
  }

  /** Seconds of this turn's audio the user has actually heard. */
  get playedSeconds(): number {
    const now = this.ctx.currentTime
    let sum = 0
    for (const [s, e] of this.segments) sum += Math.max(0, Math.min(now, e) - s)
    return sum
  }

  /** Barge-in: drop everything queued, right now. */
  flush(): void {
    // what was queued but never played is not part of this turn's timeline any more
    const now = this.ctx.currentTime
    this.segments = this.segments.filter(([s]) => s < now).map(([s, e]) => [s, Math.min(e, now)])
    this.received = this.segments.reduce((a, [s, e]) => a + (e - s), 0)
    const was = this.playing
    for (const s of this.sources) {
      s.onended = null
      try {
        s.stop()
      } catch {
        /* already stopped */
      }
    }
    this.sources.clear()
    this.nextTime = 0
    this.carry = null
    if (was) this.onPlayingChange(false)
  }

  level(): number {
    if (!this.playing) return 0
    this.analyser.getFloatTimeDomainData(this.buf)
    let sum = 0
    for (let i = 0; i < this.buf.length; i++) sum += this.buf[i] * this.buf[i]
    return Math.min(1, Math.sqrt(sum / this.buf.length) * 5)
  }
}
