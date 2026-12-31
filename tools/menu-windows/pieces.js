/* The pieces of the painted menus that every window uses: the two plaques, the divider under a
 * title and the name of the game. Coordinates are pixels of the 1672x941 menu pictures. */
const pixels = (image, x, y, w, h) => { const c = mk(image.width, image.height), g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(image, 0, 0); return g.getImageData(x, y, w, h).data; };
function painted(w, h, colour) {         // colour(x, y): red, green, blue and an alpha from 0 to 1
  const c = mk(w, h), g = c.getContext("2d"), o = g.createImageData(w, h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const p = colour(x, y); p[3] *= 255; o.data.set(p, (y * w + x) * 4); }
  g.putImageData(o, 0, 0); return c;
}

/* The brass line with its small flower, and the dark of the wood close around it. */
function divider(menu) {
  const X = 725, Y = 287, W = 222, H = 32, d = pixels(menu, X, Y, W, H);
  return painted(W, H, (x, y) => {
    const k = (y * W + x) * 4, v = Math.max(d[k], d[k + 1], d[k + 2]), brass = clamp((v - 84) / 50, 0, 1), dark = clamp((34 - v) / 26, 0, 1) * .75;
    const near = Math.abs(Y + y - 303) < (Math.abs(X + x - 836) > 22 ? 6 : 16), ends = clamp(Math.min(x - 2, W - 7 - x) / 16, 0, 1);
    return [...(brass > 0 ? d.subarray(k, k + 3) : [6, 3, 1]), near ? Math.max(brass, dark * (1 - brass)) * ends : 0];
  });
}

/* The dark and the lit plaque, cut out along their bevelled outline, with the shadow around them.
 * Both follow once more below, mirrored: long plaques need their wood in both directions. */
function plaques(menu) {
  const W = 348, H = 83, BEVEL = 11, both = [[432, 665, 433.4, 1006.8, 512.8], [333, 665, 335, 1006.8, 414.4]].map(([top, ...outline]) => ({ d: pixels(menu, 662, top, W, H), top, outline }));
  return painted(W, 4 * H + 4, (x, y) => {
    if (y >= 2 * H + 2) { y -= 2 * H + 2; x = W - 1 - x; }
    const { d, top, outline: [x0, y0, x1, y1] } = both[y > H ? 1 : 0], row = y > H ? y - H - 2 : y; if (row < 0 || row >= H) return [0, 0, 0, 0];
    const X = 662.5 + x, Y = top + row + .5, corner = (BEVEL - Math.min(X - x0, x1 - X) - Math.min(Y - y0, y1 - Y)) / Math.SQRT2, out = Math.max(x0 - X, X - x1, y0 - Y, Y - y1, corner);
    const body = clamp(.5 - out, 0, 1), shadow = clamp(1 - Math.max(0, out) / 3.2, 0, 1) * .6, alpha = body + (1 - body) * shadow, k = (row * W + x) * 4;
    return [...[0, 1, 2].map(q => alpha > 0 ? d[k + q] * body / alpha : 0), alpha];
  });
}

/* The name of the game with its divider, lifted off the board of the main menu: what is brighter there
 * than on the plain board, with the wood close around it. Single bright fibres of the wood are no letters. */
function logo(board, plain) {
  const X = 142, Y = 148, W = 440, H = 172, top = pixels(board, X, Y, W, H), wood = pixels(plain, X, Y, W, H), R = 8, ink = new Float32Array(W * H), solid = new Float32Array(W * H);
  for (let i = 0; i < W * H; i++) { let more = 0, bright = 0; for (let q = 0; q < 3; q++) { more = Math.max(more, top[i * 4 + q] - wood[i * 4 + q]); bright = Math.max(bright, top[i * 4 + q]); } ink[i] = sst(24, 52, more) * sst(70, 110, bright); }
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { let n = 0; for (let v = -2; v <= 2; v++) for (let u = -2; u <= 2; u++) n += ink[(y + v) * W + x + u] || 0; if (n > 5) solid[y * W + x] = ink[y * W + x]; }
  return painted(W, H, (x, y) => {
    let a = 0;
    for (let v = Math.max(0, y - R); v <= Math.min(H - 1, y + R); v++) for (let u = Math.max(0, x - R); u <= Math.min(W - 1, x + R); u++) { const s = solid[v * W + u]; if (s > a) a = Math.max(a, s * clamp((R - Math.hypot(u - x, v - y)) / 5.5, 0, 1)); }
    const k = (y * W + x) * 4; return [top[k], top[k + 1], top[k + 2], a];
  });
}

async function layers(pictures) {
  const menu = await load(pictures.main);
  return { ...await boards(pictures.plainBoard), "menu-divider.png": divider(menu), "menu-plaques.png": plaques(menu), "menu-logo.png": logo(await load(pictures.board), await load(pictures.plainBoard)) };
}
