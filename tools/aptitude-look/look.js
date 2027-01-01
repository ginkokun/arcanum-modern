/* The finish of the panels for a hero who leans to technology or to magick. It is drawn on the
 * same panels (../world-panels/panels.js) with the same light, in three kinds of pictures:
 *   tone     the same places in another wood and metal;
 *   fittings what is added at one of five steps, with the shade right beside it;
 *   light    what the lamps of a step add to everything around them.
 * SIDE is 1 for technology and 2 for magick. Places on the bottom panel are halves of the
 * 2080x436 picture, as in bottomPanel; places on the top panel are those of topPanel. */
const TECHNOLOGY = SIDE === 1, TAU = 2 * Math.PI;

/* ---- wood and metal of the side ---- */
let patches = true; /* of oil: not on the boards of a conversation, which are cut to their height */
{
  const plain = walnut;
  if (TECHNOLOGY) {
    /* wood soaked with machine oil, copper instead of brass, iron that has begun to rust */
    walnut = o => { const f = plain(o); return (M, ...a) => { f(M, ...a); const oil = patches ? ss(.50, .74, fbm(a[0] * .013 + 4, a[1] * .017 + 9, 4)) : .25; M.d = [M.d[0] * mix(.80, .46, oil), M.d[1] * mix(.72, .42, oil), M.d[2] * mix(.62, .40, oil)]; M.r = mix(M.r, M.r * .72, oil * .6); }; };
    brass = o => metal([.62, .285, .135], { rough: .44, age: .70, green: .85, ...o });
    oldBrass = o => metal([.47, .200, .095], { age: .84, rough: .52, green: 1, ...o });
    steel = o => metal([.150, .146, .142], { dark: [.011, .0095, .008], rough: .50, age: .74, spots: .5, ...o, rust: Math.max(.34, (o && o.rust || 0) * 1.5) });
  } else {
    /* night-blue wood, old silver, bluish steel without rust. What is tarnished all over, the lines between the entries of the log, is pale and not black */
    walnut = o => { const f = plain(o); return (M, ...a) => { f(M, ...a); M.d = [M.d[0] * .47, M.d[1] * .52, M.d[2] * .92]; }; };
    brass = o => metal([.37, .375, .385], { dark: [.0065, .0075, .0120], rough: .34, age: .80, ...o, green: 0 });
    oldBrass = o => metal([.27, .28, .305], { dark: o && o.age > 1 ? [.028, .029, .032] : [.0065, .0075, .0120], age: .88, rough: .42, ...o, green: 0 });
    steel = o => metal([.066, .076, .120], { dark: [.0045, .0055, .0110], rough: .50, age: .72, spots: .35, ...o, rust: 0 });
  }
  dull = steel;
  /* what is chosen glows through the same wood on every side: its red tells a state */
  const side = walnut; walnut = o => o.gain === 2 ? plain(o) : side(o);
}
const iron = o => metal([.150, .146, .142], { dark: [.011, .0095, .008], rough: .52, age: .72, spots: .5, rust: .42, ...o });
const silver = o => metal([.43, .42, .405], { dark: [.0070, .0075, .0105], rough: .34, age: .66, ...o });
const cop = o => metal([.66, .30, .150], { rough: .40, age: .62, green: .55, ...o });
/* the face of a dial */
const paper = (col, o = {}) => (M, ux, uy) => {
  const n = fbm(ux * .011 + (o.x || 0), uy * .011, 6), f = vn(ux * 1.9, uy * 2.3) * .5 + vn(ux * 4.3, uy * .9) * .5, age = ss(.36, .86, n) * .34;
  M.d = [col[0] * (1 - .42 * age) * (.93 + .12 * f), col[1] * (1 - .62 * age) * (.92 + .13 * f), col[2] * (1 - .86 * age) * (.90 + .15 * f)];
  M.f = [.03, .03, .03]; M.r = .9; M.s = .25; M.bx += (f - .5) * .10; M.by += (vn(ux * 2.3, uy * 1.9) - .5) * .10;
};

/* ---- what belongs to a step ---- */
let STEP = 0, REACHED = 5;
const at = (step, draw) => { if (step > REACHED) return; STEP = step; draw(); STEP = 0; };
{ const part = Kit.prototype.part; Kit.prototype.part = function (o) { if (STEP) o.step = STEP; return part.call(this, o); }; }

