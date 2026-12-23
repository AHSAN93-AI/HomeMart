// All drawings in HomeMart are made here as SVG, so the project needs no image files.
// Colours are set with SVG attributes (not style="") because the server's CSP blocks inline styles.

const INK = '#10332e';

// Turns an SVG string into an element. Only fixed drawings from this file are passed in, never user text.
function svg(viewBox, inner, cls = '') {
  const t = document.createElement('template');
  t.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${viewBox}" class="${cls}" aria-hidden="true" focusable="false">${inner}</svg>`;
  return t.content.firstChild;
}

/* ---------- products ---------- */

// Each shape stands on y=96 inside a 100 x 100 box. a = main colour, b = label colour, c = detail colour.
const SHAPES = {
  sack: (a, b, c) => `<path d="M24 22c6 4 46 4 52 0l4 10c-3 6 3 16 3 34 0 14-3 26-6 30H23c-3-4-6-16-6-30 0-18 6-28 3-34z" fill="${a}"/><path d="M20 32c14 5 46 5 60 0l-1 5c-14 5-44 5-58 0z" fill="${INK}" opacity=".18"/><path d="M30 14c4 3 36 3 40 0l6 8c-10 5-42 5-52 0z" fill="${a}"/><circle cx="50" cy="65" r="19" fill="${b}"/><path d="M50 78V57m0 6c-7 0-9-5-9-9 6 0 9 4 9 9zm0 0c7 0 9-5 9-9-6 0-9 4-9 9zm0 9c-7 0-9-4-9-8 6 0 9 3 9 8zm0 0c7 0 9-4 9-8-6 0-9 3-9 8z" fill="${c}" stroke="${c}" stroke-width="2"/>`,
  bottle: (a, b, c) => `<rect x="42" y="6" width="16" height="10" rx="2" fill="${c}"/><path d="M43 16h14v10c0 6 11 9 11 20v44c0 4-2 6-6 6H38c-4 0-6-2-6-6V46c0-11 11-14 11-20z" fill="${a}"/><rect x="32" y="50" width="36" height="28" fill="${b}"/><path d="M50 55c5 6 7 9 7 12a7 7 0 0 1-14 0c0-3 2-6 7-12z" fill="${c}"/><path d="M37 48c0-7 5-10 8-13" stroke="#fff" stroke-width="3" stroke-linecap="round" fill="none" opacity=".55"/>`,
  jug: (a, b, c) => `<rect x="30" y="8" width="18" height="11" rx="2" fill="${c}"/><path fill-rule="evenodd" d="M31 19h16c14 0 29 8 29 26v44c0 5-2 7-7 7H31c-5 0-7-2-7-7V38c0-8 7-9 7-19zm26 14c0 9 0 15 4 15s6-3 6-7c0-6-6-8-10-8z" fill="${a}"/><rect x="31" y="56" width="38" height="27" rx="3" fill="${b}"/><circle cx="43" cy="70" r="6" fill="${c}"/><circle cx="55" cy="65" r="4" fill="${a}"/><circle cx="58" cy="75" r="3" fill="${c}"/>`,
  spray: (a, b, c) => `<path d="M34 8h26c4 0 6 3 6 7v7H46v8h-8v-8h-8l-6 7-4-2 7-13c1-4 3-6 7-6z" fill="${c}"/><path d="M36 30h20v8c0 6 12 9 12 20v32c0 4-2 6-6 6H32c-4 0-6-2-6-6V58c0-11 10-14 10-20z" fill="${a}"/><rect x="26" y="59" width="42" height="24" fill="${b}"/><path d="M47 63l3 6 6 1-5 4 1 6-5-3-5 3 1-6-5-4 6-1z" fill="${c}"/><g fill="${c}" opacity=".5"><circle cx="13" cy="16" r="2"/><circle cx="9" cy="22" r="2"/><circle cx="15" cy="24" r="2"/></g>`,
  box: (a, b, c) => `<path d="M24 14h46v82H24z" fill="${a}"/><path d="M70 14l10 7v75H70z" fill="${a}"/><path d="M70 14l10 7v75H70z" fill="${INK}" opacity=".25"/><path d="M24 14h46v13H24z" fill="${c}"/><circle cx="47" cy="50" r="16" fill="${b}"/><path d="M36 53c3 9 19 9 22 0z" fill="${c}"/><circle cx="43" cy="47" r="3" fill="${a}"/><circle cx="51" cy="46" r="3" fill="${a}"/><rect x="32" y="75" width="30" height="4" rx="2" fill="${b}"/><rect x="37" y="83" width="20" height="3" rx="1.5" fill="${b}" opacity=".7"/>`,
  carton: (a, b, c) => `<path d="M31 32l7-14h24l7 14v64H31z" fill="${b}"/><path d="M38 8h24v11H38z" fill="${a}"/><path d="M31 32l7-13h24l7 13z" fill="${a}" opacity=".8"/><path d="M31 60c10-8 24 8 38-2v38H31z" fill="${a}"/><circle cx="50" cy="46" r="7" fill="${c}"/><path d="M61 32h8v64h-8z" fill="${INK}" opacity=".1"/>`,
  jar: (a, b, c) => `<rect x="29" y="20" width="42" height="14" rx="3" fill="${c}"/><path d="M31 34h38c6 5 8 10 8 18v34c0 7-3 10-10 10H33c-7 0-10-3-10-10V52c0-8 2-13 8-18z" fill="${a}"/><rect x="23" y="54" width="54" height="26" fill="${b}"/><circle cx="50" cy="67" r="8" fill="${a}"/><path d="M50 59c2-4 6-5 9-4-1 4-5 5-9 4z" fill="${c}"/><path d="M29 51c0-6 2-9 5-12" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round" opacity=".5"/>`,
  shaker: (a, b, c) => `<path d="M36 20c0-9 28-9 28 0v12H36z" fill="${c}"/><g fill="${b}"><circle cx="44" cy="19" r="1.8"/><circle cx="50" cy="17" r="1.8"/><circle cx="56" cy="19" r="1.8"/></g><path d="M34 32h32c3 3 4 6 4 10v46c0 5-3 8-8 8H38c-5 0-8-3-8-8V42c0-4 1-7 4-10z" fill="${a}"/><rect x="30" y="50" width="40" height="28" fill="${b}"/><path d="M42 72c0-10 5-14 16-16 0 11-5 16-16 16z" fill="${a}"/>`,
  can: (a, b, c) => `<path d="M24 36h52v52c0 5-12 8-26 8s-26-3-26-8z" fill="${a}"/><ellipse cx="50" cy="36" rx="26" ry="7" fill="#dfe6e3"/><ellipse cx="50" cy="36" rx="20" ry="4.5" fill="#b9c6c1"/><path d="M24 52c12 6 40 6 52 0v26c-12 6-40 6-52 0z" fill="${b}"/><circle cx="50" cy="68" r="9" fill="${c}"/><path d="M50 60c1-3 4-5 7-4-1 3-4 5-7 4z" fill="${a}"/>`,
  roll: (a, b) => `<g><rect x="16" y="50" width="34" height="46" rx="6" fill="${b}"/><ellipse cx="33" cy="52" rx="17" ry="7" fill="#fff"/><ellipse cx="33" cy="52" rx="6" ry="2.6" fill="${a}"/><rect x="52" y="50" width="34" height="46" rx="6" fill="${b}"/><ellipse cx="69" cy="52" rx="17" ry="7" fill="#fff"/><ellipse cx="69" cy="52" rx="6" ry="2.6" fill="${a}"/><rect x="34" y="10" width="34" height="46" rx="6" fill="${b}"/><ellipse cx="51" cy="13" rx="17" ry="7" fill="#fff"/><ellipse cx="51" cy="13" rx="6" ry="2.6" fill="${a}"/></g><path d="M16 74h34v8H16zM52 74h34v8H52zM34 34h34v8H34z" fill="${a}" opacity=".6"/>`,
  foil: (a, b, c) => `<path d="M10 62h70l10 8v26H20l-10-8z" fill="${a}"/><path d="M20 70h70v26H20z" fill="${c}" opacity=".9"/><path d="M26 48c0-6 60-6 60 0v20H26z" fill="${b}"/><path d="M26 48c0-6 60-6 60 0" fill="none" stroke="#fff" stroke-width="3"/><rect x="32" y="78" width="34" height="5" rx="2.5" fill="${b}"/><rect x="32" y="87" width="22" height="3" rx="1.5" fill="${b}" opacity=".7"/>`,
  bulb: (a, b, c) => `<path d="M50 8c17 0 28 12 28 27 0 13-9 18-12 30H34c-3-12-12-17-12-30C22 20 33 8 50 8z" fill="${b}"/><path d="M33 32c0-8 6-13 13-14" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round"/><path d="M34 65h32l-3 11H37z" fill="${a}"/><path d="M38 76h24v5H38zm1 7h22v5H39zm4 7h14l-3 6h-8z" fill="${c}"/>`,
  strip: (a, b, c) => `<path d="M12 70c-6-20 2-44 26-46 20-2 20-14 40-14" fill="none" stroke="${INK}" stroke-width="4"/><rect x="74" y="4" width="16" height="12" rx="3" fill="${INK}"/><rect x="8" y="66" width="84" height="30" rx="7" fill="${a}"/><g fill="${b}"><circle cx="24" cy="81" r="8"/><circle cx="43" cy="81" r="8"/><circle cx="62" cy="81" r="8"/></g><g fill="${INK}"><circle cx="21" cy="81" r="1.6"/><circle cx="27" cy="81" r="1.6"/><circle cx="40" cy="81" r="1.6"/><circle cx="46" cy="81" r="1.6"/><circle cx="59" cy="81" r="1.6"/><circle cx="65" cy="81" r="1.6"/></g><rect x="76" y="74" width="9" height="14" rx="2" fill="${c}"/>`,
  battery: (a, b, c) => [14, 33, 52, 71].map(x => `<rect x="${x + 4}" y="28" width="7" height="6" fill="#9fb0aa"/><rect x="${x}" y="33" width="15" height="63" rx="3" fill="${a}"/><rect x="${x}" y="33" width="15" height="17" rx="3" fill="${c}"/><path d="M${x + 9} 60l-5 9h4l-2 9 6-11h-4z" fill="${b}"/>`).join(''),
  sponge: (a, b, c) => `<rect x="14" y="66" width="72" height="30" rx="6" fill="${a}"/><path d="M14 72c0-4 2-6 6-6h60c4 0 6 2 6 6v6H14z" fill="${c}"/><g fill="${INK}" opacity=".18"><circle cx="28" cy="87" r="3"/><circle cx="45" cy="90" r="2"/><circle cx="60" cy="86" r="3.5"/><circle cx="75" cy="90" r="2"/></g><rect x="24" y="36" width="60" height="28" rx="6" fill="${b}"/><path d="M24 42c0-4 2-6 6-6h48c4 0 6 2 6 6v5H24z" fill="${c}"/><g fill="#fff" opacity=".9"><circle cx="20" cy="28" r="6"/><circle cx="32" cy="20" r="4"/><circle cx="12" cy="42" r="3.5"/></g>`,
  broom: (a, b, c) => `<path d="M64 2l6 2-14 54-7-2z" fill="${c}"/><path d="M40 54l27 7-3 12-28-7z" fill="${a}"/><path d="M35 66l29 7c0 9 0 16 2 23H22c8-8 11-18 13-30z" fill="${b}"/><path d="M42 74l-6 22m15-19l-3 19m12-17v17" stroke="${INK}" stroke-width="2" opacity=".25"/>`,
  pan: (a, b, c) => `<path d="M6 62h60v14c0 12-10 20-22 20H28C16 96 6 88 6 76z" fill="${a}"/><rect x="3" y="58" width="66" height="8" rx="4" fill="${b}"/><path d="M66 64l28-6c3 0 4 8 1 8l-29 7z" fill="${c}"/><path d="M14 72c0 8 5 14 12 15" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity=".5"/><g fill="none" stroke="${INK}" stroke-width="3" stroke-linecap="round" opacity=".25"><path d="M24 48c-6-7 6-11 0-19M38 48c-6-7 6-11 0-19M52 48c-6-7 6-11 0-19"/></g>`,
  mug: (a, b, c) => `<path d="M70 52h8c14 0 14 28 0 28h-8" fill="none" stroke="${a}" stroke-width="7"/><path d="M20 42h54v40c0 9-6 14-14 14H34c-8 0-14-5-14-14z" fill="${a}"/><ellipse cx="47" cy="42" rx="27" ry="6" fill="${c}"/><path d="M47 84c-12-8-14-13-14-17 0-7 10-9 14-2 4-7 14-5 14 2 0 4-2 9-14 17z" fill="${b}"/><path d="M38 30c-5-6 5-9 0-16m18 16c-5-6 5-9 0-16" stroke="${INK}" opacity=".25" stroke-width="3" fill="none" stroke-linecap="round"/>`,
  board: (a, b, c) => `<rect x="18" y="22" width="48" height="74" rx="8" fill="${a}"/><circle cx="42" cy="33" r="4.5" fill="${INK}" opacity=".35"/><path d="M27 48v40m10-40v40m10-40v40m10-40v40" stroke="${INK}" stroke-width="2" opacity=".12"/><path d="M74 8c9 8 11 30 9 48h-9z" fill="${b}"/><rect x="73" y="56" width="10" height="38" rx="4" fill="${c}"/>`,
  tub: (a, b, c) => `<path d="M14 44h72l-7 52H21z" fill="${a}"/><rect x="9" y="36" width="82" height="11" rx="5" fill="${c}"/><g stroke="${b}" stroke-width="5" stroke-linecap="round" opacity=".8"><path d="M30 57l2 28M43 57l1 28M57 57l-1 28M70 57l-2 28"/></g><path d="M22 36c4-16 18-18 27-12 9-9 27-3 29 12z" fill="${b}"/>`,
  cheese: (a, b, c) => `<path d="M8 66l70-32c8 6 14 16 14 28v4z" fill="${b}"/><path d="M8 66h84v30H8z" fill="${a}"/><g fill="${c}" opacity=".55"><circle cx="28" cy="80" r="6"/><circle cx="52" cy="87" r="4"/><circle cx="72" cy="77" r="7"/><ellipse cx="64" cy="53" rx="7" ry="4"/></g>`,
  tube: (a, b, c) => `<g transform="rotate(-14 50 60)"><path d="M30 14h40l-5 58H35z" fill="${b}"/><path d="M29 10h42v8H29z" fill="${a}"/><path d="M32 34c10 8 26-6 37 2l-2 20c-11-8-23 6-34 0z" fill="${a}"/><rect x="38" y="72" width="24" height="18" rx="3" fill="${c}"/></g>`,
  pump: (a, b, c) => `<path d="M46 10h20c4 0 5 7 1 7H54v13h-8z" fill="${c}"/><rect x="38" y="28" width="24" height="9" rx="2" fill="${c}"/><path d="M36 37h28c8 3 12 8 12 16v35c0 5-3 8-8 8H32c-5 0-8-3-8-8V53c0-8 4-13 12-16z" fill="${a}"/><rect x="32" y="56" width="36" height="28" rx="5" fill="${b}"/><path d="M50 61c6 7 8 10 8 13a8 8 0 0 1-16 0c0-3 2-6 8-13z" fill="${a}"/>`,
  soap: (a, b, c) => `<rect x="14" y="70" width="72" height="26" rx="5" fill="${a}"/><rect x="38" y="70" width="24" height="26" fill="${b}"/><rect x="20" y="43" width="60" height="25" rx="5" fill="${c}"/><rect x="38" y="43" width="24" height="25" fill="${b}"/><g fill="#fff" stroke="${a}" stroke-width="2"><circle cx="32" cy="29" r="8"/><circle cx="50" cy="20" r="6"/><circle cx="64" cy="31" r="7"/></g>`,
  brush: (a, b, c) => `<g transform="rotate(8 40 50)"><rect x="31" y="34" width="9" height="62" rx="4" fill="${a}"/><rect x="31" y="8" width="9" height="28" rx="2" fill="${c}"/><path d="M40 10h9v22h-9z" fill="${b}"/></g><g transform="rotate(-8 64 50)"><rect x="60" y="34" width="9" height="62" rx="4" fill="${c}"/><rect x="60" y="8" width="9" height="28" rx="2" fill="${a}"/><path d="M51 10h9v22h-9z" fill="${b}"/></g>`,
  towel: (a, b, c) => `<rect x="12" y="76" width="76" height="20" rx="8" fill="${a}"/><rect x="12" y="55" width="76" height="20" rx="8" fill="${c}"/><rect x="16" y="34" width="68" height="20" rx="8" fill="${b}"/><path d="M22 34v20m6-20v20" stroke="${a}" stroke-width="3"/><path d="M20 55v20m6-20v20M20 76v20m6-20v20" stroke="#fff" stroke-width="3" opacity=".6"/>`,
  mat: (a, b, c) => `<path d="M20 48h60l14 48H6z" fill="${a}"/><path d="M26 54h48l9 36H17z" fill="none" stroke="${b}" stroke-width="3"/><path d="M50 60l15 11h-4v12H39V71h-4z" fill="${c}"/>`,
  hanger: (a, b) => `<path d="M50 38v-8c9-1 10-16 0-16-5 0-8 3-8 7" fill="none" stroke="${b}" stroke-width="5" stroke-linecap="round"/><path d="M50 40L12 68c-5 4-2 10 3 10h70c5 0 8-6 3-10z" fill="none" stroke="${a}" stroke-width="7" stroke-linejoin="round"/><path d="M24 90h52" stroke="${a}" stroke-width="5" stroke-linecap="round" opacity=".5"/>`,
  peg: (a, b, c) => [16, 42, 68].map((x, i) => `<path d="M${x} 30h7v66h-7c-2-20-2-44 0-66zM${x + 9} 30h7c2 22 2 46 0 66h-7z" fill="${[a, c, a][i]}"/><rect x="${x - 2}" y="54" width="20" height="6" rx="3" fill="#9fb0aa"/>`).join(''),
  umbrella: (a, b, c) => `<path d="M50 16v66c0 10 14 10 14 0" fill="none" stroke="${INK}" stroke-width="5" stroke-linecap="round"/><path d="M6 54C8 28 28 14 50 14s42 14 44 40c-8-8-20-8-29 0-8-8-22-8-30 0-9-8-21-8-29 0z" fill="${a}"/><path d="M35 54c0-20 6-34 15-40 9 6 15 20 15 40-8-8-22-8-30 0z" fill="${b}"/>`,
  torch: (a, b, c) => `<path d="M58 44L98 24v72L58 76z" fill="#ffe58a" opacity=".75"/><rect x="4" y="50" width="38" height="20" rx="4" fill="${a}"/><path d="M42 50l16-8v36l-16-8z" fill="${c}"/><rect x="18" y="46" width="12" height="6" rx="2" fill="${b}"/><path d="M10 50v20m5-20v20" stroke="${INK}" stroke-width="2" opacity=".3"/><path d="M4 90h50" stroke="${INK}" stroke-width="3" opacity=".12"/>`,
  candle: (a, b, c) => `<path d="M50 12c8 11 9 15 9 20a9 9 0 0 1-18 0c0-5 1-9 9-20z" fill="#ffb347"/><path d="M50 22c4 5 4 8 4 10a4 4 0 0 1-8 0c0-2 0-5 4-10z" fill="#fff3c4"/><path d="M50 40v10" stroke="${INK}" stroke-width="3"/><path d="M26 50h48v38c0 5-3 8-8 8H34c-5 0-8-3-8-8z" fill="${a}"/><path d="M26 50h48v7H26z" fill="#fff" opacity=".6"/><rect x="35" y="65" width="30" height="20" rx="3" fill="${b}"/><path d="M42 75h16" stroke="${c}" stroke-width="3" stroke-linecap="round"/>`,
  tape: (a, b) => `<circle cx="48" cy="62" r="34" fill="${a}"/><circle cx="48" cy="62" r="19" fill="${b}"/><circle cx="48" cy="62" r="14" fill="#fff"/><path d="M48 96h42v-9H70z" fill="${a}"/><path d="M22 52c3-9 9-14 17-16" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round" opacity=".6"/>`,
  paper: (a, b, c) => `<path d="M14 60l12-10h62l-10 10z" fill="#fff"/><path d="M14 60h64v36H14z" fill="${a}"/><path d="M78 60l10-10v36L78 96z" fill="${c}"/><path d="M14 72h64v13H14z" fill="${b}"/><path d="M30 78.500h32" stroke="${a}" stroke-width="4" stroke-linecap="round"/><path d="M34 44l8-26 34 10-6 18z" fill="#fff" stroke="${c}" stroke-width="2"/><path d="M46 28l20 6m-22 1l20 6" stroke="${c}" stroke-width="2.500"/>`,
  pens: (a, b, c) => [[20, a], [36, c], [52, a], [68, c]].map(([x, f], i) => `<rect x="${x}" y="${i % 2 ? 22 : 14}" width="11" height="60" rx="2" fill="${f}"/><rect x="${x + 8}" y="${i % 2 ? 26 : 18}" width="3" height="22" fill="${b}"/>`).join('') + `<path d="M12 56h74v34c0 4-2 6-6 6H18c-4 0-6-2-6-6z" fill="${b}"/><path d="M26 76h46" stroke="${a}" stroke-width="5" stroke-linecap="round"/>`,
  notebook: (a, b, c) => `<rect x="24" y="16" width="56" height="80" rx="5" fill="${a}"/><rect x="38" y="30" width="32" height="20" rx="3" fill="${b}"/><path d="M44 38h20m-20 6h12" stroke="${c}" stroke-width="3" stroke-linecap="round"/><g stroke="#9fb0aa" stroke-width="4" stroke-linecap="round"><path d="M18 26h12M18 38h12M18 50h12M18 62h12M18 74h12M18 86h12"/></g>`,
  tote: (a, b, c) => `<path d="M36 44c0-38 28-38 28 0" fill="none" stroke="${c}" stroke-width="5"/><path d="M20 38h60l6 58H14z" fill="${a}"/><path d="M50 82c-14-9-17-14-17-19 0-9 12-11 17-2 5-9 17-7 17 2 0 5-3 10-17 19z" fill="${b}"/>`,
  tin: (a, b, c) => `<ellipse cx="50" cy="88" rx="38" ry="8" fill="${INK}" opacity=".15"/><path d="M12 66v18c0 8 17 12 38 12s38-4 38-12V66z" fill="${a}"/><ellipse cx="50" cy="66" rx="38" ry="13" fill="${c}"/><ellipse cx="50" cy="65" rx="28" ry="8.500" fill="${b}"/>`
};

