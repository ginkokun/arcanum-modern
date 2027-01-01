/* The pieces of the character sheet. bench.js and parts.js of tools/game-windows have the materials and the
 * old frame; what is printed on the dials and on the round keys is cut out of our own character-sheet.png
 * and gamepad-wheel.png. Places are units of the old sheet, 800 x 400, as in modern_sheet_window.inc. */
const S = 1.644, Q = S / U;                                   // units of the bench, pixels of the drawing in one unit of the sheet
const s = (x, y, ...r) => p(x * Q, y * Q, ...r.map(v => v * Q));
const size = (w, h, more = 0) => [w * Q + more / U, h * Q + more / U];
const around_ = (x, y, r) => pad(x - r, y - r, 2 * r, 2 * r);
let SHEET, WHEEL;                                             // the two old pictures

/* minus and plus: a dark domed face in a brass collar, its sign in red enamel */
function sign(T, x, y, r, plus) {
  T.button(x, y, r, { h: .2, rim: brass({ y: x }), face: lacquer([.030, .026, .010], { r: .2 }) }); const a = r * .42, b = r * .135;
  T.part({ box: around_(x, y, r), draw: g => { g.fillRect(x - a, y - b, 2 * a, 2 * b); if (plus) g.fillRect(x - b, y - a, 2 * b, 2 * a); }, z: 'on', prof: P.bevel(r * .10, r * .07), m: lacquer([.42, .018, .012], { r: .14 }) });
}
const key = (r, plus) => [...size(2 * r, 2 * r), all(0), T => sign(T, ...s(r, r, r), plus)];

function gear(cx, cy, r, n, a, o = {}) {
  return g => {
    g.beginPath(); const t = Math.PI / n, d = o.d || r * .17, m = o.spokes || 0;
    for (let i = 0; i < n; i++) { const b = a + i * 2 * t; for (const [k, top] of [[-.62, 0], [-.36, 1], [.36, 1], [.62, 0]]) g.lineTo(cx + Math.cos(b + k * t) * (top ? r : r - d), cy + Math.sin(b + k * t) * (top ? r : r - d)); }
    g.closePath();
    const r0 = r * .26, r1 = r * .66, w = .16 * r;
    for (let i = 0; i < m; i++) {
      const b = a + i * 2 * Math.PI / m, c = b + 2 * Math.PI / m, u = Math.asin(Math.min(1, w / 2 / r1)), v = Math.asin(Math.min(1, w / 2 / r0));
      g.moveTo(cx + Math.cos(b + u) * r1, cy + Math.sin(b + u) * r1); g.arc(cx, cy, r1, b + u, c - u); g.arc(cx, cy, r0, c - v, b + v, true); g.closePath();
    }
    g.fill('evenodd');
  };
}

/* The works behind the tube of a skill have a bench of their own, so that every turn of the wheels has true
 * light and shade. Four kinds: mirrored or not, a large first wheel or a smaller one. */