const sheetOf = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); return [c, g, g.createImageData(w, h)]; };
/* only the fittings of one step; over: those that lie above what moves */
Kit.prototype.fittings = function (step, over) {
  const { K, W, H, id, parts, out, ow, oh } = this, s = W / ow | 0 || 1, whole = new Float32Array(ow * oh), high = new Float32Array(ow * oh), f = 1 / (s * s);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const q = parts[id[y * W + x]]; if (!q || q.step !== step || (over && !q.over)) continue;
    const X = (x / s) | 0, Y = (y / s) | 0; if (X >= ow || Y >= oh) continue; whole[Y * ow + X] += f; if (!q.carved) high[Y * ow + X] += f;
  }
  const shade = this.blur(high, ow, oh, Math.max(1, Math.round((over ? .7 : 1.7) * K / s))), [c, g, im] = sheetOf(ow, oh);
  for (let i = 0; i < ow * oh; i++) {
    const n = out[i * 4 + 3]; if (!n) continue; const a = Math.max(whole[i], ss(.02, .42, shade[i])); if (a < .004) continue;
    for (let k = 0; k < 3; k++) im.data[i * 4 + k] = tone(out[i * 4 + k] / n); im.data[i * 4 + 3] = Math.min(255, 255 * a * Math.min(1, n / this.full));
  }
  g.putImageData(im, 0, 0); return c;
};
/* what the lamps of one step add: their own light, and what it does to the wood and metal around them */
Kit.prototype.light = function (step, lamps) {
  const { K, W, H, z, id, parts, out, ow, oh } = this, s = W / ow | 0 || 1, add = new Float32Array(ow * oh * 3), M = {}, q = 1 / (s * s), dx0 = this.dx || 0, dy0 = this.dy || 0;
  lamps = lamps.map(l => ({ ...l, x: l.x + dx0, y: l.y + dy0 }));
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const ux = x / K, uy = y / K, i = y * W + x, o = parts[id[i]]; if (!o || o.m === bare) continue;
    const near = lamps.filter(l => Math.hypot(l.x - ux, l.y - uy) < l.r), own = o.step === step && o.glow; if (!near.length && !own) continue;
    const X = (x / s) | 0, Y = (y / s) | 0; if (X >= ow || Y >= oh) continue; const t = (Y * ow + X) * 3;
    if (own) { const e = o.glow(ux - dx0, uy - dy0); for (let k = 0; k < 3; k++) add[t + k] += e[k] * q; }
    if (!near.length) continue;
    let gx = (z[i + (x < W - 1 ? 1 : 0)] - z[i - (x > 0 ? 1 : 0)]) * K * .5, gy = (z[i + (y < H - 1 ? W : 0)] - z[i - (y > 0 ? W : 0)]) * K * .5;
    M.bx = M.by = 0; M.emit = 0; o.m(M, ux, uy, 0, o, x, y); gx = clamp(gx, -3, 3) + M.bx; gy = clamp(gy, -3, 3) + M.by;
    const n = 1 / Math.hypot(gx, gy, 1), nx = -gx * n, ny = -gy * n, nz = n;
    for (const l of near) {
      const dx = l.x - ux, dy = l.y - uy, dz = l.z - z[i], d = Math.hypot(dx, dy, dz) || 1e-3, nl = Math.max(0, (nx * dx + ny * dy + nz * dz) / d); if (nl <= 0) continue;
      let open = 1;
      for (let k = 1; k < 12; k++) {
        const f = k / 12, jx = Math.round(x + dx * f * K), jy = Math.round(y + dy * f * K); if (jx < 0 || jy < 0 || jx >= W || jy >= H) continue;
        const pj = parts[id[jy * W + jx]]; if (pj && (pj.glow || pj.over)) continue; const e = z[jy * W + jx] - (z[i] + dz * f); if (e > 0) open *= Math.exp(-e * .16);
      }
      const a = l.i / (1 + d * d / (l.s * l.s)) * ss(l.r, l.r * .35, Math.hypot(dx, dy)) * open, hx = dx / d, hy = dy / d, hz = dz / d + 1, hn = Math.hypot(hx, hy, hz), nh = Math.max(0, (nx * hx + ny * hy + nz * hz) / hn);
      const e = 2 / (M.r ** 4 + .02) + 1, shine = Math.pow(nh, Math.min(e, 60)) * Math.min(e, 60) * .11 * M.s;
      for (let k = 0; k < 3; k++) add[t + k] += q * a * l.c[k] * nl * (M.d[k] + M.f[k] * shine);
    }
  }
  const [c, g, im] = sheetOf(ow, oh);
  for (let i = 0; i < ow * oh; i++) { const n = out[i * 4 + 3]; for (let k = 0; k < 3; k++) { const was = n ? out[i * 4 + k] / n : 0; im.data[i * 4 + k] = Math.max(0, tone(was + add[i * 3 + k]) - tone(was)); } im.data[i * 4 + 3] = 255; }
  g.putImageData(im, 0, 0); return c;
};
const AMBER = [1, .43, .10], BLUE = [.045, .16, 1];

