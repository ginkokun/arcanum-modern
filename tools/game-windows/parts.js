/* The pieces every window of the game is put together from. All places are pixels of the accepted
 * drawing at 1920x1080 (1.2 of them make one unit of the interface); U turns them into the units
 * of the bench. Every piece lies on a bare board, so its picture carries its own shade. */
const U = 1344.8 / 1520, UP = 1.25, EDGE = 12;     // pictures have a quarter more pixels than the drawing: edges in fours
let OX = 0, OY = 0, K = 0;
const p = (x, y, ...r) => [(x - OX) * U, (y - OY) * U, ...r.map(v => v * U)];

/* ---- materials and shapes only these windows use ---- */
/* lining: dark worn wool, a little lighter where things were pushed to and fro */
function felt(col = [.0165, .0130, .0098], o = {}) {
  return (M, ux, uy, cav) => {
    const w = worn(ux, uy), nap = vn(ux * 1.5, uy * 1.7), f = vn(ux * 4.6, uy * 4.9), big = fbm(ux * .011 + (o.x || 0), uy * .013, 5), rub = ss(.5, .78, big) * .16 + w.s * .5, l = (.80 + .34 * big) * (.72 + .56 * f) * (1 + rub) * (1 - .55 * ss(.1, 1.4, cav));
    M.d = col.map((c, k) => c * l + w.s * [.012, .010, .008][k]); M.f = [.02, .02, .02]; M.r = .98; M.s = .12;
    M.bx += (nap - .5) * .42 + (f - .5) * .35; M.by += (vn(ux * 1.5 + 9, uy * 1.7) - .5) * .42 + (vn(ux * 4.6, uy * 4.9 + 5) - .5) * .35;
  };
}
/* dull red and blue cloth of the two counters, darker towards the frame */
function cloth(blue, c, rad) {
  const f = felt(blue ? [.0042, .0052, .029] : [.029, .0032, .0030], { x: blue ? 50 : 0 });
  return (M, ux, uy, cav) => { f(M, ux, uy, cav); if (c) { const k = 1.15 - .85 * ss(.25, 1.15, Math.hypot(ux - c[0], uy - c[1]) / rad); for (let i = 0; i < 3; i++) M.d[i] *= k; } };
}
/* the lines of the cells: tailor's chalk, a little rubbed off where hands go */
const chalk = a => (M, ux, uy, cav) => {
  const n = .62 + .5 * fbm(ux * .021 + 7, uy * .023, 4) + .34 * (vn(ux * 1.3, uy * 1.3) - .5), k = a * n * (1 - .5 * ss(.2, 1.4, cav));
  M.d = [.071 * k, .066 * k, .057 * k]; M.f = [.02, .02, .02]; M.r = .98; M.s = .05; M.bx += (vn(ux * 1.5, uy * 1.7) - .5) * .3; M.by += (vn(ux * 1.5 + 9, uy * 1.7) - .5) * .3;
};
function curve(pts, n = 14) {
  const o = [], m = pts.length;
  for (let i = 0; i < m - 1; i++) {
    const a = pts[Math.max(0, i - 1)], b = pts[i], c = pts[i + 1], d = pts[Math.min(m - 1, i + 2)];
    for (let k = 0; k < n; k++) { const t = k / n, q = (u, v, w, z) => .5 * (2 * v + (w - u) * t + (2 * u - 5 * v + 4 * w - z) * t * t + (3 * v - u - 3 * w + z) * t * t * t); o.push([q(a[0], b[0], c[0], d[0]), q(a[1], b[1], c[1], d[1])]); }
  }
  o.push(pts[m - 1]); return o;
}
const trace = (g, l, close) => { g.beginPath(); l.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); if (close) g.closePath(); };
const cord = (l, w, close) => g => { trace(g, l, close); g.lineWidth = 2 * w; g.stroke(); }, area = l => g => { trace(g, l, true); g.fill(); };

