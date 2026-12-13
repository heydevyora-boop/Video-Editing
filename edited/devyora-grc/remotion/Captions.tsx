import React from "react";
import {AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring} from "remotion";
import beats from "./beats.json";
import {ensureFonts} from "./fonts";

/* ------------------------------------------------------------------ */
/* Design system                                                       */
/* ------------------------------------------------------------------ */
const CREAM  = "#F7F3EC";   // base text
const AMBER  = "#FFB547";   // accent -- picked to echo the warm key light
const DIM    = 0.42;        // opacity of a list word that is not being spoken

type Tier = "small" | "mid" | "list" | "hero" | "brand";

const TIER: Record<Tier, React.CSSProperties & {_lh: number}> = {
  small: {fontFamily:"Inter", fontWeight:500, fontSize:44,  letterSpacing:"0.02em",
          color:CREAM, opacity:0.78, textTransform:"lowercase", _lh:1.18},
  mid:   {fontFamily:"Inter", fontWeight:800, fontSize:86,  letterSpacing:"-0.015em",
          color:CREAM, textTransform:"lowercase", _lh:1.08},
  list:  {fontFamily:"Inter", fontWeight:700, fontSize:62,  letterSpacing:"-0.005em",
          color:CREAM, textTransform:"lowercase", _lh:1.22},
  hero:  {fontFamily:"Inter", fontWeight:800, fontSize:104, letterSpacing:"-0.025em",
          color:CREAM, textTransform:"uppercase", _lh:1.04},
  brand: {fontFamily:"Anton", fontWeight:400, fontSize:132, letterSpacing:"0.01em",
          color:AMBER, textTransform:"uppercase", _lh:1.0},
};

// A soft drop shadow instead of a heavy stroke: an outline is the single thing
// that most dates a caption, but type over footage still needs separation.
const SHADOW = "0 0 46px rgba(0,0,0,0.78), 0 0 18px rgba(0,0,0,0.62), "
             + "0 8px 30px rgba(0,0,0,0.55), 0 2px 5px rgba(0,0,0,0.45)";

/* ------------------------------------------------------------------ */

type Word = {w: string; s: number; e: number; wpx: number};
type Line = {tier: Tier; words: Word[]};
type Beat = {id: string; s: number; e: number; y: number;
             align: "left"|"center"|"right"; style: "pop"|"highlight"; lines: Line[]};

const EASE_OUT = (t: number) => 1 - Math.pow(1 - t, 3);

const WordSpan: React.FC<{
  word: Word; tier: Tier; style: Beat["style"]; t: number; fps: number; idx: number;
}> = ({word, tier, style, t, fps}) => {
  const st = TIER[tier];
  const {_lh, ...css} = st;
  const FS = st.fontSize as number;

  if (style === "highlight") {
    // Every word of the phrase is on screen for the whole beat; the one being
    // spoken right now lifts out of the others. Nothing moves position, so a
    // long list stays readable -- only emphasis travels.
    const active = t >= word.s && t < word.e;
    const since  = (t - word.s) * fps;
    const pop = active
      ? spring({frame: Math.max(0, since), fps, config:{damping: 14, mass: 0.42}})
      : 0;
    const past = t >= word.e;
    return (
      <span style={{
        ...css,
        display:"inline-block",
        color: active ? AMBER : (css.color as string),
        opacity: active ? 1 : (past ? 0.62 : DIM),
        transform: `scale(${1 + 0.075 * pop}) translateY(${-5 * pop}px)`,
        textShadow: active ? `${SHADOW}, 0 0 34px rgba(255,181,71,0.42)` : SHADOW,
        transition: "none",
        marginRight: "0.26em",
      }}>{word.w}</span>
    );
  }

  // "pop": the word is not on screen at all until it is spoken, then springs in.
  // This is what makes sync legible -- the arrival IS the sync cue.
  //
  // A word that has not been spoken yet must also take up no WIDTH, or the line
  // is laid out around text nobody can see: a centred "hi" ends up left of
  // centre, holding a gap open for the "ujjain" that has not arrived. So each
  // word sits in a slot whose width is animated from 0 to the word's own
  // measured width (`wpx`, baked in by measure_words.js against these exact
  // fonts). The line re-centres itself every frame -- a smooth push rather
  // than a jump on each new word. The width has to be a real number of pixels:
  // a `0fr` grid track does NOT collapse here, because in a shrink-to-fit box
  // an fr track still resolves to its max-content size.
  const since = (t - word.s) * fps;
  const slot  = EASE_OUT(Math.max(0, Math.min(1, since / 4)));
  const sp    = spring({frame: Math.max(0, since), fps, config:{damping: 15, mass: 0.5}});
  // the slot finishes opening before the glyphs are legible, so neighbours have
  // already moved aside by the time the word can actually be read.
  const fade  = interpolate(since, [2, 7], [0, 1], {extrapolateLeft:"clamp", extrapolateRight:"clamp"});
  const blur  = interpolate(since, [2, 9], [7, 0], {extrapolateLeft:"clamp", extrapolateRight:"clamp"});
  return (
    <span style={{
      display:"inline-block",
      width: `${word.wpx * slot}px`,
      // in px, not em: this wrapper carries no font-size of its own, so an em
      // here would resolve against the inherited 16px root and collapse the
      // word gap to a quarter of its intended size ("wemanufacture").
      marginRight: `${0.26 * FS * slot}px`,
      verticalAlign: "baseline",
    }}>
      <span style={{
        ...css,
        display:"inline-block",
        whiteSpace:"nowrap",
        opacity: fade * (css.opacity as number ?? 1),
        transform: `translateY(${22 * (1 - sp)}px) scale(${0.88 + 0.12 * sp})`,
        filter: blur > 0.3 ? `blur(${blur}px)` : "none",
        textShadow: SHADOW,
      }}>{word.w}</span>
    </span>
  );
};