// words in the product name -> [shape, department]. The first match wins.
const RULES = [
  [/saucepan|frying|\bpan\b|pot\b/, 'pan', 'Kitchen'], [/\bmug|cup\b/, 'mug', 'Kitchen'], [/cutting board|knife/, 'board', 'Kitchen'],
  [/foil|cling|wrap/, 'foil', 'Kitchen'], [/storage|bin\b|basket/, 'tub', 'Home'], [/water bottle/, 'bottle', 'Kitchen'],
  [/bulb/, 'bulb', 'Home'], [/power strip|extension/, 'strip', 'Home'], [/batter/, 'battery', 'Home'], [/flashlight|torch/, 'torch', 'Home'],
  [/dishwash|detergent|softener|bleach/, 'jug', 'Cleaning'], [/cleaner|disinfectant/, 'spray', 'Cleaning'], [/freshener/, 'spray', 'Home'],
  [/sponge|scour|steel wool/, 'sponge', 'Cleaning'], [/broom|mop/, 'broom', 'Cleaning'], [/paper towel|toilet tissue|trash bag/, 'roll', 'Cleaning'], [/cleaning cloth/, 'towel', 'Cleaning'],
  [/facial tissue|swab|bandage/, 'box', 'Personal care'], [/toothbrush/, 'brush', 'Personal care'], [/toothpaste/, 'tube', 'Personal care'],
  [/handwash|lotion|shampoo|conditioner|sanitizer/, 'pump', 'Personal care'], [/antiseptic/, 'bottle', 'Personal care'], [/soap/, 'soap', 'Personal care'],
  [/towel|bed sheet|pillow|blanket/, 'towel', 'Home'], [/\bmat\b/, 'mat', 'Home'], [/hanger/, 'hanger', 'Home'], [/pegs?\b/, 'peg', 'Home'],
  [/umbrella/, 'umbrella', 'Home'], [/candle/, 'candle', 'Home'], [/coil|polish/, 'tin', 'Home'], [/glue/, 'tube', 'Home'], [/tape/, 'tape', 'Home'],
  [/printing paper/, 'paper', 'Home'], [/pens?\b|pencil/, 'pens', 'Home'], [/notebook/, 'notebook', 'Home'], [/tote|shopping bag/, 'tote', 'Home'],
  [/butter\b.*\d+g|cheese/, 'cheese', 'Dairy and drinks'], [/milk can|coconut milk/, 'can', 'Pantry'], [/milk|juice/, 'carton', 'Dairy and drinks'],
  [/\btea\b/, 'box', 'Dairy and drinks'], [/coffee/, 'jar', 'Dairy and drinks'],
  [/honey|jam|peanut|pickle/, 'jar', 'Pantry'], [/canned|tin\b|tuna/, 'can', 'Pantry'], [/oil|vinegar|ketchup|sauce/, 'bottle', 'Pantry'],
  [/salt|powder|seed|pepper|spice/, 'shaker', 'Pantry'], [/cereal|flakes|oats|pasta|spaghetti|biscuit/, 'box', 'Pantry'],
  [/rice|flour|sugar|lentil|chickpea|dal|suji|besan/, 'sack', 'Pantry']
];
export const DEPARTMENTS = ['Pantry', 'Dairy and drinks', 'Kitchen', 'Cleaning', 'Personal care', 'Home'];