/* ---- the pieces ---- */
/* a sunk window: its outer edge is the place it is given, so that everything stands on one line */
const well = (T, x, y, w, h, o) => { const e = o.t / U; T.window(...p(x + e, y + e, w - 2 * e, h - 2 * e), o); };
const seam = (T, x, y, w) => T.part({ box: pad(...p(x, y - 1, w, 2)), draw: rr(...p(x, y - .7, w, 1.4), .3), z: { cut: 0 }, follow: true, prof: () => -1, m: oldBrass({ age: 1.2, x: y }) });
/* the long button: a dark plate in a brass collar; the chosen one glows red */
function button(T, x, y, w, h, face) {
  const q = p(x, y, w, h), [a, b, c, d] = q;
  T.part({ box: pad(...q), draw: rr(...q, 6), z: 'on', prof: P.round(4.4, 3), m: brass({ x: a * 2 }) });
  T.part({ box: pad(...q), draw: rr(a + 5, b + 5, c - 10, d - 10, 3.4), z: { cut: 4 }, prof: P.flat(0), m: lacquer([.004, .003, .002], { r: .7, s: .2 }) });
  T.part({ box: pad(...q), draw: rr(a + 6.2, b + 6.2, c - 12.4, d - 12.4, 3), z: 'on', prof: P.round(3.4, 2.6), m: face || walnut({ gain: .62, x: a * 3, y: b * 2 }) });
}
function arrow(T, x, y, w, h, dir) {
  const q = p(x, y, w, h), [a, b, c, d] = q; T.window(a + 4, b + 4, c - 8, d - 8, { t: 4, r: 2, h: 2.2, deep: 2.4, fill: walnut({ gain: .55, x: a * 3, y: 500 + b }) });
  const cx = a + c / 2, cy = b + d / 2, r = c * .23;
  T.part({ box: pad(...q), draw: g => { g.beginPath(); g.moveTo(cx, cy + dir * r * .95); g.lineTo(cx - r, cy - dir * r * .75); g.lineTo(cx + r, cy - dir * r * .75); g.closePath(); g.fill(); }, z: 'on', prof: P.bevel(2.2, 2), m: brass({ x: a }) });
}
/* a steel plate with a printed sign under an oval of brass; the sign is painted on inventory-actions.png */
function action(T, x, y, w, h, art, cx) {
  const [a, b, c, d] = p(x, y, w, h), X = a + c / 2, Y = b + d / 2, B = pad(a, b, c, d), oval = (u, v) => g => { g.beginPath(); g.ellipse(X, Y, u, v, 0, 0, 7); g.fill(); };
  T.part({ box: B, draw: rr(a, b, c, d, 3), z: 'on', prof: P.round(3.6, 2.6), m: steel({ x: cx, y: b }) });
  for (const [u, v] of [[7, 7], [c - 7, 7], [7, d - 7], [c - 7, d - 7]]) T.rivet(a + u, b + v, 2.9, steel({ age: .3, spots: 0 }));
  T.part({ box: B, draw: oval(c / 2 - 2.2, d / 2 - 2), z: 'on', prof: P.rail(5, 4.6), m: brass({ x: cx, y: b }) });
  T.part({ box: B, draw: g => { g.beginPath(); g.ellipse(X, Y, c / 2 - 8.4, d / 2 - 8, 0, 0, 7); g.clip(); const s = 2 * (c / 2 - 2) / 505; g.drawImage(art, cx - 240, 353 - 138, 480, 276, X - 240 * s, Y - 138 * s, 480 * s, 276 * s); }, z: { cut: 4.2 }, prof: P.flat(0), m: picture({ gain: 1.0 }) });
}
/* scattered things on the left, the same things in order on the right */
function sorting(T, X, Y, W, H) {
  button(T, X, Y, W, H); const [x, y, w, h] = p(X, Y, W, H), bone = (c, a) => lacquer(c, { raw: 1, chip: .25, r: .85, s: .25, x: a });
  const die = (a, b, s, m) => T.part({ box: pad(x + a * U, y + b * U, s * U, s * U), draw: rr(x + a * U, y + b * U, s * U, s * U, .7), z: 'on', prof: P.bevel(1.2, .8), m });
  for (const [a, b] of [[12, 14], [26, 9.5], [45, 12], [37, 25], [14, 36], [31, 38]]) die(a, b, 6.4, bone([.40, .315, .195], a));
  T.part({ box: pad(x, y, w, h), draw: g => { g.beginPath(); g.moveTo(x + 60 * U, y + h / 2 - 9.5 * U); g.lineTo(x + 74 * U, y + h / 2); g.lineTo(x + 60 * U, y + h / 2 + 9.5 * U); g.closePath(); g.fill(); }, z: 'on', prof: P.bevel(2, 1.8), m: metal([.72, .47, .19], { rough: .5, age: .5, green: .3, y: x }) });
  for (let i = 0; i < 9; i++) die(87.5 + (i % 3) * 11.3, H / 2 - 15.1 + (i / 3 | 0) * 11.3, 7.6, bone([.86, .70, .46], i * 31));
}
function lens(T, X, Y, R) {
  const [x, y, r] = p(X, Y, R), B = pad(x - r, y - r, 2 * r, 2 * r);
  T.part({ box: B, draw: disc(x, y, r), at: [x, y, r], z: 'on', prof: P.round(8, 6), m: brass({ x: 77 }) }); T.part({ box: B, draw: ring(x, y, r * .895, r * .935), z: { cut: 0 }, prof: () => -1.4, m: oldBrass() });
  for (let i = 0; i < 72; i++) { const a = i * Math.PI / 36; T.part({ box: [x + Math.cos(a) * r * .985 - 6, y + Math.sin(a) * r * .985 - 6, 12, 12], draw: g => { g.translate(x, y); g.rotate(a); g.fillRect(r * .955, -.8, r * .06, 1.6); }, z: { cut: 0 }, follow: true, prof: () => -1.5, m: oldBrass({ age: 1 }) }); }
  T.part({ box: B, draw: disc(x, y, r * .86), at: [x, y, r * .86], z: { cut: 8 }, prof: P.flat(0), m: blackGlass() });
}
/* the plate with the name: the old frame with its curls. Outlines were traced from the painted character sheet */
const CURL = (() => {
  const at = q => q.map(([x, y]) => [((x / 1.744 + 240) / 2.2175 - 111) * 1.644, ((y / 1.744) / 2.2175 - 7) * 1.644]);
  return {
    top: at([[230, 30], [150, 30], [121, 34], [112, 60], [96, 108], [62, 146], [45, 176], [46, 215], [46, 290]]), loop: at([[46, 128], [46, 60], [47, 32], [78, 29], [99, 42], [98, 78], [80, 112], [48, 128], [20, 143], [10, 163], [14, 184], [24, 190]]),
    foot: at([[46, 290], [50, 309], [66, 300], [80, 276], [100, 279], [99, 300], [74, 322], [46, 346], [41, 362], [54, 371], [90, 372], [230, 372]]), height: (372 - 30) / 1.744 / 2.2175 * 1.644, screws: at([[46, 32], [43, 366]]),
  };
})();
function oldFrame(T, x, y, w, h) {
  const L = (q, right, foot) => q.map(([a, b]) => [right ? x + w - a : x + a, foot ? y + h - (CURL.height - b) : y + b]), B = [x - 15, y - 7, w + 30, h + 14], R = 2.88;
  T.part({ box: B, draw: g => { const l = [...L(CURL.top, 0, 0), ...L(CURL.foot, 0, 1)], r = [...L(CURL.top, 1, 0), ...L(CURL.foot, 1, 1)].reverse(); trace(g, [...l, ...r], true); g.fill(); }, z: { cut: 3.4 }, prof: P.flat(0), m: blackGlass() });
  for (const f of [0, 1]) T.part({ box: B, draw: vine(L(CURL.loop, f, 0), t => R * (t < .3 ? .95 : mix(1.02, .62, ss(.3, 1, t)))), z: 7, prof: P.round(4.2, R * .95), m: brass({ x: f * 50, y }) });
  T.part({ box: B, draw: g => {
    for (const f of [0, 1]) { vine(L(CURL.top, f, 0), () => R)(g); vine(L(CURL.foot, f, 1), () => R)(g); }
    const a = L(CURL.top, 0, 0), b = L(CURL.top, 1, 0), c = L(CURL.foot, 0, 1), d = L(CURL.foot, 1, 1); g.lineWidth = 2 * R;
    g.beginPath(); g.moveTo(...a[0]); g.lineTo(...b[0]); g.moveTo(...c.at(-1)); g.lineTo(...d.at(-1)); g.moveTo(...a.at(-1)); g.lineTo(...c[0]); g.moveTo(...b.at(-1)); g.lineTo(...d[0]); g.stroke();
  }, z: 8, prof: P.round(4.6, R * .95), m: brass({ x: x * .3, y: y * .7 }) });
  for (const f of [0, 1]) CURL.screws.forEach((q, i) => T.rivet(...L([q], f, i)[0], 2.4, brass({ age: .1 })));
}
/* the fitted case for what is worn: the outline of the old rack, the counters of attack and defence in its corners */
function doll(T) {
  const RW = 2.88, R = ([a, b], f) => p(58.7 + (f ? 1254 - a : a) * .4945, 273.1 + b * .4945), B = pad(...p(58, 268, 622, 634), 4);
  const A = [[240, 22], [110, 22], [88, 28], [84, 58], [70, 92], [44, 124], [33, 148], [33, 182], [39, 189], [48, 180], [53, 166], [64, 166], [66, 181], [47, 199], [33, 217], [33, 262], [33, 300], [33, 420], [33, 560]], loop = [[38, 108], [38, 50], [44, 27], [64, 24], [77, 40], [73, 74], [50, 104], [20, 122], [10, 140], [16, 152], [24, 146]];
  const CX = 33, CY = 1250, R2 = 322, R1 = 356, e = 24, PI = Math.PI, arc = (x, y, q, a, b, n = 26) => [...Array(n + 1)].map((_, i) => { const t = a + (b - a) * i / n; return [x + q * Math.cos(t), y + q * Math.sin(t)]; }), dA = Math.sqrt((R1 + e) ** 2 - e * e), dQ = Math.sqrt((R2 - e) ** 2 - e * e);
  const low = [...arc(CX + e, CY - dA, e, PI, Math.atan2(dA, -e)), ...arc(CX, CY, R1, Math.atan2(-dA, e), Math.atan2(-e, dA), 80), ...arc(CX + dA, CY - e, e, Math.atan2(e, -dA), PI / 2)];
  const Q = [...arc(CX + e, CY - dQ, e, PI, 2 * PI + Math.atan2(-dQ, e)), ...arc(CX, CY, R2, Math.atan2(-dQ, e), Math.atan2(-e, dQ), 80), ...arc(CX + dQ, CY - e, e, Math.atan2(-e, dQ), PI / 2), ...arc(CX + e, CY - e, e, PI / 2, PI)];
  const L = f => [...curve(A, 12), ...low].map(q => R(q, f)), l = L(0), r = L(1), inside = [...l, ...[...r].reverse()];
  T.part({ box: B, draw: area(inside), z: { cut: 4.4 }, prof: P.flat(0), m: felt(undefined, { x: 31 }) });
  T.part({ box: B, draw: g => { area(inside)(g); g.globalCompositeOperation = 'source-in'; g.beginPath(); for (let i = 0; i < 10; i++) g.rect(...p(142.4 + i * 56.3 - .6, 280, 1.2, 620)); for (let j = 0; j < 10; j++) g.rect(...p(60, 347.5 + j * 56.72 - .6, 620, 1.2)); g.fill(); }, z: { cut: 0 }, follow: true, prof: () => 0, m: chalk(.55) });
  for (const f of [0, 1]) {
    T.part({ box: B, draw: vine(loop.map(q => R(q, f)), t => RW * (t < .3 ? .95 : mix(1.02, .62, ss(.3, 1, t)))), z: 7, prof: P.round(4.2, RW * .95), m: brass({ x: f * 50, y: 200 }) });
    const q = Q.map(v => R(v, f)); T.part({ box: B, draw: area(q), z: { cut: 3.4 }, prof: P.flat(0), m: cloth(f, R([f ? 1254 - 150 : 150, 1130], 0), 190 * U) }); T.part({ box: B, draw: cord(q, RW, true), z: 7, prof: P.round(4.4, RW * .95), m: brass({ x: f * 70, y: 400 }) });
  }
  T.part({ box: B, draw: cord(inside, RW, true), z: 8, prof: P.round(4.6, RW * .95), m: brass({ x: 20, y: 140 }) });
}

