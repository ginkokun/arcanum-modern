/* The panels that lie over the living world. Materials, light and shapes come from
 * ../game-windows (bench.js and parts.js); here is only what those panels are made of.
 * Places are pixels of the accepted drawing at 1920x1080. The bottom panel is the one
 * exception: it is measured in halves of the 2080x436 picture its places come from.
 *
 * What moves or changes is a piece of its own: the faces of the buttons, the liquid, the
 * sand. The engine lays them on the two long panels. */
const FINE = 5 / 3;                       // five pixels of a picture for three of the drawing: two in one unit
const HALF = 1040 / 980;                  // halves of the old picture in one unit

/* ---- signs: painted for the wheel of the controller, laid here on small keys and round buttons ---- */
const SIGNS = { gear: [1166, 1613], book: [1309, 1616], map: [1455, 1613], bag: [1167, 1757], key: [1306, 1757], turn: [1455, 1757], cog: [1166, 1901], globe: [1129, 2013, 66] };
/* the soft black around them belongs to the wheel; the bench throws shadows of its own */
function cutSigns(wheel) {
  const c = document.createElement('canvas'); c.width = 1536; c.height = 2048; const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(wheel, 0, 0);
  const im = g.getImageData(1090, 1536, 446, 512), d = im.data;
  for (let i = 0; i < d.length; i += 4) d[i + 3] = Math.min(d[i + 3], 255 * ss(46, 84, Math.max(d[i], d[i + 1], d[i + 2])));
  g.putImageData(im, 1090, 1536); return c;
}
/* a sign that calls: red enamel with a light behind it */
const ember = () => (M, ux, uy, cav, q, x, y) => {
  const m = q.px, i = ((y - m.Y) * m.W + x - m.X) * 4, l = Math.pow(Math.max((m.p[i] * .5 + m.p[i + 1] * .4 + m.p[i + 2] * .1), m.p[i + 2] * .8) / 255, 1.5), n = fbm(ux * .35 + 3, uy * .35, 4);
  M.d = [.30 * l, .022 * l, .012 * l]; M.f = [.04, .04, .04]; M.r = .75; M.s = .25; M.emit = (.34 + .62 * l) * (.8 + .4 * n) * (1 - .5 * ss(.05, .8, cav)); M.e = [.62, .040, .016];
};
function sign(T, art, name, x, y, size, m) {
  const [a, b, w = 144] = SIGNS[name];
  T.part({ box: pad(x - size / 2, y - size / 2, size, size), draw: g => g.drawImage(art, a - w / 2, b - w / 2, w, w, x - size / 2, y - size / 2, size, size), z: 'on', prof: P.bevel(1.7, 1.1), m: m || picture({ gain: .95 }) });
}

/* ---- parts ---- */
const enamel = () => lacquer([.020, .0135, .0075], { r: .16 }), bed = () => lacquer([.004, .003, .002], { r: .7, s: .2 });
/* a round button without its face: a brass collar and a dark groove. Those of the bottom panel are larger and carry
 * larger signs, in a collar that is as thick as the small ones */
const ROUND = { rim: .13, groove: .83, face: .785 }, WIDE = { rim: .10, groove: .88, face: .86 };
function collar(T, x, y, r, x0, o = ROUND) {
  const B = pad(x - r, y - r, 2 * r, 2 * r);
  T.part({ box: B, draw: disc(x, y, r), at: [x, y, r], z: 'on', prof: P.round(r * o.rim, r * (o.rim - .01)), m: brass({ x: x0 }) });
  T.part({ box: B, draw: disc(x, y, r * o.groove), z: { cut: r * .15 }, prof: P.flat(0), m: bed() });
}
/* the face, that lies in it */
function face(T, x, y, r, m, h, o = ROUND) {
  const q = r * o.face; T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, q), at: [x, y, q], z: 'on', prof: P.dome(r * h, r * .62), m });
}
/* a key so small that only its rim and its sign fit in */
function tinyKey(T, m) {
  T.window(...p(2.8, 2.8, 18.4, 18.4), { t: 2.6 * U, r: 3.4, h: 2.2, deep: 1.6, m: brass({ x: 44, y: 3, age: .55 }), fill: m || bed() });
}
/* the same dark key everywhere: a thin rail, a groove, a face of wood */
function smallKey(T, x, y, w, h, m) {
  T.window(...p(x + 2.6, y + 2.6, w - 5.2, h - 5.2), { t: 2.6 * U, r: 2, h: 2.4, deep: 3.2, m: brass({ x: x * 2, y, age: .6 }), fill: bed() });
  const q = p(x + 3.8, y + 3.8, w - 7.6, h - 7.6); T.part({ box: pad(...q), draw: rr(...q, 2), z: 'on', prof: P.round(2.6, 2), m: m || walnut({ gain: .62, x: x * 3, y: y * 2 }) });
}
const mark = (T, w, h, draw, tone = [.92, .64, .29]) => T.part({ box: pad(...p(0, 0, w, h)), draw: g => { g.lineCap = 'butt'; draw(g); }, z: 'on', prof: P.bevel(1.8, 1.4), m: metal(tone, { rough: .5, age: .25, green: .15, x: w * 3 }) });
const stick = (g, a, b, c, d, w) => { g.lineWidth = w * U; g.beginPath(); g.moveTo(...p(a, b)); g.lineTo(...p(c, d)); g.stroke(); };
const copper = o => metal([.66, .33, .165], { rough: .42, age: .75, green: .8, ...o });

