// Measure each beat word's rendered width with the real caption fonts, so the
// component can open a word's slot by an exact number of pixels instead of
// guessing. Done once, offline: a measurement taken during the render would
// have to round-trip through React state on every frame.
const {chromium} = require('playwright');
const fs = require('fs');
const path = require('path');

const TIER = {
  small: {family:'Inter', weight:500, size:44,  ls:'0.02em',   transform:'lowercase'},
  mid:   {family:'Inter', weight:800, size:86,  ls:'-0.015em', transform:'lowercase'},
  list:  {family:'Inter', weight:700, size:62,  ls:'-0.005em', transform:'lowercase'},
  hero:  {family:'Inter', weight:800, size:104, ls:'-0.025em', transform:'uppercase'},
  brand: {family:'Anton', weight:400, size:132, ls:'0.01em',   transform:'uppercase'},
};

const fontsDir = process.argv[2];
const beatsPath = process.argv[3];
const outPath = process.argv[4];

const b64 = (f) => fs.readFileSync(path.join(fontsDir, f)).toString('base64');
const faces = [
  ['Inter', 500, 'Inter-Medium.otf', 'opentype'],
  ['Inter', 700, 'Inter-SemiBold.otf', 'opentype'],
  ['Inter', 800, 'Inter-ExtraBold.otf', 'opentype'],
  ['Anton', 400, 'Anton-Regular.ttf', 'truetype'],
].map(([fam, w, file, fmt]) =>
  `@font-face{font-family:'${fam}';font-weight:${w};src:url(data:font/${fmt};base64,${b64(file)}) format('${fmt}');}`
).join('\n');

(async () => {
  const beats = JSON.parse(fs.readFileSync(beatsPath, 'utf8'));
  const jobs = [];
  for (const beat of beats.beats)
    for (const line of beat.lines)
      for (const w of line.words)
        jobs.push({tier: line.tier, text: w.w});

  const browser = await chromium.launch();
  const page = await browser.newPage({viewport:{width:1080, height:1920}, deviceScaleFactor:1});
  await page.setContent(`<!doctype html><html><head><style>
    ${faces}
    body{margin:0}
    span.probe{display:inline-block;white-space:nowrap}
  </style></head><body><div id="root"></div></body></html>`);
  // A declared @font-face is not downloaded until something uses it, so
  // awaiting document.fonts.ready alone can measure in a fallback face and
  // return widths for the wrong font entirely. Force each face to load.
  await page.evaluate(async (TIER) => {
    const want = new Set(Object.values(TIER).map(t => `${t.weight} ${t.size}px ${t.family}`));
    await Promise.all([...want].map(spec => document.fonts.load(spec, 'Wgqy0123')));
    await document.fonts.ready;
  }, TIER);
  const loaded = await page.evaluate(() => [...document.fonts].map(f => `${f.family} ${f.weight} ${f.status}`));
  console.log('font faces: ' + loaded.join(', '));

  const widths = await page.evaluate(({jobs, TIER}) => {
    const root = document.getElementById('root');
    return jobs.map(j => {
      const t = TIER[j.tier];
      const s = document.createElement('span');
      s.className = 'probe';
      s.style.fontFamily = t.family;
      s.style.fontWeight = String(t.weight);
      s.style.fontSize = t.size + 'px';
      s.style.letterSpacing = t.ls;
      s.style.textTransform = t.transform;
      s.textContent = j.text;
      root.appendChild(s);
      const w = s.getBoundingClientRect().width;
      root.removeChild(s);
      return w;
    });
  }, {jobs, TIER});

  await browser.close();

  let i = 0;
  for (const beat of beats.beats)
    for (const line of beat.lines)
      for (const w of line.words)
        w.wpx = Math.round(widths[i++] * 100) / 100;

  fs.writeFileSync(outPath, JSON.stringify(beats, null, 1));
  console.log('measured ' + jobs.length + ' words');
  for (const beat of beats.beats)
    for (const line of beat.lines)
      console.log('  %s %-6s %-14s %7.2f px', beat.id, line.tier,
        line.words.map(w=>w.w).join(' ').slice(0,14), line.words.reduce((a,w)=>a+w.wpx,0));
})();
