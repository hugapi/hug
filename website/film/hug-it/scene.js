// One box, one price, one function. draw(ctx, t) is a pure function of time.
// 120 bpm: a beat is 0.5 s. Every hit below lands on a beat in score.py.
const W = 1920, H = 1080;
const INK = "#191b35", BLUE = "#235484", PAPER = "#fffaf1", GREY = "#a7b0ba";
const RED = "#ff806f", YELLOW = "#ffdb4b", LIME = "#b2ec50", TEAL = "#53e4cb",
  SKY = "#6fd0ff", VIOLET = "#bc9aff", PINK = "#ff75bd", ORANGE = "#ffae61";
const C = [RED, YELLOW, LIME, TEAL, SKY, VIOLET, PINK, ORANGE];
const END = 56;

const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const mix = (a, b, u) => a + (b - a) * u;
const span = (t, a, b) => clamp((t - a) / (b - a));
const smooth = (u) => u * u * u * (u * (6 * u - 15) + 10);
const out = (u) => 1 - (1 - u) ** 4;
const pop = (u) => (u <= 0 ? 0 : u >= 1 ? 1 : 1 - Math.exp(-7 * u) * Math.cos(11 * u));
const hit = (t, at, k = 7) => (t < at ? 0 : Math.exp(-(t - at) * k));
const rand = (i) => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };

let g, art, data;

const FONT = { display: "Display", text: "Body", mono: "Mono" };
function type(s, x, y, size, color, face = "display", align = "left", weight = 600) {
  g.font = `${face === "display" ? 400 : weight} ${size}px ${FONT[face]}`;
  g.textAlign = align; g.textBaseline = "alphabetic"; g.fillStyle = color;
  g.fillText(s, x, y);
}
function rect(x, y, w, h, color, r = 24) {
  g.beginPath(); g.roundRect(x, y, w, h, r); g.fillStyle = color; g.fill();
}
function at(x, y, scale, angle, fn, alpha = 1) {
  if (scale <= 0.001 || alpha <= 0) return;
  g.save(); g.translate(x, y); g.rotate(angle); g.scale(scale, scale);
  g.globalAlpha *= alpha; fn(); g.restore();
}
function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const f = (v) => Math.round(k < 0 ? v * (1 + k) : v + (255 - v) * k);
  return `rgb(${f(n >> 16)},${f((n >> 8) & 255)},${f(n & 255)})`;
}

// Words land one at a time so the eye always knows where to look.
function headline(t, from, to, s, { y = 158, size = 124, color = PAPER, x = W / 2, step = 0.11, hot = "", hotColor = YELLOW } = {}) {
  if (t < from || t > to) return;
  const leave = smooth(span(t, to - 0.22, to));
  g.font = `400 ${size}px Display`;
  const words = s.split(" "), gap = g.measureText(" ").width;
  const widths = words.map((w) => g.measureText(w).width);
  let cx = x - (widths.reduce((a, b) => a + b, 0) + gap * (words.length - 1)) / 2;
  words.forEach((w, i) => {
    const u = span(t, from + i * step, from + i * step + 0.45);
    at(cx + widths[i] / 2, y - size * 0.35 - 70 * leave, 0.5 + 0.5 * pop(u), 0, () => {
      type(w, 0, size * 0.35, size, hot.split(" ").includes(w) ? hotColor : color, "display", "center");
    }, clamp(u * 6) * (1 - leave));
    cx += widths[i] + gap;
  });
}