/* ---- the panel at the top: 1116 x 75. Its own places are those of the former picture, 1370 x 92 ---- */
const TOP = 1116 / 1370, tp = (x, y, ...r) => p(x * TOP, y * TOP, ...r.map(v => v * TOP));
function topPanel(T) {
  hands(T.w, T.h, [[118, 40, 130, 34, .8], [843, 38, 40, 34, 1], [32, 38, 40, 34, 1], [558, 70, 240, 16, .6]].map(([a, b, c, d, e]) => [...p(a, b), c * U, d * U, e]));
  T.part({ box: [0, 0, T.w, T.h], draw: rr(...p(.5, .5, 1115, 74, 3)), z: 0, prof: P.round(9, 4), m: walnut({ gain: 1.02, x: 430, y: 60 }) });
  for (const [x, y, w] of [[470, 4.4, 400], [428, 81.4, 506]]) {
    const q = tp(x, y, w, 5.4), e = tp(x, y < 9 ? y + 6.8 : y - 2.4, w, 1.1);
    T.part({ box: pad(...q), draw: g => g.fillRect(...q), z: 7, prof: P.rail(3, 1.7), m: brass({ x, y: 9 }) });
    T.part({ box: pad(...e), draw: g => g.fillRect(...e), z: { cut: 0 }, follow: true, prof: () => -1.2, m: lacquer([.004, .003, .002], { r: .8, s: .1 }) });
  }
  /* steel at both ends, cut out in an arc for the board */
  const arc = (cx, rx, f) => [...Array(31)].map((_, i) => { const a = i / 30 * Math.PI / 2; return tp(cx + f * rx * Math.sin(a), 86 - 65 * Math.cos(a)); }), L = arc(497, 57, -1), R = arc(849, 76, 1);
  const left = [tp(2.5, 2.5), tp(499, 2.5), tp(499, 17), tp(497, 21), ...L, tp(440, 88), tp(440, 90.5), tp(2.5, 90.5)], right = [tp(1367.5, 2.5), tp(846, 2.5), tp(846, 17), tp(849, 21), ...R, tp(925, 88), tp(925, 90.5), tp(1367.5, 90.5)];
  for (const [l, x] of [[left, 13], [right, 103]]) T.part({ box: [0, 0, T.w, T.h], draw: area(l), z: 9, prof: P.round(4.6, 2.6), m: steel({ x, y: 31, rust: .30, age: .72 }) });
  for (const [l, s] of [[L, -1], [R, 1]]) T.part({ box: [0, 0, T.w, T.h], draw: g => { trace(g, l.map(([a, b], i) => i ? [a + s * 4.4, b - 2.6 + i * .09] : [a + s, b - 3.2])); g.lineWidth = 1.7; g.stroke(); }, z: 'on', follow: true, prof: P.round(1.5, .85), m: brass({ x: s * 33, age: .6 }) });
  collar(T, ...tp(39, 45, 30), 39); collar(T, ...tp(1028, 46, 30), 1028);
  /* the number of the points of fate, under the sign for what has no end */
  T.window(...tp(76, 40, 45, 25), { t: 3.4 * U, r: 1.6, h: 2.4, deep: 3.6, m: brass({ x: 5, y: 44 }) });
  const [X, Y] = tp(98.5, 23.4), a = 21 * TOP * U, loop = [...Array(61)].map((_, i) => { const t = i / 60 * 2 * Math.PI, k = 1 / (1 + Math.sin(t) ** 2); return [X + a * Math.cos(t) * k, Y + a * .9 * Math.sin(t) * Math.cos(t) * k]; });
  T.part({ box: pad(X - a, Y - a * .5, 2 * a, a), draw: g => { trace(g, loop, true); g.lineWidth = 2.1; g.stroke(); }, z: 'on', prof: P.round(1.9, 1.05), m: steel({ x: 61, age: .12, spots: 0 }) });
  /* one frame for four keys, so that no two rails stand side by side */
  const x = 135 * TOP, y = 9.6, w = 54.6, h = 55;
  T.window(...p(x, y, 4 * w + 9, h), { t: 4 * U, r: 2, h: 3.2, deep: 4.6, fill: bed(), m: brass({ x: x * 2, y }) });
  for (let i = 1; i < 4; i++) { const q = p(x + i * (w + 3) - 3, y - 1, 3, h + 2); T.part({ box: pad(...q), draw: g => g.fillRect(...q), z: 'on', prof: P.round(7, 1.3), m: brass({ x: i * 40, y: x }) }); }
  for (let i = 0; i < 3; i++) T.window(...tp(545.5 + 70 * i, 20.5, 51, 52), { t: 3.8 * U, r: 2, h: 2.8, deep: 6.2, fill: walnut({ gain: .26, y: 80 * i + 7 }), m: brass({ x: i * 50, y: 77 }) });
  for (const y of [13.5, 77.5]) { const q = tp(969, y, 7); T.part({ box: pad(q[0] - q[2], q[1] - q[2], 2 * q[2], 2 * q[2]), draw: disc(...q), at: q, z: 'on', prof: P.round(2, 1.6), m: steel({ x: 7, y, age: .3 }) }); }
  T.window(...tp(1076, 17, 250, 57), { t: 5 * U, r: 2, h: 3.6, deep: 6.5, m: brass({ x: 70, y: 5 }), fill: bed() });
  for (const [x, y] of [[13.5, 15], [13.5, 77.5], [463, 15], [429.8, 77.5], [884, 15], [938, 77.5], [1356.5, 15], [1356.5, 77.5]]) T.rivet(...tp(x, y), 4.3 * U, brass({ x: x * 3, y: y * 5, age: .5 }));
}

