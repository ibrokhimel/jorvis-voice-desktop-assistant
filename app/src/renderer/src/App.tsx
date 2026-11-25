import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import { useEffect, useState, useSyncExternalStore, type JSX, type ReactNode } from 'react'
import { controller, type Phase, type Step, type View } from './controller'
import { clean, type Speech } from './island/captions'
import { demoSpeech, isDemo, startDemo } from './island/demo'
import { ReplyText } from './island/ReplyText'
import { Island } from './island/Island'
import { Panel } from './island/Panel'

const SPRING = { type: 'spring', stiffness: 420, damping: 34, mass: 0.9 } as const

const LABEL: Record<Phase, string> = {
  idle: 'Jorvis',
  listening: 'Listening…',
  thinking: 'Thinking…',
  speaking: 'Jorvis',
  acting: 'Working…',
  confirm: 'Needs your OK',
  error: 'Something went wrong',
  offline: 'Reconnecting…'
}

const tail = (raw: string, n = 150): string => {
  const text = clean(raw)
  return text.length > n ? '…' + text.slice(-n).trimStart() : text
}

export function App(): JSX.Element {
  const live = useSyncExternalStore(controller.subscribe, controller.getSnapshot)
  const [demo, setDemo] = useState<View | null>(null)
  useEffect(() => (isDemo() ? startDemo(setDemo) : undefined), [])
  const v = demo ?? live
  const busy = v.phase === 'speaking' || v.phase === 'acting' || v.steps.some((s) => s.status === 'running')
  const done = v.steps.filter((s) => s.status === 'ok').length

  return (
    <MotionConfig reducedMotion="user" transition={SPRING}>
      <div className={`stage phase-${v.phase}`}>
        {/* Shape, liquid rim, jelly and the click-through rect live in <Island>; this is only content. */}
        <Island phase={v.phase} pill={!v.expanded} panel={v.panel} bump={done} label={`Jorvis: ${LABEL[v.phase]}`}>
          <AnimatePresence initial={false} mode="popLayout">
            <motion.div
              key={v.panel ? 'panel' : v.expanded ? 'expanded' : 'pill'}
              className="isl-swap"
              // iOS-style: the old content blurs away, the new one blurs in once the shape has started to morph
              initial={{ opacity: 0, filter: 'blur(6px)' }}
              animate={{ opacity: 1, filter: 'blur(0px)', transition: { delay: 0.12, duration: 0.22 } }}
              exit={{ opacity: 0, filter: 'blur(6px)', transition: { duration: 0.12 } }}
            >
              {v.panel ? (
                <Panel v={v} orb={<Orb phase={v.phase} />} status={v.phase === 'idle' ? '' : LABEL[v.phase]} />
              ) : v.expanded ? (
                <Expanded v={v} busy={busy} speech={demo ? demoSpeech : liveSpeech} />
              ) : (
                <Pill v={v} />
              )}
            </motion.div>
          </AnimatePresence>
        </Island>
      </div>
    </MotionConfig>
  )
}

function Pill({ v }: { v: View }): JSX.Element {
  return (
    <motion.button
      className="pill-btn"
      onClick={() => controller.toggleClickTalk()}
      title={`Hold ${v.hotkeyLabel} or click to talk`}
    >
      <span className={`dot ${v.connection !== 'online' ? 'off' : ''}`} />
      {v.yolo && <span className="yolo-dot" title="YOLO mode: confirmations are skipped" />}
      <span className={`pill-hint ${v.connection === 'online' ? '' : 'show'}`}>
        {v.connection === 'online' ? v.hotkeyLabel : 'Offline'}
      </span>
    </motion.button>
  )
}

