precision highp float; precision highp int;
uniform vec2 R; uniform int N0, STEPS, BOUNCES; /* N0 = 0: keeps the compiler from unrolling */
uniform uint PASS; out vec4 o;
float h1(float n) { return fract(sin(n * 127.1) * 43758.5453); }
float h3(vec3 p) { p = fract(p * vec3(.1031, .1030, .0973)); p += dot(p, p.yxz + 33.33); return fract((p.x + p.y) * p.z); }
float vn(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(mix(h3(i), h3(i + vec3(1,0,0)), f.x), mix(h3(i + vec3(0,1,0)), h3(i + vec3(1,1,0)), f.x), f.y), mix(mix(h3(i + vec3(0,0,1)), h3(i + vec3(1,0,1)), f.x), mix(h3(i + vec3(0,1,1)), h3(i + vec3(1,1,1)), f.x), f.y), f.z); }
const mat3 TURN = mat3(.00, 1.60, 1.20, -1.60, .72, -.96, -1.20, -.96, 1.28);
float fbm(vec3 p) { float s = 0., a = .5; for (int i = N0; i < 5; i++) { s += a * vn(p); a *= .5; p = TURN * p + 11.7; } return s / .97; }
float box(vec3 p, vec3 b, float r) { vec3 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.) - r; }
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float smin(float a, float b, float k) { float h = max(k - abs(a - b), 0.) / k; return min(a, b) - h * h * k * .25; }
float cone(vec3 p, vec3 a, vec3 b, float r, float s) { vec3 q = p - a, d = b - a; float h = clamp(dot(q, d) / dot(d, d), 0., 1.); return (length(q - d * h) - mix(r, s, h)) * .9; }
float disc(float r, float y, float w, float h, float e) { vec2 d = vec2(r - w, abs(y) - h) + e; return min(max(d.x, d.y), 0.) + length(max(d, 0.)) - e; }
float ell(vec3 p, vec3 r) { float k = length(p / r); return k * (k - 1.) / length(p / (r * r)); }
float cog(vec3 p, float r, float h, float n) {
  float a = atan(p.y, p.x), l = length(p.xy), t = smoothstep(-.45, .45, cos(a * n)), d = max(l - r - .15 * r * t, abs(p.z) - h);
  d = max(d, r * .15 - l); float s = abs(mod(a + .6283, 1.25664) - .6283) * l;
  d = max(d, -max(max(l - r * .76, r * .34 - l), .11 * r - s)); d = min(d, max(max(l - r * .28, r * .15 - l), abs(p.z) - h * 1.9)); return d * .8; }
/* the nearest part: distance, matter, its own coordinates, its number */
float D_, M_, I_; vec3 Q_;
void put(float d, float m, vec3 q, float i) { if (d < D_) { D_ = d; M_ = m; Q_ = q; I_ = i; } }
/* 1 old wood, 2 iron, 3 brass, 4 void, 5 table, 6 stone, 7 cloth, 8 leather, 9 leaf, 10 earth, 11 bone, 12 embers, 13 paper, 14 rusty iron, 15 glass, 16 rope, 17 berry, 18 wax, 19 flame, 20 painted iron, 21 walnut */
void plank(vec3 p, vec3 at, vec3 b, float xy, float yz, float xz, float i) {
  vec3 q = p - at; q.xz *= rot(xz); q.xy *= rot(xy); q.yz *= rot(yz);
  float e = abs(q.x) - b.x + .11 * vn(vec3(q.y * 26., q.z * 9., i * 3. + sign(q.x))) + .03 * vn(vec3(q.y * 70., q.z * 30., i)); put(max(box(q, b + vec3(.1, 0, 0), .010), e) * .8, 1., q, i); }
