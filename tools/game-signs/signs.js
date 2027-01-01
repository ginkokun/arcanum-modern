/* The signs of containers, traced: every ray runs through signs.glsl until it meets the lamp, the
 * fire or the dark. A sign is made three times as large as its place on the sheet, which is as
 * large as a screen of 3840x2160 shows it. The order is that of the numbers KIND in signs.glsl. */
const SIGNS = ['junk', 'safe', 'bin', 'body', 'plant', 'altar_good', 'altar_neutral', 'altar_evil', 'chest'];
const SIDE = 168, SCALE = 3, PASSES = 260, STEPS = 170, BOUNCES = 5;
const LIGHT = `#version 300 es
precision highp float; uniform sampler2D s; uniform float n; out vec4 o;
void main() { vec3 v = texelFetch(s, ivec2(gl_FragCoord.xy), 0).rgb / n * 1.18; v = v * (2.51 * v + .03) / (v * (2.43 * v + .59) + .14); o = vec4(pow(clamp(v, 0., 1.), vec3(1. / 2.2)), 1); }`;

function traced(name) {
  const Z = SIDE * SCALE, c = document.createElement('canvas'); c.width = c.height = Z;
  const g = c.getContext('webgl2', { preserveDrawingBuffer: true });
  if (!g || !g.getExtension('EXT_color_buffer_float') || !g.getExtension('EXT_float_blend')) throw Error('The signs need WebGL 2 that adds up floating point numbers');
  const program = code => {
    const p = g.createProgram();
    for (const [type, text] of [[g.VERTEX_SHADER, '#version 300 es\nvoid main() { vec2 p = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4. - 1.; gl_Position = vec4(p, 0, 1); }'], [g.FRAGMENT_SHADER, code]]) {
      const s = g.createShader(type); g.shaderSource(s, text); g.compileShader(s);
      if (!g.getShaderParameter(s, g.COMPILE_STATUS)) throw Error(g.getShaderInfoLog(s)); g.attachShader(p, s);
    }
    g.linkProgram(p); if (!g.getProgramParameter(p, g.LINK_STATUS)) throw Error(g.getProgramInfoLog(p)); return p;
  };
  const rays = program(`#version 300 es\n#define KIND ${SIGNS.indexOf(name)}\n${TRACED}`), light = program(LIGHT), at = n => g.getUniformLocation(rays, n);
  const sum = g.createTexture(); g.bindTexture(g.TEXTURE_2D, sum); g.texStorage2D(g.TEXTURE_2D, 1, g.RGBA32F, Z, Z);
  for (const way of [g.TEXTURE_MIN_FILTER, g.TEXTURE_MAG_FILTER]) g.texParameteri(g.TEXTURE_2D, way, g.NEAREST);
  g.bindFramebuffer(g.FRAMEBUFFER, g.createFramebuffer()); g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.TEXTURE_2D, sum, 0);
  g.viewport(0, 0, Z, Z); g.clearColor(0, 0, 0, 0); g.clear(g.COLOR_BUFFER_BIT); g.useProgram(rays);
  g.uniform2f(at('R'), Z, Z); g.uniform1i(at('N0'), 0); g.uniform1i(at('STEPS'), STEPS); g.uniform1i(at('BOUNCES'), BOUNCES);
  g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE); g.enable(g.SCISSOR_TEST); const seen = new Float32Array(4);
  for (let n = 0; n < PASSES; n++) {
    g.uniform1ui(at('PASS'), n + 1);
    for (let y = 0; y < Z; y += SIDE) { g.scissor(0, y, Z, SIDE); g.drawArrays(g.TRIANGLES, 0, 3); g.flush(); }
    if (n % 4 === 3) g.readPixels(0, 0, 1, 1, g.RGBA, g.FLOAT, seen); // waits for the card, which would stop a page that asks for too much at once
  }
  g.disable(g.SCISSOR_TEST); g.disable(g.BLEND); g.bindFramebuffer(g.FRAMEBUFFER, null); g.useProgram(light);
  g.uniform1f(g.getUniformLocation(light, 'n'), PASSES); g.drawArrays(g.TRIANGLES, 0, 3); g.finish();
  if (g.getError()) throw Error('The graphics card gave up on ' + name);
  return smaller(c);
}
/* Every point is the mean of those it is made of; how well a browser would do that is its own affair. */
function smaller(big) {
  const Z = SIDE * SCALE, c = document.createElement('canvas'), o = document.createElement('canvas'); c.width = c.height = Z; o.width = o.height = SIDE;
  const g = c.getContext('2d'), r = o.getContext('2d'), to = r.createImageData(SIDE, SIDE), sums = new Float64Array(SIDE * SIDE * 4); g.drawImage(big, 0, 0);
  const from = g.getImageData(0, 0, Z, Z).data;
  for (let y = 0; y < Z; y++) for (let x = 0; x < Z; x++) for (let k = 0; k < 4; k++) sums[((y / SCALE | 0) * SIDE + (x / SCALE | 0)) * 4 + k] += from[(y * Z + x) * 4 + k];
  to.data.set(sums.map(v => v / SCALE / SCALE)); r.putImageData(to, 0, 0);
  return o;
}
function makeSigns(names) {
  const made = {}, places = {};
  for (const name of names) { made[name] = traced(name); places[name] = { name, edge: 0, w: SIDE, h: SIDE, ends: [0, 0, 0, 0] }; }
  return { ...made, places: JSON.stringify(places) };
}
