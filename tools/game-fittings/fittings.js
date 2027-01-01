/* What the windows of spells, skills and schematics need beside the pieces of the inventory.
 * parts.js has the materials, the case and the common pieces; places are measured the same way:
 * pixels of the accepted drawing at 1920x1080, 1.2 of them make one unit of the interface. */
function mark(T, x, y, w, h, path, height, m) {
  T.part({ box: pad(...p(x, y, w, h)), draw: g => { trace(g, path.map(q => p(...q)), true); g.fill(); }, z: 'on', prof: P.bevel(height, height * .85), m });
}
/* the sign on a key that turns a page */
const turning = d => T => mark(T, 0, 0, 44, 44, [[22 + d * 19.2, 22], [22 - d * 15.4, 2.8], [22 - d * 15.4, 41.2]], 3.6, brass({ x: 474 + d * 90 }));

function wheel(cx, cy, r, n, a, spokes) {
  return g => {
    const t = Math.PI / n, d = r * .17, line = []; g.beginPath();
    for (let i = 0; i < n; i++) for (const [k, top] of [[-.62, 0], [-.36, 1], [.36, 1], [.62, 0]]) { const b = a + (i * 2 + k) * t, q = top ? r : r - d; g.lineTo(cx + Math.cos(b) * q, cy + Math.sin(b) * q); }
    g.closePath();
    for (let i = 0; i < spokes; i++) {
      const r0 = r * .3, r1 = r * .62, w = .08 * r, b = a + i * 2 * Math.PI / spokes, c = b + 2 * Math.PI / spokes, u = Math.asin(w / r1), v = Math.asin(w / r0);
      g.moveTo(cx + Math.cos(b + u) * r1, cy + Math.sin(b + u) * r1); g.arc(cx, cy, r1, b + u, c - u); g.arc(cx, cy, r0, c - v, b + v, true); g.closePath();
    }
    g.fill('evenodd');
  };
}