/* ---- the list. A piece is [width, height, how much of its ends keeps its shape, drawing, more]. The
 * ends are left, top, right, bottom, counted from the piece itself; around it lies EDGE of shade. ---- */
const MAIN = { t: 4.2, r: 2.5, h: 3.2 }, THIN = { t: 3.6, r: 2.5, h: 2.6 }, all = (n, m = n) => [n, m, n, m];
const PIECES = {
  tray: [602, 717, all(14), T => well(T, 0, 0, 602, 717, { ...MAIN, deep: 6, fill: felt(undefined, { x: 77 }) })],
  doll: [622, 634, [0, 0, 0, 0], T => { OX += 58; OY += 268; doll(T); }],
  steel: [437, 500, all(22), T => {
    const q = p(0, 0, 437, 500); T.part({ box: pad(...q), draw: rr(...q, 6), z: 'on', prof: P.round(6, 3.4), m: steel({ x: 5, y: 9 }) });
    for (const [i, j] of [[8, 8], [429, 8], [8, 492], [429, 492]]) T.screw(...p(i, j, 5.6), steel({ age: .2, spots: 0 }));
  }],
  card: [440, 400, all(16), T => T.window(...p(0, 0, 440, 400), { t: 5, r: 2, h: 3.2, deep: 5 })],
  well: [420, 106, all(14), T => well(T, 0, 0, 420, 106, { ...MAIN, deep: 4.6 })],
  counter: [96, 293, all(12), T => well(T, 0, 0, 96, 293, { ...THIN, deep: 4.4, m: oldBrass({ age: .55 }) })],
  name: [433, 147, [100, 70, 100, 70], T => oldFrame(T, ...p(0, 0, 433, 147)), { edge: 20 }],
  face: [99, 99, all(12), T => T.window(...p(0, 0, 99, 99), { t: 3.4, r: 1.5, h: 2.2, deep: 0, m: brass({ age: .5 }), fill: blackGlass() })],
  lens: [147, 147, [0, 0, 0, 0], T => lens(T, 73.5, 73.5, 73.5)],
  strip: [572, 44, all(9), T => well(T, 0, 0, 572, 44, { ...THIN, deep: 2.6, m: oldBrass({ age: .55 }), fill: walnut({ gain: .55 }) })],
  strip_on: [140, 36, all(8, 6), T => { const q = p(0, 0, 140, 36); T.part({ box: q, draw: rr(...q, 0), z: { cut: 2.6 }, prof: P.flat(0), m: hot(...q) }); }, { edge: 0 }],
  strip_cut: [2, 34, [0, 4, 0, 4], T => T.part({ box: pad(...p(-1, 0, 4, 34)), draw: rr(...p(0, 0, 2, 34), .4), z: 'on', prof: P.round(1.5, .9), m: oldBrass() }), { edge: 4 }],
  seam: [520, 2, [8, 0, 8, 0], T => seam(T, 0, 1, 520), { edge: 4 }],
  button: [460, 56, all(12), T => button(T, 0, 0, 460, 56)],
  button_on: [460, 56, all(12), T => button(T, 0, 0, 460, 56, hot(...p(0, 0, 460, 56)))],
  up: [47, 53, [0, 0, 0, 0], T => arrow(T, 0, 0, 47, 53, -1)],
  down: [47, 53, [0, 0, 0, 0], T => arrow(T, 0, 0, 47, 53, 1)],
  groove: [12, 400, all(5, 8), T => well(T, 0, 0, 12, 400, { t: 1.8, r: 4, h: 1.2, deep: 3, m: oldBrass({ age: .7 }), fill: lacquer([.006, .005, .004], { r: .8, s: .2 }) })],
  thumb: [20, 60, [0, 0, 0, 0], T => {
    T.part({ box: pad(...p(-1, -1, 22, 62)), draw: rr(...p(0, 0, 20, 60), 3), z: 'on', prof: P.round(6, 4.5), m: brass({ x: 14 }) });
    for (const d of [-6, 0, 6]) T.part({ box: pad(...p(0, 29 + d, 20, 3)), draw: rr(...p(3, 29 + d, 14, 1.6), .5), z: { cut: 0 }, follow: true, prof: () => -1.2, m: oldBrass({ age: 1 }) });
  }],
  slot: [61, 54, all(10), T => T.window(...p(4, 4, 53, 46), { t: 4, r: 2, h: 2.6, deep: 6.5, fill: walnut({ gain: .26 }) })],
  sort: [132, 55, [0, 0, 0, 0], T => sorting(T, 0, 0, 132, 55)],
  drop: [132, 80, [0, 0, 0, 0], (T, art) => action(T, 0, 0, 132, 80, art, 353)],
  use: [132, 80, [0, 0, 0, 0], (T, art) => action(T, 0, 0, 132, 80, art, 1087)],
  gamble: [132, 80, [0, 0, 0, 0], (T, art) => action(T, 0, 0, 132, 80, art, 1820)],
  art: [96, 113, all(7), T => T.window(...p(3, 3, 90, 107), { t: 2.4, r: 1, h: 1.6, deep: 2.6, fill: cloth(0) })],
  red: [45, 45, [0, 0, 0, 0], T => { const q = p(0, 0, 45, 45); T.part({ box: q, draw: rr(...q, 0), z: 'on', prof: P.flat(0), m: cloth(0) }); }, { edge: 0 }],
  blue: [45, 45, [0, 0, 0, 0], T => { const q = p(0, 0, 45, 45); T.part({ box: q, draw: rr(...q, 0), z: 'on', prof: P.flat(0), m: cloth(1) }); }, { edge: 0 }],
  plate: [220, 60, all(10), T => plate(T, 0)],
  plate_on: [220, 60, all(10), T => plate(T, 1)],
  small_face: [47, 47, all(6), T => T.window(...p(2, 2, 43, 43), { t: 2, r: 1, h: 1.4, deep: 1.6 })],
  pin: [8, 24, [0, 4, 0, 4], T => T.part({ box: pad(...p(0, 0, 8, 24)), draw: rr(...p(0, 0, 8, 24), 2), z: 2, prof: (d, x) => 4 * Math.sqrt(Math.max(0, 1 - ((x + OX * U - 4 * U) / (4 * U)) ** 2)), m: brass({ age: .6 }) }), { edge: 4 }],
  small_board: [330, 260, all(26), T => T.casing(...p(0, 0, 330, 260), { seed: 51, gain: .92, corner: 20, edge: 8 })],
  small_on: [246, 40, all(14, 5), T => { const q = p(0, 0, 246, 40); T.part({ box: pad(...q), draw: rr(...q, 2), z: { cut: 1.6 }, prof: P.flat(0), m: hot(...q) }); }, { edge: 4 }],
  /* what does not suit: the red sign of what is not allowed, and a weight: too heavy for this arm */
  mark_no: [36, 36, [0, 0, 0, 0], T => badge(T)],
  mark_low: [36, 36, [0, 0, 0, 0], T => weight(T)],
  /* the merchant is short of gold for it: a coin */
  mark_gold: [36, 36, [0, 0, 0, 0], T => coin(T)],
};
/* the plates of those who carry things; brass pins hold them to the case */
function plate(T, on) {
  const q = p(0, 0, 220, 60), i = [q[0] + 5, q[1] + 5, q[2] - 10, q[3] - 10];
  T.part({ box: pad(...q), draw: rr(...q, 5), z: 'on', prof: P.round(5, 3.4), m: brass({ x: 33 }) });
  T.part({ box: pad(...q), draw: rr(...i, 3), z: { cut: 3 }, prof: P.flat(0), m: on ? hot(...i) : walnut({ gain: .55, x: 200 }) });
}

