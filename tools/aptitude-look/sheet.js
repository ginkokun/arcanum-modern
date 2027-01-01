/* The finish of the character sheet for somebody who leans to technology or to magick. Read after finish.js and
 * after hero.js of ../game-hero, whose pieces it stands on. Two kinds of places:
 *   on a piece of the sheet and on the wood between them: units of the old sheet, 800 x 400, as in hero.js;
 *   on the case, on the black field and beside the key that closes: units of the bench. They do not grow with the sheet.
 * A picture is laid by its origin: left and top are counted from there, in pixels of the picture. */
const PIXEL = UP / U;

/* ---- a stretch of the window ---- */
/* [left, top, w, h] in pixels around the origin, which is the place ox, oy of the sheet */
function stretch([left, top, w, h], ox = 0, oy = 0) {
  K = 2 * PIXEL; HM = null; const T = new Kit(w / PIXEL, h / PIXEL, K); wearMap(T.w, T.h, 71); T.left = left; T.top = top;
  T.at = (x, y, ...r) => [(x - ox) * S - left / PIXEL, (y - oy) * S - top / PIXEL, ...r.map(v => v * S)];
  /* a piece may stand with one end outside */
  T.part = o => { const [x, y, w, h] = o.box; return x + w <= 0 || y + h <= 0 || x >= T.w || y >= T.h ? T : Kit.prototype.part.call(T, o); };
  T.by = (x, y) => [x - left / PIXEL, y - top / PIXEL];
  T.lay = (name, x, y) => { const q = T.at(x, y); OX = -q[0] / U; OY = -q[1] / U; PIECES[name][3](T); };
  return T;
}
const wooden = (...a) => { const T = stretch(...a); T.part({ box: [0, 0, T.w, T.h], draw: rr(-2, -2, T.w + 4, T.h + 4, 0), z: 5.8, prof: P.flat(0), m: walnut({ gain: 1.02, calm: 1, x: 371, y: 120.7 }) }); return T; };
/* the brass let into the right side of the case */
const rail = T => { const [x] = T.at(809, 0); T.part({ box: [x - 14, 0, 12, T.h], draw: rr(x - 11.66, -9, 6.2, T.h + 18, 0), z: 9, prof: P.rail(3.6, 3.1), m: brass({ x: 78 }) }); };

const rows = [];
const put = (owner, layer, step, picture, left, top) => rows.push({ owner, layer, step, picture, left, top });
const crop = (owner, layer, step, c, left, top, light) => { for (const b of boxes(c, light)) put(owner, layer, step, cutout(c, b), b[0] + left, b[1] + top); };
/* draws what belongs to a step and takes it off the stretch: what lies still, what lies over the films, and the light */
function take(T, owner, step, draw, { over, lamps } = {}) {
  at(step, draw); T.render(PIXEL); crop(owner, 'LAID', step, T.fittings(step), T.left, T.top);
  if (over) crop(owner, 'ABOVE', step, T.fittings(step, true), T.left, T.top);
  if (lamps) crop(owner, 'LIT', step, T.light(step, lamps), T.left, T.top, true);
}

