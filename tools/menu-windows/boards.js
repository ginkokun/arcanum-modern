/* The wide boards of the menu windows, put together from the painted board of the pause menu.
 *
 * Nothing is stretched: corners, fans and clusters stay as they are painted. The brass rope is
 * made longer by whole links between its painted joints, the carving and the wood by pieces of
 * themselves, cut where they fit best. The light of the painted board is taken off first and laid
 * over the whole new board afterwards, so that no piece shows where it came from.
 * Coordinates are pixels of menu-board-plain.png. */
const load = s => new Promise((r, e) => { const i = new Image(); i.onload = () => r(i); i.onerror = () => e(Error(s)); i.src = s; });
const mk = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };
const clamp = (v, a, b) => v < a ? a : v > b ? b : v, sst = (a, b, v) => { v = clamp((v - a) / (b - a), 0, 1); return v * v * (3 - 2 * v); };
const LIN = Float32Array.from({ length: 256 }, (_, i) => Math.pow(i / 255, 2.2)), enc = v => 255 * Math.pow(v < 0 ? 0 : v, 1 / 2.2);
const rnd = s => () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

/* A picture in linear light: four floats a pixel, the colour not multiplied by the alpha. */
class Pic {
  constructor(w, h) { this.w = w; this.h = h; this.d = new Float32Array(w * h * 4); }
  static of(im) { const c = mk(im.width, im.height), x = c.getContext("2d", { willReadFrequently: true }); x.drawImage(im, 0, 0); const s = x.getImageData(0, 0, c.width, c.height).data, p = new Pic(c.width, c.height); for (let i = 0; i < s.length; i += 4) { p.d[i] = LIN[s[i]]; p.d[i + 1] = LIN[s[i + 1]]; p.d[i + 2] = LIN[s[i + 2]]; p.d[i + 3] = s[i + 3] / 255; } return p; }
  canvas(seed = 7) { const c = mk(this.w, this.h), x = c.getContext("2d"), o = x.createImageData(this.w, this.h), R = rnd(seed); for (let i = 0; i < this.d.length; i += 4) { for (let q = 0; q < 3; q++) o.data[i + q] = Math.floor(enc(this.d[i + q]) + R()); o.data[i + 3] = Math.round(this.d[i + 3] * 255); } x.putImageData(o, 0, 0); return c; }
  at(x, y, o) { const X = Math.floor(x), Y = Math.floor(y), f = x - X, g = y - Y; let a = 0; o[0] = o[1] = o[2] = 0; for (const [i, j, w] of [[0, 0, (1 - f) * (1 - g)], [1, 0, f * (1 - g)], [0, 1, (1 - f) * g], [1, 1, f * g]]) { if (!w) continue; const k = (clamp(Y + j, 0, this.h - 1) * this.w + clamp(X + i, 0, this.w - 1)) * 4, m = w * this.d[k + 3]; a += m; for (let q = 0; q < 3; q++) o[q] += m * this.d[k + q]; } if (a) for (let q = 0; q < 3; q++) o[q] /= a; o[3] = a; return o; }
  cut(x, y, w, h) { const p = new Pic(w, h); for (let j = 0; j < h; j++) p.d.set(this.d.subarray(((y + j) * this.w + x) * 4, ((y + j) * this.w + x + w) * 4), j * w * 4); return p; }
  put(p, x, y, m) { for (let j = 0; j < p.h; j++) for (let i = 0; i < p.w; i++) { const X = x + i, Y = y + j; if (X < 0 || Y < 0 || X >= this.w || Y >= this.h) continue; const a = m ? m(i, j) : 1; if (a <= 0) continue; const s = (j * p.w + i) * 4, k = (Y * this.w + X) * 4; for (let q = 0; q < 4; q++) this.d[k + q] = this.d[k + q] * (1 - a) + p.d[s + q] * a; } return this; }
  turn() { const p = new Pic(this.h, this.w); for (let j = 0; j < this.h; j++) for (let i = 0; i < this.w; i++) for (let q = 0; q < 4; q++) p.d[(i * this.h + j) * 4 + q] = this.d[(j * this.w + i) * 4 + q]; return p; }     // rows for columns
  mirror() { const p = new Pic(this.w, this.h); for (let j = 0; j < this.h; j++) for (let i = 0; i < this.w; i++) for (let q = 0; q < 4; q++) p.d[(j * this.w + i) * 4 + q] = this.d[(j * this.w + this.w - 1 - i) * 4 + q]; return p; }
}
const lum = (d, k) => .2126 * d[k] + .7152 * d[k + 1] + .0722 * d[k + 2];
function gauss1(a, s) { const r = Math.ceil(s * 3), k = Array.from({ length: 2 * r + 1 }, (_, i) => Math.exp(-((i - r) ** 2) / (2 * s * s))), o = new Float32Array(a.length); for (let i = 0; i < a.length; i++) { let v = 0, w = 0; for (let j = -r; j <= r; j++) { const q = i + j; if (q < 0 || q >= a.length) continue; v += a[q] * k[j + r]; w += k[j + r]; } o[i] = v / w; } return o; }

