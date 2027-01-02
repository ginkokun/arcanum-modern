/* The finish of the panels for a hero who leans to technology or to magick. It is drawn on the
 * same panels (../world-panels/panels.js) with the same light, in three kinds of pictures:
 *   tone     the same places in another wood and metal;
 *   fittings what is added at one of five steps, with the shade right beside it;
 *   light    what the lamps of a step add to everything around them.
 * SIDE is 1 for technology and 2 for magick. Places on the bottom panel are halves of the
 * 2080x436 picture, as in bottomPanel; places on the top panel are those of topPanel. */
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
  /* the frame of the slot, below the thin line of brass; the wheels in it are a film */
  at(2, () => {
    const [x, y, w, h] = [68.5, 20, 36, 64];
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
      ball(T, x, y, q, 15);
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
      nut(T, ...tp(a, b), 4.4 * U, cop({ x: a, age: .2 }), a);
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
      ball(T, x, y, q, 15);
    });
    return { x, y, z: 26, r: 58, s: 15, i: 4.4, c: BLUE };
  }) };
}

/* ---- pictures ---- */
const PX = 2 / HALF;   // pixels of the picture of the bottom panel in one of its halves

/* needle of a gauge: white, the engine gives it its colour; then the cap in its middle with the light on the glass */
const DIAL = 25.4, NEEDLE = [3.4, DIAL * .64 + 5.5];
const needle = soft => painted(Math.ceil(NEEDLE[0] * PX), Math.ceil(NEEDLE[1] * PX), g => { g.filter = soft ? 'blur(1.1px)' : 'none'; g.scale(PX, PX); g.translate(NEEDLE[0] / 2, DIAL * .64 + .5); g.fillStyle = '#fff'; g.beginPath(); g.moveTo(-1.2, 4.5); g.lineTo(-.35, -DIAL * .64); g.lineTo(.35, -DIAL * .64); g.lineTo(1.2, 4.5); g.fill(); });
const cap = () => painted(2 * Math.ceil(DIAL * .8 * PX), 2 * Math.ceil(DIAL * .8 * PX), g => {
  g.translate(Math.ceil(DIAL * .8 * PX), Math.ceil(DIAL * .8 * PX)); g.scale(PX, PX);
  const c = g.createRadialGradient(-1, -1.2, .3, 0, 0, 3); c.addColorStop(0, '#c98a55'); c.addColorStop(1, '#3a1b0c'); g.fillStyle = c; g.beginPath(); g.arc(0, 0, 2.9, 0, 7); g.fill();
  g.beginPath(); g.arc(0, 0, DIAL * .79, 0, 7); g.clip(); g.fillStyle = shades(g, [-DIAL * .5, -DIAL * .7, DIAL * .1, DIAL * .1], [[0, 'rgba(255,240,210,.20)'], [1, 'rgba(255,240,210,0)']]); g.beginPath(); g.ellipse(-DIAL * .18, -DIAL * .36, DIAL * .62, DIAL * .36, -.6, 0, 7); g.fill();
});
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
    const made = PAINTED[name] ? flat(name, PAINTED[name]()) : panel(name, art), { edge } = made, T = bench, id = 'PANEL_' + name.toUpperCase();
    /* as large as its place on world-panels.png, which may be one pixel more than what was drawn */
    const picture = painted(made.w + 2 * edge, made.h + 2 * edge, g => g.drawImage(made.picture, 0, 0));
    const put = (list, c, more, light) => { for (const b of boxes(c, light)) list.push({ panel: id, picture: cutout(c, b), left: b[0] - edge, top: b[1] - edge, ...more }); };
    still.push({ panel: id, step: 0, picture, left: -edge, top: -edge }); if (!fitted) continue;
    const top = name === 'top', scale = top ? FINE / U : PX;
    /* the faces lie in their collars while the light is drawn */
    const rounds = top ? [['face_blank', ...tp(39, 45)]] : FACES.map((n, i) => [n, BUTTONS[i][0] + T.dx, BUTTONS[i][1] + T.dy]), r = (top ? 30 * TOP * U * ROUND.face : WHEEL * WIDE.face) * scale;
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
/* The board of the maintained spells is a slip (../world-panels/slip.js). Its finish is a picture of its own
 * for when the pictures of the windows are missing, laid as hud_slip lays it: the board as long as it gets, without its right edge, and that edge */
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
/* one sheet and the lines of its table */
async function lookSheet(name, list, pictures) {
  const side = TECHNOLOGY ? 'technology' : 'magick', still = name === 'still', c = await packed(list, pictures);
  const row = s => `    { ${[still ? s.panel : s.kind, s.step, ...(still ? [] : [s.from ?? s.step, s.to ?? 5, s.face || 0]), s.x, s.y, s.image.width, s.image.height, s.left, s.top].join(', ')} },`;
  return { [`aptitude-${side}-${name}.png`]: c, height: String(c.height), table: `static const ${still ? 'AptitudeFitting' : 'AptitudeLight'} ${side}_${name}[] = {\n${list.sort((a, b) => a.step - b.step).map(row).join('\n')}\n};\n` + (still || TECHNOLOGY ? '' : ways()) };
}
