/* What lies in the case of a letter, a book, a newspaper, a telegram and a plaque. These are the large
 * things: one pixel of a picture is one of the accepted drawing at 1920x1080, as in the case itself.
 * parts.js has the materials, fittings.js the paper of rags. No word stands on any of them. */
function leather(col) {
  return (M, ux, uy, cav) => {
    const a = vn(ux * 1.5, uy * 1.5), b = vn(ux * 3.3 + 9, uy * 3.3), n = fbm(ux * .03, uy * .03, 4), w = ss(.1, .8, -cav);
    M.d = col.map((c, k) => mix(c * (.55 + .7 * n) * (.8 + .4 * a), [.16, .075, .04][k], w * .45)); M.f = [.04, .04, .04]; M.r = .72 + .2 * n; M.s = .35;
    M.bx += (vn(ux * 1.5 + .3, uy * 1.5) - a) * .55 + (vn(ux * 3.3 + 9.3, uy * 3.3) - b) * .35; M.by += (vn(ux * 1.5, uy * 1.5 + .3) - a) * .55 + (vn(ux * 3.3 + 9, uy * 3.3 + .3) - b) * .35;
  };
}
const thread = col => (M, ux, uy) => { const f = .6 + .6 * vn(ux * 2.2, uy * 2.2); M.d = col.map(c => c * f); M.f = [.04, .04, .04]; M.r = .9; M.s = .3; };
/* ten stitches along the edge of the leather; the engine lays as many of these pieces as the edge needs */
const stitches = down => T => T.part({
  box: pad(...p(0, 0, down ? 4 : 98, down ? 98 : 4)), z: { cut: 0 }, follow: true, prof: () => .55, m: thread([.115, .078, .043]),
  draw: g => { for (let i = 0; i < 10; i++) { const [a, b] = p(2, i * 9.8 + 1.4), [c, d] = p(2, i * 9.8 + 7.2); g.beginPath(); g.moveTo(...down ? [a, b] : [b, a]); g.lineTo(...down ? [c, d] : [d, c]); g.lineWidth = 1.5; g.stroke(); } },
});
/* a corner of the pad: the letter is tucked under it, that is why it does not slide */
const holder = (right, low) => T => {
  const s = 66, X = v => right ? s - v : v, Y = v => low ? s - v : v, box = pad(...p(0, 0, s, s));
  T.part({ box, draw: area([p(X(1), Y(1)), p(X(s - 1), Y(1)), p(X(1), Y(s - 1))]), z: 'on', prof: P.round(2.6, 2), m: leather([.031, .0170, .0098]) });
  T.part({ box, draw: g => { trace(g, [p(X(s - 16), Y(8)), p(X(8), Y(s - 16))]); g.lineWidth = 1.3; g.setLineDash([4.2, 4]); g.stroke(); }, z: { cut: 0 }, follow: true, prof: () => .5, m: thread([.13, .088, .05]) });
};