const copper = o => metal([.66, .33, .165], { rough: .32, age: .75, green: .8, ...o });
const MW = 214, MH = 57.5, WALL = 9, TURNS = 20;
function works(kind, turn, only) {
  const k = 2 * UP / U, B = [0, 0, MW * S + 2 * WALL, MH * S + 2 * WALL], at = (a, b) => [WALL + a * S, WALL + b * S];
  const T = only ? part_(only[0], only[1], k) : new Kit(B[2], B[3], k);
  const pipe = (x, y, w, h, r, m, z = 1, lie = w > h) => T.part({ box: pad(...at(x, y), w * S, h * S), draw: rr(...at(x, y), w * S, h * S, 1), z, prof: (d, ux, uy) => { const v = lie ? (uy - WALL - y * S) / (h * S) : (ux - WALL - x * S) / (w * S); return r * S * Math.sqrt(Math.max(0, 1 - (2 * v - 1) ** 2)); }, m });
  const wheel = (cx, cy, r, n, a, o) => {
    const [x, y] = at(cx, cy), R = r * S, box = around_(x, y, R); T.part({ box, draw: gear(x, y, R, n, a, o), z: o.z, prof: P.bevel(1.6, .8), m: o.m });
    T.part({ box, draw: ring(x, y, R * .69, R * .76), z: 'on', follow: true, prof: P.round(.6, .6), m: o.m }); T.part({ box, draw: disc(x, y, R * .18), at: [x, y, R * .18], z: o.z + 2.4, prof: P.dome(R * .12, R * .18), m: steel({ age: .2, spots: 0 }) });
  };
  T.part({ box: B, draw: rr(...B, 0), z: 15, prof: P.flat(0), m: steel() }); T.part({ box: B, draw: rr(WALL, WALL, MW * S, MH * S, 1), z: 0, prof: P.flat(0), m: lacquer([.008, .007, .006], { r: .6, s: .3 }) });
  const w = wheels(kind), small = kind >> 1, f = v => kind & 1 ? MW - v : v, a = turn * Math.PI / 2, way = kind & 1 ? -1 : 1;
  pipe(0, 4.2, MW, 4.2, 1.7, steel({ y: kind * 30, age: .4 })); pipe(0, 14.5, MW, 2.8, 1.2, oldBrass({ x: kind * 50 })); for (const q of [14, 48, 78, 170, 198]) pipe(f(q) - 2.6, 2.8, 5.2, 7, 2.4, dull({ age: .3 }));
  for (const q of [24, 33, 66, 184, 205]) pipe(f(q), 0, 2.4, 57, 1.3, q % 2 ? copper({ age: .9 }) : dull({ age: .4 }), .5);
  wheel(w.x1, w.y1, w.r1, w.n1, way * a, { z: 5.5, spokes: 4, d: 1.9, m: brass({ x: kind * 40, age: .85 }) });
  wheel(w.x2, w.y1 + .8, w.r2, w.n2, (way < 0 ? Math.PI : 0) - way * a * w.n1 / w.n2 + Math.PI / w.n2, { z: 5.5, d: 1.9, m: oldBrass({ y: kind * 9 }) });
  wheel(f(small ? 70 : 158), 7.6, 8.4, 14, .1, { z: 2.6, spokes: 3, d: 1.9, m: dull({ age: .4 }) });
  /* the tube in its brass holders, a hinge below it, two keys */
  pipe(43, 26.5, 130, 22, 10, lacquer([.004, .004, .004], { r: .4, s: .2 }), 4);
  for (const e of [0, 1]) { pipe(e ? 170.5 : 40.5, 24.5, 5.4, 26.5, 12.6, brass({ x: e * 30 }), 4, true); pipe(e ? 169 : 43.6, 23.4, 2.6, 28.6, 13.8, oldBrass(), 4, true); }
  T.part({ box: B, draw: rr(...at(42, 50), 132 * S, 5.6 * S, 1), z: 11, prof: P.round(2.6, 1.4), m: brass({ x: kind * 31, y: 5, age: .7 }) });
  for (let i = 1; i < 5; i++) T.part({ box: B, draw: rr(...at(42 + i * 26.4 - .25, 50), .5 * S, 5.6 * S, 0), z: { cut: 0 }, prof: () => -1.2, m: oldBrass({ age: 1 }) });
  for (let i = 0; i < 5; i++) T.screw(...at(55.2 + i * 26.4, 52.8), 1.25 * S, brass({ age: .5 }), i * 1.3 + kind);
  return T.render(k / 2);
}
/* A bench for one stretch of the works: everything on it lies where it lies on the whole. */
function part_(from, width, k) {
  const T = new Kit(width, MH * S * .62 + WALL, k), lay = T.part;
  T.part = o => {
    const [x, y, w, h] = o.box, left = Math.max(0, x - from); if (x - from + w <= 1 || left >= T.w - 1 || y >= T.h - 1) return T;
    return lay.call(T, { ...o, box: [left, y, Math.min(T.w, x - from + w) - left, h], at: o.at && [o.at[0] - from, o.at[1], o.at[2]], draw: g => { g.translate(-from, 0); o.draw(g); }, prof: (d, ux, uy) => o.prof(d, ux + from, uy), m: (M, ux, uy, ...more) => o.m(M, ux + from, uy, ...more) });
  };
  return T;
}
function wheels(kind) {
  const small = kind >> 1, n1 = small ? 20 : 16, n2 = 10, r1 = n1 * .55, r2 = n2 * .55, x1 = small ? 124 : 100, x2 = x1 + r1 + r2 - 1.5, f = v => kind & 1 ? MW - v : v;
  return { n1, n2, r1, r2, y1: 10.6, x1: f(x1), x2: f(x2) };
}
/* what moves, in pixels of the works: both wheels and the shade they throw */
function moving(kind) {
  const w = wheels(kind), k = S * UP / U, left = Math.min(w.x1 - w.r1, w.x2 - w.r2), right = Math.max(w.x1 + w.r1, w.x2 + w.r2);
  return [Math.floor((left - 2) * k), 0, Math.ceil(39 * k), Math.ceil(23 * k)];
}
/* one of the works in its brass frame */
function caseOf(kind) {
  const made = piece('frame'), g = made.picture.getContext('2d'), rim = (EDGE + 3.6 / U) * UP; wearMap(MW * S + 2 * WALL, MH * S + 2 * WALL, 31 + kind);
  const c = works(kind, 0), i = WALL * UP / U; g.drawImage(c, i, i, MW * S * UP / U, MH * S * UP / U, rim, rim, MW * S * UP / U, MH * S * UP / U); made.name = 'works' + kind; return made;
}
/* The wheels in all their turns, a row for each of the works. Two pixels around each belong to its neighbours. */
function turning_(kind) {
  const k = UP / U, [x, y, w, h] = moving(kind), c = document.createElement('canvas'), g = c.getContext('2d'), i = WALL * k, from = Math.max(0, Math.floor(i + x - 24)); c.width = (w + 4) * TURNS; c.height = h + 4; wearMap(MW * S + 2 * WALL, MH * S + 2 * WALL, 31 + kind);
  for (let t = 0; t < TURNS; t++) g.drawImage(works(kind, t / TURNS, [from / k, (w + 52) / k]), i + x - 2 - from, i + y - 2, w + 4, h + 4, t * (w + 4), 0, w + 4, h + 4);
  return { name: 'wheels' + kind, picture: c, edge: 0, w: c.width, h: c.height, ends: [0, 0, 0, 0] };
}

