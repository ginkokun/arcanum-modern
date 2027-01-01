#version 300 es
/* A chest under the lamp of the windows: walnut boards, wrought iron, a brass lock. It stands for
 * a container where a person has a portrait. */
precision highp float;
uniform vec2 R;
out vec4 o;
const float YAW = .46, PITCH = .30, W = .86, D = .58, B = .80, LID = .86; /* half width, half depth, height of the box, how round the lid is */
float h1(float n) { return fract(sin(n * 127.1) * 43758.5453); }
float h3(vec3 p) { p = fract(p * vec3(.1031, .1030, .0973)); p += dot(p, p.yxz + 33.33); return fract((p.x + p.y) * p.z); }
float vn(vec3 p) {
  vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(mix(h3(i), h3(i + vec3(1,0,0)), f.x), mix(h3(i + vec3(0,1,0)), h3(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(h3(i + vec3(0,0,1)), h3(i + vec3(1,0,1)), f.x), mix(h3(i + vec3(0,1,1)), h3(i + vec3(1,1,1)), f.x), f.y), f.z);
}
/* each layer is turned, so that no grid shows */
const mat3 TURN = mat3(.00, 1.60, 1.20, -1.60, .72, -.96, -1.20, -.96, 1.28);
float fbm(vec3 p) { float s = 0., a = .5; for (int i = 0; i < 5; i++) { s += a * vn(p); a *= .5; p = TURN * p + 11.7; } return s / .97; }
vec3 pits(vec3 p) { return vec3(fbm(p), fbm(p + 7.), fbm(p + 15.)) - .5; }
float box(vec3 p, vec3 b, float r) { vec3 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.) - r; }
/* how far round the lid: 0 in front, pi behind */
float round_(vec3 p) { return atan((p.y - B) / LID, p.z); }
float lid(vec3 p, float grow, float wide) {
  vec2 q = vec2(p.z, (p.y - B) / LID);
  float c = (length(q) - D - grow) * .9;
  return max(max(c, abs(p.x) - wide), B + .012 - p.y);
}
float crate(vec3 p, float grow, float wide) { return box(p - vec3(0, B * .5, 0), vec3(wide, B * .5, D + grow), .012); }
/* what is nearest: x = distance, y = 1 wood, 2 iron, 3 brass, 4 dark, 5 table */
vec2 near(vec2 a, vec2 b) { return a.x < b.x ? a : b; }
vec2 map(vec3 p) {
  vec2 d = vec2(1e3, 0);
  d = near(d, vec2(p.y, 5));
  float out_ = box(p - vec3(0, .66, 0), vec3(W + .14, .80, D + .16), .02);
  if (out_ > .25) return near(d, vec2(out_, 1));
  float a = round_(p), slat = abs(fract(a / 3.14159 * 7. + .5) - .5) / 7. * 3.14159 * D, board = abs(fract(p.y / B * 3. + .5) - .5) / 3. * B;
  float wood = min(lid(p, -.014 * smoothstep(.022, .0, slat), W), crate(p, 0., W) + .014 * smoothstep(.020, .0, board) * step(.01, p.y) * step(p.y, B - .01));
  d = near(d, vec2(wood * .9, 1));
  /* iron: straps over the lid and down the front, the trims of the edges */
  float skin = min(lid(p, .030, 9.), crate(p, .030, 9.)), core = min(lid(p, -.105, 9.), crate(p, -.105, 9.));
  float iron = max(skin, abs(abs(p.x) - .47) - .066);
  iron = min(iron, max(max(skin, abs(abs(p.x) - W + .045) - .062), -core));   /* an end is boards in an iron frame */
  iron = min(iron, max(lid(p, .034, W + .03), p.y - B - .085));          /* the lower edge of the lid */
  iron = min(iron, max(crate(p, .034, W + .03), B - .070 - p.y));         /* the upper edge of the box */
  iron = min(iron, max(crate(p, .036, W + .034), p.y - .085));            /* the foot */
  d = near(d, vec2(iron * .9, 2));
  /* rivets */
  float x = min(abs(abs(p.x) - .47), abs(abs(p.x) - W + .045)), r = 1e3;
  for (int i = 0; i < 2; i++) r = min(r, length(vec3(x, p.y - .27 - .24 * float(i), p.z - D - .030)) - .030);
  float step_ = 3.14159 / 7., k = (floor(a / step_) + .5) * step_; vec2 c = vec2(cos(k), sin(k)) * (D + .030);
  if (p.y > B + .1) r = min(r, length(vec3(x, (p.y - B) / LID - c.y, p.z - c.x)) - .030);
  d = near(d, vec2(r * .8, 2));
  /* the lock: a plate, a hasp that comes down from the lid, a keyhole */
  float plate = box(p - vec3(0, B - .17, D + .045), vec3(.165, .185, .030), .018);
  plate = min(plate, max(length(vec2(p.x, p.y - B + .34)) - .125, abs(p.z - D - .045) - .030));
  float hasp = box(p - vec3(0, B + .035, D + .070), vec3(.085, .125, .030), .022);
  hasp = min(hasp, length(vec3(p.x, p.y - B - .09, p.z - D - .095)) - .034);
  float hole = min(length(p.xy - vec2(0, B - .20)) - .040, max(abs(p.x) - .019 - (B - .20 - p.y) * .10, abs(p.y - B + .275) - .075));
  plate = max(plate, -max(hole, D + .035 - p.z));
  d = near(d, vec2(min(plate, hasp) * .9, 3));
  d = near(d, vec2(max(hole - .01, abs(p.z - D - .030) - .006), 4));
  /* the ring at the side */
  vec3 q = p - vec3(W + .070, B * .50, 0); q.x -= (-.06 - q.y) * .22;
  float ring = length(vec2(length(q.zy + vec2(0, .05)) - .145, q.x)) - .026;
  ring = min(ring, box(p - vec3(W + .025, B * .60, 0), vec3(.030, .050, .062), .016));
  return near(d, vec2(ring * .8, 2));
}
vec3 slope(vec3 p) { const vec2 e = vec2(.0016, -.0016); return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x + e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x); }
float shade(vec3 p, vec3 l) { float r = 1., t = .02; for (int i = 0; i < 46; i++) { float h = map(p + l * t).x; r = min(r, 9. * h / t); t += clamp(h, .012, .12); if (r < .002 || t > 4.) break; } return smoothstep(0., 1., r); }
float hollow(vec3 p, vec3 n) { float s = 0., w = 1.; for (int i = 1; i < 6; i++) { float h = .035 * float(i * i) * .5; s += (h - map(p + n * h).x) * w; w *= .62; } return clamp(1. - 2.1 * s, 0., 1.); }
vec3 tone(vec3 v) { v *= 1.18; v = v * (2.51 * v + .03) / (v * (2.43 * v + .59) + .14); return pow(clamp(v, 0., 1.), vec3(1. / 2.2)); }
vec3 look(vec2 f) {
  vec2 u = (f - R * .5) / R.y;
  float cy = cos(YAW), sy = sin(YAW), cp = cos(PITCH), sp = sin(PITCH);
  vec3 z = vec3(sy * cp, sp, cy * cp), x = normalize(vec3(cy, 0, -sy)), y = cross(z, x), at = vec3(0., .63, 0.);
  const float FAR = 7.4; vec3 e = at + z * FAR, r = normalize(-z * 3.16 + x * u.x + y * u.y);
  /* the lamp hangs at the upper left, as over every window */
  vec3 L = normalize(-.56 * x + .62 * y + .74 * z);
  const vec3 KEY = vec3(1.75, 1.40, .98) * 1.55, AMB = vec3(.20, .185, .18);
  float t = FAR - 2.2; vec2 m = vec2(0); bool hit = false;
  for (int i = 0; i < 190; i++) { m = map(e + r * t); if (m.x < .0006 * t) { hit = true; break; } t += m.x * .85; if (t > 16.) break; }
  float glow = exp(-dot(u - vec2(-.10, .13), u - vec2(-.10, .13)) * 5.);
  vec3 back = vec3(.0150, .0105, .0072) * (.25 + 1.6 * glow);
  if (!hit) return back;
  vec3 p = e + r * t, n = slope(p), c, f0 = vec3(.04); float rough = .8, gloss = .25;
  float n1 = fbm(p * 5.), n2 = fbm(p * 21. + 4.), fine = vn(p * 90.);
  float edge = clamp((map(p + n * .03).x - .03) * -40., 0., 1.);                 /* dirt lies in the corners */
  float ridge = clamp((.022 - -map(p - n * .022).x) * 70., 0., 1.);             /* and edges are worn bare */
  if (m.y < 1.5) {
    float a = round_(p); bool side = abs(n.x) > .7, up = p.y > B + .01 && !side; float id = up ? floor(a / 3.14159 * 7. + .5) + 9. : floor(p.y / B * 3.) + (side ? 4. : 0.);
    float v = up ? a * D : p.y; vec3 g = side ? vec3(p.z * 1.4, v * 15., id * 7.) : vec3(p.x * 1.4 + h1(id) * 9., v * 15., id * 7.);
    float band = .5 * vn(g) + .3 * vn(g * vec3(2.1, 2.3, 1.) + 5.) + .2 * vn(g * vec3(3.7, 5.1, 1.) + 9.), fib = vn(g * vec3(6., 7., 1.)), pore = smoothstep(.62, .84, vn(g * vec3(4., 13., 1.) + 3.));
    c = mix(vec3(.0270, .0150, .0085), vec3(.0800, .0465, .0255), smoothstep(.25, .78, band)) * (.72 + .5 * fib) * (1. - .5 * pore) * (.82 + .36 * h1(id + 2.));
    c = mix(c, vec3(.120, .082, .052) * (.6 + .6 * fib), ridge * .42 + .25 * smoothstep(.56, .75, n1));
    c *= 1. - .55 * edge; rough = .9;
    n = normalize(n + (side ? vec3(0, 1, 0) : up ? vec3(0, .5, -.5) : vec3(0, 1, 0)) * ((vn(g * vec3(6., 7., 1.) + vec3(0, .35, 0)) - fib) * .28));
  } else if (m.y < 2.5) {
    float rust = smoothstep(.52, .74, n1) * .42;
    f0 = mix(vec3(.066, .0635, .0620), vec3(.215, .205, .190), ridge * .80) * (.70 + .56 * fbm(p * 13. + 2.)); c = mix(vec3(.020, .0195, .0190), vec3(.048, .0245, .0125), rust) * (.8 + .5 * fine);
    f0 *= 1. - .6 * rust - .4 * edge; rough = .70; gloss = 1.; n = normalize(n + pits(p * 17.) * .42);
  } else if (m.y < 3.5) {
    f0 = mix(vec3(.165, .105, .042), vec3(.47, .315, .138), clamp(ridge * .8 + .30 * n2 + .15 * n1, 0., 1.)) * (1. - .5 * edge); c = vec3(.030, .019, .0085); rough = .60; gloss = 1.;
    n = normalize(n + pits(p * 19.) * .32);
  } else if (m.y < 4.5) { c = vec3(.002); gloss = .1; }
  else {
    vec3 g = vec3(p.x * 1.1, p.z * 9., 4.); float fib = vn(g * vec3(6., 6., 1.));
    c = mix(vec3(.0125, .0066, .0038), vec3(.030, .0165, .0088), .6 * vn(g) + .4 * vn(g * vec3(2.2, 2.7, 1.))) * (.7 + .5 * fib); rough = .95;
    c *= .30 + .95 * exp(-dot(p.xz - vec2(-.15, .25), p.xz - vec2(-.15, .25)) * .55);
  }
  float S = shade(p + n * .004, L), A = hollow(p, n), nl = max(0., dot(n, L));
  vec3 H = normalize(L - r); float nh = max(0., dot(n, H)), a2 = pow(rough, 4.), q = nh * nh * (a2 - 1.) + 1., spec = a2 / (q * q) * .25;
  vec3 mir = reflect(r, n); float lamp = smoothstep(.15, 1., dot(mir, L)), sky = .035 + .13 * pow(max(0., dot(mir, y) * .5 + .5), 2.);
  float rim = smoothstep(.55, .98, dot(mir, normalize(.72 * x - .30 * y - .15 * z))) * .20;
  vec3 col = c * (KEY * nl * S + AMB * A * (.6 + .4 * dot(n, y)));
  col += f0 * gloss * (KEY * spec * nl * S * .9 + (vec3(1.02, .90, .74) * sky + vec3(1.9, 1.55, 1.05) * lamp * .20 * S + vec3(.40, .45, .52) * rim) * A);
  if (m.y > 4.5) col = mix(back, col, exp(-max(0., length(p.xz) - 1.1) * 1.6));
  return col;
}
void main() {
  vec3 s = vec3(0);
  for (int i = 0; i < 4; i++) s += tone(look(gl_FragCoord.xy + vec2(float(i & 1), float(i >> 1)) * .5 - .25));
  o = vec4(s / 4., 1);
}