// A satin strip: shaded bands across the width, pinched where it turns.
function silk(points, width, color, t, phase, grow = 1) {
  const n = Math.floor((points.length - 1) * grow);
  if (n < 2) return;
  const rail = [];
  for (let i = 0; i <= n; i++) {
    const a = points[Math.max(0, i - 1)], b = points[Math.min(points.length - 1, i + 1)];
    const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const s = i / points.length;
    const w = width * (0.82 + 0.18 * Math.sin(s * 7 + phase + t * 1.6));
    rail.push([points[i][0], points[i][1], (-(b[1] - a[1]) / l) * w, ((b[0] - a[0]) / l) * w]);
  }
  const bands = 14;
  for (let k = 0; k < bands; k++) {
    const p = k / bands - 0.5, q = (k + 1) / bands - 0.5 + 0.012;
    const light = Math.sin((k / bands) * Math.PI * 2 + phase * 0.6 + t * 0.7);
    g.beginPath();
    rail.forEach(([x, y, nx, ny], i) => g[i ? "lineTo" : "moveTo"](x + nx * p, y + ny * p));
    for (let i = rail.length - 1; i >= 0; i--) g.lineTo(rail[i][0] + rail[i][2] * q, rail[i][1] + rail[i][3] * q);
    g.fillStyle = shade(color, light > 0 ? light * 0.3 : light * 0.2);
    g.fill();
  }
}
function curve(a, b, c, d, n = 70) {
  return Array.from({ length: n + 1 }, (_, i) => {
    const u = i / n, v = 1 - u;
    return [0, 1].map((k) => v ** 3 * a[k] + 3 * v * v * u * b[k] + 3 * v * u * u * c[k] + u ** 3 * d[k]);
  });
}
function waves(t, y, amp = 46, size = 46, from = 0) {
  C.forEach((c, i) => {
    if (i < from) return;
    const pts = Array.from({ length: 81 }, (_, j) => [-60 + j * 26, y + i * size * 0.92 + amp * Math.sin(j * 0.085 + i * 0.22 + t * 1.3) + 14 * Math.sin(j * 0.2 - t * 2)]);
    silk(pts, size * 1.35, c, t, i);
  });
}

function parcel(t, x, y, scale, squash = 0) {
  g.save(); g.translate(x, y); g.scale(scale * (1 + squash * 0.35), scale * (1 - squash * 0.4));
  const poly = (c, ...p) => { g.beginPath(); p.forEach(([a, b], i) => g[i ? "lineTo" : "moveTo"](a, b)); g.closePath(); g.fillStyle = c; g.fill(); };
  poly("#ffddb0", [-150, -210], [90, -210], [150, -262], [-90, -262]);
  poly("#c67e39", [90, -210], [150, -262], [150, -52], [90, 0]);
  poly("#ffbf72", [-150, -210], [90, -210], [90, 0], [-150, 0]);
  poly(PAPER, [-54, -210], [-6, -210], [-6, -140], [-54, -140]);
  poly("#fff0d8", [-54, -210], [-6, -210], [54, -262], [6, -262]);
  type("4 kg", -30, -45, 74, INK, "display", "center");
  g.restore();
}
function tag(x, y, s, scale, color = YELLOW, angle = -0.05) {
  at(x, y, scale, angle, () => {
    g.font = "400 150px Display";
    const w = g.measureText(s).width + 90;
    rect(-w / 2 + 9, -88 + 12, w, 176, "rgba(10,12,35,.45)", 40);
    rect(-w / 2, -88, w, 176, color, 40);
    type(s, 0, 53, 150, INK, "display", "center");
  });
}

function koala(x, y, size, { arms = true, angle = 0, sy = 1 } = {}) {
  g.save(); g.translate(x, y); g.rotate(angle); g.scale(size / 512, (size / 512) * sy);
  if (!arms) {
    // Mask the raised arms. hugArms() draws them around the card instead.
    g.beginPath();
    for (const [a, b, rx, ry] of [[134, 118, 74, 74], [378, 118, 74, 74], [256, 187, 112, 106]]) {
      g.moveTo(a - 256 + rx, b - 512); g.ellipse(a - 256, b - 512, rx, ry, 0, 0, 7);
    }
    g.rect(-70, -240, 140, 240);
    g.clip();
  }
  g.drawImage(art.koala, -256, -512, 512, 512);
  g.restore();
}
// Arms run behind the card. Only the hands come round the front, clear of the code.
function hugArms(w, h, u, squeeze, front) {
  for (const s of [-1, 1]) {
    const tipx = s * (w / 2 + mix(150, 6 - 16 * squeeze, u)), tipy = mix(-h * 1.15, h * 0.1, u);
    if (!front) {
      g.lineCap = "round"; g.lineJoin = "round";
      for (const [c, width, dy] of [["#858f9a", 118, 0], [GREY, 100, -9]]) {
        g.beginPath(); g.moveTo(s * 120, -h / 2 + 25 + dy);
        g.bezierCurveTo(s * w * 0.3, -h / 2 + 5 + dy, s * (w / 2 + 50), -h / 2 - 40 + dy, tipx + s * 22, tipy + dy);
        g.strokeStyle = c; g.lineWidth = width; g.stroke();
      }
      continue;
    }
    at(tipx, tipy, 1, s * 0.12, () => {
      const oval = (a, b, rx, ry, c) => { g.beginPath(); g.ellipse(a, b, rx, ry, 0, 0, 7); g.fillStyle = c; g.fill(); };
      oval(0, 0, 70, 66, "#858f9a"); oval(0, -6, 67, 61, GREY);
      for (const k of [-1, 0, 1]) { g.beginPath(); g.moveTo(-s * 62, k * 23 - 5); g.lineTo(-s * 36, k * 20 - 5); g.strokeStyle = "#6f7984"; g.lineWidth = 7; g.stroke(); }
    });
  }
}