/* The marks are about 20 units wide in a window, so every part of them is thick. Each fills
 * its square, and a dark edge keeps it apart from light things and from brass ones. */
const around = () => pad(...p(-4, -4, 44, 44)), ink = () => lacquer([.004, .003, .002], { r: .8, s: .15, chip: 0 });
const round = r => g => { g.beginPath(); g.arc(...p(18, 18), r * U, 0, 7); g.fill(); };
function badge(T) {
  const [x, y] = p(18, 18), red = () => lacquer([.29, .013, .008], { raw: 1, chip: .4, r: .7, s: .3 });
  T.part({ box: around(), draw: round(19.6), z: 'on', prof: P.flat(0), m: ink() });
  T.part({ box: around(), draw: round(18), z: 'on', prof: P.round(2, 1.6), m: brass({ age: .3, x: 12 }) });
  T.part({ box: around(), draw: round(16), z: { cut: 1.2 }, prof: P.flat(0), m: red() });
  T.part({ box: around(), draw: g => { g.save(); round(9.8)(g); g.globalCompositeOperation = 'destination-out'; g.translate(x, y); g.rotate(Math.PI / 4); g.fillRect(-20 * U, -3.3 * U, 40 * U, 6.6 * U); g.restore(); }, z: { cut: 2.6 }, prof: P.flat(0), m: ink() });
}
function weight(T) {
  const shape = more => g => {
    g.lineWidth = (3 + 2 * more) * U; g.lineJoin = 'round'; trace(g, [p(8.6, 16), p(27.4, 16), p(34, 34), p(2, 34)], true); g.fill(); g.stroke();
    g.beginPath(); g.lineWidth = (5.4 + 2 * more) * U; g.arc(...p(18, 9.2), 6.4 * U, 0, 7); g.stroke();
  };
  T.part({ box: around(), draw: shape(1.7), z: 'on', prof: P.flat(0), m: ink() });
  T.part({ box: around(), draw: shape(0), z: 'on', prof: P.round(4, 3), m: metal([.66, .43, .17], { rough: .6, age: .12, x: 4, green: .15 }) });
}
function coin(T) {
  T.part({ box: around(), draw: round(19.6), z: 'on', prof: P.flat(0), m: ink() });
  T.part({ box: around(), draw: g => { round(18)(g); g.globalCompositeOperation = 'destination-out'; for (let i = 0; i < 20; i++) { g.save(); g.translate(...p(18, 18)); g.rotate(i * Math.PI / 10); g.fillRect(16.4 * U, -.95 * U, 3 * U, 1.9 * U); g.restore(); } }, z: 'on', prof: P.round(2.4, 2), m: metal([.74, .48, .17], { rough: .5, age: .15, x: 14 }) });
  T.part({ box: around(), draw: round(13.2), z: { cut: 1.4 }, prof: P.flat(0), m: metal([.60, .38, .13], { rough: .6, age: .3, x: 44 }) });
  T.part({ box: around(), draw: g => { g.beginPath(); g.roundRect(...p(14.6, 6.6, 6.8, 14), 2.4); g.fill(); g.beginPath(); g.arc(...p(18, 26), 3.5 * U, 0, 7); g.fill(); }, z: { cut: 1.6 }, prof: P.flat(0), m: lacquer([.29, .011, .007], { raw: 1, chip: 0, r: .7, s: .3 }) });
}

