import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, spring, interpolate, staticFile} from 'remotion';
import data from './captions.json';

// Caption system per styles/captions-modern.md. Three things make these read
// as current rather than as burnt-in subtitles:
//
//  1. Every line is placed somewhere different. scripts/place_captions.py
//     measures the subject mask and the face track over each caption's own
//     frames and hands us an x/y that is clear of his head, so the text can
//     move around the frame instead of sitting in one band. We just draw
//     where we are told - no geometry decisions here.
//  2. Each line gets its own entrance (rise / drop / pop / slide / fade),
//     so consecutive words don't arrive identically.
//  3. No stroke. A heavy black outline is the single most dated thing a
//     caption can wear; a soft shadow carries it over footage just as well.

const PALETTE: Record<string, string> = data.palette as Record<string, string>;

type Caption = {
  text: string;
  start: number;
  end: number;
  tier: 'hero' | 'mid' | 'small';
  color: string;
  motion: 'rise' | 'drop' | 'pop' | 'slideL' | 'slideR' | 'fade';
  x: number;
  y: number;
  fontSize: number;
};

const fontFace = `
@font-face {
  font-family: 'InterExtraBold';
  src: url('${staticFile('fonts/Inter-ExtraBold.otf')}') format('opentype');
  font-weight: 800;
}
@font-face {
  font-family: 'InterSemiBold';
  src: url('${staticFile('fonts/Inter-SemiBold.otf')}') format('opentype');
  font-weight: 600;
}
`;

const CaptionLine: React.FC<{caption: Caption}> = ({caption}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();

  const startFrame = caption.start * fps;
  const endFrame = caption.end * fps;
  const local = frame - startFrame;
  const duration = endFrame - startFrame;

  if (local < -1 || local > duration + 4) {
    return null;
  }

  // A spring entrance is what gives the line weight - it arrives and settles
  // rather than cutting on. Each motion below reads this same curve so the
  // timing feels consistent even though the direction differs.
  const entrance = spring({
    frame: local,
    fps,
    config: {damping: 17, mass: 0.5, stiffness: 180},
  });

  const exit = interpolate(local, [duration - 3, duration], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  let dx = 0;
  let dy = 0;
  let scale = 1;
  let opacity = Math.min(entrance, exit);

  const travel = height * 0.028;

  switch (caption.motion) {
    case 'rise':
      dy = interpolate(entrance, [0, 1], [travel, 0]);
      break;
    case 'drop':
      dy = interpolate(entrance, [0, 1], [-travel, 0]);
      break;
    case 'slideL':
      dx = interpolate(entrance, [0, 1], [travel * 1.4, 0]);
      break;
    case 'slideR':
      dx = interpolate(entrance, [0, 1], [-travel * 1.4, 0]);
      break;
    case 'pop':
      scale = interpolate(entrance, [0, 1], [0.74, 1]);
      break;
    case 'fade':
    default:
      // Opacity alone, but still eased by the spring so it doesn't flick on.
      opacity = Math.min(entrance, exit);
      break;
  }

  // A slow drift across the life of the line keeps it from sitting dead-still
  // on screen. Small enough that it never walks into the head region the
  // solver cleared for it.
  const liveDrift = interpolate(local, [0, Math.max(duration, 1)], [0, -height * 0.004], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const fontSize = caption.fontSize * height;
  const isHero = caption.tier === 'hero';
  const color = PALETTE[caption.color] ?? '#F2EEDC';

  return (
    <div
      style={{
        position: 'absolute',
        left: caption.x * width,
        top: caption.y * height,
        transform: `translate(-50%, -50%) translate(${dx}px, ${dy + liveDrift}px) scale(${scale})`,
        opacity,
        whiteSpace: 'nowrap',
        fontFamily: isHero ? 'InterExtraBold, sans-serif' : 'InterSemiBold, sans-serif',
        fontWeight: isHero ? 800 : 600,
        fontSize,
        lineHeight: 1.02,
        color,
        letterSpacing: isHero ? -fontSize * 0.018 : fontSize * 0.01,
        textTransform: 'lowercase',
        textShadow: isHero
          ? '0 6px 26px rgba(0,0,0,0.30)'
          : '0 4px 18px rgba(0,0,0,0.26)',
      }}
    >
      {caption.text}
    </div>
  );
};

export const Captions: React.FC = () => {
  return (
    <AbsoluteFill style={{backgroundColor: 'transparent'}}>
      <style>{fontFace}</style>
      {(data.captions as Caption[]).map((c, i) => (
        <CaptionLine key={i} caption={c} />
      ))}
    </AbsoluteFill>
  );
};