/* the key of a page: its sign is that of the controller's wheel, the page of skills has a red shield behind it */
const shield = (x, y, k) => g => { g.translate(x, y); g.scale(k, k); g.beginPath(); g.moveTo(-14, -15); g.quadraticCurveTo(0, -11, 14, -15); g.bezierCurveTo(15.5, 2, 10, 12, 0, 17); g.bezierCurveTo(-10, 12, -15.5, 2, -14, -15); g.fill(); };
const page_ = (cx, cy, red) => [...size(49.2, 49.2), all(0), T => {
  const [x, y, r] = s(24.6, 24.6, 24.6), B = around_(x, y, r), wide = red ? 1.22 : 1.20; T.button(x, y, r, { h: .20, face: lacquer([.020, .0135, .0075], { r: .16 }) });
  if (red) T.part({ box: B, draw: shield(x, y, r / 29), z: 'on', prof: P.round(1.4, 1.2), m: lacquer([.26, .012, .010], { r: .14 }) });
  T.part({ box: B, draw: g => { g.beginPath(); g.arc(x, y, r * .80, 0, 7); g.clip(); g.drawImage(WHEEL, cx - 72, cy - 72, 144, 144, x - r * wide / 2 - r * .02, y - r * wide / 2, r * wide, r * wide); }, z: 'on', prof: P.bevel(1.7, 1.1), m: picture({ gain: .8 }) });
}];
/* the glass stone of a group of skills */
const ink_ = () => lacquer([.010, .009, .009], { r: .25 });
const gem = (colour, draw) => [...size(31.2, 31.2), all(0), T => {
  const [x, y, r] = s(15.6, 15.6, 15.6), B = around_(x, y, r); T.part({ box: B, draw: disc(x, y, r), at: [x, y, r], z: 'on', prof: P.round(4.4, 3), m: brass({ x: colour[0] * 900 }) });
  T.part({ box: B, draw: disc(x, y, r * .83), at: [x, y, r * .83], z: { cut: 2 }, prof: P.dome(6.6, r * .83), m: lacquer(colour, { r: .09 }) }); draw(T, x, y, r, B);
}];
const RED = [.27, .008, .008];
/* the dial of life or of fatigue, between the seats of its two keys */
const vital = (blue, draw) => [...size(78, 56), all(0), T => {
  for (const e of [-1, 1]) { const [a, b, c] = s(39 + e * 26.5, 28, 12.4); T.part({ box: around_(a, b, c), draw: disc(a, b, c), z: 'on', prof: P.round(3, 3), m: brass({ x: e * 20 + blue * 9 }) }); }
  const [x, y, r] = s(37.75, 28, 28), B = around_(x, y, r); T.part({ box: B, draw: disc(x, y, r), at: [x, y, r], z: 9, prof: P.rail(6.5, 8.5), m: brass({ y: blue * 70 }) });
  T.part({ box: B, draw: disc(x, y, r * .70), at: [x, y, r * .70], z: { cut: 5 }, prof: P.flat(0), m: blackGlass() });
  T.part({ box: B, draw: draw(x, y), z: 'on', prof: P.dome(4.6, 9), m: lacquer(blue ? [.012, .035, .34] : [.36, .010, .010], { r: .12 }) });
}];

/* the old picture gives the shape of a printed sign: enlarged first and cut out after that, so that its edge is sharp */
function shape(img, sx, sy, sw, sh, w, h, test, blur) {
  const c = document.createElement('canvas'); c.width = Math.ceil(w * K); c.height = Math.ceil(h * K); const g = c.getContext('2d', { willReadFrequently: true }); g.imageSmoothingQuality = 'high'; g.filter = `blur(${blur * c.width / sw * .45}px)`; g.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
  const im = g.getImageData(0, 0, c.width, c.height), d = im.data; for (let i = 0; i < d.length; i += 4) { d[i + 3] = 255 * clamp(test(d[i], d[i + 1], d[i + 2]), 0, 1); d[i] = d[i + 1] = d[i + 2] = 255; } g.filter = 'none'; g.putImageData(im, 0, 0); return c;
}
function parchment(col = [.60, .50, .33], o = {}) {
  return (M, ux, uy) => {
    const f = vn(ux * 1.9, uy * 2.3) * .5 + vn(ux * 4.3, uy * .9) * .5, age = ss(.36, .86, fbm(ux * .011 + (o.x || 0), uy * .011, 6)) * .34;
    M.d = [col[0] * (1 - .42 * age) * (.93 + .12 * f), col[1] * (1 - .62 * age) * (.92 + .13 * f), col[2] * (1 - .86 * age) * (.90 + .15 * f)]; M.f = [.03, .03, .03]; M.r = .9; M.s = .25; M.bx += (f - .5) * .10; M.by += (vn(ux * 2.3, uy * 1.9) - .5) * .10;
  };
}
/* the printed sign of magick: a laurel wreath tied below, a spindle in the middle */
function wreath(W, H) {
  const c = document.createElement('canvas'); c.width = Math.ceil(W * K); c.height = Math.ceil(H * K); const g = c.getContext('2d'), R = 22; g.scale(c.width / 62, c.height / 68); g.translate(31, 33); g.lineCap = 'round';
  const leaf = (x, y, a, l, w) => { g.save(); g.translate(x, y); g.rotate(a); g.beginPath(); g.moveTo(0, 0); g.quadraticCurveTo(l * .45, -w, l, 0); g.quadraticCurveTo(l * .45, w, 0, 0); g.fill(); g.restore(); };
  for (const e of [-1, 1]) {
    g.lineWidth = 1.5; g.beginPath(); for (let i = 0; i <= 30; i++) { const a = Math.PI / 2 - e * (.16 + i / 30 * 2.62); g.lineTo(Math.cos(a) * R, Math.sin(a) * R); } g.stroke();
    for (let i = 0; i < 11; i++) { const a = Math.PI / 2 - e * (.30 + i * .232), x = Math.cos(a) * R, y = Math.sin(a) * R, t = a - e * Math.PI / 2, k = 1 - .028 * i; leaf(x, y, t + .52, 8.4 * k, 2.5 * k); leaf(x, y, t - .52, 8.4 * k, 2.5 * k); }
    const a = Math.PI / 2 - e * 2.80; leaf(Math.cos(a) * R, Math.sin(a) * R, a - e * Math.PI / 2, 7, 2.2);
    g.lineWidth = 2; g.beginPath(); g.moveTo(0, R + .5); g.quadraticCurveTo(e * 7, R - 5, e * 6.5, R + 1); g.quadraticCurveTo(e * 5, R + 4, 0, R + .5); g.stroke(); g.lineWidth = 1.7; g.beginPath(); g.moveTo(0, R + .5); g.quadraticCurveTo(e * 4, R + 4, e * 9, R + 6.5); g.stroke();
  }
  g.beginPath(); g.moveTo(0, -19); g.bezierCurveTo(2.2, -13, 1.4, -9, 5, -2); g.bezierCurveTo(6.4, 4, 2.6, 8, 1.8, 12); g.lineTo(3, 18); g.lineTo(-3, 18); g.lineTo(-1.8, 12); g.bezierCurveTo(-2.6, 8, -6.4, 4, -5, -2); g.bezierCurveTo(-1.4, -9, -2.2, -13, 0, -19); g.fill();
  g.lineWidth = 1.5; for (const [y, w] of [[-13, 5], [1, 10], [12, 5]]) { g.beginPath(); g.moveTo(-w, y + 1); g.quadraticCurveTo(0, y - 1.5, w, y + 1); g.stroke(); } return c;
}