/* ---- shapes ---- */
/* a lamp that lies behind a number: two threads near its edges, and no gleam in the middle, where the number is read */
function numberLamp(T, x, y, w, h, z) {
  const across = b => (b - y) / h * 2 - 1;
  T.part({
    box: pad(x, y, w, h), draw: rr(x, y, w, h, 2.6), z, prof: (d, a, b) => { const u = across(b); return h * .5 * Math.sqrt(Math.max(.02, 1 - u * u)) + 2; },
    m: (M, a, b) => { const n = fbm(a * .2, b * .2, 3); M.d = [.016 + .012 * n, .0095 + .006 * n, .005]; M.f = [.05, .05, .05]; M.r = .16 + .15 * n; M.s = 1.5 * (1 - .97 * ss(-.02, .08, (a - x) / w) * ss(1.02, .92, (a - x) / w)); },
    glow: (a, b) => {
      const u = across(b), v = (a - x) / w, e = ss(.06, .16, v) * ss(.94, .84, v); let wire = 0, haze = 0;
      for (const c of [-.78, .78]) { const q = Math.abs(u - c - .08 * Math.sin(v * TAU * w / 3.4)) * h / 2; wire += Math.exp(-((q / .50) ** 2)) * e; haze += Math.exp(-((q / (h * .20)) ** 2)) * (.35 + .65 * e); }
      const k = .55 * (1 - .8 * ss(.16, .34, v) * ss(.84, .66, v)); return [(1.7 * wire + .13 * haze + .02) * k, (.66 * wire + .040 * haze + .005) * k, (.11 * wire + .004 * haze) * k];
    },
  });
}
/* the same glass full of blue mist */
function numberMist(T, x, y, w, h, z) {
  T.part({
    box: pad(x, y, w, h), draw: rr(x, y, w, h, 2.6), z, prof: (d, a, b) => { const u = clamp((b - y) / h * 2 - 1, -1, 1); return h * .5 * Math.sqrt(Math.max(.02, 1 - u * u)) + 1; },
    m: (M, a, b) => { const n = fbm(a * .2, b * .2, 3); M.d = [.004, .007, .030]; M.f = [.05, .05, .055]; M.r = .14 + .12 * n; M.s = 1.5 * (1 - .97 * ss(-.02, .08, (a - x) / w) * ss(1.02, .92, (a - x) / w)); },
    glow: (a, b) => { const u = (b - y) / h * 2 - 1, v = (a - x) / w, e = ss(0, .10, v) * ss(1, .90, v), q = (.20 + 1.05 * ss(.34, .70, fbm(a * .07 + 3, b * .10, 5))) * (1 - .92 * Math.exp(-((u / .85) ** 2))) * (1 - .35 * u * u) * e + .10; return [.010 * q, .055 * q, .80 * q]; },
  });
}
/* both number glasses are held by two rings; where the light comes from */
const held = (T, y, m) => { for (const e of [-1, 1]) { const [x, t, h] = T.at(770 + e * 15.6, y - 10.5, 21); barrel(T, x - 3.4, t, 6.8, h, 9, m({ x: e * 9 }), { high: 5.1, up: .5 }); } };
const twoLamps = (T, y, i, c) => [761, 779].map(x => { const [a, b] = T.at(x, y); return { x: a, y: b, z: 44, r: 150, s: 46, i, c }; });
/* a coupling on a horizontal pipe */
function coupling(T, x, y) {
  barrel(T, x - 4.6, y - 6.4, 9.2, 12.8, 12, cop({ x: x * .7, y, age: .45 }), { lies: true, up: 1, round: 1.2 });
  for (const e of [-1, 1]) barrel(T, x + e * 4.6 - 1.3, y - 7.6, 2.6, 15.2, 12, cop({ x: x + e * 9, age: .7 }), { lies: true, up: 1.6, round: .8 });
}
/* a straight upright pipe with its collars: [place, how much wider than the pipe, length, metal] */
function pipe(T, x, y0, y1, r, z, collars) {
  const B = pad(x - 2 * r, y0 - 4, 4 * r, y1 - y0 + 8);
  T.part({ box: B, draw: g => { g.lineCap = 'butt'; g.lineWidth = 2 * r; g.beginPath(); g.moveTo(x, y0); g.lineTo(x, y1); g.stroke(); }, z, prof: P.round(r * 1.25, r), m: cop({ x: x * .3, y: y0 * .7, age: .62 }) });
  for (const [t, wider, length, m = cop] of collars) { const R = r * wider, y = y0 + (y1 - y0) * t; T.part({ box: B, draw: rr(x - R, y - length / 2, 2 * R, length, 0), z, prof: (d, a) => { const u = clamp((a - x) / R, -1, 1); return R * 1.25 * Math.sqrt(Math.max(.02, 1 - u * u)) - Math.max(0, 1 - d / .7) * .9; }, m: m({ x: x * 3, y, age: .45 }) }); }
}
/* a line cut into metal with a little light in it */
const cutLine = (T, box, draw, glow) => T.part({ box, draw, z: { cut: 0 }, follow: true, carved: true, prof: d => -.7 * Math.min(1, d / .5), m: lacquer([.008, .010, .022], { r: .5, s: .3 }), glow: () => glow });
/* a leaf of silver with its vein */
function leaf(T, x, y, a, l, w, m) {
  const B = pad(x - l, y - l, 2 * l, 2 * l); T.part({ box: B, draw: thorn(x, y, a, l, w), z: 'on', prof: P.round(w * .75, w * .5), m });
  T.part({ box: B, draw: g => { g.lineWidth = .55; g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.cos(a) * l * .8, y + Math.sin(a) * l * .8); g.stroke(); }, z: { cut: 0 }, follow: true, prof: () => -.35, m: lacquer([.012, .013, .017], { r: .8, s: .2 }) });
}
/* two strands twisted round each other, with thorns */
function twine(T, x0, x1, y, wave, w, n, z) {
  const B = [Math.min(x0, x1) - 8, y - wave - 8, Math.abs(x1 - x0) + 16, 2 * wave + 16], way = x1 > x0 ? 1 : -1;
  for (const e of [1, -1]) for (let i = 0; i < n; i++) {
    const line = []; for (let k = 0; k <= 24; k++) { const t = (i + k / 24) / n; line.push([x0 + (x1 - x0) * t, y + e * wave * Math.sin(t * Math.PI * n)]); }
    T.part({ box: B, draw: cord(line, w), z: z + ((i + (e > 0 ? 0 : 1)) % 2 ? 1.3 : 0), prof: P.round(w * 1.3, w), m: silver({ x: x0 + i * 7, y: e * 30, age: .66 }) });
  }
  for (let i = 1; i < n; i += 2) {
    const x = x0 + (x1 - x0) * i / n; for (const e of [-1, 1]) T.part({ box: B, draw: thorn(x, y + e * .6, (way > 0 ? 0 : Math.PI) + e * way * .42, 7.2, 2.6), z: z + 1.6, prof: P.round(1.5, 1.1), m: silver({ x: x + e * 9, age: .55 }) });
    T.rivet(x, y, 1.5, silver({ x, age: .3 }));
  }
}
/* a cut blue stone with light inside */
const stoneLight = (u, v, a, b, k) => { const n = fbm(a * .16 + 5, b * .16, 4), side = u < -.34 ? .62 : u > .34 ? .40 : 1, line = Math.exp(-((Math.abs(Math.abs(u) - .34) / .045) ** 2)) * .5, q = k * (side * (.28 + 1.15 * ss(.34, .72, n)) + line) * (.35 + .65 * ss(1.05, .1, Math.abs(v))); return [.022 * q + .016 * q * q, .085 * q + .030 * q * q, .80 * q]; };
/* a ball in the hand of talons, in a ring of silver */
function held_ball(T, x, y, r, z, age) {
  T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r), at: [x, y, r], z, prof: P.round(3, 2.4), m: silver({ x, age }) }); ball(T, x, y, r * .74, z + 2); talons(T, x, y, r, z + 11);
}

