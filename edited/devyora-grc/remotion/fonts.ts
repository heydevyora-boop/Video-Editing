import {staticFile, delayRender, continueRender} from "remotion";

/* Fonts are loaded here rather than from a .css file: css-loader tries to
 * resolve a bare "/fonts/..." url as a webpack module and fails the bundle.
 * staticFile() gives the real served URL, and delayRender holds the first
 * frame until the faces are actually ready -- without that, early frames can
 * render in a fallback face and the type jumps once the real font arrives. */
const FACES: [string, string, number][] = [
  ["Inter", "fonts/Inter-Medium.otf", 500],
  ["Inter", "fonts/Inter-SemiBold.otf", 700],
  ["Inter", "fonts/Inter-ExtraBold.otf", 800],
  ["Anton", "fonts/Anton-Regular.ttf", 400],
];

let started = false;
export const ensureFonts = () => {
  if (started || typeof document === "undefined") return;
  started = true;
  const handle = delayRender("loading caption fonts");
  Promise.all(
    FACES.map(([family, path, weight]) => {
      const f = new FontFace(family, `url(${staticFile(path)})`, {weight: String(weight)});
      return f.load().then((loaded) => { (document.fonts as any).add(loaded); });
    })
  )
    .then(() => (document as any).fonts.ready)
    .then(() => continueRender(handle))
    .catch((e) => { console.error("font load failed", e); continueRender(handle); });
};
