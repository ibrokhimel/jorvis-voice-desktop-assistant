import {Composition} from 'remotion';
import {Presentation, TOTAL} from './Presentation';

export const Root = () => (
  <Composition id="Presentation" component={Presentation} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />
);
