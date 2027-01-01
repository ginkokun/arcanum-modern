/* What the finish of the panels (look.js) and that of the character sheet (sheet.js) are both made with: wood and
 * metal of each side, what is added at a step, and the light of its lamps. SIDE is 1 for technology and 2 for magick. */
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

const blank = (w, h) => { const c = document.createElement('canvas'); c.width = Math.round(w); c.height = Math.round(h); return c; };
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
  box: pad(x, y, w, h), draw: rr(x, y, w, h, o.round || 1), z, m,
  prof: (d, a, b) => { const t = clamp(o.lies ? (b - y) / h * 2 - 1 : (a - x) / w * 2 - 1, -1, 1); return (o.lies ? h : w) * .5 * (o.high || 1) * Math.sqrt(Math.max(.02, 1 - t * t)) + (o.up || 0) - Math.max(0, 1 - d / .8) * .8; },
});
/* a nut with six sides on its washer */
function nut(T, x, y, r, m, a) {
  const six = g => { g.beginPath(); for (let i = 0; i < 6; i++) g.lineTo(x + Math.cos(a + i * Math.PI / 3) * r, y + Math.sin(a + i * Math.PI / 3) * r); g.closePath(); g.fill(); };
  T.part({ box: pad(x - r * 1.4, y - r * 1.4, r * 2.8, r * 2.8), draw: disc(x, y, r * 1.28), at: [x, y, r * 1.28], z: 'on', prof: P.round(r * .22, r * .2), m: iron({ x: x * 3, age: .5 }) });
  T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: six, z: 'on', prof: P.bevel(r * .62, r * .24), m });
  T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r * .46), at: [x, y, r * .46], z: 'on', prof: P.dome(r * .3, r * .46), m: iron({ x: x * 5, age: .3 }) });
}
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
/* the seat of a blue ball: dark glass, its living light is a film */
const ball = (T, x, y, r, z) => T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r), at: [x, y, r], z, prof: d => { const t = clamp(1 - d / r, 0, 1); return r * .62 * Math.sqrt(1 - t * t * .97); }, m: M => { M.d = [.003, .006, .026]; M.f = [.05, .05, .055]; M.r = .2; M.s = 1; } });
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
/* frames of a film in cells with a border of one pixel, so that no frame looks into the next */
function film(frames, columns, w, h, draw) {
  const c = blank(columns * (w + 2), Math.ceil(frames / columns) * (h + 2)), g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
  for (let i = 0; i < frames; i++) { const x = i % columns * (w + 2), y = (i / columns | 0) * (h + 2); draw(g, i, x, y, w + 2, h + 2); g.clearRect(x + 1, y + 1, w, h); draw(g, i, x + 1, y + 1, w, h); }
  return c;
}
const cellOf = (image, columns, rows, i) => [image, (i % columns) * image.naturalWidth / columns, (i / columns | 0) * image.naturalHeight / rows, image.naturalWidth / columns, image.naturalHeight / rows];
const painted = (w, h, draw) => { const c = blank(w, h); draw(c.getContext('2d')); return c; };
const dot = () => painted(64, 64, g => { const s = g.createRadialGradient(32, 32, 0, 32, 32, 32); s.addColorStop(0, 'rgba(190,225,255,1)'); s.addColorStop(.28, 'rgba(40,110,255,.42)'); s.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = s; g.fillRect(0, 0, 64, 64); });

const cutout = (from, [x, y, w, h], clip) => painted(w, h, g => { if (clip) { g.beginPath(); g.arc(clip[0] - x, clip[1] - y, clip[2], 0, 7); g.clip(); } g.drawImage(from, -x, -y); });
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
/* lays the pictures of a list on one sheet: the tall ones first, each as high up as it fits */
async function packed(list, pictures) {
  const W = 2048, floor = new Int32Array(W).fill(1);
  for (const s of list) s.image = await load(pictures[s.picture]);
  for (const s of [...list].sort((a, b) => b.image.height - a.image.height)) {
    const w = s.image.width + 1; s.y = Infinity;
    for (let x = 1; x + w <= W; x++) { let y = 1; for (let i = x; i < x + w && y < s.y; i++) y = Math.max(y, floor[i]); if (y < s.y) { s.x = x; s.y = y; } }
    floor.fill(s.y + s.image.height + 1, s.x, s.x + w);
  }
  const c = blank(W, Math.ceil(Math.max(...floor) / 4) * 4), g = c.getContext('2d'); for (const s of list) g.drawImage(s.image, s.x, s.y); return c;
}