/* ---- fittings of technology ---- */
const barrel = (T, x, y, w, h, z, m, o = {}) => T.part({
  box: pad(x, y, w, h), draw: rr(x, y, w, h, 1), z, m,
  prof: (d, a) => { const t = clamp((a - x) / w * 2 - 1, -1, 1); return w * .5 * Math.sqrt(Math.max(.02, 1 - t * t)) + (o.up || 0) - Math.max(0, 1 - d / .8) * .8; },
});
/* a lamp of glass: a thread wound up and down four times between its wires */
function lamp(T, x, y, w, h, z) {
  const across = a => (a - x) / w * 2 - 1;
  T.part({
    box: pad(x, y, w, h), draw: rr(x, y, w, h, 2.6), z, prof: (d, a) => { const u = across(a); return w * .5 * Math.sqrt(Math.max(.02, 1 - u * u)) + 2; },
    m: (M, a, b) => { const n = fbm(a * .2, b * .2, 3); M.d = [.016 + .012 * n, .0095 + .006 * n, .005]; M.f = [.05, .05, .05]; M.r = .16 + .15 * n; M.s = 1.5; },
    glow: (a, b) => {
      const u = across(a), v = (b - y) / h, e = ss(.06, .16, v) * ss(.94, .84, v); let wire = 0, haze = 0;
      for (const c of [-.57, -.20, .20, .57]) {
        const k = Math.sqrt(1 - c * c * .6), q = Math.abs(u - c - .05 * Math.sin(v * 11 + c * 7) - .03 * Math.sin(v * 90)) * w / 2;
        wire += k * (.62 + .38 * Math.sin(v * 3.14)) * Math.exp(-((q / .40) ** 2)) * e; haze += Math.exp(-((q / (w * .16)) ** 2)) * (.25 + .75 * e);
      }
      for (const end of [.10, .90]) for (const [a, b] of end < .5 ? [[-.57, -.20], [.20, .57]] : [[-.20, .20]]) if (u > a && u < b) wire += Math.exp(-((Math.abs(v - end) * h / .55) ** 2));
      const r = .4 + .6 * Math.sqrt(Math.max(0, 1 - u * u)); return [(3.3 * wire + .30 * haze + .03) * r, (1.12 * wire + .082 * haze + .007) * r, (.13 * wire + .008 * haze) * r];
    },
  });
}
const SLOTS = [536, 641, 746, 850, 951, 1048, 1146, 1248, 1354, 1458], WIDTHS = [94, 94, 94, 93, 91, 91, 91, 94, 94, 93];
function technology(T) {
  const lights = { 1: [] };
  at(1, () => {
    for (const cx of [233, 810.4]) {
      lamp(T, cx - 11.4, 108, 22.8, 55, 13);
      for (const [y, h, w, m] of [[101, 8.5, 25, cop({ x: cx })], [161.5, 8.5, 25, cop({ x: cx + 9 })], [104.4, 1.8, 27, cop({ x: 3, age: 1 })], [165.2, 1.8, 27, cop({ x: 8, age: 1 })]]) barrel(T, cx - w / 2, y, w, h, 13, m, { up: 2.2 });
      lights[1].push({ x: cx, y: 135, z: 33, r: 112, s: 30, i: 7.6, c: AMBER });
    }
  });
  /* the frame of the slot; the wheels in it are a film */
  at(2, () => {
    const [x, y, w, h] = [68.5, 15, 36, 64];
    T.part({ box: pad(x, y, w, h), draw: rr(x, y, w, h, 2.5), z: 9, prof: P.rail(5, 3), m: cop({ x: 40, age: .6 }) });
    T.part({ box: pad(x, y, w, h), draw: rr(x + 3.2, y + 3.2, w - 6.4, h - 6.4, 1), z: 3, prof: P.flat(0), m: lacquer([.005, .004, .003], { r: .7, s: .3 }) });
    for (const [a, b] of [[1.9, 1.9], [34.1, 1.9], [1.9, 62.1], [34.1, 62.1]]) T.rivet(x + a, y + b, 1.35, iron({ age: .3 }));
  });
  /* two gauges over the gears: red is the last quarter */
  at(3, () => {
    for (const x of [242, 802.5]) {
      const y = 28, r = 25.4, B = pad(x - r, y - r, 2 * r, 2 * r);
      T.part({ box: B, draw: disc(x, y, r), at: [x, y, r], z: 13, prof: P.rail(6.5, 5), m: cop({ x, age: .5 }) });
      T.part({ box: B, draw: disc(x, y, r * .80), at: [x, y, r * .80], z: { cut: 5 }, prof: P.flat(0), m: paper([.300, .240, .150], { x: x * 2 }) });
      T.part({ box: B, draw: g => { for (let i = -10; i <= 10; i++) { const a = -Math.PI / 2 + i * .216, l = i % 5 === 0 ? .50 : .60; g.lineWidth = i % 5 === 0 ? 1.5 : .8; g.beginPath(); g.moveTo(x + Math.cos(a) * r * l, y + Math.sin(a) * r * l); g.lineTo(x + Math.cos(a) * r * .71, y + Math.sin(a) * r * .71); g.stroke(); } }, z: { cut: 0 }, follow: true, prof: () => -.12, m: lacquer([.010, .008, .007], { r: .9, s: .1 }) });
      T.part({ box: B, draw: g => { g.lineWidth = 2.4; g.lineCap = 'butt'; g.beginPath(); g.arc(x, y, r * .745, -Math.PI / 2 - 10 * .216, -Math.PI / 2 - 5 * .216); g.stroke(); }, z: { cut: 0 }, follow: true, prof: () => -.05, m: lacquer([.36, .020, .010], { r: .8, s: .15, raw: 1 }) });
      for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 + .39; T.rivet(x + Math.cos(a) * r * .905, y + Math.sin(a) * r * .905, 1.5, iron({ age: .3 })); }
    }
  });
  /* the pipes of the fourth step are traced, see PIPES */
  at(5, () => {
    for (let i = 0; i < 9; i++) { const x = ((SLOTS[i] + WIDTHS[i]) / 2 + SLOTS[i + 1] / 2) / 2; for (const y of [8.4, 29, 50]) T.rivet(x, y, 1.75, cop({ age: .25, x: x * 2 })); }
    for (let i = 0; i <= 14; i++) for (const y of [78, 211]) T.rivet(284 + i * 33.7, y, 2, cop({ age: .25, x: i * 9 }));
    for (const x of [270, 770.5]) for (let i = 0; i < 4; i++) T.rivet(x, 108 + i * 25, 2, cop({ age: .25, x: i * 9 }));
  });
  return lights;
}

