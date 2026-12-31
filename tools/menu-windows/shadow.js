/* The light that a board takes off the table: the tool of the scene calculates it, for the body of this board. */
const HANG = 3;                           // a board that does not reach down to the table: [HANG, x0, x1, z0, z1, h0, h1]
const darkBefore = dark;
dark = function (B, sx, sh, sz, X, Z) {
  let rest = B;
  for (let i = 0; i < B.length; i += 7) if (B[i] === HANG) {
    const x = X - B[i + 1], w = B[i + 2] - B[i + 1], dx = sx - X || 1e-9, z = Z - B[i + 3], d = B[i + 4] - B[i + 3], dz = sz - Z || 1e-9, a = -x / dx, b = (w - x) / dx, c = -z / dz, e = (d - z) / dz;
    if (Math.max(B[i + 5] / sh, Math.min(a, b), Math.min(c, e)) < Math.min(1, B[i + 6] / sh, Math.max(a, b), Math.max(c, e))) return true;
    rest = B.subarray(0, i);              // it stands last in the list
  }
  return darkBefore(rest, sx, sh, sz, X, Z);
};
function boardShadow(j) {                 // w and h: the outline in pixels, bottom: the row of the picture on which it stands; stand: on the round stand of the pause board
  const old = bodies;
  if (j.stand) { const u = 3.12 / FL; bodies = cx => { const o = old(cx); return { ...o, board: [...o.board.slice(0, 2), [HANG, (-j.w / 2 - 4) * u, (j.w / 2 - 4) * u, 3.12, 3.26, .13, .13 + j.h * u]] }; }; }
  else { const z = FL / (j.bottom - YH), u = z / FL, X0 = 364 - j.w / 2, X1 = 364 + j.w / 2, b = j.bottom; bodies = cx => ({ ...old(cx), board: [block(-j.w / 2 * u, j.w / 2 * u, z, z + .11, j.h * u, 0)] });
    STAND.splice(0, STAND.length, [X0, b - 14], [364, b - 14], [X1, b - 14], [X1, b], [364, b], [X0, b]); }
  const c = boardShade(makeScene().shade); bodies = old; return c;
}

/* The middle board on the round stand of the pause board, with the gun in front of both, as it lies there.
 * The stand and the gun are cut out by the tool of the scene. */
async function onStand(board, plain, w, h, top, shift) {   // shift: from the pause board's picture to this one
  mm = await load(plain); plaque = makePlaque();
  const c = mk(w, PH), x = c.getContext("2d"), line = top + h - 4.5, cut0 = Math.floor(line) - 1;
  x.drawImage(plaque, 0, cut0, 720, PH - cut0, shift, cut0, 720, PH - cut0);
  /* the pause board is narrower: beyond its ends the longer board shades the stand as well */
  x.globalCompositeOperation = "source-atop";
  for (const [x0, x1] of [[shift + 170, shift - 10], [shift + 550, shift + 740]]) { const n = 24;
    for (let i = 0; i < n; i++) { const g = x.createLinearGradient(x0, 0, x1, 0); g.addColorStop(0, "rgba(4,2,1,0)"); g.addColorStop(.6, `rgba(4,2,1,${.13 * (1 - i / n)})`); g.addColorStop(1, `rgba(4,2,1,${.13 * (1 - i / n)})`); x.fillStyle = g; x.fillRect(Math.min(x0, x1), line - 2, Math.abs(x1 - x0), 2 + i * 1.6); } }
  x.globalCompositeOperation = "source-over"; x.drawImage(board, 0, top);
  const at = MX - SIDE - (Wb / 2 - 364) + shift, m = cut(["gun"], .6), t = m.getContext("2d"), s = mk(WIDE, PH), q = s.getContext("2d");
  q.fillStyle = "#040201"; q.drawImage(m, 0, 0); q.globalCompositeOperation = "source-in"; q.fillRect(0, 0, WIDE, PH);
  t.setTransform(1, 0, 0, 1, 0, 0); t.globalCompositeOperation = "source-in"; t.drawImage(dial.clean, 0, 0);
  x.globalCompositeOperation = "source-atop";
  for (const [ox, oy, b, a, k] of [[10, 8, 12, .6, 1.5], [5, 3, 5, .6, 1], [1, 2, 1.5, .75, .5]]) { const lift = .07 * k; x.filter = "blur(" + b + "px)"; x.globalAlpha = a; x.setTransform(1, lift, 0, 1, ox, oy - (42 + shift) * lift); x.drawImage(s, at, 0); }
  x.resetTransform(); x.filter = "none"; x.globalAlpha = 1; x.drawImage(m, at, 0);
  return c;
}

async function layers(pictures) {         // the page of export.py calls this one instead of the scene's own
  await start(pictures);
  const middle = await onStand(await load(pictures.middle), pictures.plain, 880, 762, 47, 80);
  return { "menu-board-middle.png": middle, "menu-board-middle-shade.png": boardShadow({ w: 871, h: 753, stand: true }), "menu-board-wide-shade.png": boardShadow({ w: 1147, h: 919, bottom: 948 }) };
}