/* the edge of an old sheet: it wanders in slow waves, with small tears between them */
function torn(x, y, w, h, seed) {
  const off = (at, side) => vn(at * .035, seed + side * 7) * 1.5 + vn(at * .16, seed + side * 7 + 3) * .9 + Math.max(0, vn(at * .3, seed + side * 7 + 5) - .72) * 5;
  return g => {
    const n = 420, wear = (at, all) => 2.4 * Math.exp(-Math.min(at, all - at) / 2.2); g.beginPath();
    for (let i = 0; i <= n; i++) { const t = w * i / n; g.lineTo(x + t, y + off(t, 0) + wear(t, w)); } for (let i = 0; i <= n; i++) { const t = h * i / n; g.lineTo(x + w - off(t, 1) - wear(t, h), y + t); }
    for (let i = n; i >= 0; i--) { const t = w * i / n; g.lineTo(x + t, y + h - off(t, 2) - wear(t, w)); } for (let i = n; i >= 0; i--) { const t = h * i / n; g.lineTo(x + off(t, 3) + wear(t, h), y + t); } g.closePath(); g.fill();
  };
}
/* the open book: red leather with brass corners, the block of its leaves, and two pages that rise from its back */
function book(T) {
  const W = 1548, H = 954, c = p(0, 0, W, H), b = p(10, 6, W - 20, H - 21), [back] = p(W / 2, 0);
  T.part({ box: pad(...c), draw: rr(...c, 9), z: 'on', prof: P.round(7, 5), m: leather([.034, .0085, .0065]) });
  for (const [x, y, a] of [[c[0], c[1], 0], [c[0] + c[2], c[1], 1], [c[0] + c[2], c[1] + c[3], 2], [c[0], c[1] + c[3], 3]]) T.part({
    box: [x - 50, y - 50, 100, 100], z: 16, prof: P.round(2, 1.6), m: brass({ x: a * 30, age: .7 }), draw: g => {
      g.translate(x, y); g.rotate(a * Math.PI / 2); g.beginPath(); g.moveTo(1, 9); g.quadraticCurveTo(1, 1, 9, 1); g.lineTo(40, 1); g.quadraticCurveTo(34, 12, 24, 14); g.quadraticCurveTo(14, 18, 12, 28); g.quadraticCurveTo(10, 36, 1, 42); g.closePath(); g.fill();
    },
  });
  const cut = rag(...b, 5, [.36, .285, .18]);
  T.part({
    box: pad(...b), draw: rr(...b, 3), z: 15, prof: (d, x) => Math.min(1, d / 10) * 9 * ss(0, 30, Math.abs(x - back)) + .35 * Math.sin(d * 5.2) * ss(10, 8, d),
    m: (M, x, y, cav) => { cut(M, x, y, cav); const d = Math.min(x - b[0], b[0] + b[2] - x, y - b[1], b[1] + b[3] - y), l = (.62 + .38 * vn(d * 2.6, x * .004 + y * .004)) * (1 - .72 * Math.exp(-Math.abs(x - back) / 16)); M.d = M.d.map(v => v * l); },
  });
  for (const side of [-1, 1]) {
    const [x, y, w, h] = p(side < 0 ? 21 : W / 2, 14, W / 2 - 21, H - 38), q = rag(x, y, w, h, side + 27, [.44, .375, .265], side > 0);
    T.part({
      box: pad(x, y, w, h, 3), draw: rr(x, y, w, h, .6), z: 15, prof: (d, ux) => { const t = Math.abs(ux - back) / w; return 1 + 10.5 * Math.pow(1 - Math.exp(-t * 14), .8) + 3.4 * Math.sin(Math.min(1, t) * Math.PI); },
      m: (M, ux, uy, cav) => { q(M, ux, uy, cav); const a = Math.abs(ux - back), k = 1 - .62 * Math.exp(-a / 9) - .27 * Math.exp(-a / 60); M.d = M.d.map(v => v * k); },
    });
  }
}
/* the plaque: a cast iron plate, hardly scratched, with a raised rim and a fine line in it, held by four screws */
function plaque(T, w, h) {
  const b = p(0, 0, w, h), e = 10, box = pad(...b), iron = o => metal([.074, .083, .094], { dark: [.0105, .0118, .0132], rough: .80, age: .40, spots: .22, rust: .018, ...o }), rim = o => metal([.150, .163, .178], { dark: [.0105, .0113, .0122], rough: .68, age: .66, spots: .3, rust: .03, ...o });
  T.part({ box, draw: rr(...b, 10), z: 'on', prof: P.round(7, 4), m: iron({ x: 5 }) });
  T.part({ box, draw: frameOf(b[0] + e, b[1] + e, b[2] - 2 * e, b[3] - 2 * e, 8, 6), z: 'on', prof: P.round(3.6, 3.4), m: rim({ x: 50 }) });
  T.part({ box, draw: frameOf(b[0] + e + 13, b[1] + e + 13, b[2] - 2 * e - 26, b[3] - 2 * e - 26, 2.4, 3), z: 'on', prof: P.round(1.5, 1.2), m: rim({ x: 90 }) });
  for (const [x, y, a] of [[52, 50, .5], [w - 52, 50, 2.1], [52, h - 50, 1.2], [w - 52, h - 50, 2.8]]) { const t = p(x, y, 14); T.part({ box: pad(t[0] - t[2], t[1] - t[2], 2 * t[2], 2 * t[2]), draw: disc(...t), at: t, z: 'on', prof: P.round(3, 3), m: rim({ x, y }) }); T.screw(t[0], t[1], t[2] * .68, brass({ x, age: .6 }), a); }
}
/* A fold in a sheet: a rubbed dark line that wanders a little, a light one beside it, and a soft shade.
 * It is laid over the paper, so it has only what the fold takes from the light and what it adds. */
function fold(length) {
  const wide = 28, c = document.createElement('canvas'); c.width = length; c.height = wide; const g = c.getContext('2d'), im = g.createImageData(c.width, c.height);
  for (let i = 0; i < length; i++) for (let j = 0; j < wide; j++) {
    const at = i * U, off = (j + .5 - wide / 2) * U - (fbm(at * .05, 11, 3) - .5) * 1.6, e = Math.abs(off), rub = .5 + vn(at * .8, 3);
    const light = Math.pow((1 - .30 * Math.exp(-e / 1.1) * rub - .10 * Math.exp(-e / 7)) * (1 + .10 * Math.exp(-Math.abs(off - 1.5) / .9)), 1 / 2.2), end = Math.min(1, (Math.min(i, length - 1 - i) + 1) / 5) * ss(wide / 2 * U, wide / 2 * U - 3, e);
    const o = (j * c.width + i) * 4, dark = light < 1; im.data.set(dark ? [52, 32, 12] : [255, 246, 220], o); im.data[o + 3] = 255 * end * (dark ? (1 - light) * 1.25 : (light - 1) * 2) + .5;
  }
  g.putImageData(im, 0, 0); return c;
}
/* Printer's ink: the row of lozenges around the form of a telegram, ten to a piece, and the ornament under a heading. */
function printed(w, h, draw) { const c = document.createElement('canvas'), k = 4, f = document.createElement('canvas'); c.width = w * k; c.height = h * k; const g = c.getContext('2d'); g.scale(k, k); g.strokeStyle = g.fillStyle = '#3b2c1c'; g.lineJoin = 'miter'; draw(g); f.width = w; f.height = h; const s = f.getContext('2d'); s.imageSmoothingQuality = 'high'; s.drawImage(c, 0, 0, w, h); return f; }
const lozenge = (g, x, y, a, b) => trace(g, [[x - a, y], [x, y - b], [x + a, y], [x, y + b]], true);
const lozenges = down => printed(down ? 14 : 130, down ? 130 : 14, g => { g.lineWidth = 1.3; for (let i = 0; i < 10; i++) { const at = i * 13 + 6.5; lozenge(g, down ? 7 : at, down ? at : 7, 4.4, 4.4); g.stroke(); } });