/* ---- fittings of magick ---- */
const thorn = (x, y, a, l, w) => g => { g.save(); g.translate(x, y); g.rotate(a); g.beginPath(); g.moveTo(0, 0); g.quadraticCurveTo(l * .42, -w, l, 0); g.quadraticCurveTo(l * .42, w * .9, 0, 0); g.fill(); g.restore(); };
/* a hand of talons that holds the ball from below: every one of its own length and bend */
const HAND = [[1.571, 0, .40, .17], [.66, -.34, .50, .15], [2.50, .30, .46, .155], [-.22, -.52, .62, .12], [3.42, .58, .58, .125]];
function talons(T, cx, cy, r, z) {
  const B = pad(cx - r * 1.1, cy - r * 1.1, 2.2 * r, 2.2 * r), to = (q, a) => [cx + Math.cos(a) * r * q, cy + Math.sin(a) * r * q];
  HAND.forEach(([a, t, b, w], i) => {
    const mid = t * .10;
    T.part({
      box: B, z, over: true, prof: P.round(r * .15, r * .075), m: silver({ x: cx + i * 17, y: cy + i * 5, age: .80 }), draw: g => {
        g.beginPath(); g.moveTo(...to(.96, a - w * 1.25)); g.bezierCurveTo(...to(.84, a - w * .55 + mid), ...to(.70, a - w * .40 + t * .18), ...to(b, a + t));
        g.bezierCurveTo(...to(.74, a + w * .62 + t * .42), ...to(.86, a + w * .65 + mid), ...to(.96, a + w * 1.25)); g.quadraticCurveTo(...to(1.01, a), ...to(.96, a - w * 1.25)); g.fill();
      },
    });
    for (const q of [.88, .78]) {
      const [x, y] = to(q, a + mid), [x1, y1] = to(q, a + mid - w * .55), [x2, y2] = to(q - .03, a + mid + w * .55);
      T.part({ box: B, draw: g => { g.lineWidth = r * .022; g.beginPath(); g.moveTo(x1, y1); g.quadraticCurveTo(x * 1.5 - (x1 + x2) * .25, y * 1.5 - (y1 + y2) * .25, x2, y2); g.stroke(); }, z: { cut: 0 }, follow: true, over: true, prof: () => -r * .022, m: lacquer([.010, .011, .016], { r: .8, s: .2 }) });
    }
  });
}
/* points of a smooth line: x, y and the direction across it */
function smooth(pts, k = 14) {
  const o = curve(pts, k);
  return o.map((v, i) => { const a = o[Math.max(0, i - 1)], b = o[Math.min(o.length - 1, i + 1)], x = b[0] - a[0], y = b[1] - a[1], l = Math.hypot(x, y) || 1; return [v[0], v[1], -y / l, x / l]; });
}
/* a root: two strands wound round each other along any line, with thorns */
function root(T, pts, w, wave, turns, z, o = {}) {
  if (o.back) pts = [...pts].reverse();
  const q = smooth(pts), N = q.length - 1, xs = q.map(v => v[0]), ys = q.map(v => v[1]), e = wave + w + 7, B = [Math.min(...xs) - e, Math.min(...ys) - e, Math.max(...xs) - Math.min(...xs) + 2 * e, Math.max(...ys) - Math.min(...ys) + 2 * e], thin = o.thin || 0;
  const on = (t, off) => { const f = clamp(t, 0, 1) * N, i = Math.min(N - 1, f | 0), u = f - i, a = q[i], b = q[i + 1], k = (x, y) => x + (y - x) * u; return [k(a[0], b[0]) + k(a[2], b[2]) * off, k(a[1], b[1]) + k(a[3], b[3]) * off, Math.atan2(b[1] - a[1], b[0] - a[0])]; };
  for (const s of [0, 1]) for (let i = 0; i < turns; i++) {
    const above = (i + s) % 2, line = []; for (let k = -1; k <= 9; k++) { const t = (i + k / 8) / turns; line.push(on(t, wave * (1 - thin * t) * Math.sin(t * turns * Math.PI + s * Math.PI))); }
    const r = w * (1 - thin * (i + .5) / turns); T.part({ box: B, draw: cord(line.map(v => [v[0], v[1]]), r), z: z + (above ? w * .8 : 0), prof: P.round(r * 1.35, r), m: silver({ x: i * 13 + s * 40, y: s * 30, age: .74 }) });
  }
  const m = o.thorns ?? 0;
  for (let i = 0; i < m; i++) { const t = (i + .6) / m, s = i % 2 ? -1 : 1, [x, y, a] = on(t, s * wave * .6), l = o.length * (1 - .5 * thin * t), lean = o.flat && Math.abs(Math.sin(a)) < .2 && Math.sin(a + s * .62) < 0 ? .12 : .62; T.part({ box: B, draw: thorn(x, y, a + s * lean, l, l * .30), z: z + w * .5, prof: P.round(1.6, 1.1), m: silver({ x: x + s * 9, y: y * 3, age: .62 }) }); }
}
/* the roots of the left half: from the flask to the stone, and on to the ball. Their tips stay clear of the frames of the numbers,
 * and the lower ones of the frame that a fight brings: they end under its corner, and what points up there lies flat */