/* ---- the panel at the bottom: 1040 x 218 halves ---- */
function bottomPanel(T) {
  const steps = [536, 641, 746, 850, 951, 1048, 1146, 1248, 1354, 1458], widths = [94, 94, 94, 93, 91, 91, 91, 94, 94, 93];
  hands(T.w, T.h, [[923, 51, 52, 44, 1], [864, 102, 52, 44, 1], [922, 163, 54, 46, 1], [146.5, 52, 56, 46, 1], [42, 112, 46, 90, .7], [996, 112, 46, 90, .7], [520, 222, 560, 12, .8], [148, 150, 80, 34, .55]].map(([a, b, ...r]) => [a + T.dx, b + T.dy, ...r]));
  T.part({ box: [0, 0, 1040, 222], draw: rr(0, 3, 1040, 214, 6), z: 0, prof: P.round(9, 4), m: walnut({ gain: .72, y: 300 }) });
  /* two raised boards, cut out in a quarter of a circle around the gear; the brass let in runs along that edge at one distance */
  const board = e => g => { g.beginPath(); g.moveTo(6, 9); g.lineTo(208 - e, 9); g.arc(242 - e, 28, 34, Math.PI, Math.PI / 2, true); g.lineTo(250 - e, 62); g.lineTo(250 - e, 211); g.lineTo(6, 211); g.closePath(); };
  for (const f of [0, 1]) {
    const flip = d => g => { if (f) { g.translate(1040, 0); g.scale(-1, 1); } d(g); }, B = f ? [780, 0, 260, 222] : [0, 0, 260, 222], e = f * 4.5;
    T.part({ box: B, draw: flip(g => { board(e)(g); g.fill(); }), z: 9, prof: P.round(5, 3.2), m: walnut({ gain: 1.05, x: f * 700, y: f * 210 }) });
    T.part({ box: B, draw: flip(g => { board(e)(g); g.clip(); g.lineWidth = 16.4; g.stroke(); g.globalCompositeOperation = 'destination-out'; g.lineWidth = 12; g.stroke(); }), z: { cut: 0 }, prof: P.round(.9, 1), m: oldBrass({ x: f * 90 }) });
  }
  /* ten places for things */
  T.part({ box: [262, 2, 516, 56], draw: rr(263, 3, 514, 53, 4), z: 9, prof: P.round(3, 2), m: steel({ x: 50 }) });
  steps.forEach((s, i) => T.window(s / 2 + 4, 9.5, widths[i] / 2 - 8, 39, { t: 3.6, r: 2, h: 2.4, deep: 7, fill: walnut({ gain: .26, y: 80 * i }) }));
  /* the tube of the experience, then the dark screen */
  T.part({ box: [270, 56, 500, 18], draw: rr(272, 60, 496, 11, 5.5), z: 9, prof: P.flat(-3), m: lacquer([.006, .005, .004], { r: .6, s: .3 }) });
  T.part({ box: [262, 72, 516, 148], draw: rr(266, 74.5, 508, 140, 5), z: 9, prof: P.round(5.5, 3), m: steel() });
  T.window(279, 87, 482, 115, { t: 6, r: 3, h: 4, deep: 9, fill: blackGlass() });
  for (const [x, y] of [[271.5, 80], [768.5, 80], [271.5, 209], [768.5, 209]]) T.screw(x, y, 2.7, steel({ age: .2, spots: 0 }));
  for (const x of [242, 802.5]) {
    const B = [x - 26, 2, 52, 52];
    T.part({ box: B, draw: g => { g.translate(x, 28); for (let i = 0; i < 8; i++) { g.save(); g.rotate(i * Math.PI / 4 + .39); g.fillRect(17, -3.4, 7.2, 6.8); g.restore(); } ring(0, 0, 13, 21.5)(g); }, z: 12, prof: P.round(4.5, 2.6), m: steel({ x }) });
    T.part({ box: B, draw: disc(x, 28, 13.2), z: 11, prof: P.flat(0), m: dull() }); T.part({ box: B, draw: ring(x, 28, 9.6, 12), z: 11, prof: P.round(2, 1), m: oldBrass() });
    T.part({ box: B, draw: disc(x, 28, 7.6), z: 11, prof: P.dome(6.5, 7.6), m: steel({ age: .3, spots: .3 }) });
  }
  for (const [x, y] of BUTTONS) collar(T, x, y, 34.4, x * 2, WIDE);
  T.window(81.5, 94.7, 129.5, 31, { t: 5, r: 2.5, h: 3.4, deep: 5 });
  /* the gauges: clamps, cap and foot of brass around a dark bed; the liquid and the glass are pieces */
  for (const f of [0, 1]) {
    const cx = f ? 999.5 : 38.5, B = [cx - 34, 3.5, 68, 206], put = (w, y, h, m, z, prof) => T.part({ box: B, draw: rr(cx - w / 2, y - 2.5, w, h, 1.6), z, prof, m });
    T.part({ box: B, draw: rr(cx - 20, 35.5, 40, 134, 5), z: 14, prof: P.flat(-6), m: lacquer([.004, .004, .004], { r: .6, s: .3 }) });
    for (const s of [-1, 1]) T.part({ box: B, draw: rr(cx + s * 21.6 - 2.1, 37.5, 4.2, 130, 2), z: 14, prof: P.round(8, 2), m: brass({ x: cx + s * 9 }) });
    const step = (w, y, h, b, m) => put(w, y, h, m, 14, (d, x) => { const t = clamp((x - cx) / (w / 2), -1, 1); return b * Math.sqrt(Math.max(.02, 1 - t * t)) - Math.max(0, 1 - d / 1.1) * 1.6; });
    step(12, 8.5, 7, 9, steel({ age: .2, spots: 0 })); step(25, 14, 8, 14, brass()); step(36, 20.5, 8, 18, brass({ y: 9 })); step(52, 28, 9, 24, brass({ y: 44 })); step(47, 36, 6, 22, oldBrass());
    step(48, 166, 5, 22, oldBrass()); step(54, 170, 7, 24, brass({ y: 19 })); step(56, 176.5, 4, 25, steel({ age: .2, spots: .2 }));
    for (let i = -4; i <= 4; i++) { const c = Math.cos(i * .33); T.part({ box: B, draw: rr(cx + Math.sin(i * .33) * 25 - 1.3 * c, 27, 2.6 * c, 6, .8), z: 'on', follow: true, prof: P.round(1.3, .8), m: brass({ x: i * 9 }) }); }
    for (const [s, y] of f ? [[-1, 97.5], [1, 54.5], [1, 150.5]] : [[1, 54.5], [1, 97.5], [-1, 146.5]]) { T.part({ box: B, draw: rr(cx + s * 25 - 6, y - 4.5, 12, 9, 2), z: 15, prof: P.round(7, 2.6), m: brass({ y }) }); T.rivet(cx + s * 28.5, y, 3.1, brass({ age: .2 })); }
    T.window(cx - 30, 183.1, 60, 21.4, { t: 4.6, r: 2, h: 3.6, deep: 4.6, prof: P.round });
  }
  /* the fuses beside the screen */
  for (const f of [0, 1]) {
    const cx = f ? 806.4 : 237, s = f ? -1 : 1, B = [cx - 22, 78, 44, 128];
    for (const y of [90, 190]) { T.part({ box: B, draw: rr(cx + (f ? -19 : -3), y - 9, 22, 18, 2.5), z: 12, prof: P.round(4, 2), m: steel({ y }) }); T.rivet(cx + s * 10.5, y, 4.4, oldBrass()); }
    T.part({ box: B, draw: rr(cx + s * 9 - 1.6, 99, 3.2, 82, 1.4), z: 12, prof: P.round(5, 1.5), m: steel({ age: .2 }) });
    const seg = (w, y, h, m, b = 1) => T.part({ box: B, draw: rr(cx - s * 4 - w / 2, y, w, h, 1.4), z: 13, prof: (d, x) => { const t = clamp((x - cx + s * 4) / (w / 2), -1, 1); return w * .5 * b * Math.sqrt(Math.max(.02, 1 - t * t)) + 2 - Math.max(0, 1 - d / .9) * 1.3; }, m });
    seg(2.6, 82, 16, brass()); seg(7, 93, 7, brass()); seg(11, 99, 5, brass({ y: 3 })); seg(16, 104, 9, steel({ age: .3 })); seg(20, 113, 17, brass({ y: 8 })); seg(14, 130, 18, lacquer([.42, .38, .30], { r: .2 }));
    seg(20, 148, 17, brass({ y: 15 })); seg(16, 165, 9, steel({ age: .3 })); seg(11, 174, 5, brass()); seg(7, 179, 7, brass()); seg(2.6, 183, 15, brass());
    for (const y of [115.5, 126.5, 150.5, 161.5]) seg(20.8, y, 1.4, oldBrass(), 1.08);
  }
}
const BUTTONS = [[146.5, 49.4], [923.5, 48.8], [864.8, 100.3], [923.2, 161.2]];

