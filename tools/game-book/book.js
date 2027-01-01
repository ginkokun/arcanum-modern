/* What the log book needs beside the open book of tools/game-papers: the ribbon between its pages and
 * the two marks that the player sets. papers.js has the tools. No word stands on any of them. */
const RIBBON = [34, 726], MARK = 66;

/* A narrow silk ribbon. It comes out of the back, wanders to the right and ends in two points
 * under the cover. Places are pixels of the accepted drawing at 1920x1080, as in papers.js. */
function ribbon(T) {
  const k = 1.1749, at = (x, y) => p((x - 795) * k, (y - 88) * k), [x0, y0] = at(797, 90), box = pad(...p(0, 0, ...RIBBON), 3);
  const u = at(1, 0)[0] - at(0, 0)[0], middle = y => x0 + 3 * u + ((y - y0) / u) ** 2 * .000045 * u;
  T.part({
    box, z: 'on', follow: true, prof: P.round(1.1, .9),
    draw: g => {
      g.beginPath(); g.moveTo(...at(796, 90)); g.bezierCurveTo(...at(799, 320), ...at(803, 520), ...at(812, 684)); g.lineTo(...at(814, 704)); g.lineTo(...at(819.5, 699)); g.lineTo(...at(825, 705));
      g.lineTo(...at(823, 684)); g.bezierCurveTo(...at(814, 520), ...at(806, 320), ...at(800, 90)); g.closePath(); g.fill();
    },
    m: (M, x, y) => { const w = vn(x * 3.2, y * .6), q = clamp((x - middle(y)) / (6 * u), -1, 2); M.d = [.085 * (.55 + .6 * w) * (1 - .35 * q), .005, .007]; M.f = [.05, .03, .03]; M.r = .62; M.s = .55; M.bx += (w - .5) * .3; },
  });
}

/* Ink: white here, the engine gives it its colour. A line is a little uneven, as a pen leaves it. */
function inked(draw, full) {
  const c = document.createElement('canvas'), f = document.createElement('canvas'), k = 4; c.width = c.height = MARK * k; f.width = f.height = MARK; const g = c.getContext('2d'); g.scale(k * MARK / 22, k * MARK / 22);
  g.strokeStyle = g.fillStyle = '#fff'; g.lineJoin = g.lineCap = 'round'; g.lineWidth = 1.55; draw(g); if (full) g.fill(); else g.stroke();
  const s = f.getContext('2d'); s.imageSmoothingQuality = 'high'; s.drawImage(c, 0, 0, MARK, MARK); return f;
}
const star = g => { g.beginPath(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, r = i & 1 ? 4.2 : 9.6; g.lineTo(11 + Math.cos(a) * r, 11.8 + Math.sin(a) * r); } g.closePath(); };
const pin = g => { g.beginPath(); g.arc(11, 8.4, 6.3, Math.PI * .86, Math.PI * .14); g.lineTo(11, 20.6); g.closePath(); g.moveTo(13.3, 8.4); g.arc(11, 8.4, 2.3, 0, 7, true); };

Object.assign(PAPERS, {
  ribbon: [...RIBBON, all(0), ribbon],
  star: [MARK, MARK, all(0), () => inked(star, false)], star_full: [MARK, MARK, all(0), () => inked(star, true)],
  pin: [MARK, MARK, all(0), () => inked(pin, false)], pin_full: [MARK, MARK, all(0), () => inked(pin, true)],
});
