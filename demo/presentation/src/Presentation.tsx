import {AbsoluteFill, Audio, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {loadFont} from '@remotion/google-fonts/Inter';

const {fontFamily} = loadFont('normal', {weights: ['400', '600', '800']});
const FPS = 30;
const LEAD = 0.5 * FPS;
const TAIL = 1.0 * FPS;
// narration lengths in seconds (measured from the generated files)
const VO = [7.4, 7.4, 12.9, 18.7, 10.8, 14.8, 9.5, 5.5];
const LEN = VO.map((d) => Math.ceil(d * FPS) + LEAD + TAIL);
const START = LEN.reduce<number[]>((a, _l, i) => [...a, i === 0 ? 0 : a[i - 1] + LEN[i - 1]], []);
export const TOTAL = LEN.reduce((a, b) => a + b, 0);

const C = {bg: '#07080d', text: '#f4f5f9', dim: '#9aa0b4', accent: '#7c8cff', amber: '#ffbf3c', card: '#12141d', line: '#262a3a'};

const fade = (f: number, len: number) =>
  interpolate(f, [0, 12, len - 10, len], [0, 1, 1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});

const Reveal: React.FC<{delay?: number; children: React.ReactNode; y?: number}> = ({delay = 0, children, y = 28}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f - delay, fps, config: {damping: 200}});
  return <div style={{opacity: s, transform: `translateY(${(1 - s) * y}px)`}}>{children}</div>;
};

const Screen: React.FC<{src: string; scale?: number; top?: number; h?: number}> = ({src, scale = 1.55, top = 30, h = 480}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f - 8, fps, config: {damping: 16, stiffness: 120}});
  return (
    <div style={{width: 900, height: h, borderRadius: 28, overflow: 'hidden', position: 'relative', border: `1px solid ${C.line}`,
      background: 'radial-gradient(120% 90% at 50% 0%, #26304f 0%, #12182b 45%, #0a0d18 100%)',
      boxShadow: '0 40px 120px rgba(80,100,255,.18)', transform: `scale(${0.94 + 0.06 * s})`, opacity: s}}>
      <Img src={staticFile(`img/${src}`)} style={{position: 'absolute', left: '50%', top, width: 620 * scale, marginLeft: -310 * scale}} />
    </div>
  );
};

const Chip: React.FC<{label: string; on?: boolean; color?: string}> = ({label, on, color = C.accent}) => (
  <div style={{padding: '14px 26px', borderRadius: 999, fontSize: 30, fontWeight: 600, background: on ? color : C.card,
    color: on ? '#0b0c12' : C.dim, border: `1px solid ${on ? color : C.line}`}}>{label}</div>
);

const Layout: React.FC<{kicker: string; title: string; children?: React.ReactNode; img: string; scale?: number; top?: number}> = ({kicker, title, children, img, scale, top}) => (
  <AbsoluteFill style={{padding: '110px 110px', flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 70}}>
    <div style={{flex: 1}}>
      <Reveal><div style={{fontSize: 26, letterSpacing: 6, color: C.accent, fontWeight: 600, textTransform: 'uppercase'}}>{kicker}</div></Reveal>
      <Reveal delay={5}><div style={{fontSize: 78, fontWeight: 800, lineHeight: 1.05, margin: '22px 0 40px', color: C.text}}>{title}</div></Reveal>
      {children}
    </div>
    <Screen src={img} scale={scale} top={top} h={img === 'panel.png' ? 640 : 480} />
  </AbsoluteFill>
);

const Bullet: React.FC<{text: string; delay: number}> = ({text, delay}) => (
  <Reveal delay={delay} y={16}>
    <div style={{fontSize: 36, color: C.text, margin: '16px 0', display: 'flex', gap: 18, lineHeight: 1.3}}>
      <span style={{color: C.accent}}>●</span><span>{text}</span>
    </div>
  </Reveal>
);

const States: React.FC = () => {
  const f = useCurrentFrame();
  const names = ['Listening', 'Thinking', 'Acting', 'Speaking', 'Waiting for you'];
  const active = Math.min(4, Math.floor(Math.max(0, f - 40) / 70));
  return (
    <div style={{display: 'flex', flexWrap: 'wrap', gap: 16, maxWidth: 760}}>
      {names.map((n, i) => <Chip key={n} label={n} on={i === active} color={i === 4 ? C.amber : C.accent} />)}
    </div>
  );
};

const Scene1: React.FC = () => (
  <AbsoluteFill style={{padding: 110, justifyContent: 'center'}}>
    <Reveal><div style={{fontSize: 28, letterSpacing: 8, color: C.accent, fontWeight: 600}}>TASK 2 · VOICE DESKTOP ASSISTANT</div></Reveal>
    <Reveal delay={6}><div style={{fontSize: 210, fontWeight: 800, color: C.text, lineHeight: 1, margin: '20px 0'}}>Jorvis</div></Reveal>
    <Reveal delay={14}><div style={{fontSize: 46, color: C.dim, maxWidth: 900, lineHeight: 1.3}}>Say it, and it happens. A Siri-style Dynamic Island for your Windows desktop, powered by Gemini Live.</div></Reveal>
    <div style={{position: 'absolute', right: 90, top: 200}}><Screen src="listening.png" /></div>
  </AbsoluteFill>
);