/* ---- what lies on them ---- */
const keyFace = (name, lit) => [51, 51, {}, (T, art) => { const q = p(0, 0, 51, 51); T.part({ box: pad(...q), draw: rr(...q, 3), z: 'on', prof: P.round(3.8, 3), m: enamel() }); sign(T, art, name, ...p(25.5, 25.5), (name === 'globe' ? 42 : name === 'map' ? 50 : name === 'bag' ? 51 : 52) * U, lit && ember()); }, { edge: 3, on: -4.6 }];
/* a round face; r is the radius of the collar around it */
const roundFace = (r, draw, o = ROUND) => { const d = Math.ceil(r * o.face / U * 2 / 3) * 3; return [d, d, {}, (T, art) => draw(T, art, ...p(d / 2, d / 2)), { edge: 3, on: -4 }]; };
const signFace = (name, size) => roundFace(34.4, (T, art, x, y) => { face(T, x, y, 34.4, enamel(), .2, WIDE); sign(T, art, name, x - .7, y, size, picture({ gain: .8 })); }, WIDE);
/* The red of a plate glows in its middle and dies away to the sides and below. The even red of the windows (hot)
 * is for pieces that get longer; a plate never gets wider. */
const glow = (x, y, w, h) => { const wood = walnut({ gain: 2, x: x * 3, y: y * 2 }); return (M, ux, uy, cav) => {
  wood(M, ux, uy, cav); const g = (M.d[0] + M.d[1] + M.d[2]) * 5.4, v = (uy - y) / h, k = (.42 + .66 * g) * mix(1.2, .55, v) * (1 - .6 * ss(.5, 1.02, Math.abs((ux - x) / w * 2 - 1)));
  M.d = [.082 * k, .011 * k * mix(1.4, .7, v), .005 * k]; M.r = .75; M.s *= .6; M.emit = .014 * k; M.e = [1, .13, .02];
}; };
const partyPlate = on => [112.8, 153, { top: 72, bottom: 12, left: 12, right: 12 }, T => {
  const q = p(0, 0, 112.8, 153), i = p(4.6, 4.6, 103.6, 143.8);
  T.part({ box: pad(...q), draw: rr(...q, 4), z: 0, prof: P.round(5, 3), m: walnut({ gain: .8, x: 10, y: 20 }) });
  T.window(...i, { t: 4.6 * U, r: 2.4, h: 3.4, deep: 2.6, m: brass({ x: on * 90, y: 5, age: .6 }), fill: on ? glow(...i) : walnut({ gain: .70, x: 340, y: 700 }) });
  T.window(...p(30.9, 8.7, 51, 51), { t: 2.2 * U, r: 1.2, h: 1.8, deep: 2.2, m: brass({ x: 60 + on * 30, y: 9, age: .65 }) });
}];