/* ---- the corners and the edges of the case ---- */
const CASE = [600, 370], PLATE = 70, INSIDE = 13;
const CORNERS = [[0, 0], [1, 0], [0, 1], [1, 1]];
function edges() {
  const T = stretch([0, 0, ...CASE]), { w, h } = T, lamps = []; T.casing(0, 0, w, h, { seed: 71, gain: 1.02 });
  const c = PLATE, e = INSIDE, mine = (right, low, draw) => g => { g.translate(right ? w : 0, low ? h : 0); g.scale(right ? -1 : 1, low ? -1 : 1); draw(g); };
  const copper_ = g => { g.beginPath(); for (const q of [[1, 8], [8, 1], [c, 1], [c - 5, e + 5], [e + 16, e + 5], [e + 5, e + 16], [e + 5, c - 5], [1, c]]) g.lineTo(...q); g.closePath(); g.fill(); };
  const silver_ = g => { g.beginPath(); g.moveTo(1, 8); g.lineTo(8, 1); g.lineTo(c - 6, 1); g.quadraticCurveTo(c + 2, 6, c - 2, 11); g.quadraticCurveTo(c - 16, e + 2, e + 26, e + 5); g.quadraticCurveTo(e + 8, e + 8, e + 5, e + 26); g.quadraticCurveTo(e + 2, c - 16, 11, c - 2); g.quadraticCurveTo(6, c + 2, 1, c - 6); g.closePath(); g.fill(); };
  const sprig = g => { g.lineWidth = 1.3; for (const turned of [0, 1]) { g.save(); if (turned) g.transform(0, 1, 1, 0, 0, 0); g.beginPath(); g.moveTo(25, 9); g.bezierCurveTo(36, 3, 46, 13, 60, 6); g.stroke(); thorn(33, 8, -.35, 10, 2.6)(g); thorn(43, 9, .55, 8, 2.2)(g); g.restore(); } };
  at(2, () => {
    for (const [right, low] of CORNERS) {
      const q = (a, b) => [right ? w - a : a, low ? h - b : b], B = [right ? w - c - 4 : 0, low ? h - c - 4 : 0, c + 4, c + 4];
      T.part({ box: B, draw: mine(right, low, TECHNOLOGY ? copper_ : silver_), z: 13, prof: P.round(3.4, 2), m: TECHNOLOGY ? iron({ x: right * 40, y: low * 30, rust: .5 }) : silver({ x: right * 40, y: low * 30, age: .7 }) });
      if (TECHNOLOGY) { nut(T, ...q(14, 14), 5.6, cop({ age: .25, x: right * 9 }), .3); for (const [a, b] of [[36, 9.5], [9.5, 36], [58, 9.5], [9.5, 58]]) T.rivet(...q(a, b), 2.9, cop({ age: .3, x: a + low * 9 })); continue; }
      cutLine(T, B, mine(right, low, sprig), [.006, .024, .20]); const [x, y] = q(17, 17), r = 13.5;
      T.part({ box: pad(x - r, y - r, 2 * r, 2 * r), draw: disc(x, y, r), at: [x, y, r], z: 16, prof: P.round(3.6, 2.6), m: silver({ age: .7, x: right * 9 }) }); ball(T, x, y, r * .78, 17); talons(T, x, y, r, 25); lamps.push({ x, y, z: 38, r: 104, s: 26, i: 5.6, c: BLUE });
    }
  });
  /* the middle of the upper and of the lower edge; the same nut all around, and a crest on each */
  const [mx, rim] = [CASE[0] / 2, 12], middle = low => [mx / PIXEL, (low ? CASE[1] - rim : rim) / PIXEL];
  at(5, () => {
    if (TECHNOLOGY) { nut(T, ...middle(0), 2.5, cop({ x: 72, age: .3 }), 1); return; }
    for (const low of [0, 1]) {
      const [x, y] = middle(low), B = pad(x - 13, y - 7, 26, 14), oval = (a, b) => g => { g.beginPath(); g.ellipse(x, y, a, b, 0, 0, 7); g.fill(); }; for (const e of [-1, 1]) twine(T, x + e * 10, x + e * 96, y, 2.2, 1.9, 4, 13);
      T.part({ box: B, draw: oval(12, 6.6), z: 13, prof: P.round(3.4, 2.2), m: silver({ y }) });
      T.part({ box: B, draw: oval(8.2, 3.9), z: 16, prof: P.dome(3, 4), m: M => { M.d = [.004, .007, .03]; M.f = [.05, .05, .055]; M.r = .14; M.s = 1.5; }, glow: (a, b) => stoneLight((a - x) / 9, (b - y) / 6, a, b, .8) });
    }
  });
  T.render(PIXEL); const [plates, over, light] = [T.fittings(2), T.fittings(2, true), TECHNOLOGY ? null : T.light(2, lamps)], [half, tall] = [CASE[0] / 2, CASE[1] / 2];
  CORNERS.forEach(([right, low], i) => {
    const x = right * half, y = low * tall, one = c => painted(half, tall, g => g.drawImage(c, -x, -y)), left = right ? -half : 0, top = low ? -tall : 0;
    crop('LOOK_CORNER + ' + i, 'LAID', 2, one(plates), left, top); if (!light) return; crop('LOOK_CORNER + ' + i, 'ABOVE', 2, one(over), left, top); crop('LOOK_CORNER + ' + i, 'LIT', 2, one(light), left, top, true);
  });
  const crests = T.fittings(5), glow = T.light(5, []);
  for (const low of TECHNOLOGY ? [0] : [0, 1]) {
    const one = c => painted(CASE[0], tall, g => g.drawImage(c, 0, -low * tall)), from = [-mx, low * tall - (low ? CASE[1] - rim : rim)];
    crop(TECHNOLOGY ? 'LOOK_NUT' : 'LOOK_CREST + ' + low, 'LAID', 5, one(crests), ...from); if (!TECHNOLOGY) crop('LOOK_CREST + ' + low, 'LIT', 5, one(glow), ...from, 'lines');
  }
}