/* one piece on its bare board */
function piece(name, art) {
  const [w, h, , draw, more = {}] = PIECES[name], e = more.edge ?? EDGE, W = Math.ceil((w + 2 * e) * UP), H = Math.ceil((h + 2 * e) * UP);
  K = 2 * UP / U; OX = OY = -e; HM = null; const T = new Kit(W / UP * U, H / UP * U, K); wearMap(T.w, T.h, 11 + name.length * 7 + name.charCodeAt(0));
  T.part({ box: [0, 0, T.w, T.h], draw: rr(-2, -2, T.w + 4, T.h + 4, 0), z: 5.8, prof: P.flat(0), m: bare });
  draw(T, art); return { name, picture: T.render(UP / U), edge: Math.round(e * UP), w: Math.round(w * UP), h: Math.round(h * UP), ends: PIECES[name][2].map(v => Math.round(v * UP)) };
}
/* the soft shade of a whole window on the world behind it */
function halo() {
  const n = 120, c = document.createElement('canvas'); c.width = c.height = n; const g = c.getContext('2d'); g.shadowBlur = 40; g.shadowColor = '#000'; g.shadowOffsetX = 400; g.fillRect(-400 + 34, 34, n - 68, n - 68);
  return { name: 'halo', picture: c, edge: 0, w: n, h: n, ends: [56, 56, 56, 56] };
}
/* the case itself: dark walnut, a brass rail let into it, steel corners. Hands have worn its sides and its lower edge */
function board() {
  const w = 1856, h = 996; K = 2 / U; OX = OY = 0; const T = new Kit(w * U, h * U, K); wearMap(T.w, T.h, 12);
  hands(T.w, T.h, [[...p(8, 486), 36, 260, 1], [...p(1848, 486), 36, 260, 1], [...p(928, 992), 700, 34, .9], [...p(1668, 946), 150, 46, 1], [...p(1308, 446), 70, 60, .9], [...p(1308, 741), 80, 110, 1], [...p(948, 106), 330, 40, .55], [...p(924, 946), 420, 40, .6]]);
  T.casing(...p(0, 0, w, h), { seed: 71, gain: 1.02 }); return T.render(1 / U);
}