const mirror = l => l.map(([x, y]) => [1043.4 - x, y]), RISE = [[212, 204], [228, 201], [234, 192], [233.5, 181]], CLIMB = [[233, 93], [231, 82], [221, 72], [214.5, 64], [214, 54], [220, 45]];
const TIP = [[99, 205], [112, 204.9], [127, 204.4], [144, 204.1], [161, 204.5], [178, 204.8], [195, 204.2]];
const ROOTS = [
  { line: [...TIP, ...RISE], w: 1.9, wave: 1.7, turns: 15, z: 10, thorns: 10, length: 8, back: 1, thin: .16, flat: 1 }, { line: CLIMB, w: 1.8, wave: 1.5, turns: 7, z: 10.5, thorns: 5, length: 7 }, { line: [[217, 6.2], [131, 5.6], [52, 6.2]], w: 1.8, wave: 1.5, turns: 15, z: 7, thorns: 9, length: 7.5 },
  { line: [...TIP.map(([x, y]) => [1038 - x, y]), ...mirror(RISE)], w: 1.9, wave: 1.7, turns: 15, z: 10, thorns: 10, length: 8, back: 1, thin: .16, flat: 1 }, { line: mirror(CLIMB), w: 1.8, wave: 1.5, turns: 7, z: 10.5, thorns: 5, length: 7 }, { line: [[823.5, 6.2], [909, 5.6], [986, 6.2]], w: 1.8, wave: 1.5, turns: 15, z: 7, thorns: 9, length: 7.5 },
];
function magick(T) {
  const lights = { 1: [], 3: [] };
  /* a cage of thorns; the stone hangs between them and touches nothing */
  at(1, () => {
    for (const cx of [233, 810.4]) {
      const cy = 136, B = pad(cx - 16, cy - 40, 32, 80);
      T.part({ box: B, draw: g => { g.beginPath(); g.moveTo(cx, cy - 39); g.bezierCurveTo(cx + 18.2, cy - 21.45, cx + 18.2, cy + 21.45, cx, cy + 39); g.bezierCurveTo(cx - 18.2, cy + 21.45, cx - 18.2, cy - 21.45, cx, cy - 39); g.fill(); }, z: 12, prof: P.flat(0), m: lacquer([.002, .003, .007], { r: .5, s: .4 }) });
      for (const s of [-1, 1]) for (const t of [-1, 1]) {
        T.part({ box: B, draw: vine([[cx + s * 1.5, cy + t * 39], [cx + s * 8, cy + t * 31], [cx + s * 12.6, cy + t * 17], [cx + s * 12.9, cy + t * 5], [cx + s * 11.3, cy - t * 3]], k => mix(2.5, .35, k), 12), z: 14 + (s * t > 0 ? 1.6 : 0), prof: P.round(3.4, 2.2), m: silver({ x: cx + s * 9, y: t * 30, age: .66 }) });
        T.part({ box: B, draw: vine([[cx + s * 9.3, cy + t * 27], [cx + s * 12.8, cy + t * 29], [cx + s * 15.4, cy + t * 33.5]], k => mix(1.5, .3, k), 8), z: 14, prof: P.round(2, 1.3), m: silver({ x: cx + s * 19, y: t * 50, age: .66 }) });
      }
      for (const t of [-1, 1]) T.part({ box: B, draw: g => { g.beginPath(); g.ellipse(cx, cy + t * 38, 4.6, 3.4, 0, 0, 7); g.fill(); }, z: 16, prof: P.dome(3.4, 3.4), m: silver({ x: cx + t * 5, age: .6 }) });
      lights[1].push({ x: cx, y: cy, z: 34, r: 118, s: 31, i: 7.6, c: BLUE });
    }
  });
  at(3, () => {
    for (const x of [242, 802.5]) {
      const y = 28, r = 25.4, wreath = [...Array(25)].map((_, i) => { const a = i * TAU / 24 + .1; return [x + Math.cos(a) * r * .885, y + Math.sin(a) * r * .885]; }), q = r * .80;
      T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r * .985), at: [x, y, r * .985], z: 13, prof: P.round(3, 3), m: silver({ x, age: .9 }) });
      root(T, wreath, 1.75, 1.25, 26, 15);
      /* the seat of the ball: dark glass. The living light is a film */
      T.part({ box: pad(x - q, y - q, 2 * q, 2 * q), draw: disc(x, y, q), at: [x, y, q], z: 15, prof: d => { const t = clamp(1 - d / q, 0, 1); return q * .62 * Math.sqrt(1 - t * t * .97); }, m: M => { M.d = [.003, .006, .026]; M.f = [.05, .05, .055]; M.r = .2; M.s = 1; } });
      talons(T, x, y, r * .985, 27); lights[3].push({ x, y, z: 42, r: 132, s: 34, i: 7.4, c: BLUE });
    }
  });
  at(4, () => { for (const { line, w, wave, turns, z, ...o } of ROOTS) root(T, line, w, wave, turns, z, o); });
  return lights;
}

/* ---- the top panel, in the places of its former picture ---- */
function topTechnology(T) {
  at(2, () => {
    for (let i = 1; i < 9; i++) for (const y of [6.5, 86]) T.rivet(...tp(14 + i * 50.5, y), 2.5, cop({ x: i * 9, age: .3 }));
    for (const x of [905, 962, 1000, 1066, 1110, 1154, 1198, 1242, 1286, 1330]) for (const y of [7.5, 85.5]) if (y < 50 || x > 930) T.rivet(...tp(x, y), 2.5, cop({ x, age: .3 }));
  });
  /* nuts with six sides where the brass heads were */
  at(4, () => {
    for (const [a, b] of [[13.5, 15], [13.5, 77.5], [1356.5, 15], [1356.5, 77.5]]) {
      const [x, y] = tp(a, b), r = 4.4 * U, six = g => { g.beginPath(); for (let i = 0; i < 6; i++) g.lineTo(x + Math.cos(a + i * Math.PI / 3) * r, y + Math.sin(a + i * Math.PI / 3) * r); g.closePath(); g.fill(); };
      T.part({ box: pad(x - r * 1.4, y - r * 1.4, r * 2.8, r * 2.8), draw: disc(x, y, r * 1.28), at: [x, y, r * 1.28], z: 'on', prof: P.round(r * .22, r * .2), m: iron({ x: x * 3, age: .5 }) });
      T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: six, z: 'on', prof: P.bevel(r * .62, r * .24), m: cop({ x: a, age: .2 }) });
      T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r * .46), at: [x, y, r * .46], z: 'on', prof: P.dome(r * .3, r * .46), m: iron({ x: x * 5, age: .3 }) });
    }
  });
  return {};
}
const BEADS = [[13.5, 15], [13.5, 77.5], [463, 15], [884, 15], [1356.5, 15], [1356.5, 77.5]];
function topMagick(T) {
  /* a vine cut into the steel, with a little light in it */
  const wave = (a, b, y, n, h) => T.part({
    box: pad(...tp(a, y - 9), (b - a) * TOP * U, 18 * TOP * U), z: { cut: 0 }, follow: true, carved: true, prof: d => -.7 * Math.min(1, d / .5), m: lacquer([.008, .010, .022], { r: .5, s: .3 }), glow: () => [.012, .045, .42], draw: g => {
      const on = (t, v) => tp(a + (b - a) * t, y + v); g.lineWidth = 1.25; g.beginPath(); for (let i = 0; i <= 120; i++) g.lineTo(...on(i / 120, h * Math.sin(i / 120 * n * Math.PI))); g.stroke();
      for (let i = 0; i < n; i++) { const s = i % 2 ? -1 : 1; thorn(...on((i + .5) / n, s * h * .9), -s * .5, 6.6, 1.9)(g); }
    },
  });
  at(2, () => { wave(26, 412, 85.2, 17, 1.5); wave(26, 120, 6.6, 5, 1.3); wave(952, 1336, 85.2, 17, 1.5); wave(905, 1050, 6.6, 7, 1.3); });
  /* a ring of silver around a small ball; its living light is a film */
  return { 2: [], 4: BEADS.map(([a, b]) => {
    const [x, y] = tp(a, b), r = 7.2 * U, q = r * .76;
    at(4, () => {
      T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r), at: [x, y, r], z: 'on', prof: P.round(2.2, 1.5), m: silver({ x: a }) });
      T.part({ box: pad(x - q, y - q, 2 * q, 2 * q), draw: disc(x, y, q), at: [x, y, q], z: 15, prof: d => { const t = clamp(1 - d / q, 0, 1); return q * .62 * Math.sqrt(1 - t * t * .97); }, m: M => { M.d = [.003, .006, .026]; M.f = [.05, .05, .055]; M.r = .2; M.s = 1; } });
    });
    return { x, y, z: 26, r: 58, s: 15, i: 4.4, c: BLUE };
  }) };
}

