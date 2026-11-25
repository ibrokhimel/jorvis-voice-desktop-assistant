/**
 * The pull-down panel (docs/PLAN-panel.md): history of this session, a text prompt, quick controls,
 * running timers and files Jorvis just made. Layout after the ChatGPT / Claude composer (plus, field, talk-or-send),
 * iOS Control Center (round icon toggles) and iOS Live Activity cards. Icons: Lucide (ISC).
 */
import {
  ArrowUp,
  ArrowUpRight,
  AudioLines,
  Check,
  ChevronDown,
  Copy,
  FileText,
  Mic,
  MicOff,
  Plus,
  Sparkles,
  Square,
  SquarePen,
  Timer,
  Volume2,
  X,
  Zap
} from 'lucide-react'
import { useEffect, useReducer, useRef, useState, type JSX, type ReactNode, type RefObject } from 'react'
import { controller, type Turn, type View } from '../controller'
import { clean } from './captions'

interface Tip {
  text: string
  x: number
  y: number
  top: boolean
}

/**
 * Hover text, driven from mouse positions instead of CSS :hover. The island window is click-through, so the page
 * gets no mouseleave when the pointer leaves it; CSS hover text would stay on screen. Here it is recomputed on every
 * mouse move and dropped on press, blur, scroll and when the main process reports the pointer left the island.
 */
function useTips(root: RefObject<HTMLDivElement | null>): Tip | null {
  const [tip, setTip] = useState<Tip | null>(null)
  useEffect(() => {
    const hide = (): void => setTip(null)
    const move = (e: MouseEvent): void => {
      const box = root.current
      const el = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>('[data-tip]')
      if (!box || !el || !box.contains(el)) return setTip(null)
      const r = el.getBoundingClientRect()
      const b = box.getBoundingClientRect()
      const top = el.dataset.tipPlace === 'top'
      const x = Math.max(46, Math.min(b.width - 46, r.left + r.width / 2 - b.left))
      const y = top ? r.top - b.top - 6 : r.bottom - b.top + 6
      setTip((p) => (p && p.text === el.dataset.tip && p.x === x && p.y === y ? p : { text: el.dataset.tip!, x, y, top }))
    }
    window.addEventListener('mousemove', move)
    window.addEventListener('pointerdown', hide, true)
    window.addEventListener('blur', hide)
    window.addEventListener('scroll', hide, true)
    document.addEventListener('mouseleave', hide)
    const off = window.jorvis?.onPointerOut(hide)
    return () => {
      window.removeEventListener('mousemove', move)
      window.removeEventListener('pointerdown', hide, true)
      window.removeEventListener('blur', hide)
      window.removeEventListener('scroll', hide, true)
      document.removeEventListener('mouseleave', hide)
      off?.()
    }
  }, [root])
  return tip
}

/** "Microphone (Micstream Virtual Audio Device)" -> "Micstream Virtual Audio Device" */
const micName = (label: string): string => label.replace(/^Microphone \((.*)\)$/, '$1')