// [main, label, detail]
const COLOURS = [
  ['#e2553d', '#fff4dc', '#ffc93c'], ['#1f7a5c', '#fdf6e3', '#ffc93c'], ['#f2a922', '#fff8e6', '#b5382a'], ['#2f6db5', '#eef6ff', '#ffc93c'],
  ['#c24a72', '#fff0f3', '#53263a'], ['#5aa9a0', '#f4fbf8', '#e2553d'], ['#8a5a3b', '#fbeed9', '#e9b44c'], ['#6f63b5', '#f5f2ff', '#f2a922']
];
// Some goods have a colour everybody knows.
const NATURAL = [[/red lentil|chili|ketchup|tomato|strawberry|bean/, 0], [/green tea|olive|pine|aloe|herbal|coriander|bamboo/, 1], [/honey|turmeric|corn|butter|cheese|cooking oil|gram flour|chana|penne|spaghetti/, 2],
  [/milk|glass|detergent|a4|pens|bathroom/, 3], [/himalayan|shea|vanilla|bandage/, 4], [/coffee|brown|cumin|black tea|soy|peanut|coir|mug|wheat|polish/, 6], [/lavender/, 7]];

export function classify(name) {
  const n = String(name).toLowerCase(), r = RULES.find(([re]) => re.test(n));
  return { shape: r ? r[1] : 'box', dept: r ? r[2] : 'Home' };
}
function drawing(p) {
  const n = String(p.name).toLowerCase(), nat = NATURAL.find(([re]) => re.test(n));
  const hash = [...String(p.sku ?? n)].reduce((s, c) => s * 31 + c.charCodeAt(0) >>> 0, 7);
  return SHAPES[classify(p.name).shape](...COLOURS[nat ? nat[1] : hash % COLOURS.length]);
}
export const productArt = p => svg('0 0 100 100', drawing(p), 'art');