/* ---- on the pieces ---- */
const SCALE = [743, 66], PANEL = [503, 63, 236.5, 326], FRAMES = { NAMES: [115, 7, 371, 87.6, [.33, .62, .84]], TABLE: [18.5, 277, 466, 113, [.14, .5, .86]] }, WORKS = row => [512.8, 123.8 + 66.1 * row, 218.4, 62];
/* The same light on the frame of a skill: that frame lies on the panel with the skills alone. */
function onFrame(T, owner, step, draw, lamps, row) {
  at(step, draw); T.render(PIXEL); const c = T.light(step, lamps), frame = T.at(...WORKS(row)).map(v => v * PIXEL);
  crop(owner, 'LIT', step, painted(c.width, c.height, g => { g.beginPath(); g.rect(...frame); g.clip(); g.drawImage(c, 0, 0); }), T.left, T.top, true);
}
/* the glass behind a number of the scale: the lower one is a lamp, in the upper one blue mist hangs */
function number() {
  const y = TECHNOLOGY ? 375 : 76, row = TECHNOLOGY ? 3 : 0;
  for (const framed of [false, true]) {
    const T = wooden([-142, TECHNOLOGY ? 500 : -142, 296, 300], ...SCALE), lamps = twoLamps(T, y, TECHNOLOGY ? 3.6 : 3.4, TECHNOLOGY ? AMBER : BLUE), glass = T.at(755.5, y - 9, 29, 18);
    const draw = () => { (TECHNOLOGY ? numberLamp : numberMist)(T, ...glass, 9); held(T, y, TECHNOLOGY ? o => cop({ ...o, age: .5 }) : silver); };
    rail(T); T.lay('panel', ...PANEL); if (framed) T.lay('frame', ...WORKS(row)); T.lay('scale', ...SCALE);
    if (framed) onFrame(T, 'LOOK_LAMP_FRAME', 1, draw, lamps, row); else take(T, 'HERO_SCALE', 1, draw, { lamps });
  }
}
/* the steel of the panel: rivets, or stems cut into it */
function steelwork() {
  const T = wooden([-20, -20, 589, 797], ...PANEL), [x, y, w, h] = T.at(...PANEL); T.lay('panel', ...PANEL);
  /* the frame of the last skill leaves a narrow strip of steel for the lower row, and the card of a discipline or a scheme for both sides */
  if (TECHNOLOGY) return take(T, 'HERO_PANEL', 3, () => {
    for (let i = 0; i <= 12; i++) for (const q of [x + 5.2, x + w - 5.2]) T.rivet(q, y + 30 + i * (h - 60) / 12, 2.3, cop({ age: .35, x: i * 9 }));
    for (let i = 0; i <= 9; i++) { T.rivet(x + 40 + i * (w - 80) / 9, y + 8.5, 2.9, cop({ age: .35, x: i * 7 })); T.rivet(x + 40 + i * (w - 80) / 9, y + h - 5.2, 2.3, cop({ age: .35, x: i * 7 })); }
  });
  const stem = (x0, y0, x1, y1, n) => cutLine(T, [Math.min(x0, x1) - 10, Math.min(y0, y1) - 10, Math.abs(x1 - x0) + 20, Math.abs(y1 - y0) + 20], g => {
    const l = Math.hypot(x1 - x0, y1 - y0), ux = (x1 - x0) / l, uy = (y1 - y0) / l, on = (t, v) => [x0 + (x1 - x0) * t - uy * v, y0 + (y1 - y0) * t + ux * v];
    g.lineWidth = 1.25; g.beginPath(); for (let i = 0; i <= 160; i++) g.lineTo(...on(i / 160, 2.1 * Math.sin(i / 160 * n * Math.PI))); g.stroke(); for (let i = 0; i < n; i++) { const e = i % 2 ? -1 : 1; thorn(...on((i + .5) / n, e * 2.1), Math.atan2(uy, ux) - e * .5, 8.5, 2.4)(g); }
  }, [.0045, .017, .135]);
  take(T, 'HERO_PANEL', 3, () => { for (const q of [x + 9, x + w - 9]) stem(q, y + h - 30, q, y + 30, 22); stem(x + 34, y + 9, x + w / 2 - 10, y + 9, 8); stem(x + w - 34, y + 9, x + w / 2 + 10, y + 9, 8); }, { lamps: [] });
}
/* the old frames: couplings sit on their pipes, or leaves grow out of their loops */
function framework(name) {
  const [fx, fy, fw, fh, places] = FRAMES[name], T = wooden([-30, -30, Math.round(fw * S * PIXEL) + 60, Math.round(fh * S * PIXEL) + 60], fx, fy), [x, y, w, h] = T.at(fx, fy, fw, fh); T.lay(name.toLowerCase(), fx, fy);
  if (TECHNOLOGY) return take(T, 'HERO_' + name, 4, () => { const axis = CURL.top[0][1]; for (const t of places) for (const q of [y + axis, y + h + axis]) coupling(T, x + w * t, q); });
  take(T, 'HERO_' + name, 4, () => {
    for (const right of [0, 1]) {
      const on = (line, i, low) => { const [a, b] = line[i]; return [right ? x + w - a : x + a, low ? y + h - (CURL.height - b) : y + b]; }; let n = 0;
      const grow = (line, i, turn, l, wide, low) => { const a = on(line, Math.max(0, i - 1), low), b = on(line, Math.min(line.length - 1, i + 1), low); leaf(T, ...on(line, i, low), Math.atan2(b[1] - a[1], b[0] - a[0]) + turn * (right ? -1 : 1), l, wide, silver({ x: i * 19 + right * 40, y: n++ * 7, age: .55 })); };
      const { top, loop, foot } = CURL; grow(loop, 7, .75, 12, 3.8); grow(loop, 9, -.70, 11, 3.6); grow(loop, 5, -.65, 12, 3.8); grow(loop, 1, -.60, 12, 3.6); grow(top, 4, .55, 13, 4); grow(top, 7, -.55, 13, 4); grow(foot, 3, -.6, 12, 3.8, 1); grow(foot, 7, .7, 12, 3.8, 1); grow(foot, 5, .5, 10, 3.4, 1);
      T.rivet(...on(loop, 10), 2.5, silver({ age: .3 })); T.rivet(...on(foot, 0, 1), 2.3, silver({ age: .3 }));
    }
  });
}
/* three stems between the columns, from 112 to 260 of the sheet: pipes, or roots that climb */
const STEMS = [116, 257, 399.5];
function stems() {
  STEMS.forEach((place, i) => {
    const T = wooden([-30, -14, 60, 372], place, 112), [x, y0] = T.at(place, 112), y1 = T.at(place, 260)[1];
    take(T, 'LOOK_STEM + ' + i, 3, () => TECHNOLOGY
      ? pipe(T, x, y0, y1, 3.9, 14, [[.02, 1.7, 5, iron], [.264, 1.4, 3], [.342, 1.4, 3], [.66, 1.4, 3], [.742, 1.4, 3], [.98, 1.7, 5, iron]])
      : root(T, [[x, y1], [x + .01, (y0 + y1) / 2], [x, y0]], 2.5, 2.0, 11, 14, { thorns: 6, length: 10 }));
  });
}
/* a coupling on the upper and one on the lower rim of the black field */
function field() {
  const T = wooden([-60, -20, 120, 200]), [x, y] = T.by(0, 0), h = 160 / PIXEL, e = 6.5; T.window(x - 80, y + e, 160, h - 2 * e, { t: e, r: 3, h: 4.6, deep: 5 });
  at(4, () => { coupling(T, x, y + e / 2); coupling(T, x, y + h - e / 2); }); T.render(PIXEL); const c = T.fittings(4);
  for (const low of [0, 1]) crop('LOOK_COUPLING + ' + low, 'LAID', 4, painted(120, 100, g => g.drawImage(c, 0, -100 * low)), -60, low ? 80 - 160 : -20);
}
/* the works behind a skill: no wheels but roots, and two balls that shine */
const BALLS = [[[120, 10, 9], [154, 11, 6.5]], [[114, 10, 9], [147, 10, 6.5]], [[126, 11, 9], [158, 9, 6.5]], [[117, 10, 9], [151, 11, 6.5]]];
function rooted(kind) {
  const made = piece('frame'), g = made.picture.getContext('2d'), k = PIXEL, rim = (EDGE + 3.6 / U) * UP, wall = WALL * k, B = [0, 0, MW * S + 2 * WALL, MH * S + 2 * WALL], on = (a, b) => [WALL + a * S, WALL + b * S], f = v => kind & 1 ? MW - v : v;
  K = 2 * k; wearMap(B[2], B[3], 31 + kind); const T = new Kit(B[2], B[3], K), at_ = (a, b) => on(f(a), b), lamps = [];
  const tube = (x, y, w, h, r, m, z, lies) => T.part({ box: pad(...on(x, y), w * S, h * S), draw: rr(...on(x, y), w * S, h * S, 1), z, prof: (d, a, b) => { const v = lies ? (b - WALL - y * S) / (h * S) : (a - WALL - x * S) / (w * S); return r * S * Math.sqrt(Math.max(0, 1 - (2 * v - 1) ** 2)); }, m });
  T.part({ box: B, draw: rr(...B, 0), z: 15, prof: P.flat(0), m: steel() }); T.part({ box: B, draw: rr(WALL, WALL, MW * S, MH * S, 1), z: 0, prof: P.flat(0), m: lacquer([.008, .007, .006], { r: .6, s: .3 }) });
  at(3, () => {
    root(T, [at_(-3, 9), at_(40, 13), at_(80, 6), at_(122, 12), at_(165, 6), at_(217, 11)], 3, 2.5, 18, 2, { thorns: 13, length: 11 }); root(T, [at_(-3, 18), at_(50, 6), at_(98, 16), at_(150, 10), at_(217, 17)], 1.9, 1.6, 20, 1, { thorns: 9, length: 9 });
    for (const q of [22, 68, 186]) root(T, [at_(q, 11), at_(q + 3, 26), at_(q - 3, 44), at_(q + 2, 58)], 1.9, 1.5, 7, 1, { thorns: 4, length: 8 });
    for (const [a, b, r] of BALLS[kind]) { const [x, y] = on(a, b); held_ball(T, x, y, r * S, 6, .8); lamps.push({ x, y, z: 30, r: 120, s: 24, i: 6, c: BLUE }); }
  });
  tube(43, 26.5, 130, 22, 10, lacquer([.004, .004, .004], { r: .4, s: .2 }), 4, true);
  for (const e of [0, 1]) { tube(e ? 170.5 : 40.5, 24.5, 5.4, 26.5, 12.6, brass({ x: e * 30 }), 4, true); tube(e ? 169 : 43.6, 23.4, 2.6, 28.6, 13.8, oldBrass(), 4, true); }
  T.part({ box: B, draw: rr(...on(42, 50), 132 * S, 5.6 * S, 1), z: 11, prof: P.round(2.6, 1.4), m: brass({ x: kind * 31, y: 5, age: .7 }) });
  for (let i = 1; i < 5; i++) T.part({ box: B, draw: rr(...on(42 + i * 26.4 - .25, 50), .5 * S, 5.6 * S, 0), z: { cut: 0 }, prof: () => -1.2, m: oldBrass({ age: 1 }) });
  for (let i = 0; i < 5; i++) T.screw(...on(55.2 + i * 26.4, 52.8), 1.25 * S, brass({ age: .5 }), i * 1.3 + kind);
  const c = T.render(k), w = MW * S * k, h = MH * S * k, left = Math.round(rim - wall) - made.edge, inner = v => painted(v.width, v.height, q => { q.beginPath(); q.rect(wall, wall, w, h); q.clip(); q.drawImage(v, 0, 0); });
  g.drawImage(c, wall, wall, w, h, rim, rim, w, h); put('HERO_WORKS0 + ' + kind, 'LAID', 3, made.picture, -made.edge, -made.edge);
  crop('HERO_WORKS0 + ' + kind, 'ABOVE', 3, inner(T.fittings(3, true)), left, left); crop('HERO_WORKS0 + ' + kind, 'LIT', 3, inner(T.light(3, lamps)), left, left, true);
}