/* name: width and height of the drawing, what keeps its shape, how it is made. `on` is the height of the ground it lies on */
const PANELS = {
  top: [1116, 75, {}, topPanel, { edge: 18, seed: 211 }],
  key_gear: keyFace('gear'), key_book: keyFace('book'), key_map: keyFace('map'), key_globe: keyFace('globe'), key_bag: keyFace('bag'),
  lit_gear: keyFace('gear', 1), lit_book: keyFace('book', 1), lit_map: keyFace('map', 1), lit_globe: keyFace('globe', 1), lit_bag: keyFace('bag', 1),
  face_blank: roundFace(30 * TOP * U, (T, art, x, y) => face(T, x, y, 30 * TOP * U, lacquer([.022, .0165, .0075], { r: .2 }), .24)),
  /* combat: a shield of red enamel with the old slash */
  face_fight: roundFace(34.4, (T, art, x, y) => {
    const shield = s => g => { g.translate(x, y); g.scale(s, s); g.beginPath(); g.moveTo(-14, -15); g.quadraticCurveTo(0, -11, 14, -15); g.bezierCurveTo(15.5, 2, 10, 12, 0, 17); g.bezierCurveTo(-10, 12, -15.5, 2, -14, -15); g.fill(); }, B = pad(x - 27, y - 27, 54, 54);
    face(T, x, y, 34.4, enamel(), .2, WIDE); T.part({ box: B, draw: shield(1.36), z: 'on', prof: P.round(2, 1.1), m: brass() }); T.part({ box: B, draw: shield(1.18), z: 'on', prof: P.dome(1.6, 9), m: lacquer([.30, .012, .010], { r: .12 }) });
    T.part({ box: B, draw: g => { shield(1.18)(g); g.globalCompositeOperation = 'destination-in'; g.lineWidth = 5.2; g.beginPath(); g.moveTo(-15, 15); g.lineTo(15, -15); g.stroke(); }, z: 'on', prof: P.round(1.2, 1), m: lacquer([.010, .008, .007], { r: .2 }) });
  }, WIDE),
  face_skills: signFace('key', 58.5), face_spells: signFace('turn', 59), face_schematics: signFace('cog', 55.5),
  /* a button that has nothing to do in a fight gets a blind cover */
  face_cover: roundFace(34.4, (T, art, x, y) => { face(T, x, y, 34.4, steel({ x: 3, y: 9, age: .8, rust: .3 }), .1, WIDE); for (let i = 0; i < 4; i++) T.screw(x + Math.cos(i * Math.PI / 2 + .6) * 22, y + Math.sin(i * Math.PI / 2 + .6) * 22, 2.6, oldBrass(), i * 1.3 + .4); }, WIDE),
  /* a window in the brass of the purse, for the ammunition, and the frame of the two keys of a fight */
  purse: [156, 45, { left: 12, top: 12, right: 12, bottom: 12 }, T => T.window(5, 5, 156 * U - 10, 45 * U - 10, { t: 5, r: 2.5, h: 3.4, deep: 5 }), { on: 0 }],
  frame_keys: [117, 63, {}, T => {
    T.window(...p(4.5, 4.5, 108, 54), { t: 4 * U, r: 2, h: 3.2, deep: 4.6, fill: bed(), m: brass({ x: 50, y: 9 }) }); const q = p(57, 3.5, 3, 56);
    T.part({ box: pad(...q), draw: g => g.fillRect(...q), z: 'on', prof: P.round(7, 1.3), m: brass({ x: 70 }) });
  }, { on: 0 }],
  plate: partyPlate(0), plate_on: partyPlate(1),
  /* two grooves for health and fatigue */
  gauges: [96, 21, {}, T => { for (const [y, h] of [[1.2, 8], [12, 7]]) { const q = p(.4, y, 95.2, h); T.part({ box: pad(...q), draw: rr(...q, q[3] / 2), z: { cut: 1.8 }, prof: P.flat(0), m: lacquer([.006, .005, .004], { r: .6, s: .3 }) }); } }, { on: 0, edge: 0 }],
  key: [60, 42, { left: 12, top: 12, right: 12, bottom: 12 }, T => smallKey(T, 0, 0, 60, 42)],
  key_on: [60, 42, { left: 12, top: 12, right: 12, bottom: 12 }, T => smallKey(T, 0, 0, 60, 42, hot(...p(3.8, 3.8, 52.4, 34.4)))],
  tiny: [24, 24, {}, T => tinyKey(T)], tiny_on: [24, 24, {}, T => tinyKey(T, hot(...p(2.8, 2.8, 18.4, 18.4)))],
  sign_left: [24, 24, {}, T => mark(T, 24, 24, g => { trace(g, [p(4.5, 12), p(19.5, 2), p(19.5, 22)], true); g.fill(); }), { edge: 3 }],
  sign_right: [24, 24, {}, T => mark(T, 24, 24, g => { trace(g, [p(19.5, 12), p(4.5, 2), p(4.5, 22)], true); g.fill(); }), { edge: 3 }],
  sign_together: [18, 18, {}, T => mark(T, 18, 18, g => { stick(g, 2.5, 5.8, 15.5, 5.8, 3); stick(g, 2.5, 12.2, 15.5, 12.2, 3); }), { edge: 3 }],
  sign_apart: [18, 18, {}, T => mark(T, 18, 18, g => stick(g, 4.4, 15.6, 13.6, 2.4, 3.2)), { edge: 3 }],
  sign_plus: [18, 18, {}, T => mark(T, 18, 18, g => { stick(g, 1.8, 9, 16.2, 9, 4.6); stick(g, 9, 1.8, 9, 16.2, 4.6); }, [1.25, .92, .42]), { edge: 3 }],
};