#if KIND == 8
const float W = .86, D = .58, B = .80, LID = .86;
float round_(vec3 p) { return atan((p.y - B) / LID, p.z); }
float lid(vec3 p, float g, float w) { float c = (length(vec2(p.z, (p.y - B) / LID)) - D - g) * .9; return max(max(c, abs(p.x) - w), B + .012 - p.y); }
float crate(vec3 p, float g, float w) { return box(p - vec3(0, B * .5, 0), vec3(w, B * .5, D + g), .012); }
#endif
float map(vec3 p) {
  D_ = 1e3; M_ = 0.;
#if KIND == 0 || KIND == 4
  { float g = p.y; if (g < .5) g += (.05 - .060 * vn(p * 2.6) - .030 * vn(p * 8.) - .016 * vn(p * 23.)) * smoothstep(.5, .2, g); put(g * .75, 10., p, 9.); }
#else
  put(p.y, 5., p, 0.);
#endif
  vec3 q, c; float l, a, r, t;
#if KIND == 0
  if ((a = length(p - vec3(0, .5, 0)) - 1.25) > .3) return min(D_, a);
  q = p; t = ell(p - vec3(.02, -.10, 0), vec3(1.02, .46, .76)); if (t < .2) { vec3 g = p * 5.5 + vec3(.37, 7.61, 3.23); t -= .10 * vn(g) + .05 * vn(g * 2.3) + .02 * vn(g * 6.); } put(t * .6, 10., p, 0.);
  plank(p, vec3(-.36, .54, .02), vec3(.72, .100, .034), .98, .35, 0., 1.);
  plank(p, vec3(.26, .40, .52), vec3(.56, .105, .034), -.20, -.9, .10, 2.);
  plank(p, vec3(-.18, .70, -.28), vec3(.70, .085, .030), -1.28, .25, 0., 3.);
  plank(p, vec3(.52, .32, -.16), vec3(.66, .095, .030), .55, .5, -.3, 4.);
  q = p - vec3(.36, .72, .10); q.xz *= rot(.28); q.yz *= rot(-.34); q.xy *= rot(.2); put(cog(q, .47, .060, 11.), 3., q, 1.);
  q = p - vec3(-.60, .315, .56); q.xz *= rot(-.5); q.yz *= rot(1.0); put(cog(q, .19, .030, 11.), 2., q, 2.);
  q = p - vec3(.02, .29, .68); q.xz *= rot(.9); q.yz *= rot(1.25); put(cog(q, .115, .022, 9.), 2., q, 3.);
  q = p - vec3(-.30, .80, .10); q.xy *= rot(-.58); q.yz *= rot(-.42); l = length(q.xz); t = max(disc(l, q.y, .066, .56, .006), -(l - .046)); t = min(t, max(disc(l, q.y - .50, .098, .045, .010), -(l - .046))); t = min(t, max(disc(l, q.y + .10, .088, .060, .010), -(l - .046))); put(t * .9, 14., q, 4.);
  q = p - vec3(.64, .20, .48); q.xz *= rot(.62); q.xy *= rot(.22); q.yz += .012 * (vn(q * 9.) - .5); l = length(q.yz); t = max(disc(l, q.x, .150, .18, .006), -disc(l, q.x - .10, .136, .22, .004)); t = min(t, length(vec2(l - .150, abs(q.x) - .17)) - .011); put(t * .8, 14., q, 5.);
  q = p - vec3(-.80, .17, .22); q.xy *= rot(.9); q.xz *= rot(.3); l = length(q.xz); a = atan(q.z, q.x); t = q.y * 15. - a / 6.28318; t = (t - floor(t + .5)) / 15.; t = max(length(vec2(l - .085, t * .95)) - .013, abs(q.y) - .24); put(t * .6, 2., q, 6.);
#elif KIND == 1
  if ((a = box(p - vec3(0, .78, 0), vec3(.92, .95, .86), 0.)) > .25) return min(D_, a);
  q = p - vec3(0, .86, 0); float b = box(q, vec3(.74, .76, .60), .030);
  t = max(box(q - vec3(0, 0, .60), vec3(.588, .608, .07), .010), -box(q - vec3(0, 0, .6), vec3(.566, .586, .2), .010)); b = max(b, -t);
  b = min(b, box(q - vec3(0, 0, .60), vec3(.566, .586, .050), .016)); b = max(b, -max(box(q - vec3(0, 0, .66), vec3(.47, .49, .022), .008), -1.));
  b = min(b, max(box(q, vec3(.785, .805, .590), .018), .705 - abs(q.y))); b = min(b, max(box(q, vec3(.770, .790, .622), .012), .635 - abs(q.x) + 0.)); put(b, 20., q, 1.);
  vec3 s = vec3(abs(q.x), q.yz); t = (clamp(floor((q.y + .66) / .22 + .5), 0., 6.)) * .22 - .66; r = ell(s - vec3(.702, t, .622), vec3(.030, .030, .022)); put(r, 2., q, 2.);
  c = vec3(q.x - .605, abs(q.y) - .36, q.z - .668); l = length(c.xz); t = disc(l, c.y, .044, .115, .008); t = min(t, disc(l, abs(c.y) - .125, .028, .018, .010)); t = max(t, .004 - abs(abs(c.y) - .040)); put(t, 3., q, 3.);
  put(max(box(q - vec3(0, 0, .640), vec3(.484, .504, .014), .005), -box(q - vec3(0, 0, .65), vec3(.466, .486, .1), .004)), 3., q, 4.);
  c = q - vec3(0, .20, .638); l = length(c.xy); a = atan(c.y, c.x); t = disc(l, c.z, .205, .030, .012); t = max(t, -max(abs(l - .165) - .004, .024 - c.z)); t = max(t, -max(max(abs(mod(a + .0785, .15708) - .0785) * l - .0035, abs(l - .187) - .013), .024 - c.z));
  t = min(t, disc(l, c.z - .070, .092 - .006 * smoothstep(-.3, .3, cos(a * 26.)), .046, .010)); t = min(t, disc(l, c.z - .120, .060, .008, .006)); put(t * .8, 3., c, 5.);
  c = q - vec3(0, -.22, .650); l = length(c.xy); t = disc(l, c.z, .088, .024, .010); t = min(t, disc(l, c.z - .05, .046, .050, .010)); c.xy *= rot(.42); t = min(t, cone(vec3(abs(c.x), c.yz), vec3(0, 0, .085), vec3(.25, 0, .085), .034, .022)); t = min(t, length(vec3(abs(c.x) - .27, c.y, c.z - .085)) - .042); put(t, 3., c, 6.);
  c = q - vec3(0, .445, .636); put(box(c, vec3(.17, .030, .008), .004), 3., c, 7.);
  put(disc(length(vec2(abs(p.x) - .60, abs(p.z) - .46)), p.y - .05, .085, .055, .012), 2., p, 8.);
#elif KIND == 2
  if ((a = length(p - vec3(0, .62, 0)) - 1.28) > .3) return min(D_, a);
  q = p - vec3(.10, 0, -.08); q.xz += .020 * (vec2(vn(q * 3.1), vn(q * 2.7 + 5.)) - .5); l = length(q.xz); a = atan(q.z, q.x); r = mix(.47, .585, q.y / 1.22);
  float rib = .020 * smoothstep(-.3, .5, cos(a * 22.)) * smoothstep(.14, .22, q.y) * smoothstep(1.06, .98, q.y), can = max(disc(l, q.y - .62, r + rib, .58, .004), -disc(l, q.y - .80, r - .022, .60, .004));
  can = min(can, length(vec2(l - r - .004, q.y - 1.20)) - .030); can = min(can, disc(l, q.y - .09, r + .018, .055, .006)); can = min(can, disc(l, q.y - .66, r + .030, .038, .006) + 0. * max(0., r - l)); can = max(can, -disc(l, q.y - .80, r - .022, .60, .004)); put(can * .75, 14., q, 1.);
  c = q; c.xz *= rot(-1.12); c -= vec3(r + .035, .84, 0); put(length(vec2(length(c.zy) - .115, c.x - .02)) - .019, 2., c, 2.); put(box(c - vec3(-.005, .125, 0), vec3(.030, .036, .055), .010), 2., c, 3.);
  float in_ = l - r + .035; vec3 ld = p - vec3(-.27, 1.325, -.12); ld.xy *= rot(.05); float un = .655 - length(ld.xz);
  /* three sheets of newspaper, folded once, stand in the gap well inside the rim */
  for (int i = N0; i < 3; i++) { float k = float(i); c = q - (i == 0 ? vec3(.25, 1.235, .25) : i == 1 ? vec3(.40, 1.25, -.16) : vec3(.33, 1.17, .34)); c.xz *= rot(i == 0 ? -.75 : i == 1 ? .25 : -1.15); c.xy *= rot(i == 0 ? .30 : i == 1 ? -.20 : .55);
    c.x += .030 * sin(c.z * 9. + k * 2.) + .018 * sin(c.y * 11. + k) + .035 * abs(c.z + .04 * k); t = box(c, vec3(.008, .17 - .02 * k, .17), .004); put(max(max(t, un), l - .505) * .5, 13., c * 1.6 + 5. * k, 4. + k); }
  t = ell(q - vec3(0, 1.03, 0), vec3(.53, .13, .53)); if (t < .2) t += .08 * vn(q * 7.) + .03 * vn(q * 19.); put(max(t, in_) * .55, 7., q, 6.);
  { vec3 n = normalize(vec3(.34, .92, .10)); c = q - vec3(.40, 1.13, .20); t = dot(c, n); float w = length(c - n * t), nk = mix(.118, .038, smoothstep(.08, .25, t)); w = min(max(w - nk, abs(t - .10) - .37), disc(w, t - .43, .050, .022, .010)); put(w * .7, 15., c, 7.); }
  c = p - vec3(-.27, 1.325, -.12); c.xy *= rot(.05); q = vec3(c.x, c.z, c.y); l = length(q.xy); t = q.z + .07 * smoothstep(.0, .5, l) - .03 + .010 * (vn(q * 5.) - .5); r = disc(l, t, .60, .010, .004); r = min(r, max(abs(l - .595) - .011, abs(t + .035) - .045)); r = min(r, length(vec2(l - .600, t)) - .016); r = min(r, length(vec2(l - .40, t - .002)) - .016); r = min(r, length(vec2(l - .20, t - .002)) - .012);
  r = min(r, max(length(vec2(length(q.xz - vec2(0, .03)) - .105, q.y)) - .020, .0 - q.z)); put(r * .8, 14., q + 3., 8.);
#elif KIND == 3
  if ((a = box(p - vec3(0, .25, 0), vec3(1.25, .50, .75), .0)) > .3) return min(D_, a);
  p.x += .05; q = vec3(p.x * .84 + .02, p.y, p.z * 1.10); float az = abs(q.z); vec3 m = vec3(q.x, q.y, az);
  t = ell(q - vec3(-.91, .195, 0), vec3(.150, .170, .128)); t = smin(t, cone(q, vec3(-.86, .15, 0), vec3(-.60, .15, 0), .085, .11), .09);
  t = smin(t, cone(m, vec3(-.57, .15, 0), vec3(-.55, .145, .27), .135, .115), .07); t = smin(t, ell(q - vec3(-.36, .18, 0), vec3(.30, .175, .28)), .12); t = smin(t, ell(q - vec3(.02, .135, 0), vec3(.34, .145, .235)), .14);
  t = smin(t, cone(q, vec3(.05, .13, .125), vec3(.74, .10, .17), .125, .082), .05); t = smin(t, cone(q, vec3(.05, .13, -.125), vec3(.74, .11, -.16), .125, .082), .05);
  t = smin(t, cone(m, vec3(-.55, .16, .31), vec3(-.17, .13, .33), .085, .068), .05); t = smin(t, cone(m, vec3(-.17, .14, .32), vec3(-.21, .315, .05), .066, .056), .05); t = smin(t, ell(q - vec3(-.16, .0, 0), vec3(.84, .075, .43)) + .05 * vn(q * 5.) - .02, .13);
  if (t < .2) {
    vec3 w = q + .10 * vec3(vn(q * 4.), vn(q * 4. + 9.), vn(q * 4. + 19.)); float f = abs(vn(vec3(w.x * 2.2 + w.z * 3.2, w.y * 4., w.z * 6.5 - w.x * 3.)) - .5) + .5 * abs(vn(vec3(w.x * 6. - w.z * 3., w.y * 8., w.z * 11. + w.x * 4.)) - .5);
    t += .078 * (f - .22) * mix(.35, 1., smoothstep(-.78, -.5, q.x)); t += .0012 * sin(q.x * 210. + 3. * vn(q * 9.)) * sin(q.z * 210. + 3. * vn(q * 9. + 5.)); }
  put(max(t, q.x - .70 - .07 * vn(q * vec3(3., 8., 8.))) * .5, 7., q, 1.);
  for (int i = N0; i < 2; i++) { float z = i == 0 ? .16 : -.14; c = p - vec3(.96, .11, z * .95); c.yz *= rot(i == 0 ? -.40 : .46);
    t = cone(c, vec3(-.20, -.01, 0), vec3(.02, 0, 0), .058, .080); t = smin(t, cone(c, vec3(.070, .0, 0), vec3(.080, .17, 0), .076, .068), .09); t = smin(t, length((c - vec3(.085, .235, 0)) * vec3(1., 1., 1.)) - .072, .05); t = max(t, c.x - .130); t += .007 * sin(c.x * 70. + 2. * vn(c * 14.)) * smoothstep(.05, -.02, abs(c.x - .02) - .04) + .006 * (vn(c * 16.) - .5); put(t * .8, 8., c, float(i));
    { float f = ell(vec3(c.z, c.y - .215, 0), vec3(.082, .105, 1.)), h = ell(vec3(c.z, c.y + .020, 0), vec3(.066, .080, 1.)); f = smin(f, h, .14); t = min(max(f, abs(c.x - .140) - .016), max(max(h, c.y - .030), abs(c.x - .168) - .026)) * .7; put(t, 8., c + 2., 3.); }
  }
#elif KIND == 4
  if ((a = length(p - vec3(0, .62, 0)) - 1.15) > .3) return min(D_, a);
  t = ell(p - vec3(0, -.08, 0), vec3(.70, .25, .60)); if (t < .2) t -= .07 * vn(p * 7.) + .035 * vn(p * 17.) + .012 * vn(p * 41.); put(t * .6, 10., p, 0.);
  for (int i = N0; i < 22; i++) { float k = float(i), tier = k < 8. ? 0. : k < 16. ? 1. : 2.; a = k * 2.39996 + .5 + .3 * h1(k + 3.); float L = (tier == 0. ? .84 : tier == 1. ? .74 : .46) * (.80 + .36 * h1(k)), up = (tier == 0. ? .42 : tier == 1. ? .92 : 1.25) + .28 * (h1(k + 7.) - .5);
    q = p - vec3(0, .09 + .17 * tier + .05 * h1(k + 5.), 0); q.xz *= rot(a); q.xy *= rot(-up); float x = clamp(q.x / L, 0., 1.); q.y += (tier == 0. ? .24 + .16 * h1(k + 9.) : .40 + .25 * h1(k + 9.)) * L * x * x; q.z += .09 * L * sin(x * 3. + k) * x;
    float w = .150 * L / .8 * pow(max(sin(3.14159 * pow(x, .78)), 0.), .85) * (1. + .10 * sin(x * 46. + k)) + .008, z = abs(q.z); float y = q.y - z * .45 + .020 * sin(x * 21. + k * 2. + sign(q.z)) * smoothstep(0., .10, z) * 1.3 - .006 * smoothstep(.012, .0, z);
    t = length(vec3(max(max(-q.x, q.x - L), 0.), max(abs(y) - .0035, 0.), max(z - w, 0.))) - .0045; put(t * .5, 9., vec3(x, q.z / max(w, .01), q.x), k); }
  for (int i = N0; i < 13; i++) { float k = float(i); a = k * 2.39996; r = .135 * sqrt(k / 12.) * (1. + .2 * h1(k + 2.)); c = p - vec3(cos(a) * r, 1.10 - .30 * r * r * 20. * .4 + .05 * h1(k), sin(a) * r); put(length(c) - .050 - .010 * h1(k + 4.), 17., c, k); put(cone(p, vec3(0, .86, 0), vec3(cos(a) * r, 1.06 - 2.4 * r * r, sin(a) * r), .010, .007), 9., vec3(.5, .9, 0), 30.); }
  put(cone(p, vec3(0, .05, 0), vec3(.0, .88, 0), .034, .020), 9., vec3(.5, .9, 0), 31.);
#elif KIND == 8
  if ((a = box(p - vec3(0, .66, 0), vec3(W + .14, .80, D + .16), .02)) > .25) return min(D_, a);
  a = round_(p); float slat = abs(fract(a / 3.14159 * 7. + .5) - .5) / 7. * 3.14159 * D, board = abs(fract(p.y / B * 3. + .5) - .5) / 3. * B;
  t = min(lid(p, -.014 * smoothstep(.022, .0, slat), W), crate(p, 0., W) + .014 * smoothstep(.020, .0, board) * step(.01, p.y) * step(p.y, B - .01));
  bool sd = abs(p.x) > W - .03, up = p.y > B + .01 && !sd; float id = up ? floor(a / 3.14159 * 7. + .5) + 9. : floor(p.y / B * 3.) + (sd ? 4. : 0.); put(t * .9, 21., sd ? vec3(p.z, p.y, p.x) : vec3(p.x, up ? a * D : p.y, p.z * .2), id);
  float skin = min(lid(p, .030, 9.), crate(p, .030, 9.)), core = min(lid(p, -.105, 9.), crate(p, -.105, 9.)), iron = max(skin, abs(abs(p.x) - .47) - .066);
  iron = min(iron, max(max(skin, abs(abs(p.x) - W + .045) - .062), -core)); iron = min(iron, max(lid(p, .034, W + .03), p.y - B - .085)); iron = min(iron, max(crate(p, .034, W + .03), B - .070 - p.y)); iron = min(iron, max(crate(p, .036, W + .034), p.y - .085)); put(iron * .9, 2., p, 0.);
  float x = min(abs(abs(p.x) - .47), abs(abs(p.x) - W + .045)); r = min(length(vec3(x, p.y - .27, p.z - D - .030)), length(vec3(x, p.y - .51, p.z - D - .030))) - .030; float st = 3.14159 / 7., k = (floor(a / st) + .5) * st; vec2 cc = vec2(cos(k), sin(k)) * (D + .030); if (p.y > B + .1) r = min(r, length(vec3(x, (p.y - B) / LID - cc.y, p.z - cc.x)) - .030); put(r * .8, 2., p, 1.);
  float plate = box(p - vec3(0, B - .17, D + .045), vec3(.165, .185, .030), .018); plate = min(plate, max(length(vec2(p.x, p.y - B + .34)) - .125, abs(p.z - D - .045) - .030)); float hasp = box(p - vec3(0, B + .035, D + .070), vec3(.085, .125, .030), .022); hasp = min(hasp, length(vec3(p.x, p.y - B - .09, p.z - D - .095)) - .034);
  float hole = min(length(p.xy - vec2(0, B - .20)) - .040, max(abs(p.x) - .019 - (B - .20 - p.y) * .10, abs(p.y - B + .275) - .075)); plate = max(plate, -max(hole, D + .035 - p.z)); put(min(plate, hasp) * .9, 3., p, 2.); put(max(hole - .01, abs(p.z - D - .030) - .006), 4., p, 3.);
  q = p - vec3(W + .070, B * .50, 0); q.x -= (-.06 - q.y) * .22; t = length(vec2(length(q.zy + vec2(0, .05)) - .145, q.x)) - .026; t = min(t, box(p - vec3(W + .025, B * .60, 0), vec3(.030, .050, .062), .016)); put(t * .8, 2., p, 4.);
#else
  if ((a = box(p - vec3(0, .9, 0), vec3(1.0, .95, .72), 0.)) > .25) return min(D_, a);
  q = p; if (p.y < 1.2) q += .006 * (vec3(vn(p * 7.), vn(p * 7. + 5.), vn(p * 7. + 15.)) - .5);
  float b = box(q - vec3(0, .070, 0), vec3(.88, .085, .62), .020); b = min(b, box(q - vec3(0, .18, 0), vec3(.77, .09, .53), .020));
  b = min(b, max(box(q - vec3(0, .56, 0), vec3(.66, .34, .43), .014), -box(q - vec3(0, .57, .44), vec3(.48, .215, .045), .010))); b = min(b, box(q - vec3(0, .865, 0), vec3(.71, .025, .475), .020)); b = min(b, box(q - vec3(0, .905, 0), vec3(.76, .030, .525), .020)); b = min(b, box(q - vec3(0, .975, 0), vec3(.84, .065, .58), .018));
  if (b < .1) { float ch = vn(p * 8.) * .6 + vn(p * 19. + 3.) * .4; vec3 e = abs(q - vec3(0, .975, 0)) - vec3(.84, .065, .58); b = max(b, -(.030 - .10 * max(ch - .62, 0.) * 1. ) - b - 1.); b += .016 * smoothstep(.70, .92, ch); }
  put(b * .85, 6., p, 0.); const float T = 1.04;
#if KIND == 5
  q = p - vec3(0, T + .42, -.06); l = length(q.xy); a = atan(q.y, q.x); t = disc(l, q.z, .20, .022, .008); t = min(t, length(vec2(l - .200, q.z)) - .030); t = min(t, ell(q, vec3(.135, .135, .060)));
  float ra = abs(a + 1.5708) < .62 ? 1. : abs(mod(a + .2618, .5236) - .2618) * l, lg = step(0., cos(a * 6.)) * .08; t = min(t, max(max(ra - .052 * (1. - (l - .2) / (.17 + lg)), l - .37 - lg), max(.2 - l, abs(q.z) - .022 + ra * .35)) * .7);
  c = p - vec3(0, T, -.06); l = length(c.xz); t = min(t, cone(c, vec3(0), vec3(0, .18, 0), .042, .026)); t = min(t, length(vec3(c.x, (c.y - .10) * 1.6, c.z)) - .055); t = min(t, disc(l, c.y - .016, .175, .018, .008)); t = min(t, disc(l, c.y - .045, .110, .016, .008)); put(t * .9, 3., q, 1.);
  for (int i = N0; i < 2; i++) { float k = float(i); c = p - vec3(k < .5 ? -.60 : .60, T, .14); l = length(c.xz); a = atan(c.z, c.x); float H = .30 + .07 * k; t = min(disc(l, c.y - .014, .112, .014, .006), length(vec2(l - .108, c.y - .030)) - .012); put(t, 3., c, 2. + k);
    t = disc(l, c.y - H * .5, .052 + .009 * sin(a * 3. + k * 2.) * smoothstep(.0, H, c.y) + .020 * smoothstep(.06, .02, c.y) + .006 * vn(c * 18.), H * .5, .012); t = max(t, -(length(c - vec3(0, H + .045, 0)) - .060)); put(t * .8, 18., c, H); put(cone(c, vec3(0, H - .03, 0), vec3(.004, H + .025, 0), .005, .004), 4., c, 0.); c.y -= H + .070; put(ell(c - vec3(0, .012, 0), vec3(.020 * (1. - smoothstep(-.02, .09, c.y) * .75), .060, .020)) * .5, 19., c, 0.); }
  c = p - vec3(0, .57, .402); l = length(c.xy); put(min(length(vec2(l - .13, c.z)) - .018, ell(c, vec3(.060, .060, .032))), 3., c, 4.);
#elif KIND == 6
  q = p - vec3(0, T, 0); l = length(q.xz); t = max(abs(length(q - vec3(0, .42, 0)) - .345) - .016, q.y - .36); t = min(t, length(vec2(l - .345, q.y - .36)) - .026); t = min(t, disc(l, q.y - .022, .19, .024, .010)); t = min(t, disc(l, q.y - .060, .120, .020, .010)); t = min(t, disc(l, q.y - .085, .070, .045, .006)); t = min(t, length(vec2(l - .303, q.y - .245)) - .012);
  c = vec3(abs(q.x) - .365, q.y - .25, q.z); t = min(t, length(vec2(length(c.xy) - .070, c.z)) - .014); put(t * .85, 3., q, 1.); put(disc(l, q.y - .29 - .003 * vn(q * 6.), .325, .008, .002), 22., q, 2.);
  c = p - vec3(0, .57, .400); l = length(c.xy); t = length(vec2(length(c.xy - vec2(.082, 0)) - .125, c.z - .006 - .10 * c.y)) - .016; t = min(t, length(vec2(length(c.xy + vec2(.082, 0)) - .125, c.z - .006 + .10 * c.y)) - .016); put(t * .9, 3., c, 4.);
  for (int i = N0; i < 2; i++) { float k = float(i); c = p - vec3(k < .5 ? -.60 : .58, T, .12 + .05 * k); put((ell(c - vec3(0, .070, 0), vec3(.130, .082, .100)) + .020 * vn(c * 9. + k)) * .8, 23., c, k); }
#else
  q = p - vec3(0, T, -.02); l = length(q.xz); a = atan(q.z, q.x); t = max(abs(length(q - vec3(0, .27, 0)) - .25) - .016, q.y - .22); t = min(t, length(vec2(l - .245, q.y - .22)) - .024); t = min(t, disc(l, q.y - .018, .15, .020, .008)); t = min(t, length(vec2(l - .215, q.y - .12)) - .012); put(t * .85, 2., q, 1.);
  t = ell(q - vec3(0, .18, 0), vec3(.220, .085, .220)); if (t < .1) t += .10 * abs(vn(q * 15.) - .5) * 1.6 + .03 * vn(q * 34.); put(t * .5, 12., q, 2.);
  for (int i = N0; i < 6; i++) { float k = float(i); a = k * 2.39996; float H = .17 + .20 * h1(k + 3.) * (1.3 - .15 * k), rr2 = .034 * k; c = q - vec3(cos(a) * rr2, .215, sin(a) * rr2); c.x += .026 * sin(c.y * 17. + k * 2.) * c.y / H; float w = .056 * pow(clamp(1. - c.y / H, 0., 1.), 1.35) * smoothstep(-.06, .03, c.y) + .002; put(max(length(c.xz) - w, max(c.y - H, -c.y - .03)) * .45, 24., vec3(c.y / H, 0, 0), k); }
  vec3 h = vec3(abs(p.x), p.yz), u = vec3(.46, T - .02, -.08); float hn = 1e3, rr = .105, al = 0.;
  for (int i = 1 + N0; i < 10; i++) { float s = float(i) / 9.; vec3 v = vec3(.46 + .30 * sin(s * 2.7) * smoothstep(.12, .62, s), T - .02 + .72 * s, -.08 + .16 * s * s); float r2 = .105 * pow(1. - .93 * s, .8), e = cone(h, u, v, rr, r2); if (e < hn) al = s; hn = smin(hn, e, .015); u = v; rr = r2; }
  hn += .0045 * sin(p.y * 105. + 4. * vn(p * 9.)) * smoothstep(1., .3, al) + .004 * vn(p * vec3(50., 9., 50.)); put(hn * .75, 11., vec3(p.x * 4., p.y * 4., al), 1.); t = disc(length(h.xz - vec2(.46, -.08)), p.y - T - .045, .168 - .020 * smoothstep(.02, .09, p.y - T), .050, .012); put(t, 2., p, 3.);
  c = p - vec3(0, .585, .425); c.x = abs(c.x); t = ell(c - vec3(0, .035, -.02), vec3(.150, .140, .120)); t = smin(t, ell(c - vec3(.075, -.060, .030), vec3(.055, .038, .050)), .05); t = smin(t, box(c - vec3(0, -.120, .020), vec3(.066, .050, .050), .025), .045);
  t = max(t, -ell(c - vec3(.060, -.012, .104), vec3(.046, .043, .072))); t = max(t, -(max(abs(c.x) * 1.6 + c.y * .5 + .005, abs(c.y + .070) - .030) + step(.3, abs(c.z - .1)))); t = max(t, -max(abs(mod(c.x + .0125, .025) - .0125) - .0022, max(c.y + .105, .055 - c.z))); put(t * .7, 11., c * 4., 2.);
#endif
#endif
  return D_;
}
#if KIND == 5 || KIND == 7
vec3 fire_(float u) { return KIND == 5 ? (u < .5 ? vec3(-.60, 1.44, .14) : vec3(.60, 1.51, .14)) : vec3(0, 1.45, -.02); }
#endif
uint S_; float rnd() { S_ = S_ * 747796405u + 2891336453u; uint w = ((S_ >> ((S_ >> 28u) + 4u)) ^ S_) * 277803737u; return float((w >> 22u) ^ w) / 4294967295.; }
/* fine relief of the matter, on top of the shape */
float relief(float m, vec3 p, vec3 q, float id) {
  if (m == 1. || m == 21.) { vec3 g = vec3(q.x * 2.2 + id * 7., q.y * 30. + 3. * vn(vec3(q.x * 3., q.y * 5., id)), q.z * 30. + id); return .0065 * vn(g * vec3(1., 1.8, 1.8)) + .004 * vn(g * vec3(2., 4., 4.)) - .012 * smoothstep(.72, .80, vn(vec3(q.x * .9 + id, q.y * 19., q.z * 9. + id))); }
  if (m == 2. || m == 3.) return .0035 * vn(p * 34.) + .0012 * vn(p * 95.);
  if (m == 14.) return .008 * vn(p * 26.) * smoothstep(.45, .62, fbm(p * 4.6)) + .003 * vn(p * 70.);
  if (m == 20.) return .0012 * vn(p * 60.) - .004 * smoothstep(.665, .69, fbm(p * 7.));
  if (m == 6.) return .004 * vn(p * 24.) + .0035 * vn(p * 60.) - .010 * smoothstep(.035, .0, abs(fbm(p * 1.9 + 4.) - .52));
  if (m == 7.) return .0016 * vn(q * vec3(260., 90., 90.)) + .0016 * vn(q * vec3(70., 260., 260.)) + .003 * vn(q * 40.);
  if (m == 8.) return .004 * vn(q * 48.) + .002 * vn(q * 110.);
  if (m == 9.) return .006 * smoothstep(.10, .0, abs(fract(q.x * 9. - abs(q.y) * 1.3) - .5)) + .002 * vn(q * vec3(40., 9., 9.));
  if (m == 10.) return .020 * vn(p * 42.) + .010 * vn(p * 95.);
  if (m == 11.) return .004 * vn(q * 9.) + .002 * vn(q * 26.);
  if (m == 13.) return .0012 * vn(p * 60.);
  if (m == 16.) return .010 * sin(q.x * 130. + q.y * 190.);
  if (m == 23.) return .006 * vn(p * 50.);
  return 0.;
}
const float PI = 3.14159265;
void main() {
  const float YAW = KIND == 3 ? .92 : KIND >= 5 && KIND < 8 ? .34 : .46, PITCH = KIND == 3 ? .40 : KIND == 4 ? .36 : .30;
  const float MID = KIND == 3 ? .22 : KIND == 8 ? .63 : KIND >= 5 ? .85 : KIND == 1 ? .80 : KIND == 4 ? .56 : KIND == 2 ? .78 : .56, ZOOM = KIND == 0 ? 3.35 : KIND == 3 ? 3.62 : KIND == 8 ? 3.16 : KIND >= 5 ? 3.02 : KIND == 1 ? 3.15 : KIND == 4 ? 3.80 : 3.45;
  S_ = uint(gl_FragCoord.x) * 1973u + uint(gl_FragCoord.y) * 9277u * 31u + PASS * 26699u * 7919u + 1u; rnd(); S_ ^= PASS * 0x9E3779B9u; rnd();
  vec2 u = (gl_FragCoord.xy - .5 + vec2(rnd(), rnd()) - R * .5) / R.y;
  float cy = cos(YAW), sy = sin(YAW), cp = cos(PITCH), sp = sin(PITCH); vec3 z = vec3(sy * cp, sp, cy * cp), x = normalize(vec3(cy, 0, -sy)), y = cross(z, x), at = vec3(KIND == 3 ? .07 : KIND == 2 ? -.10 : 0., MID, KIND == 3 ? .02 : 0.);
  vec3 e = at + z * 7.4, r = normalize(-z * ZOOM + x * u.x + y * u.y), L = normalize(-.56 * x + .62 * y + .74 * z), F = normalize(.86 * x + .18 * y - .30 * z), T1 = normalize(cross(L, vec3(0, 1, .1))), T2 = cross(L, T1);
  const float CL = .972; const vec3 LAMP = vec3(1.75, 1.38, .94) * 17.;
  vec3 back = vec3(.0150, .0105, .0072) * (.25 + 1.6 * exp(-dot(u - vec2(-.10, .13), u - vec2(-.10, .13)) * 5.)), sum = vec3(0), w = vec3(1); float t = 5.2, fade = 1.;
  vec3 haze = vec3(0);
#if KIND == 5 || KIND == 7
  for (int i = N0; i < (KIND == 5 ? 2 : 1); i++) { vec3 to = fire_(float(i)) - e; float off = length(to - r * dot(to, r)); haze += KIND == 5 ? vec3(.110, .052, .016) * exp(-off * 8.) : vec3(.085, .030, .007) * exp(-off * 5.); }
#endif
  for (int b = N0; b < BOUNCES; b++) {
    bool hit = false; float m = 1.;
    for (int i = N0; i < STEPS; i++) { m = map(e + r * t); if (m < .00045 * max(t, .6)) { hit = true; break; } t += m; if (t > 14.) break; }
    if (!hit) { if (b == N0) { sum = back; break; } float s = dot(r, y) * .5 + .5; sum += w * (dot(r, L) > CL ? LAMP : vec3(.060, .054, .052) + vec3(.17, .155, .140) * s * s + vec3(.55, .64, .78) * smoothstep(.55, .95, dot(r, F)) * .8); break; }
    vec3 p = e + r * t, q = Q_, n = vec3(0); float k = M_, id = I_, base = D_;
    for (int i = N0; i < 4; i++) { vec3 h = .5773 * (2. * vec3(float(((i + 3) >> 1) & 1), float((i >> 1) & 1), float(i & 1)) - 1.); float d = map(p + h * .0022); n += h * (d - (M_ == k ? relief(k, p + h * .0022, Q_, I_) : 0.)); }
    n = normalize(n); if (dot(n, r) > 0.) n = normalize(n - r * dot(n, r) * 1.02);
    vec2 cu = vec2(0); for (int i = N0; i < 2; i++) { float s = i == 0 ? .035 : -.020, d = map(p + n * s); cu[i] = d; }
    float dirt = clamp((.035 - cu.x) * 38., 0., 1.), ridge = clamp((.020 + cu.y) * 75., 0., 1.);
    /* matter */
    vec3 c = vec3(.1), f0 = vec3(.04), lit = vec3(0); float ro = .7, thr = 0., n1 = fbm(p * 5.), n2 = fbm(p * 19. + 4.), fi = vn(p * 90.);
    if (k == 1. || k == 21.) { float v = 3. * vn(vec3(q.x * 3., q.y * 5., id)); vec3 g = vec3(q.x * 2.2 + id * 7., q.y * 30. + v, q.z * 30. + id); float ring = vn(vec3(q.x * 1.1 + id * 5., q.y * 13. + v * .8, q.z * 13.)), fb = vn(g * vec3(2., 3., 3.)), cr = smoothstep(.70, .80, vn(vec3(q.x * .9 + id, q.y * 19., q.z * 9. + id)));
      c = k == 21. ? mix(vec3(.030, .0165, .0095), vec3(.115, .066, .036), smoothstep(.2, .8, ring)) : mix(vec3(.060, .046, .035), vec3(.190, .145, .105), smoothstep(.2, .85, ring)) * mix(vec3(1), vec3(.80, .86, .92), n1); c *= (.60 + .7 * fb) * (.80 + .4 * h1(id + 2.)) * (1. - .75 * cr);
      c = mix(c, c * 1.7 + .012, ridge * .55); c *= 1. - .62 * dirt; ro = .62 + .25 * fb; f0 = vec3(.035); }
    else if (k == 2. || k == 14.) { float ru = k == 2. ? smoothstep(.56, .70, n1 * .75 + .25 * n2 + .10 * dirt) * .75 : smoothstep(.42, .56, n1 * .7 + .3 * n2 + .12 * dirt - .10 * ridge), sc = smoothstep(.80, .92, vn(vec3(q.x * 9. + q.y * 50., q.y * 8. - q.x * 30., q.z * 50.)));
      vec3 me = mix(vec3(.135, .130, .126), vec3(.46, .445, .42), ridge * .7 + .25 * sc) * (.55 + .8 * n2); vec3 rs = mix(mix(vec3(.040, .017, .009), vec3(.120, .050, .020), n2 * 1.3 - .15), vec3(.20, .100, .042), smoothstep(.62, .80, vn(p * 31.)) * .6) * (.7 + .5 * fi); if (k == 2.) me *= KIND == 8 ? .85 : .62;
      f0 = mix(me, vec3(.03), ru); c = mix(vec3(.012), rs, ru); c *= 1. - .55 * dirt; f0 *= 1. - .6 * dirt; ro = mix(.52 + .22 * n2, .94, ru); }
    else if (k == 3.) { float ta = smoothstep(.26, .60, n1 * .6 + .4 * n2 + .35 * dirt - .30 * ridge); f0 = mix(vec3(.56, .385, .165), vec3(.175, .112, .047), ta) * (.80 + .3 * fi); c = mix(vec3(.004), vec3(.030, .021, .010), ta); c = mix(c, vec3(.030, .046, .034), smoothstep(.72, .9, dirt * .6 + n2 * .6) * .6); f0 *= 1. - .70 * dirt; ro = mix(.52, .66, ta) + .12 * n2; }
    else if (k == 20.) { float ch = smoothstep(.665, .69, fbm(p * 7.) + .34 * ridge * n2), sc = smoothstep(.87, .93, vn(vec3(p.x * 11. + p.y * 60., p.y * 7. - p.x * 20., p.z * 30.))); vec3 pa = mix(vec3(.0125, .0205, .0165), vec3(.022, .033, .026), n1) * (.8 + .35 * n2); float ru = smoothstep(.45, .7, n2);
      c = mix(pa, mix(vec3(.03), vec3(.13, .052, .018), ru), ch); f0 = mix(vec3(.040), mix(vec3(.34, .33, .31), vec3(.04), ru), max(ch, sc * .5)); ro = mix(.56 + .20 * n1, .74, ch); c *= 1. - .6 * dirt; f0 *= 1. - .4 * dirt; c = mix(c, vec3(.060, .046, .032), smoothstep(.55, .85, n.y) * .28 * n1); }
    else if (k == 4.) { c = vec3(.004); ro = .9; }
    else if (k == 5.) { float pl = floor(p.z / .46 + .2), v = 2. * vn(vec3(p.x * 1.4, p.z * 4., pl)); float rg = vn(vec3(p.x * .8 + pl * 5., p.z * 15. + v, 3.)), fb = vn(vec3(p.x * 5., p.z * 90. + v * 3., 1.)), gap = smoothstep(.012, .004, abs(fract(p.z / .46 + .2 + .5) - .5) * .46); c = mix(vec3(.018, .0098, .0058), vec3(.050, .028, .0155), rg) * (.55 + .75 * fb) * (1. - .85 * gap) * (.5 + .7 * n1); ro = .55 + .3 * fb; n = normalize(n + vec3(0, 0, (fb - .5) * .16)); }
    else if (k == 6.) { vec3 a = KIND == 5 ? vec3(.345, .318, .272) : KIND == 6 ? vec3(.150, .158, .142) : vec3(.072, .065, .063); float cr = smoothstep(.035, .0, abs(fbm(p * 1.9 + 4.) - .52)), sp = smoothstep(.55, .9, vn(p * 52.)); c = a * (.55 + .55 * n1 + .25 * n2) * (1. - .30 * sp); c = mix(c, a * (KIND == 7 ? vec3(1.9, .95, .72) : vec3(.34, .30, .26)), cr * .8);
      c = mix(c, a * 1.35, ridge * .35); float gr = smoothstep(.50, .78, n1 + .35 * smoothstep(.5, .0, p.y) + .25 * dirt); c = mix(c, KIND == 7 ? vec3(.030, .016, .013) : KIND == 6 ? vec3(.052, .066, .026) : vec3(.17, .125, .078), gr * .62); c *= 1. - .62 * dirt; ro = KIND == 7 ? .42 + .3 * n2 : .72; }
    else if (k == 7.) { vec3 a = KIND == 3 ? vec3(.36, .315, .245) : vec3(.10, .060, .040); c = a * (.72 + .4 * n1) * (.88 + .24 * vn(q * vec3(160., 160., 160.))); c = mix(c, a * vec3(.42, .33, .24), smoothstep(.54, .74, fbm(p * 2.7 + 2.)) * .75); c = mix(c, a * vec3(.30, .24, .18), smoothstep(.13, .0, p.y) * .55 * (KIND == 3 ? 1. : 0.)); c *= 1. - .35 * dirt; ro = .95; f0 = vec3(.02); }
    else if (k == 8.) { c = mix(vec3(.018, .0105, .0065), vec3(.052, .030, .018), n1) * (.7 + .5 * n2); c = mix(c, vec3(.13, .088, .056), ridge * .30 + .25 * smoothstep(.6, .8, n2)); c *= 1. - .5 * dirt; ro = .46 + .3 * n2; }
    else if (k == 9.) { float ve = smoothstep(.10, .0, abs(fract(q.x * 9. - abs(q.y) * 1.3) - .5)) * .5 + smoothstep(.10, .02, abs(q.y)); c = mix(vec3(.030, .070, .018), vec3(.085, .135, .034), .5 * h1(id + 1.) + .6 * n1 - .05); c = mix(c, vec3(.15, .19, .070), clamp(ve, 0., 1.) * .45); float ol = smoothstep(.55, .80, n2 * .5 + .35 * q.x + .25 * abs(q.y) * h1(id + 6.) + .12 * h1(id)); c = mix(c, vec3(.17, .105, .032), ol * .75); c *= .85 + .3 * fi; thr = .38; ro = .42 + .2 * n2; }
    else if (k == 10.) { c = mix(vec3(.020, .0125, .008), vec3(.078, .052, .033), n2 * .9 + .2 * n1 - .15); c = mix(c, vec3(.13, .115, .095), smoothstep(.74, .80, vn(p * 30.)) * .7); if (id == 9.) c *= vec3(.52, .55, .58) * (.55 + .8 * n1); ro = .95; f0 = vec3(.02); }
    else if (k == 11.) { c = mix(vec3(.20, .140, .078), vec3(.50, .415, .285), n1 * .7 + .3 * n2); if (KIND == 7 && id == 1.) c = mix(c * .78, vec3(.055, .042, .032), smoothstep(.45, 1., q.z)) * (.7 + .5 * vn(q * vec3(14., 2., 2.))); c *= 1. - .72 * dirt; ro = .48; }
    else if (k == 12.) { float h = smoothstep(.40, .66, vn(p * 17.) * .55 + n2 * .45) * (1. - .6 * ridge); c = vec3(.030, .026, .024); lit = mix(vec3(1.3, .12, .01), vec3(3.4, 1.05, .16), h * h) * h * 1.5; ro = .95; }
    else if (k == 13.) { float li = smoothstep(.25, .45, abs(fract((q.y + .35 * q.x) * 26.) - .5)) * step(.35, vn(vec3(q.x * 44., floor((q.y + .35 * q.x) * 26.), q.z * 30.))); c = vec3(.30, .255, .185) * (.70 + .45 * n1); c *= 1. - .48 * li * step(.35, vn(q * 3.)); c = mix(c, vec3(.27, .175, .085), smoothstep(.56, .8, n1) * .5); c *= 1. - .3 * dirt; thr = .15; ro = .9; }
    else if (k == 15.) { c = mix(vec3(.006, .020, .008), vec3(.060, .050, .034), smoothstep(.5, .8, n2) * .45); f0 = vec3(.06); ro = .50 + .25 * smoothstep(.4, .7, n2); }
    else if (k == 16.) { c = vec3(.150, .105, .060) * (.55 + .6 * vn(vec3(q.x * 130. + q.y * 190., q.y * 60., 1.))); ro = .95; }
    else if (k == 17.) { c = mix(vec3(.17, .008, .010), vec3(.29, .030, .014), n1) * (.75 + .4 * n2); c = mix(c, vec3(.02, .012, .008), smoothstep(.016, .008, length(q.xz)) * step(0., q.y)); ro = .55 + .15 * n2; }
    else if (k == 18.) { c = vec3(.66, .575, .42) * (.85 + .2 * n2); lit = vec3(.55, .25, .07) * smoothstep(-.13, .0, q.y - id) * .55; ro = .38; thr = .15; }
    else if (k == 19.) { lit = mix(vec3(1.9, 1.02, .30), vec3(1.5, 1.15, .62), smoothstep(.06, .0, q.y)); c = vec3(0); }
    else if (k == 24.) { lit = mix(vec3(1.7, .62, .10), vec3(.75, .13, .02), smoothstep(.1, .95, q.x)); c = vec3(0); }
    else if (k == 22.) { c = vec3(.010, .012, .010); f0 = vec3(.03); ro = .04; n = normalize(vec3(.02 * (vn(p * 9.) - .5), 1, .02 * (vn(p * 9. + 4.) - .5))); }
    else if (k == 23.) { c = (id < .5 ? vec3(.030, .028, .028) : vec3(.40, .375, .33)) * (.65 + .6 * n2); ro = .5; }
    if (b == N0 && (k == 5. || (k == 10. && id == 9.))) { fade = exp(-max(0., length(p.xz) - 1.15) * (KIND == 3 ? 2.2 : 1.5)); sum = back * (1. - fade); w *= fade; }
    sum += w * lit; if (k == 19. || k == 24.) break;
#if KIND == 5 || KIND == 7
    { float un = rnd(), sz = KIND == 5 ? .03 : .11; vec3 to = fire_(un) + sz * (2. * vec3(rnd(), rnd(), rnd()) - 1.) - p; float far = length(to), sh = .012, lo = KIND == 5 ? .075 : .15; to /= far; float nl = dot(n, to);
      if (nl > 0.) { bool free = true; vec3 s0 = p + n * .004; for (int i = N0; i < 70; i++) { if (sh > far - lo) break; float d = map(s0 + to * sh); if (d < .0008) { free = M_ == 24. || M_ == 19. || M_ == 12.; break; } sh += d; }
        vec3 H = normalize(to - r); float a = max(ro * ro, .01), nh = max(dot(n, H), 0.), q_ = nh * nh * (a * a - 1.) + 1.; if (free) sum += min(w * (c / PI + f0 * a * a / (PI * q_ * q_) * .25 / max(dot(n, -r), .15)) * nl / (far * far + .012) * (KIND == 5 ? vec3(1.05, .46, .12) * 4.5 : vec3(1.9, .62, .12) * 1.5), vec3(2.5)); } }
#endif
    /* the next ray: to the lamp, along the gloss or anywhere */
    float pl = .48, ps = (1. - pl) * clamp(.25 + 1.2 * (f0.g - .04) * 3. + (.6 - ro) * .4, .12, .82), pc = 1. - pl - ps, al = max(ro * ro, .004), a2 = al * al, xi = rnd(), x1 = rnd(), x2 = rnd() * 2. * PI; vec3 v = -r, d, tx = normalize(abs(n.y) < .9 ? cross(n, vec3(0, 1, 0)) : cross(n, vec3(1, 0, 0))), ty = cross(n, tx);
    if (xi < pl) { float ct = mix(CL, 1., x1), s = sqrt(1. - ct * ct); d = T1 * s * cos(x2) + T2 * s * sin(x2) + L * ct; }
    else if (xi < pl + ps) { float ct = sqrt((1. - x1) / (1. + (a2 - 1.) * x1)), s = sqrt(max(0., 1. - ct * ct)); d = reflect(r, tx * s * cos(x2) + ty * s * sin(x2) + n * ct); }
    else { float s = sqrt(x1); d = tx * s * cos(x2) + ty * s * sin(x2) + n * sqrt(1. - x1); if (rnd() < thr) d -= 2. * n * dot(n, d); }
    d = normalize(d); float nl = dot(n, d), nv = max(dot(n, v), .02); vec3 H = normalize(d + v); float nh = max(dot(n, H), 0.), q_ = nh * nh * (a2 - 1.) + 1., Dg = a2 / (PI * q_ * q_), pdf = pl * (dot(d, L) > CL ? 1. / (2. * PI * (1. - CL)) : 0.) + pc * abs(nl) / PI * (nl > 0. ? 1. - thr : thr);
    vec3 f = vec3(0);
    if (nl > 0.) { pdf += ps * Dg * nh / max(4. * dot(H, v), .001); float gk = al * .5, G = 1. / ((nl * (1. - gk) + gk) * (nv * (1. - gk) + gk) * 4.); vec3 Fr = f0 + (1. - f0) * pow(1. - max(dot(H, v), 0.), 5.) * (1. - ro * .7); f = c / PI * (1. - thr) * (1. - Fr) + Fr * Dg * G; } else f = c / PI * thr * vec3(1.1, 1.25, .7);
    if (pdf < 1e-5 || dot(f, vec3(1)) == 0.) break;
    w *= min(f * abs(nl) / pdf, vec3(6.)); e = p + n * (nl > 0. ? .0030 : -.028); r = d; t = .002;
  }
  o = vec4(min(sum + haze, vec3(9.)), 1);
}