/* ---- pictures ---- */
/* boxes around what is not empty; what lies nearer than two cells is one box */
function boxes(c, light) {
  const S = 16, { width: w, height: h } = c, d = c.getContext('2d').getImageData(0, 0, w, h).data, W = Math.ceil(w / S), H = Math.ceil(h / S), cell = new Array(W * H), seen = new Uint8Array(W * H), list = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = (y * w + x) * 4; if (light ? d[i] + d[i + 1] + d[i + 2] < 4 : !d[i + 3]) continue; const q = cell[(y / S | 0) * W + (x / S | 0)] ??= [w, h, 0, 0]; q[0] = Math.min(q[0], x); q[1] = Math.min(q[1], y); q[2] = Math.max(q[2], x + 1); q[3] = Math.max(q[3], y + 1); }
  for (let i = 0; i < W * H; i++) {
    if (!cell[i] || seen[i]) continue; const b = [w, h, 0, 0], todo = [i]; seen[i] = 1;
    while (todo.length) {
      const j = todo.pop(), q = cell[j], X = j % W, Y = j / W | 0; b[0] = Math.min(b[0], q[0]); b[1] = Math.min(b[1], q[1]); b[2] = Math.max(b[2], q[2]); b[3] = Math.max(b[3], q[3]);
      for (let v = Math.max(0, Y - 2); v <= Math.min(H - 1, Y + 2); v++) for (let u = Math.max(0, X - 2); u <= Math.min(W - 1, X + 2); u++) if (cell[v * W + u] && !seen[v * W + u]) { seen[v * W + u] = 1; todo.push(v * W + u); }
    }
    if (!light || b[2] - b[0] > 12 && b[3] - b[1] > (light === 'lines' ? 4 : 12)) list.push([b[0], b[1], b[2] - b[0], b[3] - b[1]]);
  }
  return list;
}

/* the last picture a panel was drawn with, to add fittings to it */
let bench = null;
{ const render = Kit.prototype.render; Kit.prototype.render = function (...a) { bench = this; return render.apply(this, a); }; }
const PX = 2 / HALF;   // pixels of the picture of the bottom panel in one of its halves

/* frames of a film in cells with a border of one pixel, so that no frame looks into the next */
function film(frames, columns, w, h, draw) {
  const c = canvas(columns * (w + 2), Math.ceil(frames / columns) * (h + 2)), g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
  for (let i = 0; i < frames; i++) { const x = i % columns * (w + 2), y = (i / columns | 0) * (h + 2); draw(g, i, x, y, w + 2, h + 2); g.clearRect(x + 1, y + 1, w, h); draw(g, i, x + 1, y + 1, w, h); }
  return c;
}
const cellOf = (image, columns, rows, i) => [image, (i % columns) * image.naturalWidth / columns, (i / columns | 0) * image.naturalHeight / rows, image.naturalWidth / columns, image.naturalHeight / rows];
const painted = (w, h, draw) => { const c = canvas(w, h); draw(c.getContext('2d')); return c; };
/* needle of a gauge: white, the engine gives it its colour; then the cap in its middle with the light on the glass */
const DIAL = 25.4, NEEDLE = [3.4, DIAL * .64 + 5.5];
const needle = soft => painted(Math.ceil(NEEDLE[0] * PX), Math.ceil(NEEDLE[1] * PX), g => { g.filter = soft ? 'blur(1.1px)' : 'none'; g.scale(PX, PX); g.translate(NEEDLE[0] / 2, DIAL * .64 + .5); g.fillStyle = '#fff'; g.beginPath(); g.moveTo(-1.2, 4.5); g.lineTo(-.35, -DIAL * .64); g.lineTo(.35, -DIAL * .64); g.lineTo(1.2, 4.5); g.fill(); });
const cap = () => painted(2 * Math.ceil(DIAL * .8 * PX), 2 * Math.ceil(DIAL * .8 * PX), g => {
  g.translate(Math.ceil(DIAL * .8 * PX), Math.ceil(DIAL * .8 * PX)); g.scale(PX, PX);
  const c = g.createRadialGradient(-1, -1.2, .3, 0, 0, 3); c.addColorStop(0, '#c98a55'); c.addColorStop(1, '#3a1b0c'); g.fillStyle = c; g.beginPath(); g.arc(0, 0, 2.9, 0, 7); g.fill();
  g.beginPath(); g.arc(0, 0, DIAL * .79, 0, 7); g.clip(); g.fillStyle = shades(g, [-DIAL * .5, -DIAL * .7, DIAL * .1, DIAL * .1], [[0, 'rgba(255,240,210,.20)'], [1, 'rgba(255,240,210,0)']]); g.beginPath(); g.ellipse(-DIAL * .18, -DIAL * .36, DIAL * .62, DIAL * .36, -.6, 0, 7); g.fill();
});
const dot = () => painted(64, 64, g => { const s = g.createRadialGradient(32, 32, 0, 32, 32, 32); s.addColorStop(0, 'rgba(190,225,255,1)'); s.addColorStop(.28, 'rgba(40,110,255,.42)'); s.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = s; g.fillRect(0, 0, 64, 64); });

