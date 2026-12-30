// Eight ribbons pour from the top edge, wrap once around the koala and open
// into the interface labels. Everything is drawn by one small WebGL program.
// The path is a spline in CSS pixels, so the last row always meets the labels.
const RIBBON_VERTEX = `#version 300 es
precision highp float;
const int KEYS = 11;
in vec2 grid;
uniform vec4 place[KEYS];
uniform vec2 turn[KEYS];
uniform vec2 size, pointer;
uniform float time, squeeze, unit, shadow;
uniform float lit[8];
out vec3 at, normal;
out vec2 uv;
out float loose;
flat out int index;

vec4 spline(vec4 a, vec4 b, vec4 c, vec4 d, float f) {
  return .5 * (2. * b + (c - a) * f + (2. * a - 5. * b + 4. * c - d) * f * f
    + (3. * b - a - 3. * c + d) * f * f * f);
}
vec3 surface(float t, float v, int id) {
  float s = clamp(t, 0., 1.) * float(KEYS - 1);
  int k = min(int(s), KEYS - 2);
  float f = s - float(k);
  int a = max(k - 1, 0), d = min(k + 2, KEYS - 1);
  vec4 c = spline(place[a], place[k], place[k + 1], place[d], f);
  vec2 r = mix(turn[k], turn[k + 1], f * f * (3. - 2. * f));
  // Both ends are fixed: the navigation and the labels sit on flat color.
  float free = smoothstep(.2, .36, t) * (1. - smoothstep(.84, .97, t));
  float n = float(id), u = n - 3.5, on = lit[id];
  float wrap = smoothstep(.36, .48, t) * (1. - smoothstep(.72, .82, t));
  float sway = sin(t * 11. - time * .9 + n * .55) + .5 * sin(t * 19. - time * 1.4 - n);
  float tilt = free * (.62 * sin(t * 15. - time * .8 + n * 1.7) * (1. - .55 * wrap) + .12 * sway);
  float width = c.w * (1. + free * (.2 + .55 * on)) * (1. - .1 * squeeze * wrap);
  float across = u * c.w * (1. - .1 * squeeze * wrap) + v * width * cos(tilt);
  vec2 dir = vec2(cos(r.x), -sin(r.x));
  vec3 p = c.xyz;
  p.xy += dir * across;
  p.y += r.y * u * u / 16.;
  p.xy += free * unit * (1. - .6 * wrap) * vec2(.018 * sway, .022 * sin(t * 13. - time + n * .4));
  p.z += v * width * sin(tilt) + free * (on * 18. + 5. * sin(n * 2.4 + t * 8. - time * .5));
  p.z += (.25 - v * v) * width * .55 * free;
  vec2 away = p.xy - pointer;
  float near = exp(-dot(away, away) / (unit * unit * .06)) * free;
  p.xy += near * away * .28;
  p.z += near * 24.;
  return p;
}
void main() {
  index = gl_InstanceID;
  uv = grid;
  float t = grid.x, v = grid.y;
  at = surface(t, v, index);
  vec3 along = surface(t + .003, v, index) - surface(t - .003, v, index);
  vec3 side = surface(t, v + .05, index) - surface(t, v - .05, index);
  normal = cross(side, along);
  loose = smoothstep(.2, .36, t) * (1. - smoothstep(.84, .97, t));
  vec2 p = at.xy + shadow * vec2(-5., 11.);
  gl_Position = vec4(p.x / size.x * 2. - 1., 1. - p.y / size.y * 2.,
    shadow > 0. ? .5 : -at.z / 2000., 1.);
  at.xy = p;
}`;
const RIBBON_FRAGMENT = `#version 300 es
precision highp float;
in vec3 at, normal;
in vec2 uv;
in float loose;
flat in int index;
uniform vec3 colors[8];
uniform float lit[8], pulse[8];
uniform vec4 koala;
uniform float time, shadow;
uniform sampler2D cutout;
out vec4 color;

float hash(float n) { return fract(sin(n * 91.345) * 47453.5453); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  float n = i.x + i.y * 57.;
  return mix(mix(hash(n), hash(n + 1.), f.x), mix(hash(n + 57.), hash(n + 58.), f.x), f.y);
}
float band(float t, float at, float w) { t = (t - at) / w; return exp(-t * t); }
void main() {
  vec2 k = (at.xy - koala.xy) / koala.zw;
  float body = all(greaterThan(k, vec2(0))) && all(lessThan(k, vec2(1)))
    ? texture(cutout, k).a : 0.;
  if (shadow > 0.) {
    if (at.z < 0. || body < .02) discard;
    color = vec4(.06, .08, .2, 1.) * .3 * body;
    return;
  }
  float seen = at.z < 0. ? 1. - body : 1.;
  if (seen < .01) discard;
  vec3 n = normalize(normal);
  if (n.z < 0.) n = -n;
  float t = uv.x, v = uv.y;
  vec3 base = colors[index];
  // Neighbors melt together at the top and separate before the labels.
  float melt = 1. - smoothstep(.2, .55, t);
  vec3 next = colors[clamp(index + (v > 0. ? 1 : -1), 0, 7)];
  base = mix(base, mix(base, next, .5), smoothstep(.12, .5, abs(v)) * melt);
  // Fine threads run the length of the silk and fade before they can alias.
  float x = v * 46. + float(index) * 71.;
  float grain = clamp(1.4 - fwidth(x) * 1.6, 0., 1.);
  float thread = (noise(vec2(x, t * 9. - time * .12)) - .5) * grain;
  float fold = noise(vec2(v * 5. + float(index) * 9., t * 14. - time * .3)) - .5;
  float facing = dot(n, normalize(vec3(-.35, -.45, .82)));
  float light = mix(1., .56 + .56 * facing, loose);
  light *= 1. + thread * mix(.012, .24, loose) + fold * .16 * loose;
  light *= 1. - loose * .3 * smoothstep(.36, .5, abs(v));
  float gloss = pow(max(dot(n, normalize(vec3(-.18, -.62, .76))), 0.), 26.);
  float travel = fract(time * .055 + hash(float(index) + 3.) );
  float glow = gloss * .5 * loose * (.75 + thread)
    + band(t, travel * 1.3 - .15, .05) * .34 * loose
    + band(t, pulse[index], .035) * .95 * smoothstep(.2, .32, t) + lit[index] * .07 * loose;
  vec3 c = base * light;
  // Shade toward a richer hue so folds never turn gray.
  c = mix(c, c * c * 1.12, loose * .35);
  c += (1. - c) * clamp(glow, 0., .92);
  color = vec4(c * seen, seen);
}`;

