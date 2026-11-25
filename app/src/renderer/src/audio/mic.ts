/**
 * Microphone capture -> PCM16 mono 16 kHz frames (40 ms) for Gemini Live.
 *
 * The stream stays open so push-to-talk starts instantly; frames are only produced
 * (and sent) while capture is on. Chromium's echo cancellation keeps Jorvis's own voice out.
 */

const WORKLET = `
class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.capturing = false;
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.out = new Int16Array(640);
    this.n = 0;
    this.port.onmessage = (e) => {
      if (e.data.capture === false && this.n > 0) this.flush();
      this.capturing = e.data.capture;
      this.pos = 0;
    };
  }
  flush() {
    const chunk = this.out.slice(0, this.n);
    this.port.postMessage(chunk.buffer, [chunk.buffer]);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch || !this.capturing) return true;
    // Linear-interpolation resampler from the context rate down to 16 kHz.
    while (this.pos < ch.length - 1) {
      const i = Math.floor(this.pos);
      const f = this.pos - i;
      const s = ch[i] * (1 - f) + ch[i + 1] * f;
      const v = Math.max(-1, Math.min(1, s));
      this.out[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.n === this.out.length) this.flush();
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor('pcm-capture', PcmCapture);
`

export class Mic {
  private ctx: AudioContext | null = null
  private node: AudioWorkletNode | null = null
  private analyser: AnalyserNode | null = null
  private buf = new Float32Array(1024)
  onFrame: (pcm: ArrayBuffer) => void = () => {}

  private stream: MediaStream | null = null
  /** Name of the input device actually in use (e.g. "Microphone (MicStream)"). */
  label = ''

  /** Open the microphone. `deviceId` = a specific input from devices(); empty = Windows default. */
  async init(deviceId = ''): Promise<void> {
    await this.close()
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true
      }
    })
    this.stream = stream
    this.label = stream.getAudioTracks()[0]?.label ?? ''
    this.ctx = new AudioContext()
    const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }))
    await this.ctx.audioWorklet.addModule(url)
    const src = this.ctx.createMediaStreamSource(stream)
    this.node = new AudioWorkletNode(this.ctx, 'pcm-capture')
    this.node.port.onmessage = (e) => this.onFrame(e.data as ArrayBuffer)
    this.analyser = this.ctx.createAnalyser()
    this.analyser.fftSize = 1024
    src.connect(this.node)
    src.connect(this.analyser)
  }

  async close(): Promise<void> {
    this.stream?.getTracks().forEach((t) => t.stop())
    this.stream = null
    this.node = null
    this.analyser = null
    if (this.ctx) await this.ctx.close().catch(() => undefined)
    this.ctx = null
  }

  /** Audio inputs Windows exposes (labels are available once mic permission is granted). */
  static async devices(): Promise<{ id: string; label: string }[]> {
    const all = await navigator.mediaDevices.enumerateDevices()
    return all
      .filter((d) => d.kind === 'audioinput' && d.deviceId !== 'default' && d.deviceId !== 'communications')
      .map((d) => ({ id: d.deviceId, label: d.label || 'Microphone' }))
  }

  get state(): string {
    return this.ctx ? `${this.ctx.state}@${this.ctx.sampleRate}Hz` : 'none'
  }

  get ready(): boolean {
    return this.node !== null
  }

  setCapture(on: boolean): void {
    if (on && this.ctx?.state === 'suspended') void this.ctx.resume()
    this.node?.port.postMessage({ capture: on })
  }

  /** 0..1 loudness for the glow. */
  level(): number {
    if (!this.analyser) return 0
    this.analyser.getFloatTimeDomainData(this.buf)
    let sum = 0
    for (let i = 0; i < this.buf.length; i++) sum += this.buf[i] * this.buf[i]
    return Math.min(1, Math.sqrt(sum / this.buf.length) * 6)
  }
}