function Expanded({ v, busy, speech }: { v: View; busy: boolean; speech: () => Speech }): JSX.Element {
  return (
    <div className="expanded-inner">
      <div className="header">
        <button className="orb-btn" onClick={() => controller.toggleClickTalk()} aria-label="Talk">
          <Orb phase={v.phase} />
        </button>
        <div className="title">
          <Title v={v} speech={speech} />
        </div>
        {v.yolo && (
          <span className="yolo" title="YOLO mode: actions run without asking. Turn it off in the tray menu.">
            YOLO
          </span>
        )}
        {busy && (
          <button className="stop" onClick={() => controller.stop()} title="Stop (Esc)">
            <span className="stop-square" /> Stop
          </button>
        )}
        {v.phase === 'listening' && v.clickMode && (
          <button className="send" onClick={() => controller.toggleClickTalk()}>
            Send
          </button>
        )}
      </div>

      <AnimatePresence initial={false}>
        {v.error && (
          <Section key="err">
            <div className="error-line">{v.error}</div>
          </Section>
        )}
        {v.confirm && (
          <Section key={`c-${v.confirm.id}`}>
            <div className="confirm">
              <div className="confirm-q">{v.confirm.question}</div>
              {v.confirm.details.length > 0 && (
                <ul className="confirm-details">
                  {v.confirm.details.slice(0, 6).map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                  {v.confirm.details.length + v.confirm.more > 6 && (
                    <li className="more">+{v.confirm.details.length + v.confirm.more - 6} more</li>
                  )}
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
          </Section>
        )}
        {v.steps.length > 0 && (
          <Section key="steps">
            <ol className="steps">
              <AnimatePresence initial={false}>
                {v.steps.map((s) => (
                  <StepRow key={s.id} s={s} />
                ))}
              </AnimatePresence>
            </ol>
          </Section>
        )}
      </AnimatePresence>
    </div>
  )
}

const liveSpeech = (): Speech => controller.speech()

/**
 * Header text (docs/PLAN-captions.md): the user's words as a small quote line, then one main line:
 * live words while listening, a shimmering "Thinking…", the karaoke reply, or the state when there is no text.
 */
function Title({ v, speech }: { v: View; speech: () => Speech }): JSX.Element {
  const user = clean(v.userText)
  const reply = clean(v.jorvisText)
  const running = v.steps.find((s) => s.status === 'running')
  const quote = user ? <div className="uline">“{tail(user, 70)}”</div> : null

  if (v.phase === 'offline') {
    return (
      <>
        <div className="state-label">{v.connection === 'offline' ? 'Offline' : LABEL.offline}</div>
        <div className="caption hint">{v.offlineReason ?? 'Connecting to Gemini Live…'}</div>
      </>
    )
  }
  if (v.phase === 'listening') {
    // never show the previous answer while the user talks
    return user ? (
      <div className="cmain live">{tail(user, 160)}</div>
    ) : (
      <>
        <div className="state-label">Listening…</div>
        <div className="caption hint">Speak now — release {v.hotkeyLabel} to send</div>
      </>
    )
  }
  if (v.phase === 'confirm' || v.phase === 'error') {
    return (
      <>
        {quote}
        <div className="state-label">{LABEL[v.phase]}</div>
      </>
    )
  }
  if (v.phase === 'acting' && running) {
    return (
      <>
        {quote}
        <div className="state-label">{running.title}</div>
      </>
    )
  }
  if (reply && (v.phase === 'speaking' || v.phase === 'idle')) {
    return (
      <>
        {quote}
        <ReplyText speech={speech} />
      </>
    )
  }
  if (v.phase === 'thinking' || v.phase === 'speaking') {
    return (
      <>
        {quote}
        <div className="cmain">
          <span className="shimmer">Thinking…</span>
        </div>
      </>
    )
  }
  return <div className="state-label">{LABEL[v.phase]}</div>
}

function Section({ children }: { children: ReactNode }): JSX.Element {
  return (
    <motion.div
      layout
      className="section"
      initial={{ opacity: 0, y: -6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -6, transition: { duration: 0.15 } }}
    >
      {children}
    </motion.div>
  )
}

const ICON: Record<Step['status'], ReactNode> = {
  running: <span className="spinner" />,
  ok: <span className="ic ok">✓</span>,
  failed: <span className="ic fail">✕</span>,
  cancelled: <span className="ic muted">■</span>,
  awaiting: <span className="ic warn">?</span>,
  declined: <span className="ic muted">–</span>
}

function StepRow({ s }: { s: Step }): JSX.Element {
  return (
    <motion.li
      layout
      className={`step ${s.status}`}
      initial={{ opacity: 0, x: -8 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0 }}
    >
      {ICON[s.status]}
      <span className="step-title">{s.title}</span>
      {s.detail && <span className="step-detail">{s.detail}</span>}
    </motion.li>
  )
}

function Orb({ phase }: { phase: Phase }): JSX.Element {
  return (
    <span className={`orb orb-${phase}`} aria-hidden>
      <span className="blob b1" />
      <span className="blob b2" />
      <span className="blob b3" />
    </span>
  )
}