function ribbonField(canvas, koala, tabs) {
  const gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, RIBBON_VERTEX],
    [gl.FRAGMENT_SHADER, RIBBON_FRAGMENT],
  ]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.warn(gl.getProgramInfoLog(program));
    return null;
  }
  gl.useProgram(program);
  const at = (name) => gl.getUniformLocation(program, name);
  const names =
    "place turn size pointer time squeeze unit shadow lit colors pulse koala";
  const uniform = Object.fromEntries(names.split(" ").map((n) => [n, at(n)]));

  const ROWS = 260;
  const COLUMNS = 8;
  const points = [];
  const order = [];
  for (let row = 0; row <= ROWS; row++)
    for (let col = 0; col <= COLUMNS; col++) {
      points.push(row / ROWS, col / COLUMNS - 0.5);
      if (row === ROWS || col === COLUMNS) continue;
      const a = row * (COLUMNS + 1) + col;
      const b = a + COLUMNS + 1;
      order.push(a, b, a + 1, a + 1, b, b + 1);
    }
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(
    gl.ELEMENT_ARRAY_BUFFER,
    new Uint16Array(order),
    gl.STATIC_DRAW,
  );
  const grid = gl.getAttribLocation(program, "grid");
  gl.enableVertexAttribArray(grid);
  gl.vertexAttribPointer(grid, 2, gl.FLOAT, false, 0, 0);
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.uniform3fv(
    uniform.colors,
    tabs.flatMap((tab) =>
      getComputedStyle(tab)
        .backgroundColor.match(/\d+/g)
        .slice(0, 3)
        .map((n) => n / 255),
    ),
  );
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, koala);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const lit = new Float32Array(8);
  const pulse = new Float32Array(8).fill(9);
  const pointer = { x: -9999, y: -9999, toX: -9999, toY: -9999 };
  let selected = 0;
  let time = 14;
  let last = 0;
  let request = 0;
  let visible = true;
  let squeeze = 0;
  let box;

  function measure() {
    const outer = canvas.getBoundingClientRect();
    const w = outer.width;
    const h = outer.height;
    const scale = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    gl.viewport(0, 0, canvas.width, canvas.height);
    const k = koala.offsetWidth;
    const x = koala.offsetLeft - canvas.offsetLeft;
    const y = koala.offsetTop - canvas.offsetTop;
    box = { x, y, k };
    const nav = document.querySelector("header").offsetHeight;
    const cx = x + k / 2;
    const full = w / 8;
    const turn = Math.PI / 2;
    // x, y, depth, ribbon width, rotation of the row, sag at the outer edges
    const path = [
      [w / 2, -40, -90, full, 0, 0],
      [w / 2, nav * 0.5, -90, full, 0, 0],
      [w / 2, nav + 4, -90, full, 0, 0],
      [cx, y + 0.13 * k, -120, Math.min(full * 0.62, 0.17 * k), 0.05, 0.2 * k],
      [cx + 0.04 * k, y + 0.56 * k, -130, 0.042 * k, 1, 0],
      [cx + 0.24 * k, y + 0.7 * k, 0, 0.033 * k, turn, 0],
      [cx, y + 0.775 * k, 110, 0.034 * k, turn + 0.08, 0],
      [cx - 0.232 * k, y + 0.82 * k, 0, 0.032 * k, turn, 0],
      [cx, y + 0.9 * k, -130, 0.028 * k, turn * 0.8, 0],
      [cx, h - 0.1 * k, -120, Math.min(full * 0.5, 0.2 * k), 0, -0.09 * k],
      [w / 2, h + 1, -90, full, 0, 0],
    ];
    gl.uniform4fv(
      uniform.place,
      path.flatMap((p) => p.slice(0, 4)),
    );
    gl.uniform2fv(
      uniform.turn,
      path.flatMap((p) => p.slice(4)),
    );
    gl.uniform2f(uniform.size, w, h);
    gl.uniform1f(uniform.unit, k);
  }
  function paint() {
    const sx = 1 + 0.03 * squeeze;
    const sy = 1 - 0.035 * squeeze;
    koala.style.transform = squeeze > 0.002 ? `scale(${sx}, ${sy})` : "";
    gl.uniform4f(
      uniform.koala,
      box.x - (box.k * (sx - 1)) / 2,
      box.y + box.k * (1 - sy),
      box.k * sx,
      box.k * sy,
    );
    gl.uniform1f(uniform.time, time);
    gl.uniform1f(uniform.squeeze, squeeze);
    gl.uniform2f(uniform.pointer, pointer.x, pointer.y);
    gl.uniform1fv(uniform.lit, lit);
    gl.uniform1fv(uniform.pulse, pulse);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    for (const shadow of [0, 1]) {
      gl.uniform1f(uniform.shadow, shadow);
      gl.drawElementsInstanced(
        gl.TRIANGLES,
        order.length,
        gl.UNSIGNED_SHORT,
        0,
        8,
      );
    }
  }
  const moving = () =>
    !reduce.matches && !document.body.classList.contains("paused");
  function settle() {
    for (let i = 0; i < 8; i++) lit[i] = i === selected ? 1 : 0;
    pulse.fill(9);
    squeeze = 0;
    pointer.x = pointer.toX = -9999;
    paint();
  }
  function tick(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    time += dt;
    const ease = 1 - Math.exp(-dt * 6);
    let hold = 0;
    for (let i = 0; i < 8; i++) {
      lit[i] += ((i === selected ? 1 : 0) - lit[i]) * ease;
      if (pulse[i] < 1.2) {
        pulse[i] += dt * 0.95;
        hold = Math.max(hold, 1 - Math.abs(pulse[i] - 0.6) / 0.22);
      }
    }
    squeeze += (Math.max(0, hold) - squeeze) * (1 - Math.exp(-dt * 11));
    pointer.x += (pointer.toX - pointer.x) * ease;
    pointer.y += (pointer.toY - pointer.y) * ease;
    paint();
    request = requestAnimationFrame(tick);
  }
  function sync() {
    cancelAnimationFrame(request);
    if (visible && !document.hidden && moving()) {
      last = performance.now();
      request = requestAnimationFrame(tick);
    } else if (reduce.matches) settle();
  }
  new ResizeObserver(() => {
    measure();
    paint();
  }).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(canvas);
  addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch") return;
    const outer = canvas.getBoundingClientRect();
    const inside = event.clientY < outer.bottom;
    pointer.toX = inside ? event.clientX - outer.left : -9999;
    pointer.toY = inside ? event.clientY - outer.top : -9999;
    if (inside !== pointer.x > -999) {
      pointer.x = pointer.toX;
      pointer.y = pointer.toY;
    }
  });
  reduce.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  measure();
  return {
    sync,
    select(i, now) {
      selected = i;
      if (now || !moving()) settle();
    },
    // One press sends light down the ribbon and through the hug.
    send(i) {
      if (moving() && visible) pulse[i] = 0.12;
    },
  };
}