// ---- The one function ------------------------------------------------------
const KEY = /^(def|return|if|else|float|bool|False)$/;
function code(s, x, y, size, chars = 1e9, color = PAPER) {
  g.font = `600 ${size}px Mono`; g.textAlign = "left";
  const adv = g.measureText("0").width;
  let i = 0;
  for (const token of s.split(/(\b)/)) {
    const shown = token.slice(0, Math.max(0, chars - i));
    g.fillStyle = color !== PAPER ? color : KEY.test(token) ? PINK : /^\d/.test(token) ? YELLOW : token === "shipping" ? TEAL : PAPER;
    g.fillText(shown, x + i * adv, y);
    i += token.length;
  }
  return adv;
}
function hub(t) {
  const wide = smooth(span(t, 34.0, 34.7));
  const w = mix(1240, 1620, wide), h = 330;
  const hold = smooth(span(t, 16.2, 17));
  const squeeze = hit(t, 17, 5) * Math.cos((t - 17) * 16);
  const up = pop(span(t, 15.1, 15.9));
  if (t > 15 && t < 50) {
    const nod = 8 * Math.sin(t * Math.PI * 2);
    koala(0, mix(460, 95, up) + nod * (t > 18 ? 0.6 : 0), 620, { arms: false, sy: 1 - 0.05 * squeeze });
  }
  g.save();
  g.scale(1 - 0.09 * squeeze, 1 + 0.06 * squeeze);
  if (t > 15.9) hugArms(w, h, hold, Math.max(0, squeeze), false);
  rect(-w / 2 + 12, -h / 2 + 16, w, h, "rgba(8,10,30,.5)", 34);
  rect(-w / 2, -h / 2, w, h, INK, 34);
  g.lineWidth = 6; g.strokeStyle = t > 43 ? LIME : "#454a7a"; g.stroke();
  type("app.py", -w / 2 + 90, -h / 2 + 62, 34, "#aab0dd", "text");
  const [a, b] = data.old, [c, d] = data.next;
  if (t < 34) {
    const n = Math.floor((t - 9.7) * 27), size = 60;
    const x = -w / 2 + 90;
    const adv = code(a, x, 24, size, n);
    code(b, x, 112, size, n - a.length);
    if (t < 15 && Math.floor(t * 4) % 2 === 0 || n < a.length + b.length) {
      const k = clamp(n, 0, a.length + b.length), row = k > a.length;
      rect(x + (row ? k - a.length : k) * adv + 4, row ? 62 : -26, 8, 62, YELLOW, 3);
    }
  } else {
    const size = mix(60, 46, wide), x = -w / 2 + 90, y = [24, 112];
    // Old code stays put and opens a gap. Only the addition is lime.
    const adv = (g.font = `600 ${size}px Mono`, g.measureText("0").width);
    [[a, c], [b, d]].forEach(([before, after], row) => {
      let p = 0; while (before[p] === after[p]) p++;
      const added = after.slice(p, p + after.length - before.length);
      const start = 35 + row * 0.9;
      const open = smooth(span(t, start, start + 0.45)), n = Math.floor(span(t, start + 0.2, start + 0.9) * added.length);
      if (open) rect(x + p * adv - 4, y[row] - 46, added.length * adv * open + 8, 62, `rgba(178,236,80,${0.2 + 0.4 * hit(t, start + 0.9, 3)})`, 10);
      code(before.slice(0, p), x, y[row], size);
      code(added, x + p * adv, y[row], size, n, LIME);
      code(before.slice(p), x + (p + added.length * open) * adv, y[row], size);
    });
  }
  if (t > 15.9) hugArms(w, h, hold, Math.max(0, squeeze), true);
  g.restore();
}