const BeatBlock: React.FC<{beat: Beat; t: number; fps: number}> = ({beat, t, fps}) => {
  const inT  = t - beat.s;
  const outT = beat.e - t;
  // The block itself fades/drifts, so a beat change reads as a move, not a cut.
  const appear = interpolate(inT, [0, 0.22], [0, 1], {extrapolateLeft:"clamp", extrapolateRight:"clamp"});
  const leave  = interpolate(outT, [0, 0.26], [0, 1], {extrapolateLeft:"clamp", extrapolateRight:"clamp"});
  const alpha  = Math.min(appear, leave);
  // slow continuous drift across the beat's life -- keeps a static shot alive
  const drift  = interpolate(inT, [0, beat.e - beat.s], [7, -7], {extrapolateLeft:"clamp", extrapolateRight:"clamp"});
  const exitUp = (1 - leave) * -16;

  const justify = beat.align === "left" ? "flex-start" : beat.align === "right" ? "flex-end" : "center";

  return (
    <div style={{
      position:"absolute", left:"7%", right:"7%",
      top:`${beat.y * 100}%`,
      transform:`translateY(calc(-50% + ${drift + exitUp}px))`,
      opacity: alpha,
      display:"flex", flexDirection:"column", alignItems: justify,
      gap: 10,
    }}>
      {beat.lines.map((ln, i) => (
        <div key={i} style={{
          display:"flex", flexWrap:"wrap", justifyContent: justify,
          alignItems:"baseline", lineHeight: TIER[ln.tier]._lh,
          maxWidth:"100%",
        }}>
          {ln.words.map((w, j) => (
            <WordSpan key={j} word={w} tier={ln.tier} style={beat.style} t={t} fps={fps} idx={j} />
          ))}
        </div>
      ))}
      {/* accent rule under a hero/brand line: a small moving mark, not a box */}
      {beat.lines.some(l => l.tier === "hero" || l.tier === "brand") && (() => {
        const hl = beat.lines.find(l => l.tier === "hero" || l.tier === "brand")!;
        const start = hl.words[0].s;
        const g = interpolate(t - start, [0, 0.42], [0, 1], {extrapolateLeft:"clamp", extrapolateRight:"clamp"});
        return (
          <div style={{
            height: 7, width: `${EASE_OUT(g) * 34}%`, background: AMBER,
            borderRadius: 4, opacity: 0.92 * alpha, alignSelf: justify,
            boxShadow:"0 4px 18px rgba(255,181,71,0.35)",
          }}/>
        );
      })()}
    </div>
  );
};

export const Captions: React.FC = () => {
  ensureFonts();
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const list = (beats as any).beats as Beat[];
  return (
    <AbsoluteFill style={{background:"transparent"}}>
      {list.filter(b => t >= b.s - 0.3 && t <= b.e + 0.3)
           .map(b => <BeatBlock key={b.id} beat={b} t={t} fps={fps} />)}
    </AbsoluteFill>
  );
};
