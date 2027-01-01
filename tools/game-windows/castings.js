/* The places of things that are not worn: small castings of darkened bronze, let into the lining.
 * castings.glsl has their shapes; here each is lit and laid on the cloth with its shade.
 * [which, half width, half height, how deep it sits, how much flatter it is for its shade, its height] */
const CASTINGS = { fist: [1, 60, 86, 3, 1.5, 18], helm: [0, 86, 92, 12, 2.2, 36], ring: [2, 36, 36, 1, 1.9, 22], neck: [3, 96, 58, 0, 1, 10], sword: [5, 104, 154, 0, 1.3, 20], cuirass: [6, 126, 126, 2, 4.6, 64], shield: [7, 96, 144, 3, 1.7, 32], boots: [4, 118, 122, 2, 5.6, 84] };
/* the chain: links along a closed line, one lying, one standing */
function links() {
  const l = curve([[14, -11], [2, -14], [-18, -18], [-42, -19], [-60, -11], [-66, 3], [-58, 16], [-42, 20], [-24, 15], [-9, 7], [2, -2], [9, -8], [14, -11], [20, -9], [29, -3], [41, 2], [53, -1], [61, -9], [60, -19], [48, -23], [32, -21], [20, -16], [14, -11]], 40), way = [0]; let len = 0;
  for (let i = 1; i < l.length; i++) way.push(len += Math.hypot(l[i][0] - l[i - 1][0], l[i][1] - l[i - 1][1]));
  const n = Math.min(72, Math.round(len / 4.35)), o = [];
  for (let i = 0; i < n; i++) { const s = (i + .5) / n * len; let k = 1; while (way[k] < s) k++; o.push(...l[k], Math.atan2(l[k][1] - l[k - 1][1], l[k][0] - l[k - 1][0]), i & 1 ? 1.15 : .18); }
  return o;
}
/* What a fragment shader draws, W by H pixels, each the mean of FINE by FINE. set gives it its numbers */
function shaded(name, code, W, H, FINE, set) {
  W *= FINE; H *= FINE; const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('webgl2', { preserveDrawingBuffer: true, premultipliedAlpha: false, antialias: false }); if (!g) throw Error('This browser has no WebGL 2');
  const shader = (type, text) => { const s = g.createShader(type); g.shaderSource(s, text); g.compileShader(s); if (!g.getShaderParameter(s, g.COMPILE_STATUS)) throw Error(name + ': ' + g.getShaderInfoLog(s)); return s; }, program = g.createProgram();
  g.attachShader(program, shader(g.VERTEX_SHADER, '#version 300 es\nvoid main(){vec2 q=vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.;gl_Position=vec4(q,0,1);}')); g.attachShader(program, shader(g.FRAGMENT_SHADER, code)); g.linkProgram(program);
  if (!g.getProgramParameter(program, g.LINK_STATUS)) throw Error(name + ': ' + g.getProgramInfoLog(program));
  g.useProgram(program); g.viewport(0, 0, W, H); const u = n => g.getUniformLocation(program, n); g.uniform2f(u('R'), W, H); set?.(g, u);
  g.enable(g.SCISSOR_TEST); for (let y = 0; y < H; y += 128) for (let x = 0; x < W; x += 128) { g.scissor(x, y, 128, 128); g.drawArrays(g.TRIANGLES, 0, 3); g.finish(); }
  const o = document.createElement('canvas'); o.width = W / FINE; o.height = H / FINE; const r = o.getContext('2d'); r.imageSmoothingQuality = 'high'; r.drawImage(c, 0, 0, o.width, o.height); g.getExtension('WEBGL_lose_context')?.loseContext();
  return { name, picture: o, edge: 0, w: o.width, h: o.height, ends: [0, 0, 0, 0] };
}
function casting(name) {
  const [which, w, h, deep, flat, top] = CASTINGS[name], FINE = 3;
  const code = SHAPES.replace('ANG', Math.atan2(125, 234).toFixed(5)).replace('GAIN', '0.50').replace('precision highp float;', `precision highp float;\n#define WHAT ${which}\n#define GZ ${deep.toFixed(1)}\n#define CZ 29.\n#define SQ ${flat.toFixed(2)}\n#define TOP ${top}.\n#define PEN ${name === 'boots' ? 15 : 11}.\n`);
  return shaded(name, code, Math.round(2 * w * UP), Math.round(2 * h * UP), FINE, (g, u) => {
    g.uniform2f(u('C0'), w, h); g.uniform1f(u('S'), UP * FINE);
    if (u('LK')) { const l = links(); g.uniform1i(u('NL'), l.length / 4); g.uniform4fv(u('LK'), new Float32Array(l)); }
  });
}
/* the sign of a container: a whole picture, twice as large as its place at 1920x1080 */
const chest = () => shaded('chest', CHEST, 168, 168, 2);