// ---- Six real ways in ------------------------------------------------------
const PLACES = [
  { name: "Terminal", c: YELLOW, x: -1700, y: -735 },
  { name: "Web", c: SKY, x: 1700, y: -735 },
  { name: "API", c: RED, x: -1700, y: 735 },
  { name: "AI agent", c: PINK, x: 1700, y: 735 },
  { name: "Text UI", c: LIME, x: -1700, y: 0 },
  { name: "Desktop", c: VIOLET, x: 1700, y: 0 },
];
const FLIP = [45, 45.5, 46, 46.5, 47, 47.5];
const POP = [18.25, 18.5, 18.75, 19, 28.5, 29];
const TOUR = [20, 22, 24, 26];

function place(i, t) {
  const p = PLACES[i], up = pop(span(t, POP[i], POP[i] + 0.55));
  if (!up) return;
  const on = t >= FLIP[i], kick = hit(t, FLIP[i], 6);
  const seen = i < 4 ? TOUR[i] + 0.35 : POP[i];
  const run = span(t, seen, seen + 0.55);
  at(p.x, p.y, up * (1 + 0.1 * kick), 0.03 * kick * (i % 2 ? 1 : -1), () => {
    if (kick > 0.02) {
      g.globalAlpha = kick; g.beginPath(); g.roundRect(-500 - 90 * (1 - kick), -310 - 90 * (1 - kick), 1000 + 180 * (1 - kick), 620 + 180 * (1 - kick), 60);
      g.strokeStyle = "white"; g.lineWidth = 22; g.stroke(); g.globalAlpha = 1;
    }
    rect(-486, -290, 1000, 620, "rgba(8,10,30,.45)", 44);
    rect(-500, -310, 1000, 620, p.c, 44);
    type(p.name, -455, -232, 64, INK);
    const light = i === 1 || i === 5;
    rect(-476, -206, 952, 492, light ? PAPER : INK, 28);
    const typed = (s) => s.slice(0, Math.ceil(s.length * run));
    const mono = (s, y, c = PAPER, z = 46) => type(s, -436, y, z, c, "mono");
    if (i === 0) {
      mono(typed("$ hug run app.py shipping 4" + (on ? " --express" : "")), -120, PAPER, on ? 38 : 46);
      if (run === 1) mono(on ? "15.0" : "5.0", -44, YELLOW, 56);
    } else if (i === 2) {
      mono("POST /shipping", -120, RED);
      mono(typed(on ? '{"weight": 4, "express": true}' : '{"weight": 4}'), -52, PAPER, 42);
      if (run === 1) mono(on ? "15.0" : "5.0", 24, YELLOW, 56);
    } else if (i === 3) {
      rect(-100, -178, 540, 84, PINK, 36);
      type(on ? "Ship 4 kg, express?" : "Ship 4 kg?", 170, -120, 46, INK, "text", "center");
      mono(typed("shipping"), -32, PINK, 44);
      mono(typed(on ? '{"weight": 4, "express": true}' : '{"weight": 4}'), 28, PAPER, 38);
    } else {
      const ink = light ? INK : PAPER;
      type("Weight", -436, -112, 46, ink, "text");
      rect(-190, -168, 260, 82, light ? "#e3e9f4" : "#343963", 16);
      type("4 kg", -60, -110, 48, ink, "text", "center");
      const born = smooth(span(t, FLIP[i] - 0.3, FLIP[i]));
      if (born) {
        g.globalAlpha *= born;
        type("Express", -436, 0, 46, ink, "text");
        const s = pop(span(t, FLIP[i], FLIP[i] + 0.35));
        rect(-190, -54, 140, 74, s ? "#2ca66f" : "#a5acbd", 37);
        g.beginPath(); g.arc(-153 + 66 * s, -17, 29, 0, 7); g.fillStyle = "white"; g.fill();
        g.globalAlpha = 1;
      }
      rect(-436, 80, 290, 88, light ? BLUE : LIME, 16);
      type("Shipping", -291, 138, 44, light ? PAPER : INK, "text", "center");
    }
    const shown = i < 4 ? pop(span(t, seen + 0.55, seen + 1)) : 1;
    tag(225, 182, on ? "$15.00" : "$5.00", shown * (1 + 0.28 * kick), on ? LIME : YELLOW);
  });
}
function route(i) {
  const p = PLACES[i], s = Math.sign(p.x);
  return curve([s * 300, p.y * 0.08], [s * 1000, p.y * 0.05], [s * 700, p.y], [p.x - s * 380, p.y]);
}