function stage(w, h, more, seed) {
  const e = more.edge ?? 6; K = 2 * FINE / U; OX = OY = -e; HM = null; const T = new Kit((w + 2 * e) * U, (h + 2 * e) * U, K); wearMap(T.w, T.h, more.seed || seed);
  T.part({ box: [0, 0, T.w, T.h], draw: rr(-2, -2, T.w + 4, T.h + 4, 0), z: more.on === undefined ? 0 : 9 + more.on, prof: P.flat(0), m: bare }); return T;
}
/* parts whose own places begin at 0, 0 though the picture has an edge */
function moved(T, dx, dy) {
  T.dx = dx; T.dy = dy;
  T.part = o => Kit.prototype.part.call(T, { ...o, box: [o.box[0] + dx, o.box[1] + dy, o.box[2], o.box[3]], at: o.at && [o.at[0] + dx, o.at[1] + dy, o.at[2]], prof: o.prof && ((d, x, y) => o.prof(d, x - dx, y - dy)), draw: g => { g.translate(dx, dy); o.draw(g); } });
  return T;
}
function panel(name, art) {
  if (name === 'bottom') {
    const e = 30, w = 1960, h = 411, s = 2 / HALF; K = 2 * s; HM = null; const T = new Kit((w + 2 * e) / s, (h + 2 * e) / s, K); wearMap(T.w, T.h, 3);
    T.part({ box: [0, 0, T.w, T.h], draw: rr(-2, -2, T.w + 4, T.h + 4, 0), z: 0, prof: P.flat(0), m: bare }); bottomPanel(moved(T, e / s, e / s)); return { name, picture: T.render(s), edge: e, w, h, ends: [0, 0, 0, 0] };
  }
  const [w, h, ends, draw, more = {}] = PANELS[name], e = Math.round((more.edge ?? 6) * FINE), T = stage(w, h, more, 11 + name.length * 7 + name.charCodeAt(0));
  if (name === 'purse') moved(T, 6 * U, 6 * U); draw(T, art);
  return { name, picture: T.render(FINE / U), edge: e, w: Math.round(w * FINE), h: Math.round(h * FINE), ends: ['left', 'top', 'right', 'bottom'].map(k => Math.round((ends[k] || 0) * FINE)) };
}