const cutout = (from, [x, y, w, h], clip) => painted(w, h, g => { if (clip) { g.beginPath(); g.arc(clip[0] - x, clip[1] - y, clip[2], 0, 7); g.clip(); } g.drawImage(from, -x, -y); });
/* the engine has the faces of the round buttons as pieces of their own, so the light on them is one too */
const FACES = ['face_fight', 'face_skills', 'face_spells', 'face_schematics'];
/* The traced pipes, each with its own light and shade. The lower left valve sits at the bend, like the right one: further left it
 * would reach the frame that a fight brings for its two keys. */
const PIPES = [['low_0', 180, 445], ['low_1', 1994, 445], ['up_0', 512, 90], ['up_1', 1996, 90], ['ledge_0', 130, 0], ['ledge_1', 2054, 0]];
/* what one page makes: panels in the wood and metal of the side, and all that is added to them if they are fitted */
async function makeLook(names, fitted, pictures) {
  patches = !names.includes("talk_answers");
  const art = cutSigns(await load(pictures.wheel)), still = [], live = [];
  for (const name of names) {
    const made = panel(name, art), { edge } = made, T = bench, id = 'PANEL_' + name.toUpperCase();
    /* as large as its place on world-panels.png, which may be one pixel more than what was drawn */
    const picture = painted(made.w + 2 * edge, made.h + 2 * edge, g => g.drawImage(made.picture, 0, 0));
    const put = (list, c, more, light) => { for (const b of boxes(c, light)) list.push({ panel: id, picture: cutout(c, b), left: b[0] - edge, top: b[1] - edge, ...more }); };
    still.push({ panel: id, step: 0, picture, left: -edge, top: -edge }); if (!fitted) continue;
    const top = name === 'top', scale = top ? FINE / U : PX;
    /* the faces lie in their collars while the light is drawn */
    const rounds = top ? [['face_blank', ...tp(39, 45)]] : FACES.map((n, i) => [n, BUTTONS[i][0] + T.dx, BUTTONS[i][1] + T.dy]), r = (top ? 30 * TOP * U * ROUND.face : 34.4 * WIDE.face) * scale;
    /* Each step is drawn with what is there by then and no more, or a lamp would light a root that has not grown yet.
     * Where a further step leaves the light as it was and adds nothing in its place, its picture lasts longer. */
    const plain = [T.z, T.id, T.parts, OX, OY], layers = {};
    for (const reached of top ? [2, 4] : TECHNOLOGY ? [1, 2, 3, 5] : [1, 3, 4]) {
      T.z = plain[0].slice(); T.id = plain[1].slice(); T.parts = [...plain[2]]; OX = plain[3]; OY = plain[4]; REACHED = reached;
      const lamps = (top ? TECHNOLOGY ? topTechnology : topMagick : TECHNOLOGY ? technology : magick)(T); T.render(scale);
      const added = rimmed(T.fittings(reached), picture), places = boxes(added); put(still, added, { step: reached }); if (!top && !TECHNOLOGY && reached === 3) put(live, T.fittings(3, true), { step: 3, kind: 'LOOK_OVER' });
      for (const [n, x, y] of rounds) { const d = PANELS[n][0]; OX = d / 2 - x / U; OY = d / 2 - y / U; PANELS[n][3]({ __proto__: T, part: o => Kit.prototype.part.call(T, o) }, art); }
      T.render(scale);
      for (const key in lamps) {
        const glow = top ? 'lines' : true, step = +key; if (step > reached) continue;
        const c = T.light(step, lamps[key]), lasts = (name, picture, show) => {
          const list = layers[name] ??= [], last = list.at(-1); if (last) last.to = reached - 1;
          if (last && alike(last.picture, picture) && (name !== step || !boxes(picture, glow).some(b => places.some(f => meet(b, f))))) last.to = 5; else list.push({ from: reached, to: 5, picture, show });
        };
        lasts(step, c, (c, more) => put(live, c, { step, kind: top ? 'LOOK_TOP' : 'LOOK_LIGHT', ...more }, glow));
        rounds.forEach(([, x, y], face) => {
          const X = x * scale, Y = y * scale, b = [Math.floor(X - r - 1), Math.floor(Y - r - 1), Math.ceil(2 * r + 3), Math.ceil(2 * r + 3)];
          lasts(step + '_' + face, cutout(c, b, [X, Y, r]), (q, more) => { for (const [a, d, w, h] of boxes(q, true)) live.push({ panel: id, step, face, kind: top ? 'LOOK_TOP_FACE' : 'LOOK_FACE', picture: cutout(q, [a, d, w, h]), left: b[0] + a - edge, top: b[1] + d - edge, ...more }); });
        });
      }
    }
    REACHED = 5; for (const list of Object.values(layers)) for (const { from, to, picture, show } of list) show(picture, { from, to });
    if (!top && TECHNOLOGY) {
      const list = await Promise.all(PIPES.map(([n]) => load(pictures[n])));
      /* they are in pixels of two and a half to a half of the drawing */
      put(still, rimmed(painted(picture.width, picture.height, g => { g.imageSmoothingQuality = 'high'; g.translate(edge, edge); g.scale(PX / 2.5, PX / 2.5); PIPES.forEach(([, x, y], i) => g.drawImage(list[i], x, y)); }), picture), { step: 4 });
    }
  }
  return pack({ still, live });
}
/* The engine lays a fitting on a picture whose own edge lets something through, and mixes with the colour there as if it were
 * solid: a bright root would get a dark rim. So its colour is made stronger there by as much as that takes away. */
