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
//
// Two further hierarchy cues, both grounded in styles/barsol-media.md's own
// typography system rather than invented from scratch:
//
//  4. `listItem` draws a small bullet before the word. Barsol's reference
//     never enumerates a list, but several lines here genuinely are one
//     ("villas, hotels, resorts, banquet halls" / "pillars, columns,
//     capitals, brackets, cornices") and a bullet tells the viewer that in
//     half a second, instead of them working it out from four unrelated
//     words flying past. It must be measured as part of the word, not
//     bolted on after - scripts/measure_captions.py renders this real
//     component, so the bullet's width is already accounted for.
//  5. `accent` draws a thin underline that grows in under true headline
//     words. This is Barsol's hero-word tier ("fills 50-70% of frame
//     width... the single warm accent color is what keeps it feeling
//     premium") translated to a lowercase, no-outline system: the
//     underline is the "this word is the point" signal that the heavy
//     uppercase treatment used to carry. A word gets one treatment or the
//     other, never both - a list item's bullet already says "this is one of
//     several", which is a different claim than "this is the headline".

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
  listItem?: boolean;
  accent?: boolean;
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

  // The accent bar grows in with the same spring the text uses, so it never
  // reads as a separate animation bolted on afterward.
  const barScale = interpolate(entrance, [0, 1], [0, 1]);

  const textRow = (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'baseline',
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
      {caption.listItem ? (
        <span style={{opacity: 0.7, marginRight: fontSize * 0.16, fontSize: fontSize * 0.85}}>
          •
        </span>
      ) : null}
      {caption.text}
    </div>
  );

  return (
    <div
      style={{
        position: 'absolute',
        left: caption.x * width,
        top: caption.y * height,
        transform: `translate(-50%, -50%) translate(${dx}px, ${dy + liveDrift}px) scale(${scale})`,
        opacity,
        display: 'inline-flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}
    >
      {textRow}
      {caption.accent ? (
        <div
          style={{
            width: '100%',
            height: Math.max(2, fontSize * 0.045),
            marginTop: fontSize * 0.1,
            borderRadius: fontSize * 0.02,
            backgroundColor: color,
            opacity: 0.55,
            transform: `scaleX(${barScale})`,
            transformOrigin: 'center',
          }}
        />
      ) : null}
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