/* Rag paper: fibres, a few spots of age, darker towards the edges and where fingers held it. It has dried in slow waves. */
function rag(x0, y0, w, h, seed, col) {
  const c = document.createElement('canvas'); c.width = Math.ceil(w * K); c.height = Math.ceil(h * K);
  const g = c.getContext('2d', { willReadFrequently: true }), R = mulberry(seed); g.scale(K, K); g.fillStyle = 'rgb(128,0,0)'; g.fillRect(0, 0, w, h); g.lineCap = 'round';
  for (let i = 0; i < w * h / 62; i++) {
    const x = R() * w, y = R() * h, a = R() * 6.3, l = 2 + R() * R() * 13, b = (R() - .5) * 1.5; g.strokeStyle = R() < .52 ? `rgba(70,0,0,${.05 + R() * .16})` : `rgba(200,0,0,${.05 + R() * .15})`; g.lineWidth = .18 + R() * .42;
    g.beginPath(); g.moveTo(x, y); g.quadraticCurveTo(x + Math.cos(a + b) * l * .6, y + Math.sin(a + b) * l * .6, x + Math.cos(a) * l, y + Math.sin(a) * l); g.stroke();
  }
  g.globalCompositeOperation = 'lighter';
  for (let i = 0; i < w * h / 2300; i++) {
    let x = R() * w, y = R() * h; if (R() < .6) { if (R() < .5) x = R() < .5 ? R() * R() * 60 : w - R() * R() * 60; else y = R() < .5 ? R() * R() * 60 : h - R() * R() * 60; }
    const r = (.3 + R() * R() * 2.6) * 1.6, G = g.createRadialGradient(x, y, 0, x, y, r), a = .10 + R() * .42; G.addColorStop(0, `rgba(0,255,0,${a})`); G.addColorStop(.45, `rgba(0,255,0,${a * .7})`); G.addColorStop(1, 'rgba(0,255,0,0)'); g.fillStyle = G; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
  }
  const d = g.getImageData(0, 0, c.width, c.height).data, W = c.width, H = c.height;
  return (M, ux, uy) => {
    const i = (clamp(Math.round((uy - y0) * K), 0, H - 1) * W + clamp(Math.round((ux - x0) * K), 0, W - 1)) * 4, f = (d[i] - 128) / 128, spot = d[i + 1] / 255;
    const right = d[Math.min(i + 4, d.length - 4)] - d[i], down = d[Math.min(i + W * 4, d.length - 4)] - d[i], cloud = fbm(ux * .013 + 4, uy * .013, 6), tooth = vn(ux * 2.7, uy * 2.7) * .55 + vn(ux * 5.9 + 3, uy * 5.9) * .45;
    const e = Math.max(0, Math.min(ux - x0, x0 + w - ux, uy - y0, y0 + h - uy) + 13 * (fbm(ux * .035, uy * .035 + 4, 4) - .5)), edge = .46 * Math.exp(-e / 6) + .24 * Math.exp(-e / 34);
    const thumb = .30 * Math.exp(-((ux - x0) ** 2 + (y0 + h - uy) ** 2) / 9500) * (.6 + .8 * fbm(ux * .05, uy * .05, 3)), age = clamp((cloud - .42) * .62 + edge + thumb + spot * .72, 0, 1), k = (1 + f * .34) * (.955 + .09 * tooth);
    M.d = [col[0] * k * (1 - .50 * age), col[1] * k * (1 - .65 * age), col[2] * k * (1 - .76 * age)]; M.f = [.03, .03, .03]; M.r = .92; M.s = .18;
    const q = .9, wave = (a, b) => fbm(a * .0085 + 4, b * .0115, 3) * 34, w0 = wave(ux, uy); M.bx += (wave(ux + q, uy) - w0) / q * .42 + (tooth - .5) * .16 + right * .0045; M.by += (wave(ux, uy + q) - w0) / q * .42 + (vn(ux * 2.7, uy * 2.7 + .4) - .5) * .14 + down * .0045;
  };
}
/* the cut of an old sheet, a little ragged, its corners rubbed off */
function ragged(x, y, w, h, seed, k) {
  return g => {
    const R = mulberry(seed), n = 150, j = () => ((R() - .5) * 1.1 + (R() < .06 ? R() * 2 : 0)) * k, c = [0, 1, 2, 3].map(() => 1 + R() * 3 * k), worn = (t, a, b) => Math.max(0, a * (1 - t * n / 4)) + Math.max(0, b * (1 - (1 - t) * n / 4)); g.beginPath();
    for (let i = 0; i <= n; i++) g.lineTo(x + w * i / n, y + j() + worn(i / n, c[0], c[1])); for (let i = 1; i <= n; i++) g.lineTo(x + w - j(), y + h * i / n);
    for (let i = n; i >= 0; i--) g.lineTo(x + w * i / n, y + h - j() - worn(i / n, c[2], c[3])); for (let i = n - 1; i > 0; i--) g.lineTo(x + j(), y + h * i / n); g.closePath(); g.fill();
  };
}