/* The engine lays the middle of a piece again and again: where it begins, it goes over into what follows it. */
function repeating(canvas, from, length, fade) {
  const g = canvas.getContext('2d'), own = g.getImageData(from - fade, 0, 2 * fade, canvas.height), next = g.getImageData(from - fade + length, 0, 2 * fade, canvas.height);
  for (let i = 0; i < own.data.length; i++) own.data[i] = mix(own.data[i], next.data[i], 1 - Math.abs((i >> 2) % (2 * fade) - fade) / fade) + .5;
  g.putImageData(own, from - fade, 0);
}
/* the paper of a small note has no dark edge: there is no room for it beside the letters */
const slip = q => rag(q[0] - 30, q[1] - 30, q[2] + 60, q[3] + 60, 11, [.455, .385, .260]);
const point = (T, up) => T.part({ box: pad(...p(0, 0, 22, 13), 2), draw: area(up ? [p(0, 13), p(11, 0), p(22, 13)] : [p(0, 0), p(22, 0), p(11, 13)]), z: 'on', prof: () => 1.4, m: slip(p(-90, up ? 0 : -291, 650, 304)) });

/* width, height, what keeps its shape at each end, and how it is made */
const PAPERS = {
  book: [1548, 954, all(90), book],
  sheet: [1120, 938, all(60), T => { const q = p(0, 0, 1120, 938); T.part({ box: pad(...q, 4), draw: torn(...q, 81), z: 'on', prof: (e, ux, uy) => 1.6 + .9 * Math.sin((ux - q[0]) / q[2] * 5 + 1) * Math.sin((uy - q[1]) / q[3] * 4), m: rag(...q, 11, [.455, .385, .260]) }); }],
  plaque: [876, 918, all(90), T => plaque(T, 876, 918), .22],
  pad: [448, 950, all(40), T => well(T, 0, 0, 448, 950, { ...MAIN, deep: 4.4, fill: leather([.0245, .0150, .0092]) })],
  holder_left: [66, 66, all(0), holder(0, 0)], holder_right: [66, 66, all(0), holder(1, 0)], holder_low_left: [66, 66, all(0), holder(0, 1)], holder_low_right: [66, 66, all(0), holder(1, 1)],
  stitch: [98, 4, all(0), stitches(0)], stitch_down: [4, 98, all(0), stitches(1)],
  fold: [1100, 28, [8, 0, 8, 0], () => fold(1100)],
  lozenges: [130, 14, all(0), () => lozenges(false)], lozenges_down: [14, 130, all(0), () => lozenges(true)],
  /* a note on the map, and the point with which it shows its place */
  slip: [650, 304, all(20), T => { const q = p(0, 0, 650, 304); T.part({ box: pad(...q, 4), draw: torn(...q, 23), z: 'on', prof: () => 1.4, m: slip(q) }); }],
  point: [22, 13, all(0), T => point(T, false)], point_up: [22, 13, all(0), T => point(T, true)],
  ornament: [16, 10, all(0), () => printed(16, 10, g => { lozenge(g, 8, 5, 8, 4.6); g.fill(); })],
};
async function makePapers(names) {
  const made = {}, places = {};
  for (const name of names) {
    const [w, h, ends, draw, wear = 1] = PAPERS[name], place = { name, edge: 0, w, h, ends };
    if (draw.length) {
      const e = EDGE; K = 2 / U; OX = OY = -e; HM = null; const T = new Kit((w + 2 * e) * U, (h + 2 * e) * U, K); wearMap(T.w, T.h, 11 + name.length * 7 + name.charCodeAt(0), wear);
      T.part({ box: [0, 0, T.w, T.h], draw: rr(-2, -2, T.w + 4, T.h + 4, 0), z: 5.8, prof: P.flat(0), m: bare }); draw(T); made[name] = T.render(1 / U); place.edge = e;
      if (name === 'pad') repeating(made[name], e + ends[0], w - 2 * ends[0], 24);
    } else made[name] = draw();
    places[name] = place;
  }
  return { ...made, places: JSON.stringify(places) };
}