/* good and evil: the old dial, without its needle */
function dial_(T) {
  const [x, y, r] = s(48.6, 48.6, 48.6), R = around_(x, y, r), w = 2 * r; T.part({ box: R, draw: disc(x, y, r), at: [x, y, r], z: 'on', prof: P.round(8, 5.5), m: brass({ x: 30, y: 80 }) }); T.part({ box: R, draw: disc(x, y, r * .885), at: [x, y, r * .885], z: { cut: 6 }, prof: P.flat(0), m: parchment([.40, .34, .235]) });
  const ink = shape(SHEET, 18, 292, 216, 216, w, w, (a, b, c) => ss(118, 84, (a + b + c) / 3) * ss(50, 34, a - c), 1);
  T.part({ box: R, draw: g => {
    for (let i = -20; i <= 20; i++) { const a = -Math.PI / 2 + i * .094, L = i % 5 === 0 ? .70 : .765; g.lineWidth = i % 5 === 0 ? 1.9 : 1.05; g.beginPath(); g.moveTo(x + Math.cos(a) * r * L, y + Math.sin(a) * r * L); g.lineTo(x + Math.cos(a) * r * .835, y + Math.sin(a) * r * .835); g.stroke(); }
    g.lineWidth = 1; g.beginPath(); g.arc(x, y, r * .835, -Math.PI / 2 - 1.88, -Math.PI / 2 + 1.88); g.stroke(); g.beginPath(); g.arc(x, y, r * .675, Math.PI * .95, Math.PI * 2.05); g.arc(x, y, r * .42, Math.PI * 2.05, Math.PI * .95, true); g.closePath(); g.clip(); g.drawImage(ink, x - r, y - r, w, w);
  }, z: { cut: 0 }, follow: true, prof: () => -.12, m: lacquer([.010, .008, .007], { r: .9, s: .1 }) });
  T.part({ box: R, draw: g => { g.beginPath(); g.arc(x, y, r * .9, Math.PI * .115, Math.PI * .885); g.quadraticCurveTo(x - r * .55, y + r * .18, x - r * .24, y + r * .02); g.arc(x, y - r * .03, r * .255, Math.PI * .93, Math.PI * 2.07); g.quadraticCurveTo(x + r * .55, y + r * .18, x + r * .86, y + r * .32); g.fill(); }, z: 9, prof: P.round(4, 2.4), m: brass({ x: 12, y: 9, age: .8 }) });
  const [a, b, c, d] = s(34.1, 69.1, 29, 13.5); T.window(a, b, c, d, { t: 3.4, r: 1.6, h: 1.6, deep: 3.6 });
}
/* magick above and tech below: a paper strip between two counters. Its corner is 743, 66 of the sheet */
function scale_(T) {
  const at = (x, y, ...r) => s(x - 743, y - 66, ...r);
  for (const y of [76, 375]) {
    for (const e of [-1, 1]) { T.part({ box: pad(...at(745, y - 6, 50, 12)), draw: rr(...at(770 + e * 18 - 4, y - 2, 8, 4), 2), z: 9, prof: P.round(4, 3), m: oldBrass() }); const c = at(770 + e * 22.5, y, 4.3); T.part({ box: pad(...at(740, y - 8, 60, 16)), draw: disc(...c), at: c, z: 9, prof: P.dome(6.5, 4.3 * S), m: brass({ age: .3 }) }); }
    const mid = at(0, y)[1], barrel = (half, high, least, flat) => (d, ux, uy) => { const t = (uy - mid) / (half * S); return high * Math.sqrt(Math.max(least, 1 - t * t * flat)); };
    T.part({ box: pad(...at(752, y - 9, 36, 18)), draw: rr(...at(754, y - 8.5, 32, 17), 1.5), z: 9, prof: barrel(8.5, 11, .02, .98), m: lacquer([.010, .009, .008], { r: .2, s: .8 }) });
    for (const e of [-1, 1]) T.part({ box: pad(...at(750, y - 10, 40, 20)), draw: rr(...at(770 + e * 15.6 - 1.6, y - 9.6, 3.2, 19.2), 1.4), z: 9, prof: barrel(9.8, 13.5, .05, .95), m: brass() });
  }
  const B = pad(...at(750, 88, 41, 276)), top = at(0, 91)[1], foot = at(0, 360.5)[1]; T.part({ box: B, draw: frameOf(...at(750.5, 88.5, 40, 274.5), 2.6 * S, 2), z: 'on', prof: P.rail(4, 2.2), m: brass({ y: 33 }) });
  T.part({ box: B, draw: rr(...at(753, 91, 35, 269.5), 1), z: { cut: 1 }, prof: (d, ux, uy) => 1.6 * ss(12, 0, Math.min(uy - top, foot - uy)), m: parchment([.41, .345, .235], { x: 9 }) });
  T.part({ box: B, draw: g => { g.lineWidth = .9; for (let i = -24; i <= 24; i++) { const y = 226 + i * 5.16, l = i % 6 ? (i % 3 ? 4.6 : 7) : 10.5; g.beginPath(); g.moveTo(...at(753.4, y)); g.lineTo(...at(753.4 + l, y)); g.stroke(); } }, z: { cut: 0 }, follow: true, prof: () => -.1, m: lacquer([.02, .014, .01], { r: .9, s: .1 }) });
  const w = 27 * S, h = 30 * S, magick = wreath(w, h), tech = shape(SHEET, 1680, 732, 62, 68, w, h, (a, b, c) => ss(58, 96, a - c), .8);
  T.part({ box: B, draw: g => g.drawImage(magick, ...at(757.6, 93.5), w, h), z: { cut: 0 }, follow: true, prof: () => -.1, m: lacquer([.018, .045, .24], { r: .8, s: .1, chip: 0 }) }); T.part({ box: B, draw: g => g.drawImage(tech, ...at(757.6, 329.5), w, h), z: { cut: 0 }, follow: true, prof: () => -.1, m: lacquer([.33, .095, .012], { r: .8, s: .15 }) });
}