/* ---------- icons ---------- */
const ICONS = {
  billing: '<path d="M5 3v18l2.500-1.500L10 21l2-1.500L14 21l2.500-1.500L19 21V3l-2.500 1.500L14 3l-2 1.500L10 3 7.500 4.500zM9 9h6M9 13h6"/>',
  products: '<path d="M3 21V4M21 21V4M3 11h18M3 20h18M6 11V6h4v5M13 11V4h5v7M7 20v-5h6v5"/>',
  customers: '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-7 7-7s7 3 7 7M16 4a4 4 0 0 1 0 8M22 21c0-3-1.500-5.500-4-6.500"/>',
  import: '<path d="M12 3v12M7 10l5 5 5-5M4 17v4h16v-4"/>',
  suppliers: '<path d="M2 6h12v11H2zM14 10h4l4 4v3h-8z"/><circle cx="7" cy="18" r="2"/><circle cx="17.500" cy="18" r="2"/>',
  orders: '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h6"/><circle cx="12" cy="16.500" r="1.800"/>',
  documents: '<path d="M3 6h7l2 3h9v11H3z"/>',
  security: '<path d="M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6zM9 12l2 2 4-4"/>',
  audit: '<rect x="3" y="4" width="8" height="6" rx="3"/><rect x="13" y="14" width="8" height="6" rx="3"/><path d="M11 7h3a3 3 0 0 1 3 3v4M7 10v4a3 3 0 0 0 3 3h3"/>',
  admin: '<circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4M5 5l2.800 2.800M16.200 16.200L19 19M19 5l-2.800 2.800M7.800 16.200L5 19"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5"/>', lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>', check: '<path d="M4 13l5 5L20 6"/>',
  exit: '<path d="M10 4H4v16h6M15 8l4 4-4 4M19 12H9"/>', upload: '<path d="M12 16V4M7 9l5-5 5 5M4 17v3h16v-3"/>', eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  alert: '<path d="M12 3l10 18H2zM12 10v5M12 18v.5"/>', pin: '<path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.500"/>'
};
export const icon = name => svg('0 0 24 24', `<g fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ''}</g>`, 'icon');

