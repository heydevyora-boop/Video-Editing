import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, spring, interpolate, staticFile} from 'remotion';
import captions from './captions.json';

// Caption system per styles/captions-modern.md, derived from the user's own
// reference clips: lowercase, cream hero word, small white lead-in above it,
// NO outlines (only a soft shadow) — the heavy black stroke is what reads as
// old-fashioned. The layer renders on transparent background so it can be
// composited BEHIND the subject in ffmpeg using the RVM matte.

const CREAM = '#DDE0A8';

// Vertical bands, measured against this footage's silhouette:
// the subject's hair crown sits at 24.3% of frame height, so the lead-in
// line has to stay above that or it disappears behind his head entirely.
const LEAD_BASELINE = 0.233;
const HERO_TOP = 0.310;
const HERO_BOTTOM = 0.455;
const HERO_MAX_WIDTH = 0.76;

type Caption = {
  lead: string | null;
  hero: string;
  start: number;
  end: number;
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

const CaptionGroup: React.FC<{caption: Caption; index: number}> = ({caption, index}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();

  const startFrame = caption.start * fps;
  const endFrame = caption.end * fps;
  const local = frame - startFrame;
  const duration = endFrame - startFrame;

  if (local < -1 || local > duration + 6) {
    return null;
  }

  // Spring entrance — this is what separates a modern caption from a
  // drawtext cut-in: it arrives with weight rather than popping on.
  const entrance = spring({
    frame: local,
    fps,
    config: {damping: 18, mass: 0.55, stiffness: 170},
  });

  // Exit is a quick fade rather than a spring, so the next line can arrive
  // cleanly without the two overlapping visually.
  const exit = interpolate(local, [duration - 3, duration], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const opacity = Math.min(entrance, exit);
  const scale = interpolate(entrance, [0, 1], [0.86, 1]);
  const drift = interpolate(entrance, [0, 1], [26, 0]);

  // Slow continuous drift over the life of the caption keeps it alive on
  // screen instead of sitting dead-still.
  const liveDrift = interpolate(local, [0, duration], [0, -10], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const heroBandHeight = (HERO_BOTTOM - HERO_TOP) * height;

  // Size the hero to fill the width band without overflowing. Rough advance
  // width for this face is ~0.56em per character at ExtraBold.
  const maxWidthPx = HERO_MAX_WIDTH * width;
  const estimatedPerChar = 0.56;
  const sizeFromWidth = maxWidthPx / (caption.hero.length * estimatedPerChar);
  const heroSize = Math.min(sizeFromWidth, heroBandHeight * 0.82);

  return (
    <AbsoluteFill
      style={{
        opacity,
        transform: `translateY(${drift + liveDrift}px) scale(${scale})`,
      }}
    >
      {caption.lead ? (
        <div
          style={{
            position: 'absolute',
            top: LEAD_BASELINE * height,
            width: '100%',
            textAlign: 'center',
            fontFamily: 'InterSemiBold, sans-serif',
            fontSize: height * 0.0235,
            letterSpacing: height * 0.0022,
            color: 'rgba(255,255,255,0.88)',
            textShadow: '0 4px 18px rgba(0,0,0,0.22)',
            textTransform: 'lowercase',
          }}
        >
          {caption.lead}
        </div>
      ) : null}

      <div
        style={{
          position: 'absolute',
          top: HERO_TOP * height,
          height: heroBandHeight,
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontFamily: 'InterExtraBold, sans-serif',
          fontSize: heroSize,
          lineHeight: 1.02,
          color: CREAM,
          opacity: 0.93,
          letterSpacing: -heroSize * 0.018,
          textShadow: '0 6px 26px rgba(0,0,0,0.22)',
          textTransform: 'lowercase',
          padding: `0 ${width * 0.08}px`,
          textAlign: 'center',
          whiteSpace: 'pre-wrap',
        }}
      >
        {caption.hero}
      </div>
    </AbsoluteFill>
  );
};

export const Captions: React.FC = () => {
  return (
    <AbsoluteFill style={{backgroundColor: 'transparent'}}>
      <style>{fontFace}</style>
      {(captions as Caption[]).map((c, i) => (
        <CaptionGroup key={i} caption={c} index={i} />
      ))}
    </AbsoluteFill>
  );
};
