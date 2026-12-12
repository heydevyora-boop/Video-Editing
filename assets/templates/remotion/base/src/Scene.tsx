import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {z} from 'zod';

export const sceneSchema = z.object({
  title: z.string(),
  subtitle: z.string(),
});

export const Scene: React.FC<z.infer<typeof sceneSchema>> = ({title, subtitle}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const rise = spring({frame, fps, config: {damping: 200}});
  const y = interpolate(rise, [0, 1], [40, 0]);

  return (
    <AbsoluteFill style={{backgroundColor: '#0d0d0f', justifyContent: 'center', alignItems: 'center'}}>
      <div style={{transform: `translateY(${y}px)`, opacity: rise, textAlign: 'center'}}>
        <div style={{fontFamily: 'sans-serif', fontSize: 96, fontWeight: 800, color: '#DDE0A8'}}>
          {title}
        </div>
        <div style={{fontFamily: 'sans-serif', fontSize: 40, color: 'white', opacity: 0.8, marginTop: 24}}>
          {subtitle}
        </div>
      </div>
    </AbsoluteFill>
  );
};