const Scenes: React.FC[] = [
  Scene1,
  () => (
    <Layout kicker="The goal" title="Not a chatbot with voice input" img="speaking.png">
      <div style={{display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap'}}>
        <Reveal delay={12}><Chip label="Speak" on /></Reveal><span style={{color: C.dim, fontSize: 34}}>→</span>
        <Reveal delay={20}><Chip label="Jorvis acts" on /></Reveal><span style={{color: C.dim, fontSize: 34}}>→</span>
        <Reveal delay={28}><Chip label="You stay in control" on /></Reveal>
      </div>
      <div style={{height: 36}} />
      <Bullet text="Real actions on your own desktop" delay={40} />
      <Bullet text="Follow-ups and context are remembered" delay={52} />
    </Layout>
  ),
  () => (
    <Layout kicker="Voice interaction" title="Always clear what it is doing" img="listening.png">
      <States />
      <div style={{height: 30}} />
      <Bullet text="Hold the key and speak" delay={30} />
      <Bullet text="Interrupt it at any moment (barge-in)" delay={44} />
    </Layout>
  ),
  () => (
    <Layout kicker="Under the hood" title="42 tools, one request" img="acting.png">
      <Bullet text="Gemini Live streams audio both ways" delay={20} />
      <Bullet text="Files, documents, web, screen, FreeCAD" delay={40} />
      <Bullet text="Multi-step requests become a live checklist" delay={60} />
    </Layout>
  ),
  () => (
    <Layout kicker="You are in control" title="It asks before it acts" img="confirm.png">
      <Bullet text="Confirmation before moving or deleting" delay={20} />
      <Bullet text="YOLO mode skips questions, if you choose" delay={38} />
      <Bullet text="Stop cancels the current task" delay={56} />
    </Layout>
  ),
  () => (
    <Layout kicker="Interaction design" title="Pull the island down" img="panel.png" scale={1.3} top={10}>
      <Bullet text="Rubber-band and spring physics, mouse driven" delay={22} />
      <Bullet text="History, typed prompts, quick controls" delay={46} />
      <Bullet text="Timers and files Jorvis just created" delay={70} />
    </Layout>
  ),
  () => (
    <AbsoluteFill style={{padding: 110, justifyContent: 'center'}}>
      <Reveal><div style={{fontSize: 26, letterSpacing: 6, color: C.accent, fontWeight: 600}}>TESTING AND VERIFICATION</div></Reveal>
      <Reveal delay={5}><div style={{fontSize: 78, fontWeight: 800, color: C.text, margin: '22px 0 60px'}}>Checked, not just built</div></Reveal>
      <div style={{display: 'flex', gap: 40}}>
        {[['106', 'automated tests'], ['9', 'spoken scenarios'], ['Real', 'mouse and keyboard checks']].map(([n, l], i) => (
          <Reveal key={n} delay={16 + i * 12}>
            <div style={{width: 520, padding: 44, borderRadius: 28, background: C.card, border: `1px solid ${C.line}`}}>
              <div style={{fontSize: 120, fontWeight: 800, color: C.accent, lineHeight: 1}}>{n}</div>
              <div style={{fontSize: 36, color: C.dim, marginTop: 10}}>{l}</div>
            </div>
          </Reveal>
        ))}
      </div>
    </AbsoluteFill>
  ),
  () => (
    <AbsoluteFill style={{padding: 110, justifyContent: 'center', alignItems: 'center', textAlign: 'center'}}>
      <Reveal><div style={{fontSize: 150, fontWeight: 800, color: C.text, lineHeight: 1.05}}>Say it,<br />and it happens.</div></Reveal>
      <Reveal delay={20}><div style={{fontSize: 34, color: C.dim, marginTop: 50, lineHeight: 1.6}}>
        Gemini Live · Electron · Remotion · narration by Gemini text-to-speech<br />
        Music: “Meditating Beat”, FreePD (CC0) · Icons: Lucide
      </div></Reveal>
    </AbsoluteFill>
  ),
];

const SceneWrap: React.FC<{len: number; children: React.ReactNode}> = ({len, children}) => {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{opacity: fade(f, len)}}>{children}</AbsoluteFill>;
};

export const Presentation: React.FC = () => {
  const frame = useCurrentFrame();
  const musicVol = interpolate(frame, [0, 45, TOTAL - 90, TOTAL], [0, 0.16, 0.16, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{background: `radial-gradient(90% 70% at 20% 0%, #151a33 0%, ${C.bg} 60%)`, fontFamily}}>
      <Audio src={staticFile('audio/music.mp3')} volume={musicVol} />
      {Scenes.map((S, i) => (
        <Sequence key={i} from={START[i]} durationInFrames={LEN[i]}>
          <SceneWrap len={LEN[i]}><S /></SceneWrap>
          <Sequence from={LEAD}><Audio src={staticFile(`audio/vo${i + 1}.wav`)} volume={1} /></Sequence>
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