/* The pieces are made in several pages at once (export.py deals them out) and meet on one sheet,
 * the tall ones first, each as high up as it fits. */
const load = url => new Promise((done, fail) => { const i = new Image(); i.onload = () => done(i); i.onerror = () => fail(Error('A picture did not load')); i.src = url; });
async function make(names, pictures) {
  const art = await load(pictures.actions), made = {}, places = {};
  for (const n of names) { const { picture, ...place } = n === 'board' ? { picture: board() } : n === 'halo' ? halo() : n === 'chest' ? chest() : CASTINGS[n] ? casting(n) : piece(n, art); made[n] = picture; places[n] = place; }
  return { ...made, places: JSON.stringify(places) };
}
/* Where every picture lies on its sheet, and the lines of the table that says so. */
async function lay(order, places, pictures, prefix, wide = 2048) {
  const list = await Promise.all(order.map(async n => ({ ...places[n], picture: await load(pictures[n]) }))), W = wide, floor = new Int32Array(W).fill(1);
  for (const s of [...list].sort((a, b) => b.picture.height - a.picture.height)) {
    const w = s.picture.width + 1; s.y = Infinity;
    for (let x = 1; x + w <= W; x++) { let y = 1; for (let i = x; i < x + w && y < s.y; i++) y = Math.max(y, floor[i]); if (y < s.y) { s.x = x; s.y = y; } }
    floor.fill(s.y + s.picture.height + 1, s.x, s.x + w);
  }
  const c = document.createElement('canvas'); c.width = W; c.height = Math.ceil(Math.max(...floor) / 4) * 4; const g = c.getContext('2d'); for (const s of list) g.drawImage(s.picture, s.x, s.y);
  return { picture: c, names: list.map(s => `    ${prefix}_${s.name.toUpperCase()},`), table: list.map(s => `    [${prefix}_${s.name.toUpperCase()}] = { ${s.x + s.edge}, ${s.y + s.edge}, ${s.w}, ${s.h}, ${s.edge}, { ${s.ends.join(', ')} } },`) };
}
async function sheet(order, places, pictures, wide) {
  const { picture: c, names, table } = await lay(order, places, pictures, 'PIECE', wide);
  return { 'game-pieces.png': c, 'modern_game_pieces.inc': `/* Written by tools/game-windows/export.py: where every piece lies on game-pieces.png. */
enum {
    GAME_PIECES_WIDTH = ${c.width},
    GAME_PIECES_HEIGHT = ${c.height},
};
enum {
${names.join('\n')}
    PIECE_COUNT
};
typedef struct GamePiece {
    short x, y, w, h, edge; /* the edge of shade lies around it */
    short ends[4]; /* left, top, right, bottom: these keep their shape */
} GamePiece;
static const GamePiece game_pieces[PIECE_COUNT] = {
${table.join('\n')}
};
` };
}