const seat_ = (T, r, inner) => {
  const [x, y, R] = s(r, r, r), B = around_(x, y, R); T.part({ box: B, draw: disc(x, y, R), at: [x, y, R], z: 'on', prof: P.round(3, 2.4), m: brass({ x: r * 9 }) }); T.part({ box: B, draw: disc(x, y, inner * S), at: [x, y, inner * S], z: { cut: 2 }, prof: P.flat(0), m: blackGlass() });
};
const TUBE = [121.8, 21];                                    // the glass of a skill's tube

const HERO = {
  /* the glass over the living world; its ring is thinner than that of the inventory, the glass as large as before */
  lens: [...size(96, 96), all(0), T => {
    const [x, y, r] = s(48, 48, 48), B = around_(x, y, r); T.part({ box: B, draw: disc(x, y, r), at: [x, y, r], z: 'on', prof: P.round(8, 5.4), m: brass({ x: 77 }) }); T.part({ box: B, draw: ring(x, y, r * .910, r * .945), z: { cut: 0 }, prof: () => -1.4, m: oldBrass() });
    for (let i = 0; i < 72; i++) { const a = i * Math.PI / 36; T.part({ box: [x + Math.cos(a) * r * .985 - 6, y + Math.sin(a) * r * .985 - 6, 12, 12], draw: g => { g.translate(x, y); g.rotate(a); g.fillRect(r * .96, -.8, r * .055, 1.6); }, z: { cut: 0 }, follow: true, prof: () => -1.5, m: oldBrass({ age: 1 }) }); }
    T.part({ box: B, draw: disc(x, y, r * .888), at: [x, y, r * .888], z: { cut: 8 }, prof: P.flat(0), m: blackGlass() });
  }],
  names: [...size(371, 87.6), all(0), T => oldFrame(T, ...s(0, 0, 371, 87.6))],
  table: [...size(466, 113), all(0), T => { oldFrame(T, ...s(0, 0, 466, 113)); T.part({ box: pad(...s(289.5, 13, 3, 86)), draw: rr(...s(290.2, 15, 1.1, 82), 1), z: 'on', prof: P.round(1.1, .8), m: oldBrass() }); }],
  portrait: [...size(67, 67, 8.8), all(0), T => { const [x, y, w, h] = s(0, 0, 67, 67); T.window(x + 4.4, y + 4.4, w, h, { t: 4.4, r: 1.5, h: 2.6, deep: 0, m: brass({ age: .5 }), fill: blackGlass() }); }],
  /* the engraved plate of a number, and its window */
  plate: [...size(44, 29), all(0), T => {
    const q = s(0, 0, 44, 29); T.part({ box: pad(...q), draw: rr(...q, 4), z: 'on', prof: P.round(3.4, 1.9), m: oldBrass({ age: .5, x: 33 }) }); T.part({ box: pad(...q), draw: rr(...s(2.6, 2.6, 38.8, 23.8), 3), z: { cut: 2 }, prof: P.flat(0), m: lacquer([.010, .007, .005], { r: .35, s: .7 }) });
    for (const e of [0, 1]) T.rivet(...s(e ? 41.6 : 2.4, 14.5, 1.15), brass({ age: .2 }));
  }],
  oval: [...size(72, 34), all(0), T => { const B = pad(...s(0, 0, 72, 34)), oval = (a, b) => g => { g.beginPath(); g.ellipse(...s(36, 17), a * S, b * S, 0, 0, 7); g.fill(); }; T.part({ box: B, draw: oval(36, 17), z: 'on', prof: P.rail(5.2, 4.6), m: brass({ x: 21 }) }); T.part({ box: B, draw: oval(31.2, 12.4), z: { cut: 4 }, prof: P.flat(0), m: blackGlass() }); }],
  less: key(9.2, 0), more: key(9.2, 1), large_less: key(14.4, 0), large_more: key(14.4, 1),
  life: vital(0, (x, y) => g => { g.translate(x, y + 1); g.scale(S * .98, S * .98); g.beginPath(); g.moveTo(0, 15.5); g.bezierCurveTo(-6, 8, -16.5, 2, -15.5, -6); g.bezierCurveTo(-14.5, -13.5, -4, -14.5, 0, -6.5); g.bezierCurveTo(4, -14.5, 14.5, -13.5, 15.5, -6); g.bezierCurveTo(16.5, 2, 6, 8, 0, 15.5); g.fill(); }),
  fatigue: vital(1, (x, y) => g => { g.translate(x, y); g.scale(S, S); g.beginPath(); g.roundRect(-14.5, -5.4, 29, 10.8, 1); g.roundRect(-5.4, -14.5, 10.8, 29, 1); g.fill(); }),
  dial: [...size(97.2, 97.2), all(0), dial_],
  cap: [...[21 / U, 21 / U], all(0), T => { const c = [...p(0, 0).map(v => v + 10.5), 10.5]; T.part({ box: around_(...c), draw: disc(...c), at: c, z: 'on', prof: P.dome(5, c[2]), m: brass({ x: 21, age: .4 }) }); }],
  scale: [...size(54, 319), all(0), scale_],
  pointer: [22 / U, 12.8 / U, all(0), T => { const [x, y] = p(0, 0); T.part({ box: pad(x, y, 22, 12.8), draw: area([[x, y + 6.4], [x + 8, y], [x + 22, y], [x + 22, y + 12.8], [x + 8, y + 12.8]]), z: 'on', prof: P.bevel(3, 4), m: lacquer([.36, .010, .008], { r: .3, chip: .3 }) }); }],
  skills: page_(1306, 1757, true), tech: page_(1166, 1901), magick: page_(1455, 1757),
  schemes: [...size(34, 34), all(0), T => {
    const B = s(0, 0, 34, 34), w = 20 * S, h = w * 54 / 46; T.part({ box: pad(...B), draw: rr(...B, 3), z: 'on', prof: P.round(5, 3.4), m: steel({ x: 90, age: .3 }) }); T.part({ box: pad(...B), draw: rr(...s(4, 4, 26, 26), 1.5), z: { cut: 1.4 }, prof: P.flat(0), m: parchment([.62, .51, .34], { x: 70 }) });
    const m = shape(SHEET, 1684, 52, 46, 54, w, h, (a, b, c) => ss(46, 78, a - c) * ss(214, 176, a), .4); T.part({ box: pad(...B), draw: g => g.drawImage(m, ...s(7, 5.5), w, h), z: { cut: 0 }, follow: true, prof: () => -.1, m: lacquer([.16, .045, .012], { r: .8, s: .1 }) });
  }],
  panel: [...size(236.5, 326), all(0), T => { const B = s(0, 0, 236.5, 326); T.part({ box: pad(...B), draw: rr(...B, 6), z: 'on', prof: P.round(6, 3.4), m: steel({ x: 5, y: 9 }) }); for (const [x, y] of [[9, 9], [227.5, 9], [9, 317.5], [227.5, 317.5]]) T.screw(...s(x, y, 4.3), steel({ age: .2, spots: 0 })); }],
  combat: gem(RED, (T, x, y, r, B) => { T.part({ box: B, draw: shield(x, y, r / 29.5), z: 'on', prof: P.round(1.2, 1), m: ink_() }); T.part({ box: B, draw: g => { g.lineWidth = r * .15; g.beginPath(); g.moveTo(x - r * .50, y + r * .5); g.lineTo(x + r * .50, y - r * .5); g.stroke(); }, z: 'on', follow: true, prof: P.round(1, .8), m: lacquer([.42, .012, .010], { r: .12 }) }); }),
  thief: gem([.010, .165, .012], (T, x, y, r, B) => T.part({ box: B, draw: g => {
    g.translate(x, y); g.scale(r / 15.6, r / 15.6); g.beginPath(); g.moveTo(-11.4, -3.2); g.bezierCurveTo(-7, -6.6, -3, -5.6, 0, -3.6); g.bezierCurveTo(3, -5.6, 7, -6.6, 11.4, -3.2); g.bezierCurveTo(10.6, 3.4, 7.4, 6.4, 3.4, 4.4); g.bezierCurveTo(1.8, 3.4, 1.2, 1.4, 0, 1.4); g.bezierCurveTo(-1.2, 1.4, -1.8, 3.4, -3.4, 4.4); g.bezierCurveTo(-7.4, 6.4, -10.6, 3.4, -11.4, -3.2);
    for (const e of [-1, 1]) { g.moveTo(e * 5.2 + 2.6, -.4); g.ellipse(e * 5.2, -.4, 2.6, 1.5, 0, 0, 7, true); } g.fill('evenodd');
  }, z: 'on', prof: P.round(1.3, 1), m: ink_() })),
  social: gem([.022, .038, .085], (T, x, y, r, B) => {
    const k = r / 15.6, hat = (a, b, c, d) => g => { g.beginPath(); g.moveTo(x - a * k, y + b * k); g.quadraticCurveTo(x, y + c * k, x + a * k, y + b * k); g.lineTo(x + 5.8 * k, y + d * k); g.quadraticCurveTo(x, y + (d + 1.8) * k, x - 5.8 * k, y + d * k); g.fill(); };
    T.part({ box: B, draw: g => { g.beginPath(); g.ellipse(x, y + 5.4 * k, 10.6 * k, 3.1 * k, 0, 0, 7); g.fill(); }, z: 'on', prof: P.round(1, .9), m: ink_() }); T.part({ box: B, draw: hat(6.6, -8.6, -10, 5), z: 'on', prof: P.dome(2.4, 5 * k), m: ink_() }); T.part({ box: B, draw: hat(6, 1.6, 3.4, 4.2), z: 'on', follow: true, prof: P.round(.5, .5), m: steel({ age: .1, spots: 0, rough: .3 }) });
  }),
  craft: gem(RED, (T, x, y, r, B) => { T.part({ box: B, draw: gear(x, y, r * .66, 10, .16, { d: r * .15 }), z: 'on', prof: P.round(1.7, 1), m: brass({ age: .2 }) }); T.part({ box: B, draw: disc(x, y, r * .36), at: [x, y, r * .36], z: { cut: 1.4 }, prof: P.flat(0), m: ink_() }); T.part({ box: B, draw: disc(x, y, r * .15), at: [x, y, r * .15], z: 'on', prof: P.dome(1.8, r * .15), m: brass({ age: .1 }) }); }),
  /* the brass around the works of one skill */
  frame: [...size(MW, MH, 7.2), all(0), T => { const [x, y] = p(0, 0), w = MW * S, h = MH * S; T.part({ box: pad(x, y, w + 7.2, h + 7.2), draw: frameOf(x, y, w + 7.2, h + 7.2, 4, 2), z: 'on', prof: P.rail(3, 2.1), m: brass({ y: 50 }) }); T.part({ box: pad(x + 3.6, y + 3.6, w, h), draw: rr(x + 3.6, y + 3.6, w, h, 1), z: { cut: 16 }, prof: P.flat(0), m: lacquer([.006, .005, .005], { r: .7, s: .2 }) }); }],
  /* the seats of the game's own signs: of a discipline and of a college */
  seat: [...size(33, 33), all(0), T => seat_(T, 16.5, 15)], small_seat: [...size(25, 25), all(0), T => seat_(T, 12.5, 11.5)],
  /* the black field that describes what is chosen */
  words: [1013 * 1.2, 152 * 1.2, all(14), T => { const e = 6.5; T.window(...p(0, 0).map(v => v + e), 1013 * 1.2 * U - 2 * e, 152 * 1.2 * U - 2 * e, { t: e, r: 3, h: 4.6, deep: 5 }); }],
};
Object.assign(PIECES, HERO);