/* ---------- the painted board, its outer wood edge 19 px narrower ---------- */
const OUT = { x0: 45.5, y0: 13.5, x1: 678.5, y1: 804.5, r: 57.5 }, KEEP = 29;
function narrow(p, cut) {          // around the corners the edge is a ring: there it is narrowed towards the middle of the ring
  const o = new Pic(p.w, p.h), a = [0, 0, 0, 0], b = [0, 0, 0, 0], L = OUT.x0 + OUT.r, R = OUT.x1 - OUT.r, T = OUT.y0 + OUT.r, B = OUT.y1 - OUT.r, edge = OUT.r - cut;
  for (let y = 0; y < p.h; y++) for (let x = 0; x < p.w; x++) {
    const cx = clamp(x, L, R), cy = clamp(y, T, B), dx = x - cx, dy = y - cy, r = Math.hypot(dx, dy), k = (y * p.w + x) * 4; if (r > edge + 1) continue;
    const t = sst(KEEP - 4, KEEP + 4, r); p.at(x, y, a);
    if (t > 0) {                    // the painted outline is not quite round: from where it ends one goes back in as far as the new one is away
      const ux = dx / r, uy = dy / r; let q = OUT.r + 4; while (q > KEEP && p.at(cx + ux * q, cy + uy * q, b)[3] < .97) q -= dx && dy ? .25 : 1;
      p.at(cx + ux * (q - Math.max(0, edge - r)), cy + uy * (q - Math.max(0, edge - r)), b); for (let c = 0; c < 3; c++) a[c] = a[c] * (1 - t) + b[c] * t; }
    a[3] = clamp(edge - r + .5, 0, 1); o.d.set(a, k);
  }
  return o;
}
/* The gun lies in front of the lower left corner: the right corner stands in for it, in the light of the left side. */
function withoutGun(p) {
  const M = 724, m = p.cut(500, 640, M - 500, 170), o = p.cut(0, 0, p.w, p.h), mean = (x0, x1, y0, y1) => { const s = [0, 0, 0]; let n = 0; for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const k = (y * p.w + x) * 4; if (p.d[k + 3] < .9) continue; for (let q = 0; q < 3; q++) s[q] += p.d[k + q]; n++; } return s.map(v => v / n); };
  const bands = [[50, 80], [80, 116], [117, 143], [143, 200]].map(([a, b]) => { const l = mean(a, b, 660, 730), r = mean(M - b, M - a, 660, 730); return [(a + b) / 2, l.map((v, q) => v / r[q])]; });
  const gain = (x, q) => { let i = 0; while (i < bands.length - 2 && x > bands[i + 1][0]) i++; const [a, u] = bands[i], [b, v] = bands[i + 1], t = clamp((x - a) / (b - a), 0, 1); return u[q] * (1 - t) + v[q] * t; };
  const t = m.mirror(); for (let j = 0; j < t.h; j++) for (let i = 0; i < t.w; i++) for (let q = 0; q < 3; q++) t.d[(j * t.w + i) * 4 + q] *= gain(i, q);
  return o.put(t, 0, 640, (i, j) => (1 - sst(118, 150, i)) * sst(84, 94, j));      // above the muzzle the painted side goes on
}

