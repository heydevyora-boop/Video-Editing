import {Composition} from 'remotion';
import {Scene, sceneSchema} from './Scene';

// motion-design replaces/extends these compositions per job. 9:16 at 30fps is
// the pipeline's default deliverable shape.
export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="Main"
      component={Scene}
      durationInFrames={90}
      fps={30}
      width={1080}
      height={1920}
      schema={sceneSchema}
      defaultProps={{title: 'Pipeline ready', subtitle: 'Remotion base template'}}
    />
  );
};