/* ---------- scenery ---------- */
const awning = (x, y, w, n, h) => {
  const s = w / n;
  return Array.from({ length: n }, (_, i) => `<path d="M${x + i * s} ${y}h${s}v${h}a${s / 2} ${s / 2} 0 0 1-${s} 0z" fill="${i % 2 ? '#fff8e6' : '#ffd43b'}"/>`).join('') +
    `<rect x="${x}" y="${y}" width="${w}" height="${h * .22}" fill="${INK}" opacity=".12"/>`;
};
export const awningStrip = () => svg('0 0 240 26', awning(0, 0, 240, 12, 15), 'awning');

const put = (name, sku, x, y, size) => `<svg x="${x}" y="${y - size * .96}" width="${size}" height="${size}" viewBox="0 0 100 100">${drawing({ name, sku })}</svg>`;

// The shop on the login page. The shutter group is animated in the CSS file.
export function storefront() {
  const shelf = (y, goods) => `<rect x="96" y="${y}" width="268" height="7" fill="#c98f4e"/><rect x="96" y="${y + 7}" width="268" height="4" fill="#8d5f2f"/>` +
    goods.map((g, i) => put(g, 'S' + i + y, 102 + i * 44, y, 40)).join('') +
    goods.map((_, i) => `<rect x="${113 + i * 44}" y="${y + 1}" width="18" height="9" rx="1.500" fill="#ffd43b"/>`).join('');
  const fruit = (x, colour, lid) => `<path d="M${x} 520h74l-7 42H${x + 7}z" fill="#c98f4e"/><path d="M${x + 3} 534h68M${x + 5} 548h64" stroke="#8d5f2f" stroke-width="3"/>` +
    [[10, 516], [26, 512], [42, 516], [58, 513], [18, 502], [34, 499], [50, 503]].map(([dx, y]) => `<circle cx="${x + dx + 3}" cy="${y}" r="10" fill="${colour}"/><circle cx="${x + dx}" cy="${y - 3}" r="2.500" fill="#fff" opacity=".5"/>`).join('') +
    `<path d="M${x + 30} 562v-24h22v16z" fill="#fff8e6"/><path d="M${x + 34} 546h13" stroke="${lid}" stroke-width="3"/>`;
  return svg('0 0 640 640', `
    <defs><clipPath id="win"><rect x="92" y="262" width="276" height="250"/></clipPath><clipPath id="door"><rect x="410" y="262" width="130" height="300"/></clipPath></defs>
    <circle cx="520" cy="96" r="42" fill="#ffd43b"/>
    <g fill="#fff" opacity=".85"><path d="M60 118c0-18 26-22 32-8 12-10 32 0 28 14 12 0 12 14 0 14H66c-14 0-16-18-6-20z"/><path d="M356 66c0-12 18-15 22-6 9-7 23 0 20 10 9 0 9 10 0 10h-38c-10 0-12-12-4-14z"/></g>
    <g fill="#1f5a4d" opacity=".55"><path d="M0 562V350h46v-40h40v252zM560 562V300h44v36h36v226z"/></g>
    <rect x="60" y="150" width="520" height="412" fill="#e2553d"/><rect x="48" y="138" width="544" height="20" rx="3" fill="#a93727"/>
    <g fill="#a93727" opacity=".35">${[[70, 480], [548, 300], [380, 540], [70, 300], [548, 420], [378, 330], [548, 500], [70, 400]].map(([x, y]) => `<rect x="${x}" y="${y}" width="18" height="8"/>`).join('')}</g>
    <rect x="126" y="92" width="388" height="82" rx="8" fill="${INK}"/><rect x="133" y="99" width="374" height="68" rx="5" fill="none" stroke="#ffd43b" stroke-width="2"/>
    <text x="320" y="150" text-anchor="middle" font-family="'Bricolage Grotesque',sans-serif" font-weight="800" font-size="52" fill="#fff8e6" class="sign">HomeMart</text>
    <rect x="84" y="254" width="292" height="266" fill="${INK}"/><rect x="92" y="262" width="276" height="250" fill="#fff1c9"/>
    <g fill="#ffe08a"><path d="M150 262l-26 60h72l-26-60zM290 262l-26 60h72l-26-60z" opacity=".7"/></g>
    ${shelf(348, ['Basmati rice', 'Cooking oil', 'Corn flakes', 'Honey jar', 'Milk carton', 'Red chili powder'])}
    ${shelf(426, ['Laundry detergent', 'Glass cleaner', 'Bulb', 'Coffee mug', 'Handwash', 'Canned beans'])}
    ${shelf(500, ['Towel', 'Saucepan', 'Cheese', 'Storage basket', 'Umbrella', 'Wheat flour'])}
    <g clip-path="url(#win)"><g class="shutter"><rect x="92" y="262" width="276" height="250" fill="#b9c6c1"/>${Array.from({ length: 16 }, (_, i) => `<path d="M92 ${276 + i * 16}h276" stroke="#8fa19a" stroke-width="3"/>`).join('')}</g></g>
    <path d="M92 512L200 262h34L126 512z" fill="#fff" opacity=".16"/>
    <rect x="402" y="254" width="146" height="308" fill="${INK}"/><rect x="410" y="262" width="130" height="300" fill="#fff1c9"/><rect x="420" y="272" width="110" height="280" rx="2" fill="#1f7a5c"/><rect x="432" y="284" width="86" height="150" fill="#fff1c9"/>
    <path d="M432 434l62-150h18l-62 150z" fill="#fff" opacity=".5"/><rect x="446" y="330" width="58" height="26" rx="4" fill="#fff8e6" stroke="${INK}" stroke-width="2"/><text x="475" y="348.500" text-anchor="middle" font-family="'Bricolage Grotesque',sans-serif" font-weight="800" font-size="15" fill="${INK}">OPEN</text><path d="M458 330l17-14 17 14" fill="none" stroke="${INK}" stroke-width="2"/>
    <circle cx="520" cy="452" r="5" fill="#ffd43b"/>
    ${awning(70, 196, 500, 14, 50)}
    <rect y="562" width="640" height="78" fill="#cfdcd6"/><rect y="562" width="640" height="9" fill="#a9bdb4"/><path d="M0 604h640" stroke="#b9cbc3" stroke-width="2"/>
    ${fruit(104, '#f08a24', '#e2553d')}${fruit(196, '#d63f36', '#1f7a5c')}${fruit(288, '#7fb53c', '#1f7a5c')}
    <g><path d="M562 562h46l-6-40h-34z" fill="#fff8e6"/><path d="M585 522c-32-14-30-54-14-72 0 20 8 30 14 40 4-22 8-34 26-46 6 34-4 62-26 78z" fill="#1f7a5c"/></g>
    <g fill="none" stroke="${INK}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"><path d="M388 520h12l10 44h48l10-34h-64"/></g><path d="M406 534h58l-8 26h-43z" fill="#fff8e6" opacity=".9"/><circle cx="418" cy="584" r="7" fill="${INK}"/><circle cx="452" cy="584" r="7" fill="${INK}"/><path d="M412 566l-2 10h46" fill="none" stroke="${INK}" stroke-width="4"/>
  `, 'scene');
}