/* ---------- a strip of the frame made longer ---------- */
function light(s, soft) { const a = new Float32Array(s.w), n = new Float32Array(s.w); for (let i = 0; i < s.w; i++) { for (let j = 0; j < s.h; j++) { const k = (j * s.w + i) * 4; a[i] += lum(s.d, k) * s.d[k + 3]; n[i] += s.d[k + 3]; } a[i] /= n[i] || 1; } return gauss1(a, soft); }
function lit(s, f) { for (let i = 0; i < s.w; i++) { const g = f(i); for (let j = 0; j < s.h; j++) for (let q = 0; q < 3; q++) s.d[(j * s.w + i) * 4 + q] *= g; } return s; }
function jump(s, b, a, w) {      // s up to b, then on from a; within the last w columns the line between both runs where they differ least
  const o = new Pic(s.w + b - a, s.h); o.put(s.cut(0, 0, b, s.h), 0, 0); const t = s.cut(a - w, 0, s.w - a + w, s.h);
  if (w < 4) return o.put(t, b - w, 0, i => i < w ? (i + 1) / (w + 1) : 1);
  const E = new Float32Array(w * s.h), D = new Float32Array(w * s.h);
  for (let j = 0; j < s.h; j++) for (let i = 0; i < w; i++) { const k = (j * s.w + b - w + i) * 4, l = (j * s.w + a - w + i) * 4; let e = 0; for (let q = 0; q < 3; q++) e += (Math.sqrt(s.d[k + q]) - Math.sqrt(s.d[l + q])) ** 2; E[j * w + i] = e + 1e-6 + (i < 2 || i > w - 3 ? 1 : 0); }
  for (let j = 0; j < s.h; j++) for (let i = 0; i < w; i++) { let m = 0; if (j) { m = 1e9; for (let q = -1; q <= 1; q++) if (i + q >= 0 && i + q < w) m = Math.min(m, D[(j - 1) * w + i + q]); } D[j * w + i] = E[j * w + i] + m; }
  const P = new Int16Array(s.h); let i = 0; for (let q = 1; q < w; q++) if (D[(s.h - 1) * w + q] < D[(s.h - 1) * w + i]) i = q; for (let j = s.h - 1; j >= 0; j--) { P[j] = i; if (j) { let best = i; for (let q = -1; q <= 1; q++) if (i + q >= 0 && i + q < w && D[(j - 1) * w + i + q] < D[(j - 1) * w + best]) best = i + q; i = best; } }
  return o.put(t, b - w, 0, (i, j) => i >= w ? 1 : clamp((i - P[j]) / 2 + .5, 0, 1));
}
function match(s, d, lo, hi, w) { let best = [1e9, 0]; for (let b = Math.max(lo + d, w + d); b <= hi; b++) { let e = 0; for (let j = 0; j < s.h; j++) for (let i = 1; i <= w; i += 2) { const k = (j * s.w + b - i) * 4, l = k - d * 4; for (let q = 0; q < 3; q++) e += (Math.sqrt(s.d[k + q]) - Math.sqrt(s.d[l + q])) ** 2; } if (e < best[0]) best = [e, b]; } return best; }
/* need: how much longer; lo and hi: the part of the strip that may be repeated; steps: jumps that are given */
function longer(s, need, lo, hi, { steps, w = 22, soft = 60, warm } = {}) {
  if (!need) return s; const L = light(s, soft), o0 = s.cut(0, 0, s.w, s.h); let o = lit(o0, i => 1 / L[i]);
  if (steps) for (const [b, a] of steps) o = jump(o, b, a, 2);
  else for (let left = need, free = hi - lo - w; left > 0;) {      // the first jump is as long as may be, the last one exactly what is missing
    let d = left; if (left > free * .8) { let best = 1e9; const p = Math.ceil(left / (free * .8)); for (let q = Math.floor(left / p * .8); q <= Math.min(free * .8, left / p * 1.2); q++) { const [e] = match(o0, q, lo, hi, w); if (e < best) { best = e; d = q; } } }
    const [, b] = match(o0, d, lo, hi, w); const at = o.w - s.w; o = jump(o, b + (at ? (left % 2 ? 0 : at) : 0), b + (at ? (left % 2 ? 0 : at) : 0) - d, w); left -= d;
  }
  const n = o.w; return lit(o, i => { const u = i * (s.w - 1) / (n - 1), k = Math.min(s.w - 2, Math.floor(u)); return L[k] + (L[k + 1] - L[k]) * (u - k); });
}

