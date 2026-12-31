/* The slip: what pops up over the world, or only tells something, lies on it. Thin dark wood and
 * one thread of brass, with the materials and the light of ../game-windows. The board is measured in
 * pixels of the accepted drawing at 1920x1080. All else here is pixels of the picture, two for a unit.
 *
 * On the picture: the wood, that can follow itself to the right and below, and around it the edge with
 * its thread, that fades into the wood. At the right the shade, one pixel for a unit, and the thread
 * alone, white, for a slip whose color tells a state. */
const FINE_SLIP = 5 / 3, WOOD = [1170, 570], EDGE_SLIP = 15, GAP = 2;

/* one board, larger than any piece of it: the picture has a border of ten pixels */
function slipBoard() {
  const w = 752, h = 420;
  K = 2 * FINE_SLIP / U; OX = OY = -6; const T = new Kit((w + 12) * U, (h + 12) * U, K); wearMap(T.w, T.h, 85); hands(T.w, T.h, [[...p(380, 400), 260 * U, 14 * U, .3]]);
  T.part({ box: pad(...p(0, 0, w, h)), draw: rr(...p(0, 0, w, h), 5 * U), z: 0, prof: P.round(2.4, 1.5), m: walnut({ gain: .50, x: 205 - U, y: 900 - 2 * U }) });
  T.part({ box: pad(...p(0, 0, w, h)), draw: g => { g.lineWidth = 1.5 * U; g.beginPath(); g.roundRect(...p(2.6, 2.6, w - 5.2, h - 5.2), 3.4 * U); g.stroke(); }, z: 'on', prof: P.round(1, .62), m: brass({ x: 9, y: 3, age: .5 }) });
  return { picture: T.render(FINE_SLIP / U), w: Math.round(w * FINE_SLIP), h: Math.round(h * FINE_SLIP) };
}
/* A stretch of the board with one more pixel on every side. One that has to follow itself goes over,
 * near its end, into what lies before its beginning: side by side such stretches show no seam. */
function stretch(board, x, y, w, h, right, below) {
  const over = 40, cut = (u, v) => { const c = document.createElement('canvas'); c.width = w + 2; c.height = h + 2; c.getContext('2d').drawImage(board, -(x + u + 9), -(y + v + 9)); return c; };
  const goes = (from, into, ...line) => { const g = into.getContext('2d'), k = g.createLinearGradient(...line); k.addColorStop(0, 'rgba(0,0,0,0)'); k.addColorStop(1, '#000'); g.globalCompositeOperation = 'destination-in'; g.fillStyle = k; g.fillRect(0, 0, w + 2, h + 2); from.getContext('2d').drawImage(into, 0, 0); return from; };
  const row = v => right ? goes(cut(0, v), cut(-w, v), w + 1 - over, 0, w + 1, 0) : cut(0, v);
  return below ? goes(row(0), row(-h), 0, h + 1 - over, 0, h + 1) : row(0);
}
function slipWood() {
  const { picture: board, w: W, h: H } = slipBoard(), [w, h] = WOOD, e = EDGE_SLIP, c = document.createElement('canvas'); c.width = w + 2 * (e + GAP); c.height = h + 2 * (e + GAP); const g = c.getContext('2d');
  const put = (at, to, ...what) => g.drawImage(stretch(board, ...what), at - 1, to - 1), far = [w + e + 2 * GAP, h + e + 2 * GAP], mid = e + GAP;
  for (const [u, U_] of [[0, 0], [far[0], W - e]]) { put(u, mid, U_, 95, e, h, false, true); for (const [v, V] of [[0, 0], [far[1], H - e]]) put(u, v, U_, V, e, e); }
  for (const [v, V] of [[0, 0], [far[1], H - e]]) put(mid, v, 61, V, w, e, true);
  /* towards the wood the edge fades */
  const im = g.getImageData(0, 0, c.width, c.height), wood = d => ss(7.5, 14.5, d);
  for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) im.data[(y * c.width + x) * 4 + 3] *= 1 - wood(Math.min(x, c.width - 1 - x) + .5) * wood(Math.min(y, c.height - 1 - y) + .5);
  g.putImageData(im, 0, 0); g.clearRect(mid - 1, mid - 1, w + 2, h + 2); put(mid, mid, 53, 87, w, h, true, true); return c;
}
/* the shade falls away from the lamp; the slip lies 16 pixels inside its edge */
function slipShade() {
  const c = document.createElement('canvas'), m = 1 / 1.2; c.width = c.height = 64; const g = c.getContext('2d');
  g.shadowColor = 'rgba(0,0,0,.62)'; g.shadowBlur = 10 * m; g.shadowOffsetX = 200 + 2.5 * m; g.shadowOffsetY = 2.77 * m; g.beginPath(); g.roundRect(16 + 2 * m - 200, 16 + 2 * m, 32 - 4 * m, 32 - 4 * m, 5 * m); g.fill(); return c;
}
function slipThread() {
  const c = document.createElement('canvas'), k = FINE_SLIP; c.width = c.height = 40; const g = c.getContext('2d');
  g.strokeStyle = '#fff'; g.lineWidth = 1.7 * k; g.beginPath(); g.roundRect(2.6 * k, 2.6 * k, 40 - 5.2 * k, 40 - 5.2 * k, 3.4 * k); g.stroke(); return c;
}
function slip() {
  const wood = slipWood(), c = document.createElement('canvas'); c.width = wood.width + 68; c.height = wood.height; const g = c.getContext('2d');
  g.drawImage(wood, 0, 0); g.drawImage(slipShade(), wood.width + 2, 2); g.drawImage(slipThread(), wood.width + 2, 70); return { 'game-slip.png': c };
}