const FITTINGS = {
  /* the plate with the name of the window */
  title: [360, 66, [20, 12, 20, 12], T => {
    const q = p(0, 0, 360, 66); T.part({ box: pad(...q), draw: rr(...q, 5), z: 'on', prof: P.round(4, 2.6), m: brass({ x: 5, age: .7 }) });
    T.part({ box: pad(...q), draw: rr(q[0] + 5, q[1] + 5, q[2] - 10, q[3] - 10, 3), z: { cut: 2.2 }, prof: P.flat(0), m: lacquer([.010, .007, .005], { r: .6, s: .3 }) });
  }],
  screw: [8, 8, [0, 0, 0, 0], T => T.screw(...p(4, 4, 2.6), brass({ age: .3 }))],
  /* the frame around the sign of a spell. The sign itself comes from the game */
  sign: [56, 56, all(10), T => T.window(...p(0, 0, 56, 56), { t: 2.6, r: 1.5, h: 1.8, deep: 2.4, m: brass({ x: 988, y: 200, age: .6 }) })],
  /* the frame around the picture of a skill: riveted steel, a brass window in it */
  skill: [92, 92, all(26), T => {
    const q = p(0, 0, 92, 92); T.part({ box: pad(...q), draw: rr(...q, 5), z: 'on', prof: P.round(4.6, 3.2), m: steel({ x: 40, y: 30, age: .55 }) });
    for (const [a, b] of [[7, 7], [85, 7], [7, 85], [85, 85]]) T.rivet(...p(a, b, 2.6), steel({ age: .3, spots: 0 })); T.window(q[0] + 11, q[1] + 11, q[2] - 22, q[3] - 22, { t: 3, r: 2, h: 2, deep: 4, m: brass({ x: 31 }) });
  }],
  /* the dark board under the drawing of a schematic */
  slate: [440, 300, all(14), T => well(T, 0, 0, 440, 300, { ...MAIN, deep: 7, fill: lacquer([.0085, .0095, .0105], { r: .85, s: .2, chip: 0 }) })],
  /* the sheet with its description, held by four tacks */
  paper: [1044, 292, [40, 40, 40, 40], T => {
    const [a, b, c, d] = p(0, 0, 1044, 292); T.part({ box: pad(a, b, c, d, 4), draw: ragged(a, b, c, d, 31, .6), z: 'on', prof: (e, ux, uy) => 1.5 + 1.1 * Math.sin((ux - a) / c * 7) * Math.sin((uy - b) / d * 3.1), m: rag(a, b, c, d, 21, [.42, .355, .245]) });
    for (const [i, j] of [[15, 15], [1029, 15], [15, 277], [1029, 277]]) T.rivet(...p(i, j, 7.5), brass({ x: i, age: .45 }));
  }],
  /* the fields of knowledge, and the keys that are larger than the long button of the inventory */
  field: [1100, 125, all(9), T => well(T, 0, 0, 1100, 125, { ...THIN, deep: 2.6, m: oldBrass({ y: 9, age: .55 }), fill: walnut({ gain: .55, y: 77 }) })],
  bar: [2, 118, [0, 0, 0, 0], T => T.part({ box: pad(...p(-1, 0, 4, 118)), draw: rr(...p(0, .1, 2, 117.8), .4), z: 'on', prof: P.round(1.5, .9), m: oldBrass({ x: 70 }) })],
  plate: [776, 158, all(14), T => button(T, 0, 0, 776, 158)],
  key: [96, 84, all(14), T => button(T, 0, 0, 96, 84)],
  plus: [18, 18, [0, 0, 0, 0], T => mark(T, 0, 0, 18, 18, [[6.2, 0], [11.8, 0], [11.8, 6.2], [18, 6.2], [18, 11.8], [11.8, 11.8], [11.8, 18], [6.2, 18], [6.2, 11.8], [0, 11.8], [0, 6.2], [6.2, 6.2]], 1.8, brass({ x: 8, age: .5 }))],
  previous: [44, 44, [0, 0, 0, 0], turning(-1)],
  next: [44, 44, [0, 0, 0, 0], turning(1)],
  /* two wheels: putting a thing together */
  gears: [64, 52, [0, 0, 0, 0], T => {
    const q = p(0, 0, 64, 52), c = p(23, 32), s = p(47, 18); T.part({ box: pad(...q), draw: wheel(c[0], c[1], 17, 12, .1, 4), z: 'on', prof: P.bevel(2.4, 1.2), m: brass({ x: 3, age: .6 }) });
    T.part({ box: pad(...q), draw: wheel(s[0], s[1], 9.6, 8, .24, 0), z: 'on', prof: P.bevel(2.2, 1.1), m: steel({ x: 3, age: .5 }) });
  }],
};
Object.assign(PIECES, FITTINGS);