/* ---------- the field: the painted burl, laid new without its light, in patches ---------- */
function blur2(a, w, h, s) { const o = new Float32Array(a.length); for (let j = 0; j < h; j++) o.set(gauss1(a.subarray(j * w, (j + 1) * w), s), j * w); const c = new Float32Array(h); for (let i = 0; i < w; i++) { for (let j = 0; j < h; j++) c[j] = o[j * w + i]; const g = gauss1(c, s); for (let j = 0; j < h; j++) o[j * w + i] = g[j]; } return o; }
function field(p, w, h, seed) {
  const X0 = 150, Y0 = 160, S = p.cut(X0, Y0, 420, 548), n = S.w * S.h, Y = new Float32Array(n); for (let i = 0; i < n; i++) Y[i] = lum(S.d, i * 4);
  const B = blur2(Y, S.w, S.h, 34); for (let i = 0; i < n; i++) for (let q = 0; q < 3; q++) S.d[i * 4 + q] /= B[i];
  const P = 132, V = 44, st = P - V, nx = Math.ceil((w - V) / st), ny = Math.ceil((h - V) / st), o = new Pic(nx * st + V, ny * st + V), R = rnd(seed), used = [];
  for (let r = 0; r < ny; r++) for (let c = 0; c < nx; c++) {
    let best = [1e9]; for (let t = 0; t < 260; t++) {
      const sx = Math.floor(R() * (S.w - P)), sy = Math.floor(R() * (S.h - P)); let e = 0, m = 0;
      for (const [cx, cy, ux, uy] of used) { const near = Math.hypot(ux - c, uy - r) < 3.2, d = Math.hypot(cx - sx, cy - sy); if (near && d < 110) e += (110 - d) * 14; }        // no patch near another one from the same place
      for (let j = 0; j < P; j += 3) for (let i = 0; i < P; i += 3) { if (!((c && i < V) || (r && j < V))) continue; const k = ((r * st + j) * o.w + c * st + i) * 4, l = ((sy + j) * S.w + sx + i) * 4; for (let q = 0; q < 3; q++) e += (Math.sqrt(o.d[k + q]) - Math.sqrt(S.d[l + q])) ** 2; m++; if (e > best[0]) { j = P; break; } }
      if (e < best[0]) best = [e, sx, sy];
    }
    const [, sx, sy] = best, T = S.cut(sx, sy, P, P), diff = (i, j) => { let e = 0; const k = ((r * st + j) * o.w + c * st + i) * 4, l = (j * P + i) * 4; for (let q = 0; q < 3; q++) e += (Math.sqrt(o.d[k + q]) - Math.sqrt(T.d[l + q])) ** 2; return e + 1e-5; };
    const path = f => { const D = Array.from({ length: P }, () => new Float32Array(V)); for (let a = 0; a < P; a++) for (let b = 0; b < V; b++) { let m = 0; if (a) { m = 1e9; for (let q = -1; q <= 1; q++) if (b + q >= 0 && b + q < V) m = Math.min(m, D[a - 1][b + q]); } D[a][b] = m + f(a, b) + (b < 3 || b > V - 4 ? .5 : 0); } const o = []; let b = 0; for (let q = 1; q < V; q++) if (D[P - 1][q] < D[P - 1][b]) b = q; for (let a = P - 1; a >= 0; a--) { o[a] = b; if (a) { let n = b; for (let q = -1; q <= 1; q++) if (b + q >= 0 && b + q < V && D[a - 1][b + q] < D[a - 1][n]) n = b + q; b = n; } } return o; };
    const left = c ? path((a, b) => diff(b, a)) : null, top = r ? path((a, b) => diff(a, b)) : null;
    o.put(T, c * st, r * st, (i, j) => Math.min(left && i < V ? clamp((i - left[j]) / 5 + .5, 0, 1) : 1, top && j < V ? clamp((j - top[i]) / 5 + .5, 0, 1) : 1)); used.push([sx, sy, c, r]);
  }
  const light = (u, v) => { const x = u * (S.w - 1), y = v * (S.h - 1), i = Math.min(S.w - 2, x | 0), j = Math.min(S.h - 2, y | 0), f = x - i, g = y - j, k = j * S.w + i; return (B[k] * (1 - f) + B[k + 1] * f) * (1 - g) + (B[k + S.w] * (1 - f) + B[k + S.w + 1] * f) * g; };
  return { pic: o.cut(0, 0, w, h), light };
}