const fmtLeft = (ms: number): string => {
  const s = Math.max(0, Math.round(ms / 1000))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const ss = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

/** One suggestion, from the app in front. */
function suggestion(app: string): { label: string; prompt: string } {
  if (/^(chrome|msedge|firefox|brave|opera|vivaldi|arc)$/.test(app))
    return { label: 'Summarize this page', prompt: 'Read the page open in my browser and summarize it.' }
  if (app === 'explorer') return { label: 'What is new in Downloads?', prompt: 'What are the newest files in my Downloads folder?' }
  if (/freecad/.test(app)) return { label: 'Which project is open?', prompt: 'Which FreeCAD project is open right now?' }
  return { label: 'What is on my screen?', prompt: 'Look at my screen and tell me what you see.' }
}

function IconBtn({
  tip,
  children,
  onClick,
  on,
  warn,
  small,
  place
}: {
  tip: string
  children: ReactNode
  onClick: () => void
  on?: boolean
  warn?: boolean
  small?: boolean
  place?: 'top'
}): JSX.Element {
  return (
    <button
      className={`ibtn${on ? ' on' : ''}${warn ? ' warn' : ''}${small ? ' sm' : ''}`}
      data-tip={tip}
      data-tip-place={place}
      aria-label={tip}
      onClick={onClick}
    >
      {children}
    </button>
  )
}

function TurnView({ t, last, thinking }: { t: Turn; last: boolean; thinking: boolean }): JSX.Element {
  const [copied, setCopied] = useState(false)
  const reply = clean(t.reply)
  const user = clean(t.user)
  const copy = (): void => {
    void navigator.clipboard.writeText(reply).catch(() => undefined)
    setCopied(true)
    setTimeout(() => setCopied(false), 1000)
  }
  return (
    <div className="turn">
      {user && <div className="ub">{user}</div>}
      {t.steps.length > 0 && (
        <div className="used">
          <Check />
          <span>{t.steps.join(' · ')}</span>
        </div>
      )}
      {reply ? (
        <>
          <div className="jv">{reply}</div>
          {!(last && thinking) && (
            <div className="tools">
              <IconBtn small tip={copied ? 'Copied' : 'Copy'} onClick={copy}>
                {copied ? <Check /> : <Copy />}
              </IconBtn>
              {controller.canHear(t.id) && (
                <IconBtn small tip="Hear again" onClick={() => controller.hearAgain(t.id)}>
                  <Volume2 />
                </IconBtn>
              )}
            </div>
          )}
        </>
      ) : last && thinking ? (
        <div className="jv shimmer">Thinking…</div>
      ) : null}
    </div>
  )
}

export function Panel({ v, orb, status }: { v: View; orb: ReactNode; status: string }): JSX.Element {
  const root = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const stick = useRef(true) // keep the newest message in view unless the user scrolled up
  const [text, setText] = useState('')
  const [attach, setAttach] = useState<{ name: string; path: string } | null>(null)
  const [menu, setMenu] = useState(false)
  const [drop, setDrop] = useState(false)
  const [, tick] = useReducer((n: number) => n + 1, 0)
  const tip = useTips(root)

  useEffect(() => {
    const t = setTimeout(() => input.current?.focus({ preventScroll: true }), 200)
    const onFocus = (): void => input.current?.focus({ preventScroll: true }) // the window takes the keyboard a moment after opening
    window.addEventListener('focus', onFocus)
    const i = setInterval(tick, 1000) // timer countdowns
    return () => {
      clearTimeout(t)
      clearInterval(i)
      window.removeEventListener('focus', onFocus)
    }
  }, [])
  const last = v.turns[v.turns.length - 1]
  useEffect(() => {
    const l = list.current
    if (l && stick.current) l.scrollTop = l.scrollHeight
  }, [v.turns, last?.reply, v.phase])

  const thinking = v.phase === 'thinking' || v.phase === 'acting' || v.phase === 'speaking'
  const sug = suggestion(v.contextApp)
  const mic = micName(v.mics.find((m) => m.id === v.micId)?.label ?? 'Windows default')
  const busy = v.phase === 'speaking' || v.phase === 'acting' || v.phase === 'thinking'

  const send = (raw: string, display?: string): void => {
    const body = raw.trim()
    if (!body && !attach) return
    if (attach) {
      controller.sendText(`[The user attached the file "${attach.path}"] ${body || 'Tell me about it.'}`, `${attach.name}${body ? ' · ' + body : ''}`)
    } else controller.sendText(body, display)
    setText('')
    setAttach(null)
    stick.current = true
  }
  const attachFile = (f: File | undefined): void => {
    if (!f) return
    let path = ''
    try {
      path = window.jorvis.pathForFile(f)
    } catch {
      /* no path available */
    }
    if (path) setAttach({ name: f.name, path })
    input.current?.focus()
  }

  return (
    <div
      ref={root}
      className={`sheet${drop ? ' drop' : ''}`}
      onDragOver={(e) => {
        e.preventDefault()
        setDrop(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrop(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDrop(false)
        attachFile(e.dataTransfer.files[0])
      }}
    >
      <div className="shead">
        <button className="orb-btn" aria-label="Talk" onClick={() => { controller.closePanel(); controller.toggleClickTalk() }}>
          {orb}
        </button>
        <div className="ttl">
          <div className="lbl">
            Jorvis
            {v.yolo && <span className="ybadge">YOLO</span>}
            {status && <span className="pstate">{status}</span>}
          </div>
          <div className="micwrap">
            <button className="micsel" data-tip="Change microphone" onClick={() => setMenu((m) => !m)}>
              <Mic />
              <span>{mic}</span>
              <ChevronDown />
            </button>
            {menu && (
              <div className="menu" role="menu">
                {[{ id: '', label: 'Windows default' }, ...v.mics].map((m) => (
                  <button
                    key={m.id || 'default'}
                    role="menuitemradio"
                    aria-checked={m.id === v.micId}
                    onClick={() => {
                      controller.chooseMic(m.id)
                      setMenu(false)
                    }}
                  >
                    <span>{micName(m.label)}</span>
                    {m.id === v.micId && <Check />}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
        <div className="ibtns">
          {busy && (
            <IconBtn tip="Stop" onClick={() => controller.stop()} on>
              <Square fill="currentColor" />
            </IconBtn>
          )}
          <IconBtn tip={v.muted ? 'Unmute microphone' : 'Mute microphone'} on={v.muted} onClick={() => controller.setMuted(!v.muted)}>
            {v.muted ? <MicOff /> : <Mic />}
          </IconBtn>
          <IconBtn tip="YOLO: skip confirmations" on={v.yolo} warn onClick={() => controller.setYolo(!v.yolo)}>
            <Zap />
          </IconBtn>
          <IconBtn tip="New session" onClick={() => controller.newSession()}>
            <SquarePen />
          </IconBtn>
        </div>
      </div>

      {(v.timers.length > 0 || v.files.length > 0) && (
        <div className="strip">
          {v.timers.map((t) => (
            <div className="tcard" key={t.id}>
              <span className="ti">
                <Timer />
              </span>
              <span className="tx">
                <b>{fmtLeft(t.due - Date.now())}</b>
                <small>{t.label}</small>
              </span>
              <IconBtn small tip="Cancel" onClick={() => controller.cancelTimer(t.id)}>
                <X />
              </IconBtn>
            </div>
          ))}
          {v.files.map((f) => (
            <div className="tcard file" key={f.path}>
              <span className="ti">
                <FileText />
              </span>
              <span className="tx">
                <b>{f.name}</b>
                <small>{f.action}</small>
              </span>
              <IconBtn small tip="Open" onClick={() => controller.openFile(f.path)}>
                <ArrowUpRight />
              </IconBtn>
            </div>
          ))}
        </div>
      )}

      {v.error && <div className="error-line">{v.error}</div>}
      {v.confirm && (
        <div className="confirm">
          <div className="confirm-q">{v.confirm.question}</div>
          {v.confirm.details.length > 0 && (
            <ul className="confirm-details">
              {v.confirm.details.slice(0, 4).map((d) => (
                <li key={d}>{d}</li>
              ))}
              {v.confirm.details.length + v.confirm.more > 4 && <li className="more">+{v.confirm.details.length + v.confirm.more - 4} more</li>}
            </ul>
          )}
          <div className="confirm-actions">
            <span className="confirm-hint">Say “yes” or “no”</span>
            <button className="btn ghost" onClick={() => controller.answerConfirm(false)}>
              No
            </button>
            <button className="btn primary" onClick={() => controller.answerConfirm(true)}>
              Yes
            </button>
          </div>
        </div>
      )}

      <div
        ref={list}
        className="sheet-list"
        onScroll={(e) => {
          const l = e.currentTarget
          stick.current = l.scrollHeight - l.scrollTop - l.clientHeight < 24
        }}
      >
        {v.turns.map((t, i) => (
          <TurnView key={t.id} t={t} last={i === v.turns.length - 1} thinking={thinking} />
        ))}
      </div>

      <button className="sug" onClick={() => send(sug.prompt, sug.label)}>
        <Sparkles />
        <span>{sug.label}</span>
      </button>

      <div className={`comp${text.trim() || attach ? ' has' : ''}`}>
        <IconBtn tip="Attach a file" place="top" onClick={() => fileInput.current?.click()}>
          <Plus />
        </IconBtn>
        {attach && (
          <span className="achip">
            <FileText />
            <span>{attach.name}</span>
            <button aria-label="Remove file" onClick={() => setAttach(null)}>
              <X />
            </button>
          </span>
        )}
        <input
          ref={input}
          value={text}
          placeholder="Message Jorvis"
          autoComplete="off"
          spellCheck={false}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') send(text)
            else if (e.key === 'Escape') {
              e.stopPropagation()
              controller.closePanel()
            }
          }}
        />
        <button className="cbtn dictate" data-tip="Talk instead" data-tip-place="top" aria-label="Talk instead" onClick={() => { controller.closePanel(); controller.toggleClickTalk() }}>
          <AudioLines />
        </button>
        <button className="cbtn send" data-tip="Send" data-tip-place="top" aria-label="Send" onClick={() => send(text)}>
          <ArrowUp />
        </button>
        <input ref={fileInput} type="file" hidden onChange={(e) => { attachFile(e.target.files?.[0]); e.target.value = '' }} />
      </div>
      <div className="dropov">Drop a file to ask about it</div>
      {tip && (
        <div className="tip" style={{ left: tip.x, top: tip.y, transform: tip.top ? 'translate(-50%, -100%)' : 'translateX(-50%)' }}>
          {tip.text}
        </div>
      )}
    </div>
  )
}