/* the needle of the dial, drawn upright and turned by the game: the game adds its shade */
function needle() {
  const k = UP / U, L = 48.6 * S * .79, c = document.createElement('canvas'), w = 5.2, h = L + 6; c.width = Math.ceil((w + 4) * k); c.height = Math.ceil((h + 4) * k); const g = c.getContext('2d'); g.scale(k, k); g.translate(2 + w / 2, 2 + L);
  for (const [e, colour] of [[-1, '#8e2a20'], [1, '#4e0f0c']]) { g.beginPath(); g.moveTo(e * 2.6, 6); g.lineTo(e * .6, -L * .937); g.lineTo(0, -L); g.lineTo(0, 6); g.fillStyle = colour; g.fill(); }
  return { name: 'needle', picture: c, edge: 0, w: c.width, h: c.height, ends: [0, 0, 0, 0] };
}

/* What lies over the live parts: glass, its shade, light. w and h are units of the sheet, one unit is S long. */
function over(name, w, h, draw) {
  const k = UP / U, c = document.createElement('canvas'), g = c.getContext('2d'); c.width = Math.round(w * S * k); c.height = Math.round(h * S * k); g.scale(c.width / w / S, c.height / h / S); draw(g, w * S, h * S);
  return { name, picture: c, edge: 0, w: c.width, h: c.height, ends: [0, 0, 0, 0] };
}
const stops = (c, list) => { for (const [at, colour] of list) c.addColorStop(at, colour); return c; };
const wash = (g, c, x, y, w, h) => { g.fillStyle = c; g.fillRect(x, y, w, h); };
const halo = (name, size, shape) => over(name, size, size, (g, w) => {
  for (const [blur, line, colour] of [[5.6, 5, 'rgba(255,186,80,.55)'], [2, 3, 'rgba(255,206,110,.8)'], [0, 1.9, 'rgba(255,226,148,1)']]) { g.filter = blur ? `blur(${blur}px)` : 'none'; g.lineWidth = line; g.strokeStyle = colour; g.beginPath(); shape(g, w / 2); g.stroke(); }
});
const OVER = {
  /* the carved disc behind a new character, where the world is not seen yet */
  ornament: () => over('ornament', 85.25, 85.25, (g, w) => {
    const r = w / 2; g.beginPath(); g.arc(r, r, r, 0, 7); g.clip(); g.filter = 'sepia(.45) brightness(.72) contrast(.9)'; g.drawImage(SHEET, 125.7 - 101, 118.2 - 101, 202, 202, 0, 0, w, w);
  }),
  lens_glass: () => over('lens_glass', 85.25, 85.25, (g, w) => {
    const r = w / 2; g.translate(r, r); g.beginPath(); g.arc(0, 0, r, 0, 7); g.clip(); wash(g, stops(g.createRadialGradient(r * .1, r * .12, r * .35, 0, 0, r), [[0, 'rgba(0,0,0,0)'], [.78, 'rgba(0,0,0,.12)'], [1, 'rgba(0,0,0,.72)']]), -r, -r, w, w);
    g.save(); g.rotate(-.75); g.fillStyle = stops(g.createLinearGradient(0, -r * .93, 0, -r * .42), [[0, 'rgba(255,240,210,.17)'], [1, 'rgba(255,240,210,0)']]); g.beginPath(); g.ellipse(0, -r * .62, r * .60, r * .30, 0, 0, 7); g.fill(); g.restore();
    g.strokeStyle = 'rgba(255,230,190,.16)'; g.lineWidth = 2.4; g.beginPath(); g.arc(0, 0, r - 4, .35, 1.35); g.stroke();
  }),
  portrait_glass: () => over('portrait_glass', 67, 67, (g, w) => {
    wash(g, stops(g.createLinearGradient(0, 0, w, w), [[0, 'rgba(255,240,210,.09)'], [.30, 'rgba(255,240,210,.03)'], [.31, 'rgba(0,0,0,0)'], [1, 'rgba(0,0,0,.30)']]), 0, 0, w, w); wash(g, 'rgba(0,0,0,.45)', 0, 0, w, 2.4); wash(g, 'rgba(0,0,0,.45)', 0, 0, 2.4, w);
  }),
  /* the light around what is chosen: its brass is five sixths of this wide */
  ring: () => halo('ring', 59, (g, r) => g.arc(r, r, r * .842, 0, 7)),
  square: () => halo('square', 41, (g, r) => g.roundRect(r * .125, r * .125, r * 1.75, r * 1.75, 3)),
  /* the red of a full tube, without its end */
  liquid: () => over('liquid', TUBE[0], TUBE[1], (g, w, h) => wash(g, stops(g.createLinearGradient(0, 0, 0, h), [[0, '#1c0206'], [.18, '#5f0b10'], [.42, '#771015'], [.70, '#ad3022'], [.86, '#6d1014'], [1, '#1c0206']]), 0, 0, w, h)),
  /* twenty ranks, the lines of the points in brass, and the glass */
  tube: () => over('tube', TUBE[0], TUBE[1], (g, w, h) => {
    for (let i = 1; i < 20; i++) {
      const q = w * i / 20; if (i % 4) { wash(g, 'rgba(0,0,0,.42)', q - .6, 0, 1.1, h); wash(g, 'rgba(255,235,205,.07)', q + .5, 0, .7, h); continue; }
      wash(g, 'rgba(0,0,0,.5)', q + 1, 0, 1.6, h); wash(g, stops(g.createLinearGradient(0, 0, 0, h), [[0, '#4a3012'], [.2, '#b8924f'], [.45, '#7d5a28'], [1, '#231405']]), q - 1.3, 0, 2.6, h);
    }
    wash(g, stops(g.createLinearGradient(0, 0, 0, h), [[0, 'rgba(0,0,0,.7)'], [.10, 'rgba(255,244,220,.05)'], [.17, 'rgba(255,244,220,.19)'], [.25, 'rgba(255,244,220,.15)'], [.31, 'rgba(255,244,220,.03)'], [.74, 'rgba(255,244,220,0)'], [.86, 'rgba(255,244,220,.13)'], [1, 'rgba(0,0,0,.72)']]), 0, 0, w, h);
    wash(g, stops(g.createLinearGradient(0, 0, w, 0), [[0, 'rgba(0,0,0,.55)'], [.05, 'rgba(0,0,0,0)'], [.96, 'rgba(0,0,0,0)'], [1, 'rgba(0,0,0,.45)']]), 0, 0, w, h);
  }),
  /* the ground of the letters over the works, and the lamplight on the chosen skill */
  shade: () => over('shade', MW, MH, (g, w) => {
    for (const [x, rx] of [[0, 130], [w, 90]]) { g.save(); g.translate(x, 15); g.scale(rx, 24); g.fillStyle = stops(g.createRadialGradient(0, 0, .35, 0, 0, 1), [[0, 'rgba(5,4,3,.86)'], [.6, 'rgba(5,4,3,.62)'], [1, 'rgba(5,4,3,0)']]); g.beginPath(); g.arc(0, 0, 1, 0, 7); g.fill(); g.restore(); }
  }),
  light: () => over('light', MW, MH, (g, w, h) => wash(g, stops(g.createRadialGradient(w / 2, h * .25, 10, w / 2, h * .4, w * .62), [[0, 'rgba(120,72,22,.30)'], [1, 'rgba(60,32,8,.05)']]), 0, 0, w, h)),
};