// ---- Camera: hold, then move. Never both reading and flying. ---------------
const HUB = [0, 0, 1.1, 560], HOLD = [0, 0, 1, 720], CODE = [0, 0, 0.95, 700], WALL = [0, 0, 0.405, 622];
const stop = (i) => [PLACES[i].x, PLACES[i].y, 1.2, 640];
const CAMERA = [
  [0, HUB], [14.95, HUB], [15.6, HOLD], [18, HOLD], [18.75, WALL], [19.6, WALL], [20.15, stop(0)], [21.7, stop(0)],
  [22.2, stop(1)], [23.7, stop(1)], [24.2, stop(2)], [25.7, stop(2)], [26.2, stop(3)], [27.7, stop(3)],
  [28.4, WALL], [31, WALL], [31.7, CODE], [43.95, CODE], [44.7, WALL], [END, WALL],
];
function camera(t) {
  let i = CAMERA.findLastIndex(([at]) => at <= t);
  const [a, p] = CAMERA[i], [b, q] = CAMERA[Math.min(i + 1, CAMERA.length - 1)];
  const u = b > a ? smooth(span(t, a, b)) : 0;
  const far = Math.hypot(q[0] - p[0], q[1] - p[1]);
  const pose = p.map((v, k) => (k === 2 ? Math.exp(mix(Math.log(v), Math.log(q[k]), u)) : mix(v, q[k], u)));
  if (far > 800 && p[2] > 1 && q[2] > 1) pose[2] *= 1 - 0.5 * Math.sin(Math.PI * u);
  const beat = (t > 18 && t < 31) || (t > 44 && t < 50) ? hit(t % 0.5, 0, 9) : 0;
  pose[2] *= 1 + 0.012 * beat;
  return pose;
}

function backdrop(t) {
  const warm = hit(t, 18, 2.5) + hit(t, 44, 2.5);
  const b = g.createRadialGradient(W / 2, H * 0.52, 60, W / 2, H / 2, 1200);
  b.addColorStop(0, t > 8 && t < 9.6 ? "#262a4c" : "#3580be"); b.addColorStop(1, t > 8 && t < 9.6 ? INK : "#1d4470");
  g.fillStyle = b; g.fillRect(0, 0, W, H);
  // Quiet moving rays give speed without adding anything to read.
  g.save(); g.translate(W / 2, H * 0.56); g.rotate(t * 0.06); g.fillStyle = "white"; g.globalAlpha = 0.035 + 0.12 * Math.min(1, warm);
  if (t < 8 || t > 9.6) for (let i = 0; i < 14; i++) { g.rotate(Math.PI / 7); g.beginPath(); g.moveTo(0, 0); g.lineTo(1500, -150); g.lineTo(1500, 150); g.fill(); }
  g.restore();
}

function confetti(t, from, x, y, n = 130, power = 1) {
  const d = t - from; if (d < 0 || d > 2.6) return;
  for (let i = 0; i < n; i++) {
    const a = rand(i) * Math.PI * 2, v = (500 + 1300 * rand(i + 500)) * power;
    const k = (1 - Math.exp(-2.6 * d)) / 2.6;
    at(x + Math.cos(a) * v * k, y + Math.sin(a) * v * k + 420 * d * d, 1, a + d * (rand(i + 90) * 12 - 6), () => rect(-13, -7, 26, 14, C[i % 8], 4), clamp((2.6 - d) * 2));
  }
}