function rimmed(c, panel) {
  const g = c.getContext('2d'), im = g.getImageData(0, 0, c.width, c.height), q = im.data, p = panel.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  for (let i = 3; i < q.length; i += 4) {
    if (!q[i] || p[i] === 255) continue; const a = q[i] / 255, b = p[i] / 255, e = a / (a + b * (1 - a));
    for (let k = 1; k < 4; k++) q[i - k] = clamp((q[i - k] * e - p[i - k] * (e - a)) / a, 0, 255);
  }
  g.putImageData(im, 0, 0); return c;
}
const meet = (a, b) => a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3];
/* no point differs by more than a hundredth */
function alike(a, b) {
  const [p, q] = [a, b].map(c => c.getContext('2d').getImageData(0, 0, c.width, c.height).data);
  for (let i = 0; i < p.length; i++) if (Math.abs(p[i] - q[i]) > 3) return false; return true;
}
const pack = o => { const r = {}; for (const list of Object.values(o)) list.forEach(q => { const n = 'p' + Object.keys(r).length; r[n] = q.picture; q.picture = n; }); return { ...r, lists: JSON.stringify(o) }; };
/* The board of the maintained spells is a slip (../world-panels/slip.js), and so are all hints, which keep their brass.
 * So its finish is a picture of its own, laid as hud_slip lays it: the board as long as it gets, without its right edge, and that edge */
function spellBoard() {
  const wood = slipWood(), w = 964, h = 128, e = EDGE_SLIP, [W, H] = WOOD, mid = e + GAP, far = [W + mid + GAP, H + mid + GAP], rows = [[0, 0, e], [e, mid, h - 2 * e], [h - e, far[1], e]];
  const end = painted(e, h, g => { for (const [y, v, k] of rows) g.drawImage(wood, far[0], v, e, k, 0, y, e, k); });
  const board = painted(w, h, g => {
    g.drawImage(wood, mid, mid, w - e / 2, h - e, e / 2, e / 2, w - e / 2, h - e);
    for (const [y, v, k] of rows) { g.drawImage(wood, 0, v, e, k, 0, y, e, k); if (k === e) g.drawImage(wood, mid, v, w - e, e, e, y, w - e, e); }
  });
  return [['LOOK_BOARD', board], ['LOOK_BOARD_END', end]];
}
/* what moves. The wheels, the ball and the stone are traced, see traced/ */
async function makeFilms(pictures) {
  const live = [], put = (kind, picture) => live.push({ kind, picture, step: 0, left: 0, top: 0 });
  for (const part of spellBoard()) put(...part);
  if (TECHNOLOGY) {
    const wheels = await Promise.all([0, 30, 60, 90].map(i => load(pictures['train_' + i])));
    put('LOOK_TRAIN', film(120, 20, 57, 110, (g, i, ...to) => g.drawImage(...cellOf(wheels[i / 30 | 0], 10, 3, i % 30), ...to)));
    put('LOOK_NEEDLE', needle(false)); put('LOOK_NEEDLE_SHADE', needle(true)); put('LOOK_CAP', cap());
  } else {
    const ball = await load(pictures.ball), stone = await load(pictures.stone);
    put('LOOK_BALL', film(96, 16, 80, 80, (g, i, ...to) => g.drawImage(...cellOf(ball, 12, 8, i), ...to)));
    put('LOOK_BEAD', film(96, 24, 20, 20, (g, i, ...to) => g.drawImage(...cellOf(ball, 12, 8, i), ...to)));
    put('LOOK_STONE', film(72, 24, 34, 95, (g, i, ...to) => g.drawImage(...cellOf(stone, 12, 6, i), ...to))); put('LOOK_DOT', dot());
  }
  return pack({ live });
}
/* the lines of the roots for the light that runs along them, in points about four halves apart */
function ways() {
  const points = [], list = ROOTS.map(({ line }) => {
    const l = smooth(line, 18), d = [0]; for (let i = 1; i < l.length; i++) d.push(d[i - 1] + Math.hypot(l[i][0] - l[i - 1][0], l[i][1] - l[i - 1][1]));
    const length = d.at(-1), n = Math.round(length / 4), first = points.length; for (let i = 0, j = 0; i <= n; i++) { const u = length * i / n; while (j < d.length - 2 && d[j + 1] < u) j++; const f = (u - d[j]) / (d[j + 1] - d[j]); points.push([0, 1].map(k => mix(l[j][k], l[j + 1][k], f).toFixed(1))); }
    return `    { ${first}, ${n + 1}, ${length.toFixed(1)}f },`;
  });
  return `static const AptitudeWay magick_ways[] = {\n${list.join('\n')}\n};\nstatic const SDL_FPoint magick_points[] = {\n${points.map(q => `    { ${q.map(v => v + 'f').join(', ')} },`).join('\n')}\n};\n`;
}
/* one sheet and the lines of its table: the tall pictures first, each as high up as it fits */
async function lookSheet(name, list, pictures) {
  const W = 2048, floor = new Int32Array(W).fill(1), side = TECHNOLOGY ? 'technology' : 'magick', still = name === 'still';
  for (const s of list) s.image = await load(pictures[s.picture]);
  for (const s of [...list].sort((a, b) => b.image.height - a.image.height)) {
    const w = s.image.width + 1; s.y = Infinity;
    for (let x = 1; x + w <= W; x++) { let y = 1; for (let i = x; i < x + w && y < s.y; i++) y = Math.max(y, floor[i]); if (y < s.y) { s.x = x; s.y = y; } }
    floor.fill(s.y + s.image.height + 1, s.x, s.x + w);
  }
  const c = canvas(W, Math.ceil(Math.max(...floor) / 4) * 4), g = c.getContext('2d'); for (const s of list) g.drawImage(s.image, s.x, s.y);
  const row = s => `    { ${[still ? s.panel : s.kind, s.step, ...(still ? [] : [s.from ?? s.step, s.to ?? 5, s.face || 0]), s.x, s.y, s.image.width, s.image.height, s.left, s.top].join(', ')} },`;
  return { [`aptitude-${side}-${name}.png`]: c, height: String(c.height), table: `static const ${still ? 'AptitudeFitting' : 'AptitudeLight'} ${side}_${name}[] = {\n${list.sort((a, b) => a.step - b.step).map(row).join('\n')}\n};\n` + (still || TECHNOLOGY ? '' : ways()) };
}