/* ---------- a board: links across, links down ---------- */
const CUT = 19, LINK = 276, JOIN = [498, 222];
const ROWS = { wood: [32, 49], carving: [49, 77], rope: [77, 117], ropeB: [712, 748], carvingB: [748, 775], woodB: [775, 787] };
function makeBoard(p, across, down, { dark = .5, calm = .55, seed = 5 } = {}) {
  const b = narrow(withoutGun(p), CUT), x0 = 60, x1 = 664, y0 = 28, y1 = 790, W0 = x1 - x0, H0 = y1 - y0, dx = LINK * across, dy = down.reduce((s, [b, a]) => s + b - a, 0), W = W0 + dx, H = H0 + dy, o = new Pic(W, H);
  const src = b.cut(x0, y0, W0, H0), inner = { x: 143 - x0, y: 107 - y0, w: 434 + dx, h: 622 + dy };
  // the field first, darker and calmer than on the pause board, for there is text on it
  const f = field(b, inner.w + 4, inner.h + 4, seed), q = [0, 0, 0]; let mean = [0, 0, 0]; for (let i = 0; i < f.pic.d.length; i += 4) for (let c = 0; c < 3; c++) mean[c] += f.pic.d[i + c]; mean = mean.map(v => v / (f.pic.w * f.pic.h));
  const shade = (i, j) => { const e = Math.min(i, j, inner.w - i, inner.h - j); return dark + (1 - dark) * (1 - sst(4, 34, e)); };
  for (let j = 0; j < f.pic.h; j++) for (let i = 0; i < f.pic.w; i++) { const k = (j * f.pic.w + i) * 4, l = f.light(i / f.pic.w, j / f.pic.h) * shade(i, j); for (let c = 0; c < 3; c++) f.pic.d[k + c] = mean[c] * Math.pow(f.pic.d[k + c] / mean[c], calm) * l; }
  o.put(f.pic, inner.x - 2, inner.y - 2);
  // the four sides: every ring of the frame is a strip of its own
  const X = v => v - x0, Yy = v => v - y0, side = (rows, opt) => longer(src.cut(0, Yy(rows[0]), W0, rows[1] - rows[0]), dx, X(150), X(570), opt), links = Array.from({ length: across }, (_, i) => [X(JOIN[0]) + 0, X(JOIN[1])]);
  const col = (cols, opt) => longer(src.cut(X(cols[0]), 0, cols[1] - cols[0], H0).turn(), dy, Yy(180), Yy(700), opt).turn();
  const vjoin = down.map(([b, a]) => [Yy(b), Yy(a)]);
  // sides, then top and bottom, then the four corners as they are painted
  o.put(col([60, 80]), 0, 0); o.put(col([80, 111]), X(80), 0); o.put(col([111, 150], { steps: vjoin }), X(111), 0, (i, j) => 1 - sst(31, 38, i));
  o.put(col([644, 664]), X(644) + dx, 0); o.put(col([609, 644]), X(609) + dx, 0); o.put(col([570, 609], { steps: vjoin }), X(570) + dx, 0, i => sst(1, 8, i));
  const band = (rows, y, opt, m) => o.put(side(rows, opt), 0, y, (i, j) => { const c = 57; return i < X(143) && i < 57 || i > W - 57 ? 0 : m ? m(i, j) : 1; });
  band(ROWS.wood, Yy(ROWS.wood[0])); band(ROWS.carving, Yy(ROWS.carving[0])); band(ROWS.rope, Yy(ROWS.rope[0]), { steps: links }, (i, j) => 1 - sst(29, 36, j));
  band(ROWS.woodB, Yy(ROWS.woodB[0]) + dy); band(ROWS.carvingB, Yy(ROWS.carvingB[0]) + dy); band(ROWS.ropeB, Yy(ROWS.ropeB[0]) + dy, { steps: links }, (i, j) => sst(5, 13, j));
  const corner = (cx, cy, tx, ty, w, h, m) => o.put(src.cut(cx, cy, w, h), tx, ty, m);
  const fan = (i, j) => { const x = i + x0, y = j + y0; if (x < 142 || y < 107) return (1 - sst(150, 170, x)) * 1 + sst(150, 170, x) * (y < 111 ? 1 : 0) || 0; return 1 - sst(-1, 5, Math.max(Math.hypot(Math.max(0, x - 158), Math.max(0, y - 128)) - 20, y - 152 + Math.max(0, x - 146) * .25)); };
  corner(0, 0, 0, 0, X(222), Yy(163), (i, j) => { const x = i + x0, y = j + y0; if (y < 108) return x < 218 ? 1 : 1 - sst(218, 222, x); if (x < 141) return y < 158 ? 1 : 1 - sst(158, 163, y); return fan(i, j); });
  const R = W0 - X(222); corner(R, 0, W - X(222), 0, X(222), Yy(163), (i, j) => { const x = x0 + X(222) - 1 - i, y = j + y0; if (y < 108) return x < 218 ? 1 : 1 - sst(218, 222, x); if (x < 141) return y < 158 ? 1 : 1 - sst(158, 163, y); return fan(X(222) - 1 - i, j); });
  const low = (i, j) => { const x = i + x0, y = j + 660; return y < 718 ? (x < 141 ? sst(660, 666, y) : 0) : y < 726 ? Math.max(x < 141 ? 1 : 0, sst(718, 726, y) * (1 - sst(150, 160, x))) : 1 - sst(150, 160, x); };
  corner(0, Yy(660), 0, Yy(660) + dy, X(160), y1 - 660, low); corner(W0 - X(160), Yy(660), W - X(160), Yy(660) + dy, X(160), y1 - 660, (i, j) => low(X(160) - 1 - i, j));
  // the outline as it is painted
  return { pic: o, x0: 64.5 - x0, y0: 32.5 - y0, inner };
}