/* ---- glass, liquid and sand: painted, not modelled ---- */
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.round(w); c.height = Math.round(h); return c; };
const shades = (g, a, list) => { const s = g.createLinearGradient(...a); for (const [at, c] of list) s.addColorStop(at, c); return s; };
const FLASK = [34, 116], LIQUIDS = { health: ['#640b0f', '#b51b1f', '#d63226'], fatigue: ['#0e2b62', '#1f5bb8', '#3480da'] };
/* the liquid of a full flask: the engine shows as much of it as there is, so what is left has to be as bright as the rest */
function liquid([dark, mid, hot]) {
  const c = canvas(FLASK[0] * 2, FLASK[1] * 2), g = c.getContext('2d'), { width: w, height: h } = c;
  g.fillStyle = shades(g, [0, 0, w, 0], [[0, dark], [.16, mid], [.42, mid], [.67, hot], [.84, mid], [1, dark]]); g.fillRect(0, 0, w, h);
  g.fillStyle = shades(g, [0, 0, 0, h], [[0, 'rgba(0,0,0,.10)'], [.4, 'rgba(0,0,0,0)']]); g.fillRect(0, 0, w, h); return c;
}
/* its surface, seen a little from above */
function surface([, mid, hot]) {
  const c = canvas(FLASK[0] * 2, 10), g = c.getContext('2d'), w = c.width; g.beginPath(); g.ellipse(w / 2, 5, w / 2 - .5, 4.4, 0, 0, 7);
  g.fillStyle = shades(g, [0, 0, w, 0], [[0, mid], [.62, hot], [1, mid]]); g.fill(); g.strokeStyle = 'rgba(255,225,205,.42)'; g.lineWidth = 1; g.beginPath(); g.ellipse(w / 2, 4.6, w / 2 - 1.4, 4, 0, .15, Math.PI - .15); g.stroke(); return c;
}
/* one bubble in it: a soft dot no larger than it is drawn, so that it glides without a flicker */
function bubble() {
  const c = canvas(4, 4), g = c.getContext('2d'), s = g.createRadialGradient(2, 2, 0, 2, 2, 2);
  s.addColorStop(0, 'rgba(255,235,220,.55)'); s.addColorStop(.5, 'rgba(255,235,220,.45)'); s.addColorStop(1, 'rgba(255,235,220,0)'); g.fillStyle = s; g.fillRect(0, 0, 4, 4); return c;
}
/* what the wall of the flask adds: the lamp, dust, and the shade of the brass around it */
function glass() {
  const [w, h] = FLASK.map(v => v * 2), c = canvas(w, h), g = c.getContext('2d'), im = g.createImageData(w, h), n = 3; K = 4; wearMap(260, 260, 3);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let A = 0, R = 0;
    for (let j = 0; j < n; j++) for (let k = 0; k < n; k++) {
      const u = (x + (k + .5) / n) / w * 2 - 1, v = (y + (j + .5) / n) / h, wob = (fbm(v * 3 + 1, 2, 3) - .5) * .05, W = worn(200 + (u + 1) * 20, 20 + v * 134);
      const win = ss(.075, .045, Math.abs(u + .52 + wob)) * ss(.085, .125, v) * ss(.95, .88, v) * (1 - .92 * ss(.012, .004, Math.abs(v - .36))) * .25 * (.55 + .9 * fbm(u * 2 + 9, v * 14, 4));
      const line = ss(.028, .008, Math.abs(u + .30 + wob * .6)) * ss(.10, .15, v) * ss(.80, .60, v) * .07, back = ss(.10, .02, Math.abs(u - .70 + wob)) * ss(.08, .2, v) * ss(.97, .75, v) * .10, rim = ss(.90, .985, Math.abs(u)) * .17;
      const dust = (ss(.20, 0, v) * .10 + ss(.86, 1, v) * .04 + .055 * ss(.50, .74, fbm(u * 1.7 + 3, v * 5 + 4, 4))) * (.6 + .8 * fbm(u * 9, v * 40, 3)) + W.s * .16, light = win + line + back + dust + rim * (u < 0 ? 1 : .7);
      const dark = clamp(ss(.60, 1, Math.abs(u)) * .62 + ss(.10, 0, v) * .30 + ss(.96, 1, v) * .12 + ss(-.70, -1, u) * .4, 0, .94); R += light; A += light + (1 - light) * dark;
    }
    const a = A / n / n, col = R / n / n / Math.max(a, 1e-4), i = (y * w + x) * 4; im.data.set([255 * col, 246 * col, 222 * col, 255 * a], i);
  }
  g.putImageData(im, 0, 0); return c;
}
/* the thread of experience, and the ten parts of its tube with the light on the glass */
const TUBE = [464, 8];
function thread() {
  const c = canvas(TUBE[0] * 2, TUBE[1] * 2), g = c.getContext('2d'); g.fillStyle = shades(g, [0, 0, 0, c.height], [[0, '#5d0d0b'], [.35, '#a02a1c'], [1, '#4c0708']]); g.beginPath(); g.roundRect(0, 0, c.width, c.height, 7); g.fill(); return c;
}
function rings() {
  const c = canvas(TUBE[0] * 2, 26), g = c.getContext('2d'), w = c.width;
  g.save(); g.beginPath(); g.roundRect(0, 5, w, 16, 7); g.clip(); g.fillStyle = shades(g, [0, 5, 0, 21], [[0, 'rgba(255,240,215,.10)'], [.26, 'rgba(255,240,215,.13)'], [.42, 'rgba(255,240,215,.04)'], [1, 'rgba(0,0,0,.45)']]); g.fillRect(0, 5, w, 16); g.restore();
  for (let i = 1; i < 10; i++) { const x = Math.round(w / 10 * i), t = i === 5 ? 3 : 2; g.fillStyle = 'rgba(8,5,3,.8)'; g.fillRect(x - t - 1, 1, 2 * t + 2, 24); g.fillStyle = shades(g, [0, 0, 0, 26], [[0, '#a98544'], [.35, '#7a5626'], [1, '#2c1c0c']]); g.fillRect(x - t, 1, 2 * t, 24); }
  return c;
}
/* bars of the small gauges */
function bar([dark, mid, hot]) {
  const c = canvas(154, 14), g = c.getContext('2d'); g.fillStyle = shades(g, [0, 0, 0, 14], [[0, mid], [.34, hot], [.7, mid], [1, dark]]); g.beginPath(); g.roundRect(0, 0, 154, 14, 6); g.fill();
  g.fillStyle = 'rgba(255,240,215,.22)'; g.beginPath(); g.roundRect(4, 2.4, 146, 2.4, 1.2); g.fill(); return c;
}
/* the sand glass: caps and pillars from the bench, glass and sand painted. Every picture is four minutes later */
const HOURGLASS = 15;
function sand(n) {
  const s = .91, w = 39, h = 57, T = stage(w, h, { edge: 6, on: 0 }, 5), e = Math.round(6 * FINE), u = v => v * s * U, X = (T.w - u(40)) / 2, Y = (T.h - u(62)) / 2; moved(T, X, Y);
  const cap = (y, h, w, m, b = 1) => T.part({ box: pad(u(20 - w / 2), u(y), u(w), u(h)), draw: rr(u(20 - w / 2), u(y), u(w), u(h), 1), z: 12, prof: (d, x) => { const t = clamp((x - u(20)) / u(w / 2), -1, 1); return 6 * b * Math.sqrt(Math.max(.03, 1 - t * t)) - Math.max(0, 1 - d / .9) * 1.4; }, m });
  for (const x of [6.2, 33.8]) T.part({ box: pad(u(x - 1.3), u(8), u(2.6), u(46)), draw: rr(u(x - 1.3), u(8), u(2.6), u(46), .8), z: 12, prof: P.round(3, 1.3), m: copper({ x: x * 3, age: .8 }) });
  cap(3, 4.6, 35, copper({ x: 3 })); cap(7.4, 2.6, 29, brass({ x: 3 }), .9); cap(54.4, 4.6, 35, copper({ x: 9 })); cap(52, 2.6, 29, brass({ x: 8 }), .9);
  const c = T.render(FINE / U), g = c.getContext('2d'), v = (n + .5) / HOURGLASS, b = 18.8, r = 10; g.translate(c.width / 2, c.height / 2); g.scale(FINE, FINE);
  const bulb = () => { g.beginPath(); g.moveTo(-r * .72, -b); g.bezierCurveTo(-r * 1.25, -b * .55, -r * .9, -b * .28, -1.3, 0); g.bezierCurveTo(-r * .9, b * .28, -r * 1.25, b * .55, -r * .72, b); g.lineTo(r * .72, b); g.bezierCurveTo(r * 1.25, b * .55, r * .9, b * .28, 1.3, 0); g.bezierCurveTo(r * .9, -b * .28, r * 1.25, -b * .55, r * .72, -b); g.closePath(); };
  g.save(); bulb(); g.clip(); g.fillStyle = shades(g, [-r, 0, r, 0], [[0, 'rgba(150,160,150,.34)'], [.25, 'rgba(40,46,44,.42)'], [.8, 'rgba(16,18,18,.55)'], [1, 'rgba(120,126,118,.30)']]); g.fillRect(-r * 1.3, -b, r * 2.6, 2 * b);
  g.fillStyle = shades(g, [-r, 0, r, 0], [[0, '#d9a95c'], [.45, '#b98540'], [1, '#6b4319']]); const up = -b + 3 + v * (b - 5), down = b - 2 - v * (b - 6);
  g.beginPath(); g.moveTo(-r * 1.3, up - .8); g.quadraticCurveTo(0, up + 2.4, r * 1.3, up - .8); g.lineTo(r * 1.3, 0); g.lineTo(-r * 1.3, 0); g.fill();
  g.beginPath(); g.moveTo(-r * 1.3, b); g.lineTo(-r * 1.3, down + 5.5); g.quadraticCurveTo(-3, down + 3, 0, down); g.quadraticCurveTo(3, down + 3, r * 1.3, down + 5.5); g.lineTo(r * 1.3, b); g.fill();
  g.fillStyle = '#d7a558'; g.fillRect(-.45, -1, .9, down + 1); g.restore();
  bulb(); g.strokeStyle = 'rgba(214,206,180,.42)'; g.lineWidth = .9; g.stroke(); g.strokeStyle = 'rgba(255,244,220,.40)'; g.lineWidth = 1.1; g.beginPath();
  g.moveTo(-r * .72, -b + 5); g.quadraticCurveTo(-r * .92, -b * .5, -r * .62, -b * .32); g.moveTo(-r * .68, b * .42); g.quadraticCurveTo(-r * .9, b * .6, -r * .7, b * .82); g.stroke();
  return { name: 'sand_' + n, picture: c, edge: e, w: c.width - 2 * e, h: c.height - 2 * e, ends: [0, 0, 0, 0] };
}
/* three piles of coins for the purse, no smaller than the sign of the game. One unit is 1.57 pixels at 1920 x 1080 */
function coins() {
  const c = canvas(72, 42), g = c.getContext('2d'); g.scale(2.61, 2.61); g.translate(-86.5, -100.5);
  const side = (x, y, w, h, over) => { g.beginPath(); g.ellipse(x, y, w, h, 0, 0, Math.PI); g.lineTo(x - w, y - over); g.ellipse(x, y - over, w, h, 0, Math.PI, 2 * Math.PI, true); g.lineTo(x + w, y); g.fill(); };
  for (const [dx, n] of [[0, 3], [8.2, 5], [16.2, 2]]) for (let i = 0; i < n; i++) {
    const x = 92 + dx + [0, .35, -.3, .2, -.15][i], y = 113 - i * 2.05; g.fillStyle = '#120b05'; g.beginPath(); g.ellipse(x, y + .35, 4.1, 1.6, 0, 0, 7); g.fill();
    g.fillStyle = shades(g, [x - 4, 0, x + 4, 0], [[0, '#8d6c35'], [.35, '#b18a48'], [1, '#3b270f']]); side(x, y, 3.8, 1.35, 1.3);
    g.fillStyle = shades(g, [x - 4, y - 3, x + 4, y], [[0, '#c7a35f'], [1, '#7a5a2b']]); g.beginPath(); g.ellipse(x, y - 1.3, 3.6, 1.2, 0, 0, 7); g.fill();
  }
  return c;
}
const flat = (name, picture) => ({ name, picture, edge: 0, w: picture.width, h: picture.height, ends: [0, 0, 0, 0] });
const PAINTED = {
  liquid_health: () => liquid(LIQUIDS.health), liquid_fatigue: () => liquid(LIQUIDS.fatigue), surface_health: () => surface(LIQUIDS.health), surface_fatigue: () => surface(LIQUIDS.fatigue), glass, thread, rings,
  bar_health: () => bar(['#3d0a08', '#8f1f16', '#d0463a']), bar_fatigue: () => bar(['#0c1a3d', '#274a94', '#5f87d8']), bar_poison: () => bar(['#12300d', '#346f27', '#6cb858']),
  coins, bubble, sky: skyDay, sky_pane: skyPane, ...Object.fromEntries(MOONS.map((_, n) => ['moon_' + n, () => moonShade(n)])),
};

/* ---- the sheet ---- */
async function makePanels(names, pictures) {
  const art = cutSigns(await load(pictures.wheel)), made = {}, places = {};
  for (const n of names) { const { picture, ...place } = PAINTED[n] ? flat(n, PAINTED[n]()) : n.startsWith('sand_') ? sand(+n.slice(5)) : panel(n, art); made[n] = picture; places[n] = place; }
  return { ...made, places: JSON.stringify(places) };
}
async function panelSheet(order, places, pictures) {
  const { picture: c, names, table } = await lay(order, places, pictures, 'PANEL');
  return { 'world-panels.png': c, 'modern_world_pieces.inc': `/* Written by tools/world-panels/export.py: where every piece lies on world-panels.png. */
enum {
    WORLD_PIECES_WIDTH = ${c.width},
    WORLD_PIECES_HEIGHT = ${c.height},
};
enum {
${names.join('\n')}
    PANEL_COUNT
};
static const GamePiece world_pieces[PANEL_COUNT] = {
${table.join('\n')}
};
` };
}