// Wax seal: ok = true (valid), false (broken)
export function seal(ok) {
  const c = ok ? '#17704a' : '#b3261e';
  const edge = Array.from({ length: 16 }, (_, i) => { const t = i * Math.PI / 8; return `<circle cx="${50 + 36 * Math.cos(t)}" cy="${50 + 36 * Math.sin(t)}" r="9" fill="${c}"/>`; }).join('');
  return svg('0 0 100 100', `${edge}<circle cx="50" cy="50" r="38" fill="${c}"/><circle cx="50" cy="50" r="29" fill="none" stroke="#fff" stroke-width="2" stroke-dasharray="3 4" opacity=".7"/>` +
    (ok ? '<path d="M36 51l10 10 19-22" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
      : '<path d="M38 38l24 24M62 38L38 62" stroke="#fff" stroke-width="7" stroke-linecap="round"/>'), 'seal');
}
export function emptyShelf() {
  return svg('0 0 200 90', `<rect x="10" y="66" width="180" height="9" rx="2" fill="#c98f4e"/><rect x="10" y="75" width="180" height="5" fill="#8d5f2f"/><rect x="84" y="67" width="32" height="13" rx="2" fill="#ffd43b"/><g fill="none" stroke="#a9bdb4" stroke-width="2.500" stroke-dasharray="5 5"><rect x="30" y="28" width="28" height="38" rx="3"/><rect x="86" y="18" width="28" height="48" rx="3"/><rect x="142" y="34" width="28" height="32" rx="3"/></g>`, 'empty-art');
}
// Ring chart. parts = [[label, value, colour]]
export function ring(parts) {
  const total = parts.reduce((s, p) => s + p[1], 0) || 1, R = 42, C = 2 * Math.PI * R;
  let at = 0;
  const gap = parts.length > 1 ? 2 : 0;
  return svg('0 0 110 110', parts.map(([l, v, c]) => {
    const len = v / total * C, s = `<circle cx="55" cy="55" r="${R}" fill="none" stroke="${c}" stroke-width="15" stroke-dasharray="${Math.max(len - gap, .5)} ${C}" stroke-dashoffset="${-at}" transform="rotate(-90 55 55)"><title>${l}: ${v}</title></circle>`;
    at += len; return s;
  }).join('') + `<text x="55" y="60" text-anchor="middle" font-family="'Bricolage Grotesque',sans-serif" font-weight="800" font-size="24" fill="${INK}">${total}</text>`, 'ring');
}