// ---- Act one: the question, then the mess ----------------------------------
const FILES = ["cli.py", "args.py", "routes.py", "forms.py", "schema.py", "views.py", "price.py", "client.py", "types.py", "tools.py", "utils.py", "rules.py", "price_v2.py", "server.py", "convert.py", "helpers.py"];
const SLAMS = [[4, "a terminal", YELLOW], [5, "a website", SKY], [6, "an API", RED], [7, "an AI agent", PINK]];
function opening(t) {
  const suck = span(t, 8.1, 8.75) ** 2;
  const shake = SLAMS.reduce((s, [a]) => s + hit(t, a, 9), hit(t, 0.5, 9));
  g.save();
  g.translate(Math.sin(t * 91) * 16 * shake, Math.cos(t * 77) * 16 * shake);
  const quiet = t > 8;
  if (t < 8.75) {
    g.save();
    g.translate(W / 2, 610); g.scale(1 - suck, 1 - suck); g.rotate(suck * 2.5); g.translate(-W / 2, -610);
    if (!quiet) waves(t, 845);
    const hop = 26 * Math.abs(Math.sin(t * Math.PI));
    const rise = pop(span(t, 0.9, 1.5));
    if (rise) koala(1290, 1420 - 470 * rise - (t < 3 ? hop * rise : 0), 620, { angle: quiet ? 0 : 0.03 * Math.sin(t * 6) });
    const fall = span(t, 0, 0.5) ** 2;
    parcel(t, 700, mix(-300, 890, fall), 1.75, hit(t, 0.5, 9));
    if (!quiet) waves(t, 845, 46, 46, 2);
    FILES.forEach((name, i) => {
      const start = 4 + i * 0.235, u = span(t, start, start + 0.34);
      if (!u) return;
      const x = 90 + ((i * 677) % 1330), y = 330 + ((i * 263) % 420);
      at(x + 200, mix(-300, y + 120, u * u), 1, (rand(i + 7) - 0.5) * 0.4, () => {
        rect(-190, -118, 400, 250, "rgba(10,12,35,.35)", 18);
        rect(-200, -130, 400, 250, quiet ? "#c9cad6" : PAPER, 18);
        type(name, -172, -76, 42, INK, "mono");
        for (let j = 0; j < 4; j++) rect(-172 + (j % 2) * 34, -42 + j * 36, 150 + rand(i * 9 + j) * 150, 15, quiet ? "#8f93ad" : C[(i + j) % 8], 7);
      });
    });
    g.restore();
  }
  headline(t, 0.75, 3, "What does it cost to ship this?", { hot: "cost" });
  if (t > 3 && t < 8) {
    headline(t, 3, 8, "Now put that answer in…", { size: 100, y: 140, step: 0.07 });
    SLAMS.forEach(([a, word, c], i) => {
      const end = a + 1;
      if (t < a || t >= end) return;
      at(W / 2, 610, 1 + 1.6 * (1 - out(span(t, a, a + 0.2))), i % 2 ? 0.035 : -0.035, () => {
        g.font = "400 230px Display"; const w = g.measureText(word).width + 150;
        rect(-w / 2 + 14, -160 + 18, w, 320, "rgba(10,12,35,.55)", 60); rect(-w / 2, -160, w, 320, c, 60);
        type(word, 0, 78, 230, INK, "display", "center");
      });
    });
  }
  g.restore();
}

function footnote(t, a, b) {
  const v = Math.min(span(t, a, a + 0.3), span(b - t, 0, 0.3));
  if (v > 0) { g.globalAlpha = v * 0.85; type("Prices come from recorded runs. Screens are illustrated.", W / 2, 1064, 25, PAPER, "text", "center"); g.globalAlpha = 1; }
}

function callout(t, from, to, x, y, down, a) {
  const u = pop(span(t, from, from + 0.4)) * (1 - smooth(span(t, to - 0.2, to)));
  at(x, y, u, 0, () => {
    g.font = "400 54px Display"; const w = g.measureText(a).width + 76;
    g.beginPath(); g.moveTo(-24, down ? -38 : 38); g.lineTo(24, down ? -38 : 38); g.lineTo(0, down ? -78 : 78); g.fillStyle = LIME; g.fill();
    rect(-w / 2, -48, w, 96, LIME, 30); type(a, 0, 19, 54, INK, "display", "center");
  });
}