/* ---- beside the key that closes: the governor of a steam engine, or a large ball ---- */
/* Its middle on the sheet while the letters are as large as usual. Later it stays where it is from the key and from the corner. */
const ENGINE = [725.7, 424];
const SIDE_ROOT = [[104, 18], [84, 24], [64, 14], [50, -2], [38, -4]];
function largeBall() { for (const framed of [false, true]) largeBallOn(framed); }
function largeBallOn(framed) {
  const T = wooden([-260, -300, 454, 420], ...ENGINE), [x, y] = T.by(0, 0), R = 42, B = pad(x - R, y - R, 2 * R, 2 * R), circle = []; rail(T); T.lay('panel', ...PANEL); if (framed) T.lay('frame', ...WORKS(3)); T.window(x - 420, y - 40, 300, 149, { t: 6.5, r: 3, h: 4.6, deep: 5 });
  T.part({ box: pad(x - 105, y + 57.6, 210, 57), draw: rr(x - 105, y + 57.6, 210, 57, 4), z: 'on', prof: P.round(4, 3), m: brass({ x: 5 }) });
  for (let i = 0; i <= 30; i++) { const a = i * TAU / 30 + .1; circle.push([x + Math.cos(a) * R * .89, y + Math.sin(a) * R * .89]); }
  const lamps = [{ x, y, z: 58, r: 210, s: 56, i: 7.4, c: BLUE }], draw = () => {
    T.part({ box: B, draw: disc(x, y, R * .97), at: [x, y, R * .97], z: 5, prof: P.round(6, 5), m: silver({ age: .9 }) }); root(T, circle, 2.7, 1.9, 30, 9, { thorns: 0 }); ball(T, x, y, R * .80, 9); talons(T, x, y, R, 32);
    for (const e of [-1, 1]) root(T, SIDE_ROOT.map(([a, b]) => [x + e * a, y + b]), 2.9, 2.4, 11, 6, { thorns: 7, length: 11 });
  };
  if (framed) onFrame(T, 'LOOK_ENGINE_FRAME', 4, draw, lamps, 3); else take(T, 'LOOK_ENGINE', 4, draw, { over: true, lamps });
}