async function craft(names) {
  [SHEET, WHEEL] = await Promise.all([load(ART.sheet), load(ART.wheel)]);
  { /* the signs of the wheel without the dark ground they are painted on */
    const c = document.createElement('canvas'); c.width = WHEEL.width; c.height = WHEEL.height; const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(WHEEL, 0, 0);
    const im = g.getImageData(1090, 1536, 446, 512), d = im.data; for (let i = 0; i < d.length; i += 4) d[i + 3] = Math.min(d[i + 3], 255 * ss(46, 84, Math.max(d[i], d[i + 1], d[i + 2]))); g.putImageData(im, 1090, 1536); WHEEL = c;
  }
  const made = {}, places = {};
  for (const n of names) { const { picture, ...place } = n === 'needle' ? needle() : OVER[n] ? OVER[n]() : /^works/.test(n) ? caseOf(+n[5]) : /^wheels/.test(n) ? turning_(+n[6]) : piece(n); delete place.name; place.name = n; made[n] = picture; places[n] = place; }
  return { ...made, places: JSON.stringify(places) };
}
/* where the moving part of each of the works lies on it */
const movingTable = () => `enum {
    HERO_TURNS = ${TURNS}, /* pictures of one quarter of a turn */
    HERO_WHEEL_WIDTH = ${moving(0)[2]},
    HERO_WHEEL_HEIGHT = ${moving(0)[3]},
    HERO_WHEEL_EDGE = 2, /* pixels around each of these pictures */
};
static const short hero_wheels[4] = { ${[0, 1, 2, 3].map(k => moving(k)[0]).join(', ')} }; /* where they begin, in pixels of the works */
`;