function draw(ctx, t) {
  g = ctx; g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1;
  backdrop(t);
  if (t < 9.5) { opening(t); headline(t, 8.7, 9.55, "Or…", { size: 260, y: 660, hot: "Or…" }); return; }
  if (t >= 50) return finale(t);

  const [cx, cy, zoom, sy] = camera(t);
  const jolt = hit(t, 18, 6) + hit(t, 44, 6) + 0.5 * hit(t, 9.6, 8);
  g.save();
  g.translate(W / 2 + 22 * jolt * Math.sin(t * 83), sy + 22 * jolt * Math.cos(t * 71));
  g.scale(zoom, zoom); g.translate(-cx, -cy);
  if (t > 18) PLACES.forEach((p, i) => {
    const pts = route(i).map(([x, y], j) => [x, y + 26 * Math.sin(j * 0.13 - t * 3 + i) * Math.sin((Math.PI * j) / 70)]);
    silk(pts, 170, p.c, t, i, smooth(span(t, POP[i] - 0.25, POP[i] + 0.25)));
    const u = span(t, FLIP[i] - 0.75, FLIP[i]);
    if (u > 0 && u < 1) for (let k = 0; k < 14; k++) {
      const q = pts[Math.floor(clamp(u * u - k * 0.012) * 70)];
      g.beginPath(); g.arc(q[0], q[1], 88 - k * 5, 0, 7); g.fillStyle = `rgba(255,255,255,${k ? 0.12 : 0.95})`; g.fill();
    }
  });
  PLACES.forEach((_, i) => place(i, t));
  at(0, 0, pop(span(t, 9.5, 10)), 0, () => hub(t));
  g.restore();

  headline(t, 9.8, 12.6, "Write it once.", { hot: "once." });
  headline(t, 12.7, 15.1, "Two lines of Python.", { hot: "Two lines" });
  if (t > 12.7 && t < 15.3) {
    const go = smooth(span(t, 14.95, 15.25)) * 420;
    const bits = [["4 kg", ORANGE], ["×", 0], ["$1.25", SKY], ["=", 0]];
    [420, 652, 905, 1158].forEach((x, i) => at(x, 930 + go, pop(span(t, 12.9 + i * 0.22, 13.3 + i * 0.22)), 0, () => {
      const [s, c] = bits[i];
      if (c) { rect(-155, -70, 310, 140, c, 36); type(s, 0, 32, 92, INK, "display", "center"); }
      else type(s, 0, 36, 110, PAPER, "display", "center");
    }));
    tag(1465, 925 + go, "$5.00", pop(span(t, 14, 14.4)));
  }
  headline(t, 15.5, 18, "Now hug it.", { hot: "hug", y: 140, hotColor: "#8cf29a" });
  if (t > 18) { confetti(t, 18, W / 2, 600); confetti(t, 44, W / 2, 600); }
  if (t < 18.3 && t >= 18) { g.fillStyle = `rgba(255,255,255,${0.85 * (1 - span(t, 18, 18.3))})`; g.fillRect(0, 0, W, H); }

  const T = (i, s, hot) => headline(t, TOUR[i] + 0.1, TOUR[i] + 1.85, s, { hot, hotColor: PLACES[i].c });
  T(0, "It’s a command.", "command."); T(1, "It’s a web app.", "web app.");
  T(2, "It’s an API.", "API."); T(3, "It’s a tool for AI.", "AI.");
  headline(t, 28.3, 31.1, "Two lines. Six ways to use them.", { hot: "Six ways", size: 116, y: 142 });
  footnote(t, 20.2, 31);

  // The breakdown. One question, one readable edit, one human decision.
  if (t > 31.5 && t < 34.6) {
    const u = pop(span(t, 31.75, 32.2)) * (1 - smooth(span(t, 34.3, 34.6)));
    at(W / 2, 965, u, -0.015, () => {
      rect(-690 + 10, -88 + 14, 1380, 176, "rgba(10,12,35,.45)", 60); rect(-690, -88, 1380, 176, PAPER, 60);
      type("Can we add express shipping for $10?", 0, 26, 72, INK, "display", "center");
    });
  }
  headline(t, 31.6, 34.5, "Then someone asks…", { hot: "asks…" });
  headline(t, 34.7, 38, "An AI suggests a change.", { hot: "AI", hotColor: LIME });
  headline(t, 38.1, 41.9, "And you can read it.", { hot: "you", hotColor: LIME });
  callout(t, 38.6, 41.9, 1521, 598, false, "Off unless you ask");
  callout(t, 39.8, 41.9, 1180, 948, true, "$10 more when you do");
  headline(t, 42, 44, "You say yes.", { hot: "yes.", hotColor: LIME });
  if (t > 41.9 && t < 44.3) {
    const down = hit(t, 43, 8), go = smooth(span(t, 43.8, 44.2));
    at(W / 2, 965, pop(span(t, 42, 42.4)) * (1 - 0.12 * down) * (1 - go), 0, () => {
      rect(-250 + 8, -78 + 14, 500, 156, "rgba(10,12,35,.5)", 48); rect(-250, -78, 500, 156, t > 43 ? "#8cf29a" : LIME, 48);
      type(t > 43 ? "Approved!" : "Approve", 0, 30, 86, INK, "display", "center");
    });
    const u = smooth(span(t, 42.2, 42.9));
    at(mix(1650, 1100, u), mix(1180, 985, u), 2.6 * (1 - 0.15 * down) * (1 - go), 0, () => {
      g.beginPath(); [[0, 0], [0, 34], [9, 26], [15, 40], [22, 37], [16, 24], [27, 23]].forEach(([a, b], i) => g[i ? "lineTo" : "moveTo"](a, b)); g.closePath();
      g.fillStyle = "white"; g.fill(); g.strokeStyle = INK; g.lineWidth = 3; g.lineJoin = "round"; g.stroke();
    });
  }
  headline(t, 44.2, 47.4, "Change it once.", { hot: "once.", y: 142 });
  headline(t, 47.5, 50.1, "All six follow.", { hot: "six", hotColor: LIME, y: 142 });
  footnote(t, 44.8, 50);
}