/* ---- films ---- */
async function sheetFilms(pictures) {
  const [engine, ball_] = [['governor_0', 'governor_16', 'governor_32'], ['ball']].map(l => TECHNOLOGY === (l.length > 1) ? Promise.all(l.map(n => load(pictures[n]))) : null);
  if (TECHNOLOGY) {
    const turning = await engine, still = await load(pictures.governor), w = 250 * PIXEL, h = 116 * PIXEL;
    crop('LOOK_ENGINE', 'LAID', 4, painted(Math.ceil(w), Math.ceil(h), g => { g.imageSmoothingQuality = 'high'; g.drawImage(still, 0, 0, w, h); }), -w / 2, -h / 2);
    put('LOOK_GOVERNOR', 'FILM', 4, film(48, 12, 164, 127, (g, i, ...to) => g.drawImage(...cellOf(turning[i / 16 | 0], 8, 2, i % 16), ...to)), 0, 0); return;
  }
  const [turning] = await ball_;
  put('LOOK_SPHERE', 'FILM', 4, film(96, 16, 100, 100, (g, i, ...to) => g.drawImage(...cellOf(turning, 12, 8, i), ...to)), 0, 0); put('LOOK_PEARL', 'FILM', 2, film(96, 24, 32, 32, (g, i, ...to) => g.drawImage(...cellOf(turning, 12, 8, i), ...to)), 0, 0);
  put('LOOK_SPARK', 'FILM', 1, dot(), 0, 0);
  put('LOOK_DARK', 'FILM', 1, painted(64, 64, g => { const c = g.createRadialGradient(32, 32, 0, 32, 32, 32); for (const [t, a] of [[0, .88], [.75, .80], [1, 0]]) c.addColorStop(t, `rgba(1,2,10,${a})`); g.fillStyle = c; g.fillRect(0, 0, 64, 64); }), 0, 0);
}