/* ---------- the light of the lamp and of the orb on the frame ---------- */
/* Both stand behind the board and beside it. So they light what looks to their side: the round outer edge most of all,
 * then the slopes of the carving and the sides of the brass. Places are in pixels of the scene, z towards the eye. */
const SOURCES = {
  lamp: { x: 170, y: 282, z: -20, r: [165, 78, 150], power: 17, reach: 125, gleam: [1.9, .84, .12], wood: [[3.1, .47, .04], [2.85, .55, .05], [2.65, .62, .06], [2.55, .65, .07], [2.4, .69, .09], [2.1, .77, .13]],
    brass: [[3.84, .26, .002], [3.37, .40, .003], [2.96, .52, .009], [2.60, .62, .043], [2.20, .73, .109], [1.31, .96, .48]] },
  orb: { x: 1281, y: 283, z: -110, r: [98, 92, 98], power: 4.2, reach: 80, gleam: [.30, .72, 5.6], wood: Array(6).fill([.20, .55, 7.6]), brass: Array(6).fill([.24, .66, 6.6]) } };
const tone = (m, l) => { const t = clamp(Math.log2(l + 1e-5) / 2 + 5, 0, 4.999), i = t | 0; return [0, 1, 2].map(c => m[i][c] + (m[i + 1][c] - m[i][c]) * (t - i)); };
function shine(o, left, top) {
  const { w, h, d } = o, m = 4.5, R = 38.5, v = new Float32Array(w * h), pts = {};
  for (let i = 0; i < w * h; i++) v[i] = lum(d, i * 4);
  const soft = (a, s) => { const q = new Float32Array(w * h); for (let y = 0; y < h; y++) q.set(gauss1(a.subarray(y * w, y * w + w), s), y * w); const c = new Float32Array(h); for (let x = 0; x < w; x++) { for (let y = 0; y < h; y++) c[y] = q[y * w + x]; const e = gauss1(c, s); for (let y = 0; y < h; y++) q[y * w + x] = e[y]; } return q; };
  const fine = soft(v, .9), wide = soft(v, 7);
  for (const [k, s] of Object.entries(SOURCES)) {      // points of the glowing glass that the board does not hide
    pts[k] = []; for (let i = 0; i < 60; i++) { const z = 1 - 2 * (i + .5) / 60, a = i * 2.39996, q = Math.sqrt(1 - z * z), X = s.x + s.r[0] * q * Math.cos(a) - left, Y = s.y + s.r[1] * q * Math.sin(a) - top, Z = s.z + s.r[2] * z; if (X > m + 2 && X < w - m - 2) continue; pts[k].push([X, Y, Z]); }
  }
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = y * w + x, k = i * 4; if (!d[k + 3]) continue;
    const cx = clamp(x, m + R, w - 1 - m - R), cy = clamp(y, m + R, h - 1 - m - R), dx = x - cx, dy = y - cy, r = Math.hypot(dx, dy);
    let e, ux = 0, uy = 0;                              // how far it is to the outline, and where that is
    if (dx || dy) { e = R - r; ux = dx / r; uy = dy / r; } else { const a = [x - m, w - 1 - m - x, y - m, h - 1 - m - y], n = a.indexOf(Math.min(...a)); e = a[n]; ux = [-1, 1, 0, 0][n]; uy = [0, 0, -1, 1][n]; }
    if (uy > .5 && y > h - 90 || uy < -.5 && y < 100) { const s = uy > 0 ? [0, 10, 37, 51.5, 63, 200] : [0, 16.5, 44.5, 62.5, 74, 200], t = [0, 17, 45, 65.5, 79, 214]; let n = 0; while (n < 4 && e > s[n + 1]) n++; e = t[n] + (t[n + 1] - t[n]) * clamp((e - s[n]) / (s[n + 1] - s[n]), 0, 1); }      // these sides are painted narrower
    /* the text field stays as it is: above the lower brass and below the upper one the light ends on the rope */
    if (e > 81) continue; const inside = Math.abs(uy) > .5 ? 1 - sst(60, 70, e) : 1; if (!inside) continue;
    const rope = sst(49, 53, e) * (1 - sst(77, 81, e)), edge = 1 - sst(15, 18, e), carving = 1 - edge - sst(44, 48, e), brass = rope;
    let out = 0; if (e < 15) out = Math.pow(clamp(1 - e / 15, 0, 1), .8) * .99; else if (rope) out = clamp((65.5 - e) / 13.5, -1, 1) * .95 * rope;
    const gx = (fine[Math.min(w * h - 1, i + 1)] - fine[Math.max(0, i - 1)]) / (fine[i] + .006), gy = (fine[Math.min(w * h - 1, i + w)] - fine[Math.max(0, i - w)]) / (fine[i] + .006), g = carving > .5 ? 1.5 : rope > .5 ? .35 : .5;
    let nx = ux * out - clamp(gx * g, -.8, .8), ny = uy * out - clamp(gy * g, -.8, .8); const nn = Math.max(1, Math.hypot(nx, ny) / .985); nx /= nn; ny /= nn; const nz = Math.sqrt(1 - nx * nx - ny * ny);
    const tex = clamp((fine[i] * .5 + v[i] * .5 + .002) / (wide[i] + .004), .04, 2.6), groove = 1 - sst(43, 46, e) * (1 - sst(50, 54, e)) * .93 - sst(15, 17, e) * (1 - sst(18, 20, e)) * .5;
    for (const [name, s] of Object.entries(SOURCES)) {
      const P = pts[name]; if (!P.length) continue; let E = 0, G = 0;
      for (const [X, Y, Z] of P) { const a = X - x, b = Y - y, D = Math.sqrt(a * a + b * b + Z * Z), n = (nx * a + ny * b + nz * Z) / D; if (n <= 0) continue; const f = 1 / (1 + (D / s.reach) ** 3); E += n * f; const hx = a / D, hy = b / D, hz = Z / D + 1, H = Math.sqrt(hx * hx + hy * hy + hz * hz); G += f * Math.pow((nx * hx + ny * hy + nz * hz) / H, 26) * n; }
      E *= s.power / P.length; G *= s.power / P.length; if (E < 1e-4) continue;
      const open = (1 - carving * .3) * groove * inside, l = E * tex * (brass * .16 + (1 - brass) * .072) * open, q = G * tex * (brass > .5 ? .55 : .20) * open;
      const c1 = tone(s.wood, l), c2 = tone(s.brass, l); for (let c = 0; c < 3; c++) d[k + c] += l * (c1[c] + (c2[c] - c1[c]) * brass) + q * s.gleam[c];
    }
  }
  return o;
}

/* ---------- the two boards ---------- */
async function boards(plain) {
  const painted = Pic.of(await load(plain)), wide = makeBoard(painted, 2, [[493, 410], [493, 410]]), middle = makeBoard(painted, 1, []);
  return { "menu-board-wide.png": shine(wide.pic, 258, 24.5).canvas(), "menu-board-middle.png": shine(middle.pic, 396, 47).canvas() };
}