function finale(t) {
  const u = pop(span(t, 50, 50.7));
  C.forEach((c, i) => {
    const a = i * 0.27 - 1.4, grow = smooth(span(t, 50 + i * 0.05, 50.8 + i * 0.05));
    const pts = curve([530, 800], [530 + a * 200, 420], [530 + a * 800, 300], [530 + a * 1400, -160]).map(([x, y], j) => [x + 14 * Math.sin(j * 0.12 + t * 2.4 + i), y]);
    silk(pts, 130, c, t, i, grow);
  });
  koala(530, mix(1750, 1010, u) - 16 * Math.abs(Math.sin(t * Math.PI)) , 860, { angle: 0.025 * Math.sin(t * Math.PI) });
  waves(t, 930, 34, 44);
  at(1370, 330, pop(span(t, 50.5, 51)), 0, () => g.drawImage(art.lettering, -274, -224, 548, 448));
  headline(t, 51.5, 99, "Build more.", { x: 1370, y: 700, size: 104 });
  headline(t, 52.2, 99, "Understand everything.", { x: 1370, y: 810, size: 80, hot: "Understand everything." });
  confetti(t, 50, 530, 600, 90, 0.9);
  const fade = span(t, 55.4, END); if (fade) { g.fillStyle = `rgba(25,27,53,${fade})`; g.fillRect(0, 0, W, H); }
}

// ---- Frame access for render.py -------------------------------------------
const paint = Object.assign(document.createElement("canvas"), { width: W, height: H });
const film = Object.assign(document.createElement("canvas"), { width: W, height: H });
const brush = paint.getContext("2d"), sum = film.getContext("2d");
async function ready(values) {
  data = values;
  art = {};
  for (const [k, f] of [["koala", "logo"], ["lettering", "lettering"]]) {
    art[k] = new Image(); art[k].src = `/assets/${f}.png`; await art[k].decode();
  }
  for (const [name, file, w] of [["Display", "display", "400"], ["Body", "text", "300 700"], ["Mono", "mono", "300 700"]])
    document.fonts.add(await new FontFace(name, `url(/assets/${file}.woff2)`, { weight: w }).load());
}
// Average moments inside a half-open shutter for natural motion blur.
function shoot(t, fps, samples) {
  for (let k = 0; k < samples; k++) {
    draw(brush, t + (k / samples) * (0.5 / fps));
    sum.globalAlpha = 1 / (k + 1); sum.drawImage(paint, 0, 0);
  }
  return film.toDataURL("image/jpeg", 0.95).split(",")[1];
}
