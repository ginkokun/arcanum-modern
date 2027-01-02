/* The wood and metal of a side for the pieces of all windows. Every piece has been drawn twice over, as it lies on
 * its own sheet and in the materials of the side. Only what differs is kept, so paper, pictures, red and what
 * belongs to an item are never touched. */
const ALIKE = 3; /* a step of 255 that no eye sees */
const ROUND = 24; /* what the bend of a corner takes */
/* A cast sign is rubbed bright by fingers: it must be seen as well as the plain one. The arrows lie in the middle of their key. */
const SIGNS = ['less', 'more', 'most', 'plus', 'previous', 'next', 'gears', 'compass', 'compass_on', 'up', 'down'];

const light = v => { v /= 255; return v <= .04 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; };
const lightness = (d, i, gain = 1) => [.2126, .7152, .0722].reduce((a, f, k) => a + f * light(Math.min(255, d[i + k] * gain)), 0);
/* Makes the metal of a sign as light as it is on the plain sheet. */
function rubbed(d, old, w, h, keyed) {
  const of = []; let want = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4, l = old[i + 3] ? lightness(old, i) : 0; if (old[i + 3] < 128 || keyed && (Math.abs(x / w - .5) > .25 || Math.abs(y / h - .5) > .22 || l < .03)) continue;
    if (Math.max(...[0, 1, 2].map(k => Math.abs(d[i + k] - old[i + k]))) > ALIKE) { of.push(i); want += l; }
  }
  let gain = 1; while (gain < 2 && of.reduce((a, i) => a + lightness(d, i, gain), 0) < want) gain += .01;
  for (const i of of) for (let k = 0; k < 3; k++) d[i + k] = Math.min(255, Math.round(d[i + k] * gain));
}

/* What of a piece differs, in up to four parts: the screws of a sheet of paper need not carry the paper along, and a
 * frame not what it goes round. */
function differing(made, plain, p) {
  const w = made.width, h = made.height, c = blank(w, h), g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(plain, p.x, p.y, w, h, 0, 0, w, h);
  const old = g.getImageData(0, 0, w, h).data; g.clearRect(0, 0, w, h); g.drawImage(made, 0, 0); const im = g.getImageData(0, 0, w, h), d = im.data;
  if (SIGNS.includes(p.name)) rubbed(d, old, w, h, p.name === 'up' || p.name === 'down');
  const box = [0, 1, 2, 3].map(() => [w, h, 0, 0]);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4; if (!old[i + 3] || Math.max(...[0, 1, 2].map(k => Math.abs(d[i + k] - old[i + k]))) <= ALIKE) d[i + 3] = 0;
    if (!d[i + 3]) { d[i] = d[i + 1] = d[i + 2] = 0; continue; }
    const q = box[(y * 2 >= h) * 2 + (x * 2 >= w)]; q[0] = Math.min(q[0], x); q[1] = Math.min(q[1], y); q[2] = Math.max(q[2], x + 1); q[3] = Math.max(q[3], y + 1);
  }
  g.putImageData(im, 0, 0); const found = box.filter(q => q[2] > q[0]), part = q => { const s = blank(q[2] - q[0], q[3] - q[1]); s.getContext('2d').drawImage(c, -q[0], -q[1]); return { left: q[0], top: q[1], picture: s }; };
  if (!found.length) return [];
  const all = found.reduce((a, q) => [Math.min(a[0], q[0]), Math.min(a[1], q[1]), Math.max(a[2], q[2]), Math.max(a[3], q[3])]), area = q => (q[2] - q[0]) * (q[3] - q[1]);
  if (found.reduce((a, q) => a + area(q), 0) < .6 * area(all)) return found.map(part);
  /* as wide as the frame is in the middle of its sides */
  const full = (x, y) => d[(y * w + x) * 4 + 3] > 0, n = [all[0], all[1], all[2], all[3]], third = (v, size) => v * 3 > size && v * 3 < 2 * size;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (!full(x, y)) continue;
    if (third(y, h)) { if (x * 2 < w) n[0] = Math.max(n[0], x + 1); else n[2] = Math.min(n[2], x); }
    if (third(x, w)) { if (y * 2 < h) n[1] = Math.max(n[1], y + 1); else n[3] = Math.min(n[3], y); }
  }
  n[0] += ROUND; n[1] += ROUND; n[2] -= ROUND; n[3] -= ROUND;
  for (let y = n[1]; y < n[3]; y++) for (let x = n[0]; x < n[2]; x++) if (full(x, y)) return [part(all)];
  if (area(n) < .3 * area(all) || n[2] <= n[0] || n[3] <= n[1]) return [part(all)];
  return [[all[0], all[1], all[2], n[1]], [all[0], n[3], all[2], all[3]], [all[0], n[1], n[0], n[3]], [n[2], n[1], all[2], n[3]]].filter(q => q[2] > q[0] && q[3] > q[1]).map(part);
}
/* list: { sheet, name, x, y }, where a piece with its shade begins on its own sheet */
async function windowParts(list, pictures) {
  const parts = [];
  for (const p of list) for (const q of differing(await load(pictures[p.sheet + p.name]), await load(pictures[p.sheet]), p)) parts.push({ sheet: p.sheet, x: p.x + q.left, y: p.y + q.top, picture: q.picture });
  return pack({ parts });
}
async function windowSheet(list, pictures) {
  const side = TECHNOLOGY ? 'technology' : 'magick', at = list.map(s => [s.x, s.y]), c = await packed(list, pictures);
  const row = (s, i) => `    { COAT_${s.sheet}, ${[s.x, s.y, s.image.width, s.image.height, ...at[i]].join(', ')} },`;
  return { [`aptitude-${side}-windows.png`]: c, height: String(c.height), table: `static const WindowTone ${side}_windows[] = {\n${list.map(row).join('\n')}\n};\n` };
}
