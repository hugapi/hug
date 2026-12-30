// Eight ribbons hang straight down with a koala behind them. The koala wrestles
// them until every one is wound around its body, then they open into the
// interface labels. Everything is drawn by one small WebGL program.
//
// A ribbon has two shapes: a flat stripe, and a path that runs behind the head,
// around the body and out to its label. "bind" moves each ribbon between them.
const RIBBON_VERTEX = `#version 300 es
precision highp float;
const int KEYS = 11;
in vec2 grid;
uniform vec4 place[KEYS];
uniform float sag[KEYS];
uniform vec2 size, pointer, pivot;
uniform vec3 pose; // lean, stretch across, stretch up
uniform vec3 bump[3];
uniform float time, unit, shadow, press;
uniform float lit[8], bind[8];
out vec3 at, normal;
out vec2 uv;
out float loose;
flat out int index;

vec4 spline(vec4 a, vec4 b, vec4 c, vec4 d, float f) {
  return .5 * (2. * b + (c - a) * f + (2. * a - 5. * b + 4. * c - d) * f * f
    + (3. * b - a - 3. * c + d) * f * f * f);
}
float hump(float t, float a, float b, float c, float d) {
  return smoothstep(a, b, t) * (1. - smoothstep(c, d, t));
}
// The koala's own frame: the origin sits between its feet, one unit is its height.
vec2 carry(vec2 q) {
  q *= pose.yz * unit;
  float c = cos(pose.x), s = sin(pose.x);
  return pivot + vec2(c * q.x - s * q.y, s * q.x + c * q.y);
}
float settled(float t, int id) {
  return smoothstep(0., 1., bind[id] * 1.35 - .35 * smoothstep(.02, .2, abs(t - .61)));
}
vec3 surface(float t, float v, int id) {
  t = clamp(t, 0., 1.);
  float s = t * float(KEYS - 1);
  int k = min(int(s), KEYS - 2);
  float f = s - float(k);
  int a = max(k - 1, 0), d = min(k + 2, KEYS - 1);
  vec4 c = spline(place[a], place[k], place[k + 1], place[d], f);
  float n = float(id), u = n - 3.5, on = lit[id];
  // Both ends are fixed: the navigation and the labels sit on flat color.
  float free = hump(t, .2, .36, .86, .97);
  float sway = sin(t * 11. - time * .9 + n * .55) + .5 * sin(t * 19. - time * 1.4 - n);
  float tilt = free * (1. - .75 * smoothstep(.76, .84, t)) * (.6 * sin(t * 15. - time * .8 + n * 1.7) + .12 * sway);
  float width = c.w * (1. + free * (.2 + .4 * on));
  vec3 p = c.xyz;
  p.x += u * c.w + v * width * cos(tilt);
  p.y += mix(sag[k], sag[k + 1], f * f * (3. - 2. * f)) * u * u / 16.;
  p.xy += free * unit * vec2(.018 * sway, .02 * sin(t * 13. - time + n * .4));
  p.z += v * width * sin(tilt) + free * (on * 18. + 5. * sin(n * 2.4 + t * 8. - time * .5));
  p.z += (.25 - v * v) * width * .55 * free;
  // Near the koala the free ribbon follows its body.
  float held = hump(t, .3, .42, .8, .9);
  p.xy = mix(p.xy, carry((p.xy - vec2(place[5].x, size.y)) / unit), held);

  // Wound part: a strip lying on the body itself, never beside it. Half of the
  // ribbons turn left and half turn right, so they cross and lock together.
  float m = settled(t, id);
  float q = clamp((t - .42) / .38, 0., 1.);
  float turn = mod(n, 2.) < .5 ? 1. : -1.;
  float row = mod(n * 3. + 1., 8.) / 7.;
  float angle = 3.14159 + turn * (q * 12.56637 - (1. - m) * 5.);
  float high = -.265 + .19 * row + (q - .5) * .17 + v * (.047 + .008 * on);
  high = clamp(high, -.335, -.004);
  float girth = .241 - 1.15 * (high + .185) * (high + .185);
  float layer = 2. + 3. * mod(n * 5., 8.) + 1.5 * smoothstep(.4, .6, q) + on * 4.;
  vec3 wound = vec3(carry(vec2(-.001 + girth * sin(angle), high)),
    cos(angle) * unit * .13 + sign(cos(angle)) * layer + (.25 - v * v) * 4.);
  // Loose turns gather over a longer stretch, then pull tight.
  float slack = .1 * (1. - m);
  float body = hump(t, .42 - slack, .455 + slack, .765 - slack, .8 + slack);
  p = mix(p, wound, body);

  vec2 away = p.xy - pointer;
  float near = exp(-dot(away, away) / (unit * unit * .06)) * free * (1. - held);
  p.xy += near * away * .28;
  p.z += near * 24.;
  if (m >= 1.) return p;

  // Flat stripe, pushed out from behind by the head and both paws.
  vec3 flatly = vec3(size.x * (n + .5 + v) / 8., mix(-40., size.y + 1., t),
    170. - 6. * abs(size.x * (n + .5) / 8. - pivot.x) / size.x);
  float shove = 0., still = hump(t, .2, .4, .75, .95);
  for (int i = 0; i < 3; i++) {
    vec2 gap = flatly.xy - bump[i].xy;
    float push = exp(-dot(gap, gap) / (unit * unit * .024)) * bump[i].z;
    flatly.x += gap.x * push * .55;
    shove += push;
  }
  flatly.z += min(shove, 1.4) * unit * .24;
  // The tugging fades with distance from whoever is doing the tugging.
  float reach = exp(-abs(flatly.x - pivot.x) / (unit * 1.1));
  flatly.x += still * reach * press * unit * .035 * sin(t * 9. + time * 7. + n * .8);
  // Each ribbon parts around the head on its way behind it.
  float part = 4. * m * (1. - m) * hump(t, .21, .34, .42, .6);
  float side = size.x * (n + .5) / 8. < pivot.x ? -1. : 1.;
  vec3 path = mix(flatly, p, m);
  path.x += side * part * unit * .55;
  path.z = mix(flatly.z, p.z, smoothstep(.3, .7, m));
  p = path;
  return p;
}
void main() {
  index = gl_InstanceID;
  uv = grid;
  float t = grid.x, v = grid.y;
  at = surface(t, v, index);
  if (shadow == 0.) {
  vec3 along = surface(t + .002, v, index) - surface(t - .002, v, index);
  vec3 side = surface(t, v + .05, index) - surface(t, v - .05, index);
  normal = cross(side, along);
  }
  float ends = hump(t, .2, .36, .86, .97);
  loose = mix(press * hump(t, .2, .36, .75, .95) * .8 * exp(-abs(at.x - pivot.x) / (unit * 1.6)), ends, settled(t, index));
  vec2 p = at.xy + shadow * vec2(-1., 5.);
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
uniform vec2 pivot;
uniform vec3 pose;
uniform float unit, spin;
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
  vec2 q = at.xy - pivot;
  float c = cos(pose.x), s = sin(pose.x);
  vec2 k = vec2(c * q.x + s * q.y, c * q.y - s * q.x)
    / (unit * pose.yz * vec2(spin, 1.)) + vec2(.5, 1.);
  // Sample before testing the bounds. Inside a branch the GPU cannot pick a
  // mip level along the edge, which draws the picture's outline as a thin box.
  float body = texture(cutout, k).a;
  if (any(lessThan(k, vec2(0))) || any(greaterThan(k, vec2(1)))) body = 0.;
  if (shadow > 0.) {
    if (at.z < 0. || body < .02) discard;
    color = vec4(.06, .08, .2, 1.) * .34 * body;
    return;
  }
  float seen = 1. - body * smoothstep(3., -3., at.z);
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
  vec3 paint = base * light;
  // Shade toward a richer hue so folds never turn gray.
  paint = mix(paint, paint * paint * 1.12, loose * .35);
  paint += (1. - paint) * clamp(glow, 0., .92);
  color = vec4(paint * seen, seen);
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
    "place sag size pointer pivot pose bump time unit shadow press lit bind colors pulse spin";
  const uniform = Object.fromEntries(names.split(" ").map((n) => [n, at(n)]));

  const ROWS = 320;
  const COLUMNS = 6;
  const points = [];
  const faces = [];
  for (let row = 0; row <= ROWS; row++)
    for (let col = 0; col <= COLUMNS; col++) {
      points.push(row / ROWS, col / COLUMNS - 0.5);
      if (row === ROWS || col === COLUMNS) continue;
      const a = row * (COLUMNS + 1) + col;
      const b = a + COLUMNS + 1;
      faces.push(a, b, a + 1, a + 1, b, b + 1);
    }
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(
    gl.ELEMENT_ARRAY_BUFFER,
    new Uint16Array(faces),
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
  let slow = 0;
  let detail = 1;
  let box;
  // Seconds into the wrestling match. It ends at DONE and can be replayed.
  const DONE = 4.3;
  let act = 0;
  let order = [];

  const ramp = (n, from, to) => {
    const f = Math.min(1, Math.max(0, (n - from) / (to - from)));
    return f * f * (3 - 2 * f);
  };
  // The words appear once the ribbons have cleared them.
  const reveal = () =>
    canvas.parentElement.classList.toggle("ready", act > 3.45);
  function measure() {
    const outer = canvas.getBoundingClientRect();
    const w = outer.width;
    const h = outer.height;
    const scale = Math.min(devicePixelRatio || 1, 2) * detail;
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
    // x, y, depth, ribbon width, sag at the outer edges. The middle rows hide
    // behind the body, where the wound part takes over.
    const path = [
      [w / 2, -40, -90, full, 0],
      [w / 2, nav * 0.5, -90, full, 0],
      [w / 2, nav + 4, -90, full, 0],
      [cx, y + 0.11 * k, -120, Math.min(full * 0.62, 0.15 * k), 0.1 * k],
      [cx, y + 0.56 * k, -130, 0.036 * k, 0],
      [cx, y + 0.68 * k, -130, 0.028 * k, 0],
      [cx, y + 0.76 * k, -130, 0.028 * k, 0],
      [cx, y + 0.82 * k, -130, 0.028 * k, 0],
      [cx, y + 0.87 * k, -130, 0.034 * k, 0],
      [cx, h - 0.1 * k, -120, Math.min(full * 0.5, 0.2 * k), -0.09 * k],
      [w / 2, h + 1, -90, full, 0],
    ];
    // The ribbons that hide the koala are the last to go.
    order = [...tabs.keys()]
      .sort((a, b) => far(b) - far(a))
      .reduce((all, ribbon, i) => ((all[ribbon] = i), all), []);
    function far(i) {
      return Math.abs((i + 0.5) * full - cx);
    }
    gl.uniform4fv(
      uniform.place,
      path.flatMap((p) => p.slice(0, 4)),
    );
    gl.uniform1fv(
      uniform.sag,
      path.map((p) => p[4]),
    );
    gl.uniform2f(uniform.size, w, h);
    gl.uniform1f(uniform.unit, k);
  }
  function paint() {
    const { x, y, k } = box;
    const fight = ramp(act, 0.25, 0.7) * (1 - ramp(act, 3.3, 4.1));
    const lean =
      fight * (0.15 * Math.sin(act * 8.3) + 0.09 * Math.sin(act * 13.7)) +
      0.013 * Math.sin(time * 1.1);
    const sx = 1 + 0.035 * squeeze + 0.05 * fight * Math.sin(act * 17);
    const sy = 1 - 0.045 * squeeze - 0.05 * fight * Math.sin(act * 17);
    const dx = fight * 0.07 * k * Math.sin(act * 5.9);
    // Sink as it leans so the cut below the feet never shows.
    const dy = Math.abs(Math.sin(lean)) * 0.24 * k + fight * 0.03 * k;
    // The drawing is symmetrical, so narrowing it reads as turning around.
    const around = ramp(act, 1.1, 3) * Math.PI * 6;
    const spin = 0.72 + 0.28 * Math.abs(Math.cos(around));
    koala.style.transform = `translate(${dx}px, ${dy}px) rotate(${lean}rad) scale(${sx * spin}, ${sy})`;
    const px = x + k / 2 + dx;
    const py = y + k + dy;
    const body = (u, v, amount) => {
      const a = u * k * sx * spin;
      const b = v * k * sy;
      return [
        px + Math.cos(lean) * a - Math.sin(lean) * b,
        py + Math.sin(lean) * a + Math.cos(lean) * b,
        amount * fight,
      ];
    };
    gl.uniform2f(uniform.pivot, px, py);
    gl.uniform3f(uniform.pose, lean, sx, sy);
    gl.uniform1f(uniform.spin, spin);
    gl.uniform1f(uniform.press, fight);
    gl.uniform3fv(uniform.bump, [
      ...body(0, -0.66, 1.15),
      ...body(-0.42, -0.52, 0.85 + 0.45 * Math.sin(act * 11)),
      ...body(0.42, -0.52, 0.85 - 0.45 * Math.sin(act * 11)),
    ]);
    gl.uniform1fv(
      uniform.bind,
      order.map((i) => Math.min(1, Math.max(0, (act - 1.2 - i * 0.2) / 1.35))),
    );
    gl.uniform1f(uniform.time, time);
    gl.uniform2f(uniform.pointer, pointer.x, pointer.y);
    gl.uniform1fv(uniform.lit, lit);
    gl.uniform1fv(uniform.pulse, pulse);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    for (const shadow of [0, 1]) {
      gl.uniform1f(uniform.shadow, shadow);
      gl.drawElementsInstanced(
        gl.TRIANGLES,
        faces.length,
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
    act = DONE;
    reveal();
    pointer.x = pointer.toX = -9999;
    paint();
  }
  function tick(now) {
    const passed = Math.max(0, (now - last) / 1000);
    const dt = Math.min(0.05, passed);
    // Trade sharpness for smooth motion on slower devices.
    slow = passed > 0.034 ? slow + 1 : Math.max(0, slow - 1);
    if (slow > 6 && detail > 0.45) {
      detail *= 0.7;
      slow = 0;
      measure();
    }
    last = now;
    time += dt;
    const ease = 1 - Math.exp(-dt * 6);
    act = Math.min(DONE, act + Math.min(0.15, passed));
    reveal();
    // One last tug pulls everything tight.
    let hold = 1 - Math.abs(act - 3.75) / 0.3;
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
    } else if (!moving()) reduce.matches || act < DONE ? settle() : paint();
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
  if (!moving()) act = DONE;
  return {
    replay() {
      if (!moving()) return;
      act = 0;
      reveal();
    },
    sync,
    select(i, now) {
      selected = i;
      if (now) lit.fill(0)[i] = 1;
      if (!moving()) settle();
    },
    // One press sends light down the ribbon and through the hug.
    send(i) {
      if (moving() && visible && act === DONE) pulse[i] = 0.12;
    },
  };
}
