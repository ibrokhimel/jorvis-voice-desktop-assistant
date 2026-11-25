/**
 * The "liquid": one WebGL fragment shader painting domain-warped noise in a 4-colour palette.
 * It is only visible through the island rim (clip-path) and, blurred, as the outer glow.
 */

const FRAG = `
precision highp float;
uniform vec2 res; uniform float t; uniform float level; uniform float dim; uniform float reveal;
uniform vec3 c0; uniform vec3 c1; uniform vec3 c2; uniform vec3 c3;
uniform vec2 mouse; uniform float hover;
vec2 hash(vec2 p){ p = vec2(dot(p,vec2(127.1,311.7)), dot(p,vec2(269.5,183.3))); return -1.0 + 2.0*fract(sin(p)*43758.5453123); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p); vec2 u = f*f*(3.0-2.0*f);
  return mix(mix(dot(hash(i),f), dot(hash(i+vec2(1,0)),f-vec2(1,0)),u.x),
             mix(dot(hash(i+vec2(0,1)),f-vec2(0,1)), dot(hash(i+vec2(1,1)),f-vec2(1,1)),u.x),u.y);
}
float fbm(vec2 p){ float v=0.0, a=0.5; for(int i=0;i<5;i++){ v+=a*noise(p); p=p*2.03+vec2(1.7,9.2); a*=0.5; } return v; }
float cw(float s, float i){ float d = abs(s - i); d = min(d, 4.0 - d); return max(0.0, 1.0 - d); }
vec3 pal(float k){ float s = fract(k)*4.0; return c0*cw(s,0.0) + c1*cw(s,1.0) + c2*cw(s,2.0) + c3*cw(s,3.0); }
void main(){
  vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
  vec2 p = px / res.y * 2.2;
  vec2 q = vec2(fbm(p + vec2(0.0, t*0.35)), fbm(p + vec2(5.2, 1.3) - t*0.28));
  vec2 r = vec2(fbm(p + 3.0*q + vec2(1.7, 9.2) + t*0.22), fbm(p + 3.0*q + vec2(8.3, 2.8) - t*0.18));
  float fl = fbm(p + 2.6*r);
  float md = length(mouse - px) / res.y;
  float pull = exp(-md*md*18.0) * hover;
  vec3 col = pal(fl*1.6 + p.x*0.18 + t*0.06 + pull*0.35);
  col = mix(col, vec3(1.0), pull*0.25);
  float bright = (0.9 + 0.7*fl + 0.5*level) * dim;
  float pour = smoothstep(reveal + 0.08, reveal - 0.08, px.y / res.y);
  gl_FragColor = vec4(col * bright * pour, 1.0);
}`
const VERT = `attribute vec2 a; void main(){ gl_Position = vec4(a,0.,1.); }`

const NAMES = ['res', 't', 'level', 'dim', 'reveal', 'c0', 'c1', 'c2', 'c3', 'mouse', 'hover'] as const
type Uniform = (typeof NAMES)[number]

export interface LiquidFrame {
  t: number
  level: number
  dim: number
  reveal: number
  palette: number[][] // 4 x rgb 0..1
  mouse: [number, number] // CSS px
  hover: number
}

export class Liquid {
  readonly ok: boolean
  private gl: WebGLRenderingContext | null
  private u = {} as Record<Uniform, WebGLUniformLocation | null>

  constructor(
    readonly canvas: HTMLCanvasElement,
    private dpr: number
  ) {
    this.gl = canvas.getContext('webgl', { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false })
    this.ok = !!this.gl && this.init()
  }

  private init(): boolean {
    const gl = this.gl!
    const compile = (type: number, src: string): WebGLShader | null => {
      const s = gl.createShader(type)!
      gl.shaderSource(s, src)
      gl.compileShader(s)
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
        console.error('[island] shader', gl.getShaderInfoLog(s))
        return null
      }
      return s
    }
    const vs = compile(gl.VERTEX_SHADER, VERT)
    const fs = compile(gl.FRAGMENT_SHADER, FRAG)
    if (!vs || !fs) return false
    const prog = gl.createProgram()!
    gl.attachShader(prog, vs)
    gl.attachShader(prog, fs)
    gl.linkProgram(prog)
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return false
    gl.useProgram(prog)
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW)
    const loc = gl.getAttribLocation(prog, 'a')
    gl.enableVertexAttribArray(loc)
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0)
    for (const n of NAMES) this.u[n] = gl.getUniformLocation(prog, n)
    return true
  }

  resize(w: number, h: number): void {
    this.canvas.width = Math.round(w * this.dpr)
    this.canvas.height = Math.round(h * this.dpr)
  }

  draw(fr: LiquidFrame): void {
    const gl = this.gl
    if (!this.ok || !gl) return
    const { u } = this
    gl.viewport(0, 0, this.canvas.width, this.canvas.height)
    gl.uniform2f(u.res, this.canvas.width, this.canvas.height)
    gl.uniform1f(u.t, fr.t)
    gl.uniform1f(u.level, fr.level)
    gl.uniform1f(u.dim, fr.dim)
    gl.uniform1f(u.reveal, fr.reveal)
    fr.palette.forEach((c, i) => gl.uniform3f(u[`c${i}` as Uniform], c[0], c[1], c[2]))
    gl.uniform2f(u.mouse, fr.mouse[0] * this.dpr, fr.mouse[1] * this.dpr)
    gl.uniform1f(u.hover, fr.hover)
    gl.drawArrays(gl.TRIANGLES, 0, 6)
  }
}

export const hexRgb = (h: string): number[] => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