/* ---- pages ---- */
/* what one page makes */
async function makeSheet(name, pictures) {
  await craft([]); // the old pictures that the signs are cut from
  if (/^works/.test(name)) rooted(+name[5]); else if (FRAMES[name]) framework(name); else await ({ edges, number, steelwork, stems, field, largeBall, films: () => sheetFilms(pictures) })[name]();
  return pack({ rows });
}
/* the pieces of one page in the wood and metal of the side; the works keep their brass until roots take their place */
async function toned(names) { const made = await craft(names); delete made.places; return made; }
/* lays pictures where the plain ones lie: [name, left, top] */
async function again(places, w, h, pictures, name) { const c = blank(w, h), g = c.getContext('2d'); for (const [n, x, y] of places) g.drawImage(await load(pictures[n]), x, y); return { [name]: c }; }
/* one sheet and the lines of its table */
async function finishSheet(list, pictures) {
  const side = TECHNOLOGY ? 'technology' : 'magick', c = await packed(list, pictures), n = v => Number.isInteger(v) ? String(v) : v.toFixed(1) + 'f';
  const row = s => `    { ${[s.owner, 'LOOK_' + s.layer, s.step, s.x, s.y, s.image.width, s.image.height, n(s.left), n(s.top)].join(', ')} },`;
  return { [`aptitude-${side}-sheet.png`]: c, height: String(c.height), table: `static const SheetLook ${side}_sheet[] = {\n${list.map(row).join('\n')}\n};\n` };
}
