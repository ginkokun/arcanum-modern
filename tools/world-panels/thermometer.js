/* The scale of the points of action, a thermometer that lies on a worn plate, and the target. Glass, liquid and
 * metal are painted at 4.8 pixels to a unit and come onto the sheet with two. The engine lays the
 * liquids between the plate and the glass, each cut to its length, and adds the marks and figures,
 * because their number differs from hero to hero. */
const thermometer = (() => {
  const SIDES = typeof SIDE === 'undefined' ? 0 : SIDE, Q = 4.8, LENGTH = 230, TUBE_HIGH = 11.8, PLATE = [252, 31], LID = 17;
  const METAL = [[178, 130, 58], [186, 108, 62], [136, 131, 123]], GLEAM = [[255, 222, 140], [255, 196, 140], [226, 226, 220]];
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t), step = (a, b, x) => { x = Math.min(1, Math.max(0, (x - a) / (b - a))); return x * x * (3 - 2 * x); };
  const rgba = (c, k, a = 1) => `rgba(${c.map(v => Math.min(255, Math.round(v * k))).join(',')},${a})`;
  function grain(seed) {
    const T = new Float32Array(65536); let s = seed * 7919 + 1; for (let i = 0; i < 65536; i++) { s = (s * 16807) % 2147483647; T[i] = s / 2147483647; }
    const v = (x, y) => { const X = Math.floor(x), Y = Math.floor(y), a = x - X, b = y - Y, u = a * a * (3 - 2 * a), w = b * b * (3 - 2 * b), q = (i, j) => T[((i & 255) << 8) | (j & 255)]; return (q(X, Y) * (1 - u) + q(X + 1, Y) * u) * (1 - w) + (q(X, Y + 1) * (1 - u) + q(X + 1, Y + 1) * u) * w; };
    return (x, y, o = 4) => { let r = 0, a = .5, n = 0; for (let i = 0; i < o; i++) { r += a * v(x, y); n += a; x = x * 2.03 + 17; y = y * 2.03 + 5; a *= .5; } return r / n; };
  }
  /* height and colour of every point under one light from the upper left, without gloss */
  function relief(W, H, at) {
    const c = canvas(W, H), g = c.getContext('2d'), im = g.createImageData(W, H), D = im.data, all = [], h = new Float32Array(W * H);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const r = at(x, y); all.push(r); h[y * W + x] = r ? r.h : 0; }
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const i = y * W + x, r = all[i]; if (!r) continue;
      let nx = -(h[y * W + Math.min(W - 1, x + 1)] - h[y * W + Math.max(0, x - 1)]) * .5, ny = -(h[Math.min(H - 1, y + 1) * W + x] - h[Math.max(0, y - 1) * W + x]) * .5, nz = 1;
      const m = Math.hypot(nx, ny, nz); nx /= m; ny /= m; nz /= m; const d = Math.max(0, nx * -.42 + ny * -.66 + nz * .62), s = Math.pow(Math.max(0, 2 * d * nz - .62), r.g || 10) * (r.s || 0), k = (.26 + d * 1.18) * (r.o ?? 1), gleam = r.gleam || GLEAM[r.side ?? SIDES];
      for (let j = 0; j < 3; j++) D[i * 4 + j] = Math.min(255, r.c[j] * k + s * gleam[j]); D[i * 4 + 3] = 255 * (r.a ?? 1);
    }
    g.putImageData(im, 0, 0); return c;
  }
  const SCRATCHES = [[22, 21, 9, .5], [61, 9, 13, 1.1], [88, 24, 16, -.25], [133, 20, 8, .9], [171, 25, 19, -.12], [203, 19, 7, .7], [228, 26, 12, -.5]];
  function plate() {
    const W = Math.round(PLATE[0] * Q), H = Math.round(PLATE[1] * Q), n1 = grain(5), n2 = grain(23), B = METAL[SIDES], light = mix(B, GLEAM[SIDES], .55), rad = H * .12;
    return relief(W, H, (x, y) => {
      const ex = Math.min(x, W - 1 - x), ey = Math.min(y, H - 1 - y); if (ex < rad && ey < rad && Math.hypot(rad - ex, rad - ey) > rad) return null;
      const e = Math.min(ex, ey), brushed = .5 + .32 * (n1(x / 22, y * 1.3, 3) - .5); let n = .5 + (.35 * n2(x / 34, y / 22, 4) + .65 * n2(x / 9, y / 9, 3) - .5) * 1.25;
      const u = step(H * .40, H * .56, y) * step(0, Q * 3, e); n = n * (1 - .72 * u) + .66 * .72 * u;                        // where the figures stand it is rubbed even
      let c = mix(mix(B, [44, 30, 17], .66), B, (.16 + .50 * step(.28, .80, n) * (.7 + .6 * brushed)) * (.45 + .55 * step(0, Q * 2.4, e)));
      for (const [a, b, l, t] of SCRATCHES) { const u = (x / Q - a) * Math.cos(t) + (y / Q - b) * Math.sin(t), v = Math.abs(-(x / Q - a) * Math.sin(t) + (y / Q - b) * Math.cos(t)); if (u > 0 && u < l && v < .16) c = mix(c, light, .42 * (1 - u / l)); }
      if (SIDES === 2) c = c.map(v => v * .93);
      return { h: (Math.min(1, e / 5) * 5 + (brushed - .5) * 1.5) * 1.15, c, s: .08 * step(.4, .8, n) };
    });
  }
  /* turned metal: the two clips and the index */
  function block(w, h, x, round, side) {
    const W = Math.round(w * Q), H = Math.round(h * Q), n1 = grain(31), B = METAL[side];
    return relief(W, H, (i, j) => {
      const v = j / H * 2 - 1, n = .5 + (.5 * n1(i / 60 + x, j / 5, 3) + .5 * n1(i / 9 + x + 50, j / 9, 3) - .5) * 1.2, ex = Math.min(i, W - 1 - i), ey = Math.min(j, H - 1 - j), R = Math.min(W, H) * round; if (ex < R && ey < R && Math.hypot(R - ex, R - ey) > R) return null;
      return { h: Math.sqrt(Math.max(0, 1 - v * v)) * H * .42 + (n - .5) * 1.6, c: mix(mix(B, [44, 30, 17], .62), B, .12 + .8 * step(.28, .78, n)), s: .16, g: 8, side };
    });
  }
  /* The target of a shooting gallery: cast iron in a turned rim, its old paint worn and dented by shots. */
  const DENTS = [[.52, -.38, .07], [-.6, .2, .055], [.2, .66, .06], [-.3, -.62, .05], [.7, .24, .045], [-.16, .44, .04], [.38, -.72, .035], [-.74, -.24, .04], [.05, -.8, .045]];
  const GROOVES = [.50, .67, .83], PAINT = [[27, 22, 18], [98, 32, 22], [62, 54, 41], [92, 30, 21]];
  function iron(size) {
    const N = Math.round(size * Q), R = N / 2, n1 = grain(3), n2 = grain(11), B = METAL[SIDES];
    return relief(N, N, (px, py) => {
      const x = (px + .5 - R) / R, y = (py + .5 - R) / R, r = Math.hypot(x, y); if (r > .995) return null;
      const n = n1(x * 9 + 20, y * 9 + 20, 4), m = n2(x * 26 + 40, y * 26 + 40, 3);
      if (r > .845) { const t = (r - .845) / .15, w = step(.35, .75, n); return { h: Math.sin(Math.min(1, t) * Math.PI) * N * .026 + m * 1.6, c: mix(mix(B, [52, 36, 20], .55), B, .25 + .75 * w), s: .16 * w, g: 9, a: step(.995, .98, r), o: .72 + .28 * step(0, .25, t) }; }
      const q = r / .845, edge = Math.min(...GROOVES.map(k => Math.abs(q - k))); let h = (m - .5) * 3.4 + (n - .5) * 5 + Math.cos(q * 1.2) * 5, bare = 0;
      for (const k of GROOVES) h -= Math.exp(-(((q - k) / .016) ** 2)) * 6.5;
      for (const [a, b, d] of DENTS) { const e = Math.hypot(x / .845 - a, y / .845 - b) / d; if (e < 1.7) { h += Math.exp(-(((e - 1.1) / .25) ** 2)) * 2.4 - Math.exp(-e * e * 1.8) * 9; bare = Math.max(bare, step(1.35, .5, e + (m - .5) * .7)); } }
      const wear = step(.50, .66, n * .72 + m * .28 + (.05 - Math.min(.05, edge)) * 3), metal = mix([38, 34, 31], [62, 40, 27], step(.4, .7, n2(x * 5 + 3, y * 5 + 9, 3)));
      return { h: h - wear * 1.5, c: mix(mix(PAINT[GROOVES.filter(k => q >= k).length], metal, wear * .92), [92, 87, 80], bare * .7), s: .05 + .10 * bare, g: 9, gleam: [255, 232, 190], o: (step(1, .86, q) * .45 + .55) * (1 - .28 * step(.15, -.9, y - .25 * q)) }; // the rim throws its shade
    });
  }
  const down = (g, list) => (y0, y1) => shades(g, [0, y0, 0, y1], list);
  const bore = (g, W, H) => { g.fillStyle = down(g, [[0, '#3a342b'], [.05, '#15100b'], [.16, '#0b0805'], [.5, '#14100b'], [.74, '#272018'], [.9, '#17120d'], [1, '#2f291f']])(0, H); g.fillRect(0, 0, W, H); };
  /* wall rims, round shading, the light of a window that breaks off, darker ends by the clips */
  function front(g, W, H) {
    let seed = 7; const some = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    g.fillStyle = down(g, [[0, 'rgba(0,0,0,.5)'], [.03, 'rgba(206,198,178,.34)'], [.085, 'rgba(206,198,178,.10)'], [.1, 'rgba(0,0,0,.42)'], [.2, 'rgba(0,0,0,.10)'], [.5, 'rgba(0,0,0,0)'], [.86, 'rgba(0,0,0,.10)'], [.915, 'rgba(0,0,0,.45)'], [.93, 'rgba(206,198,178,.10)'], [.97, 'rgba(206,198,178,.26)'], [1, 'rgba(0,0,0,.5)']])(0, H); g.fillRect(0, 0, W, H);
    for (const [a, b, h, k] of [[.02, .57, .075, .34], [.585, .97, .075, .27], [.03, .97, .2, .08]]) { g.save(); g.filter = `blur(${H * .018}px)`; g.fillStyle = shades(g, [W * a, 0, W * b, 0], [[0, 'rgba(255,244,222,0)'], [.12, `rgba(255,244,222,${k})`], [.8, `rgba(255,244,222,${k * .8})`], [1, 'rgba(255,244,222,0)']]); g.fillRect(W * a, H * .2, W * (b - a), H * h); g.restore(); }
    g.strokeStyle = 'rgba(255,244,222,.10)'; g.lineWidth = H * .02; for (let k = 0; k < 7; k++) { const x = some() * W, y = H * (.25 + some() * .5); g.beginPath(); g.moveTo(x, y); g.lineTo(x + H * (.3 + some() * .5), y - H * (.1 + some() * .25)); g.stroke(); }
    for (const [e, d] of [[0, 1], [W, -1]]) { g.fillStyle = shades(g, [e, 0, e + d * H * .75, 0], [[0, 'rgba(0,0,0,.62)'], [.4, 'rgba(0,0,0,.2)'], [1, 'rgba(0,0,0,0)']]); g.fillRect(0, 0, W, H); }
  }
  /* a picture of w by h units with an edge for its shade, drawn in units of 4.8 pixels and brought to two */
  function small(w, h, edge, draw) {
    const big = canvas((w + edge) * Q, (h + edge) * Q), g = big.getContext('2d'); g.translate(edge / 2 * Q, edge / 2 * Q); draw(g);
    const c = canvas(Math.round(w * 2) + edge * 2, Math.round(h * 2) + edge * 2), s = c.getContext('2d'); s.imageSmoothingQuality = 'high'; s.drawImage(big, 0, 0, c.width, c.height); c.edge = edge; return c;
  }
  const shaded = (g, [colour, blur, x, y], draw) => { g.save(); g.shadowColor = colour; g.shadowBlur = blur * 4; g.shadowOffsetX = x * 4; g.shadowOffsetY = y * 4; draw(); g.restore(); };
  const tube = (g, x, w, draw) => { const c = canvas(w * Q, TUBE_HIGH * Q); draw(c.getContext('2d'), c.width, c.height); g.drawImage(c, x * Q, 2.2 * Q); };
  return {
    scale: () => small(...PLATE, 8, g => {
      shaded(g, ['rgba(0,0,0,.8)', 5, 1, 2], () => g.drawImage(plate(), 0, 0));
      shaded(g, ['rgba(0,0,0,.6)', 2.5, 0, 1], () => { g.fillStyle = '#0a0704'; g.fillRect(8 * Q, 3.2 * Q, (LENGTH + 6) * Q, (TUBE_HIGH - 1.5) * Q); });
      tube(g, 8, LENGTH + 6, (q, W, H) => { bore(q, W, H); front(q, W, H); }); tube(g, 11, LENGTH, bore);
    }),
    scale_glass: () => small(PLATE[0], LID, 4, g => {
      tube(g, 11, LENGTH, front);
      for (const x of [4, 11 + LENGTH]) shaded(g, ['rgba(0,0,0,.75)', 4, 1, 2], () => g.drawImage(block(7, 13.8, x + 580, .2, SIDES), x * Q, 1.2 * Q));
      g.fillStyle = shades(g, [(8 + LENGTH) * Q, 0, (11 + LENGTH) * Q, 0], [[0, 'rgba(8,5,3,0)'], [.7, 'rgba(8,5,3,.75)'], [1, 'rgba(8,5,3,.9)']]); g.fillRect((8 + LENGTH) * Q, 2.4 * Q, 3 * Q, 11.4 * Q);
    }),
    target: () => small(96, 96, 20, g => {
      shaded(g, ['rgba(0,0,0,.85)', 9, 2, 4], () => g.drawImage(iron(96), 0, 0, 96 * Q, 96 * Q));
      /* a dark breath behind the chance */
      const c = 48 * Q, q = g.createRadialGradient(c, c, 0, c, c, c * .6); q.addColorStop(0, 'rgba(8,5,3,.72)'); q.addColorStop(.6, 'rgba(8,5,3,.5)'); q.addColorStop(1, 'rgba(8,5,3,0)');
      g.translate(0, c * .45); g.scale(1, .55); g.fillStyle = q; g.beginPath(); g.arc(c, c, c * .68, 0, 7); g.fill();
    }),
    /* where a sign of what lowers the chance sits on the rim */
    target_seat: () => small(26, 26, 2, g => {
      const W = 26 * Q, n1 = grain(47), B = METAL[SIDES]; g.fillStyle = 'rgba(0,0,0,.65)'; g.beginPath(); g.arc(W / 2, W / 2, 13.2 * Q, 0, 7); g.fill();
      g.drawImage(relief(Math.round(W), Math.round(W), (x, y) => {
        const a = (x + .5) / Q - 13, b = (y + .5) / Q - 13, r = Math.hypot(a, b), n = n1(x / 14, y / 14, 4), t = (r - 10) / 2.8; if (r > 12.8) return null;
        return t < 0 ? { h: 0, c: [26, 15, 8], o: .72 + .28 * step(10, 7, r) } : { h: Math.sin(t * Math.PI) * 6 + n, c: mix(mix(B, [52, 36, 20], .55), B, .1 + .55 * step(.35, .75, n)), s: .07, g: 9, o: .86, a: step(12.8, 12.4, r) };
      }), 0, 0);
    }),
    /* the metal behind a figure, rubbed bright by fingers */
    scale_rubbed: () => { const c = canvas(40, 26), g = c.getContext('2d'); g.fillStyle = shades(g, [0, 0, 40, 0], [[0, 'rgba(0,0,0,0)'], [.1, 'rgba(0,0,0,.12)'], [.26, 'rgba(0,0,0,.92)'], [.5, '#000'], [.74, 'rgba(0,0,0,.92)'], [.9, 'rgba(0,0,0,.12)'], [1, 'rgba(0,0,0,0)']]); g.fillRect(0, 0, 40, 26); g.globalCompositeOperation = 'source-in'; g.fillStyle = rgba(mix(METAL[SIDES], GLEAM[SIDES], .34), .99, .62); g.fillRect(0, 0, 40, 26); return c; },
    liquid: colour => () => small(LENGTH, TUBE_HIGH, 0, g => {
      const W = LENGTH * Q, H = TUBE_HIGH * Q, wall = H * .085, inner = H - 2 * wall; let seed = 7; const some = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      g.beginPath(); g.rect(0, wall, W, inner); g.clip(); g.fillStyle = down(g, [[0, rgba(colour, .26)], [.1, rgba(colour, .5)], [.3, rgba(colour, .74)], [.55, rgba(colour, .95)], [.74, rgba(colour, 1.2)], [.88, rgba(colour, .86)], [1, rgba(colour, .34)]])(wall, H - wall); g.fillRect(0, 0, W, H);
      for (let k = 0; k < W / 40; k++) { const x = some() * W, y = wall + inner * (.2 + some() * .7), R = H * (.3 + some() * .7), s = g.createRadialGradient(x, y, 0, x, y, R); s.addColorStop(0, some() < .5 ? 'rgba(0,0,0,.07)' : rgba(colour, 1.4, .08)); s.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = s; g.fillRect(0, 0, W, H); }
      g.fillStyle = 'rgba(255,236,214,.5)'; for (let k = 0; k < 9; k++) { g.beginPath(); g.arc(some() * W, wall + inner * (.25 + some() * .5), H * (.018 + some() * .022), 0, 7); g.fill(); }
    }),
    /* what is missing: red hatching in the empty glass, and a band of it on the plate below */
    scale_missing: () => small(LENGTH, 15.4, 0, g => {
      const W = LENGTH * Q, H = TUBE_HIGH * Q, wall = H * .085; g.save(); g.beginPath(); g.rect(0, wall, W, H - 2 * wall); g.clip();
      g.fillStyle = down(g, [[0, 'rgba(168,40,32,.3)'], [.7, 'rgba(168,40,32,.62)'], [1, 'rgba(168,40,32,.34)']])(wall, H - wall); g.fillRect(0, 0, W, H);
      g.strokeStyle = down(g, [[0, 'rgba(214,116,90,.12)'], [.3, 'rgba(214,116,90,.38)'], [.72, 'rgba(214,116,90,.5)'], [1, 'rgba(214,116,90,.14)']])(wall, H - wall); g.lineWidth = H * .06; for (let t = -H; t < W + H; t += H * .36) { g.beginPath(); g.moveTo(t, H); g.lineTo(t + H, 0); g.stroke(); } g.restore();
      g.beginPath(); g.rect(0, 12.6 * Q, W, 2.8 * Q); g.clip(); g.fillStyle = 'rgba(40,24,15,.7)'; g.fillRect(0, 0, W, 16 * Q); g.strokeStyle = 'rgba(158,40,27,.94)'; g.lineWidth = Q * 1.9 / 2 / Math.SQRT2; for (let t = 0; t < W + 20 * Q; t += Q * 1.9) { g.beginPath(); g.moveTo(t, 0); g.lineTo(t - 20 * Q, 20 * Q); g.stroke(); }
    }),
    /* the end of a liquid that no index covers */
    scale_brim: () => small(3, TUBE_HIGH, 0, g => { const H = TUBE_HIGH * Q, b = H * .13, x = 2 * Q, wall = H * .085; g.strokeStyle = 'rgba(255,234,204,.95)'; g.lineWidth = H * .085; g.beginPath(); g.rect(0, wall, 3 * Q, H - 2 * wall); g.clip(); g.beginPath(); g.moveTo(x - b * .55, wall); g.quadraticCurveTo(x + b * .45, H / 2, x - b * .55, H - wall); g.stroke(); }),
    scale_index: () => small(3, 14, 4, g => { shaded(g, ['rgba(0,0,0,.75)', 4, 1, 2], () => g.drawImage(block(3, 14, 600, .35, 2), 0, 0)); g.fillStyle = 'rgba(255,250,236,.55)'; g.fillRect(.9 * Q, 2 * Q, .85 * Q, 8.4 * Q); }),
    scale_point: () => small(6.6, 4.6, 4, g => shaded(g, ['rgba(0,0,0,.95)', 3, 0, 1], () => g.drawImage(relief(34, 28, (i, j) => { const u = Math.abs(i + .5 - 17) / 17, v = j / 28; return u > 1 - v ? null : { h: (1 - v - u) * 16, c: [214, 210, 198], s: .16, g: 9, a: step(0, .10, 1 - v - u), side: 0 }; }), 0, 0, 6.6 * Q, 4.6 * Q))),
  };
})();
