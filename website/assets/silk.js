// Every page ties its ribbon into a different picture. A figure is a list of
// ribbons, each a curve through points in CSS pixels. The curve is turned into
// a strip once, then the GPU only adds light and a little sway.
//
// The ribbon draws itself in, settles and rests. The pointer stirs it again.
const COLORS = {
  coral: "#ff806f",
  yellow: "#ffdb4b",
  lime: "#b2ec50",
  teal: "#53e4cb",
  sky: "#6fd0ff",
  violet: "#bc9aff",
  pink: "#ff75bd",
  orange: "#ffae61",
  plain: "#d5e0ea",
};

// Where a figure may draw: beside the words on a wide page, below them on a
// narrow one, or above them where the picture leads. "s" is the size of the free square and x, y its center.
function room(w, h, nav, words) {
  if (w > 850) {
    const left = Math.max(words.right + 30, w * 0.5);
    const s = Math.min(h - nav - 30, (w - left - 40) / 1.3);
    return {
      x: (left + w - 40) / 2,
      y: nav + (h - nav) / 2,
      s,
      left,
      wide: true,
    };
  }
  if (words.y > nav + 150) {
    const s = Math.min(words.y - nav - 30, w * 0.86);
    return { x: w / 2, y: (nav + words.y) / 2, s, wide: false };
  }
  const top = words.bottom + 14;
  const s = Math.min(h - top - 18, w * 0.8);
  return { x: w / 2, y: top + (h - top - 8) / 2, s, wide: false };
}

// Loops of silk along a line: center, radius and width for a turn from 0 to 1.
function coil(turns, from, at, first = 0) {
  const points = [];
  for (let i = 0; i <= turns * 12; i++) {
    const t = i / 12;
    const { x, y, r, scale } = at(t / turns);
    const a = t * Math.PI * 2;
    points.push([
      from + x + r * Math.sin(a),
      y - r * (1 - Math.cos(a)),
      first + a * 11,
      0,
      scale,
    ]);
  }
  return points;
}

const figures = {
  // The function's ribbon runs under the parcel, turns over once and opens
  // into the ground the chosen interface stands on.
  belt({ w, h, find }) {
    const stage = find(".stage");
    const parcel = find(".parcel");
    const color = getComputedStyle(document.documentElement)
      .getPropertyValue("--deep")
      .trim();
    const y = parcel.bottom + (w > 850 ? 6 : 0);
    if (w > 850) {
      // The lower edge runs on while the upper one sweeps up.
      const wide = stage.h + 16;
      const thin = 78 / wide;
      const low = stage.bottom + 4;
      const start = stage.x;
      const open = (x, scale, rise = 0) => [
        x,
        low - (wide * scale) / 2 - rise,
        0,
        0,
        scale,
      ];
      const belt = (x, turn, up = 0) => [x, y - up, 0, turn, thin];
      return {
        ribbons: [
          {
            color,
            width: wide,
            loose: 0.4,
            upright: true,
            points: [
              belt(-160, -Math.PI, -16),
              belt(w * 0.14, -Math.PI, 3),
              belt(parcel.x, -Math.PI, -2),
              belt(parcel.right - 20, -Math.PI),
              open(start - 60, thin * 1.1, 14),
              open(start + 12, 0.72),
              open(start + 90, 0.985),
              open(start + 330, 1),
              open(w * 0.9, 1),
              open(w + 160, 1.03),
            ],
          },
        ],
      };
    }
    // On a phone it leaves on the right and comes back round, much wider.
    const middle = stage.y + stage.h / 2 + 6;
    const edge = (x, dy) => [x, middle + dy, 0, 0, 1];
    return {
      ribbons: [
        {
          color,
          width: 46,
          loose: 0.3,
          points: [
            [-60, y + 10],
            [w * 0.35, y - 4],
            [w * 0.75, y + 3],
            [w + 60, y - 8],
          ],
        },
        {
          color,
          width: stage.h + 6,
          loose: 0.3,
          points: [
            edge(w + 90, -9),
            edge(w * 0.6, 4),
            edge(w * 0.25, -4),
            edge(-90, 8),
          ],
        },
      ],
    };
  },
  // A gift, tied once each way, with a bow on top.
  showcase({ nav, find, wide }) {
    const g = find(".gift");
    const cx = g.x + g.w * 0.36;
    const cy = g.y + g.h * 0.36;
    const width = Math.max(26, g.w * 0.085);
    const lift = 40;
    const bow = (side) => {
      const points = [[cx, cy, 30, 0, 0.45]];
      for (let i = 1; i < 10; i++) {
        const a = (i / 10) * Math.PI * 2;
        points.push([
          cx + side * g.w * 0.17 * (1 - Math.cos(a)) * 0.62,
          cy - g.h * 0.15 * Math.sin(a) - g.h * 0.1 * (1 - Math.cos(a)),
          60 + 50 * Math.sin(a / 2),
          0,
          0.6 + 0.5 * Math.sin(a / 2),
        ]);
      }
      points.push([cx, cy, 40, 0, 0.45]);
      return {
        color: "yellow",
        width,
        points,
        axis: [0.25 * side, 0.45, 0.86],
      };
    };
    const tail = (side) => ({
      color: "yellow",
      width: width * 0.9,
      points: [
        [cx, cy, 70, 0, 0.5],
        [cx + side * g.w * 0.07, cy + g.h * 0.12, 80, 0.5 * side, 1],
        [cx + side * g.w * 0.13, cy + g.h * 0.26, 70, -0.4 * side, 1],
        [cx + side * g.w * 0.2, cy + g.h * 0.42, 60, 0.2 * side, 1],
      ],
    });
    return {
      ribbons: [
        {
          color: "yellow",
          width,
          points: [
            ...(wide
              ? [
                  [cx + 8, -30, 0],
                  [cx - 10, nav + (g.y - nav) * 0.4, 10, 0.4],
                ]
              : [
                  [cx, g.y + 30, -30, Math.PI],
                  [cx, g.y - 9, 0, 1.4],
                ]),
            [cx, g.y - 6, lift, 0],
            [cx, cy, lift],
            [cx, g.bottom, lift],
            [cx + 2, g.bottom + 20, 0, 1.2],
            [cx + 4, g.bottom, -30, Math.PI],
            [cx + 4, g.y + 20, -30, Math.PI],
          ],
        },
        {
          color: "yellow",
          width,
          loose: 0.3,
          points: [
            [g.x + 40, cy, -30, Math.PI],
            [g.x, cy, -20, Math.PI],
            [g.x - 9, cy, 0, 1.6],
            [g.x + 6, cy, 20, 0],
            [cx, cy, 25],
            [g.right - 6, cy, 20],
            [g.right + 9, cy, 0, 1.6],
            [g.right, cy, -20, Math.PI],
            [g.right - 40, cy, -30, Math.PI],
          ],
        },
        tail(-1),
        tail(1),
        bow(-1),
        bow(1),
      ],
      behind: [g],
      notch: 12,
    };
  },
  // A radical sign over the number it takes the root of.
  stdlib({ w, find, wide }) {
    const g = find(".radicand");
    const pen = g.h * (wide ? 0.2 : 0.22);
    const top = g.y - g.h * 0.06;
    const foot = g.bottom - g.h * 0.1;
    const x = g.x - g.h * 0.3;
    return {
      ribbons: [
        {
          color: "lime",
          width: pen,
          loose: 0.6,
          points: [
            ...(wide
              ? [
                  [x - g.h * 0.98, -40, -20, 0, 0.6],
                  [x - g.h, g.y - g.h * 0.3, -20, 0.2, 0.7],
                ]
              : [[-50, g.y + g.h * 0.9, -20, 0, 0.7]]),
            [x - g.h * 0.96, g.y + g.h * 0.38, 0, 0.9, 0.8],
            [x - g.h * 0.76, g.y + g.h * 0.36, 10, 0.1, 0.95],
            [x - g.h * 0.36, foot - 14, 20, 0, 1.15],
            [x - g.h * 0.28, foot, 30, 0.7, 1.1],
            [x - g.h * 0.2, foot - 24, 40, 0.2, 0.8],
            [x + g.h * 0.03, top + 30, 50, 0, 0.8],
            [x + g.h * 0.16, top, 60, 0.9, 1],
            [x + g.h * 0.42, top - 4, 60, 0, 1],
            [g.right + 14, top + 2, 60, 0, 1],
            [
              Math.min(w - 14, g.right + g.h * 0.24),
              top + g.h * 0.2,
              60,
              0.4,
              1,
            ],
          ],
        },
      ],
      notch: 12,
    };
  },
  // The agent asks: a question mark, and its dot is a rolled-up tool.
  mcp({ x, y, s, wide }) {
    const arc = [];
    const top = y - s * 0.17;
    const r = s * 0.27;
    for (let i = 0; i <= 10; i++) {
      const a = Math.PI * (1.02 + (i / 10) * 1.32);
      arc.push([
        x + r * Math.cos(a),
        top + r * Math.sin(a),
        i * 6,
        0.45 * Math.sin(i * 0.8),
        1,
      ]);
    }
    return {
      ribbons: [
        {
          color: "pink",
          width: s * 0.17,
          points: [
            ...(wide
              ? [
                  [x - s * 0.6, -40, -60, 0, 0.5],
                  [x - s * 0.62, top + s * 0.2, -50, 0.5, 0.7],
                ]
              : [[-60, top + s * 0.5, -50, 0, 0.7]]),
            [x - s * 0.44, top + s * 0.36, -20, 0.2, 0.9],
            [x - s * 0.3, top + s * 0.16, -8, 0.2, 1],
            ...arc,
            [x + s * 0.03, top + s * 0.38, 70, 0.5, 1],
            [x, top + s * 0.47, 80, 0, 1],
          ],
        },
        {
          color: "pink",
          width: s * 0.17,
          loose: 0.2,
          points: [
            [x - s * 0.1, y + s * 0.42, 0, 0.3],
            [x, y + s * 0.44, 10, 0],
            [x + s * 0.13, y + s * 0.42, 20, -0.3],
          ],
        },
      ],
    };
  },
  // The outline of a phone. Both ends are cut: it needs no line back home.
  phone({ find }) {
    const g = find(".pocket");
    const width = 32;
    const m = width / 2 - 3;
    const [l, t, b, e] = [g.x - m, g.y - m, g.bottom + m, g.right + m];
    const q = 38;
    const cx = g.x + g.w / 2;
    const corner = (x, y, from, z) =>
      [0, 1, 2, 3].map((i) => {
        const a = from + (i / 3) * (Math.PI / 2);
        return [x + q * Math.cos(a), y + q * Math.sin(a), z, 0.12];
      });
    return {
      ribbons: [
        {
          color: "teal",
          width,
          loose: 0.2,
          points: [
            [cx + g.w * 0.52, b + 62, 60, 0.3],
            [cx + g.w * 0.2, b + 30, 60, -0.3],
            [cx - g.w * 0.08, b + 5, 50, 0.2],
            ...corner(l + q, b - q, Math.PI / 2, 40),
            [l, g.y + g.h * 0.5, 30],
            ...corner(l + q, t + q, Math.PI, 20),
            [cx, t, 10],
            ...corner(e - q, t + q, Math.PI * 1.5, 5),
            [e, g.y + g.h * 0.5, 5],
            ...corner(e - q, b - q, 0, 5),
            [cx + g.w * 0.08, b + 5, 5, 0.2],
            [cx - g.w * 0.2, b + 30, 5, -0.3],
            [cx - g.w * 0.52, b + 62, 5, 0.3],
          ],
        },
      ],
      notch: 14,
    };
  },
  // Seven ribbons are taken. The eighth is blank and waits for a name.
  extend({ w, floor, nav, find, wide }) {
    const g = find(".blank");
    const names = ["coral", "yellow", "lime", "teal", "sky", "violet", "pink"];
    const left = wide ? w * 0.53 : w * 0.04;
    const span = wide ? w * 0.42 : w * 0.92;
    const mid = g.y + g.h / 2;
    return {
      ribbons: [
        {
          color: "orange",
          width: g.h * 1.5,
          loose: 0.4,
          upright: true,
          points: [
            [w + 80, mid - 26, 60, Math.PI],
            [g.right + 10, mid - 6, 70, Math.PI + 0.12],
            [g.x + g.w * 0.5, mid, 80, Math.PI],
            [g.x + 10, mid + 2, 80, Math.PI],
            [g.x - (wide ? 40 : 10), mid + 6, 70, Math.PI + 0.3],
            [g.x - (wide ? 110 : 30), mid - 4, 60, Math.PI + 0.7],
          ],
        },
        ...names.map((color, i) => {
          const f = (i + 0.5) / 7;
          return {
            color,
            width: span * 0.055,
            points: [
              [left + span * f, -40, -120 - i],
              [left + span * f, nav + 10, -120 - i],
              [left + span * (0.3 + 0.4 * f), g.y - 30, -120 + i * 8, 0.5],
              [left + span * (0.75 - 0.5 * f), mid, -100 + i * 6, 0.2],
              [
                left + span * (0.25 + 0.5 * f),
                g.bottom + 34,
                -110 - i * 6,
                -0.5,
              ],
              [left + span * (1.35 * f - 0.18), floor, -120 + i],
            ],
          };
        }),
      ],
      notch: 24,
    };
  },
  // Strands cross from the old side to the new one, each in its own time.
  migration({ w, nav, x, y, s, left, wide }) {
    const from = wide ? Math.max(left + 80, x - s * 0.95) : -30;
    const to = w + 60;
    const row = (i) => y - s * 0.36 + i * s * 0.145;
    const mess = [3, 0, 5, 1, 4, 2];
    return {
      ribbons: mess.map((other, i) => ({
        color: ["plain", "violet"],
        swap: 0.36 + 0.055 * i,
        width: s * 0.105,
        points: [
          [
            from - 40 + (wide ? 60 * i : 0),
            wide ? -40 : row(other),
            -60 + i * 9,
            0,
            0.8,
          ],
          [
            from + (to - from) * 0.05 + (wide ? 34 * i : 0),
            wide ? nav + s * 0.16 : row(other),
            -50 + i * 9,
            0.4,
            0.8,
          ],
          [
            from + (to - from) * 0.24,
            row(other) + (i % 2 ? 12 : -12),
            40 * (i % 2 ? 1 : -1),
            0.5,
            0.9,
          ],
          [
            from + (to - from) * (0.36 + 0.03 * i),
            (row(other) + row(i)) / 2,
            i * 14 - 40,
            1,
            1,
          ],
          [from + (to - from) * (0.52 + 0.035 * i), row(i), 0, 0.1, 1],
          [from + (to - from) * 0.8, row(i), 0, 0, 1],
          [to, row(i) - 8, 0, 0, 1],
        ],
      })),
    };
  },
  // The ribbon winds around the field you search with.
  handbook({ w, find }) {
    const g = find("#lookup");
    const wide = w > 850;
    const turns = 3;
    const pitch = g.h * (wide ? 0.62 : 0.5);
    const start = g.right - pitch * turns - g.h * 0.32;
    const points = [];
    for (let i = 0; i <= turns * 12; i++) {
      const a = (i / 12) * Math.PI * 2;
      points.push([
        start + (i / 12) * pitch + Math.sin(a) * 4,
        g.y + g.h / 2 - Math.cos(a) * (g.h / 2 + 10),
        Math.sin(a) * 46,
        0,
        1,
      ]);
    }
    points.reverse().unshift(
      ...(wide
        ? [
            [g.right + g.h * 0.9, -40, -60, 0, 1.2],
            [g.right + g.h * 0.75, g.y - g.h * 0.5, -40, 0, 1.1],
          ]
        : [[w + 60, g.y + g.h * 0.4, -40, 0, 1.1]]),
    );
    points.push(
      [start - g.h * 0.16, g.bottom + g.h * 0.35, 40, 0, 1],
      [start - g.h * 0.1, g.bottom + g.h * 0.75, 40, 0, 1],
    );
    return {
      ribbons: [
        {
          color: "sky",
          width: g.h * 0.36,
          loose: 0.3,
          points,
          axis: [0.95, 0.1, 0.3],
        },
      ],
      behind: [g],
    };
  },
  // Tight weave where work is done, loose threads where it is not.
  roadmap({ w, floor, nav, x, y, s, wide }) {
    const names = [
      "coral",
      "yellow",
      "lime",
      "teal",
      "sky",
      "violet",
      "pink",
      "orange",
    ];
    const n = names.length;
    const cell = s * 0.105;
    const left = x - cell * (n / 2 - 0.5) + (wide ? 20 : 0);
    const top = Math.max(nav + cell * 0.8, y - s * 0.42);
    const over = (i, j) => ((i + j) % 2 ? 14 : -14);
    const drift = (k) => Math.sin(k * 5.3) * cell;
    return {
      ribbons: [
        ...names.map((color, i) => {
          const done = 7 - Math.round(i * 0.42);
          const points = [
            [
              ((i + 0.5) / n) * w * (wide ? 0.5 : 1) + (wide ? w / 2 : 0),
              -30,
              0,
            ],
            [left + i * cell, top - cell * 0.7, 0],
          ];
          for (let j = 0; j < done; j++)
            points.push([left + i * cell, top + j * cell, over(i, j)]);
          points.push(
            [
              left + i * cell + drift(i) * 0.6,
              top + (done + 0.6) * cell,
              10,
              0.5,
            ],
            [
              left + i * cell + drift(i + 9) * 1.3,
              floor - (wide ? 0 : (i % 3) * 14),
              20,
              0.2,
            ],
          );
          return { color, width: cell * 0.8, points, loose: 0.35 };
        }),
        ...Array.from({ length: 7 }, (_, j) => {
          const done = 8 - Math.round(j * 0.55);
          const points = [[left - cell * 1.1, top + j * cell, 0]];
          for (let i = 0; i < done; i++)
            points.push([left + i * cell, top + j * cell, -over(i, j)]);
          points.push(
            [
              left + (done + 0.5) * cell,
              top + j * cell + drift(j + 3) * 0.4,
              12,
              0.6,
            ],
            [
              left + (done + 1.5 + (j % 3) * 0.4) * cell,
              top + j * cell + drift(j + 5) * 0.9,
              24,
              -0.3,
            ],
          );
          return { color: "#ffffff", width: cell * 0.8, points, loose: 0.35 };
        }),
      ],
      notch: 10,
    };
  },
  // Eight ribbons run behind the button. Under it only the wires are left.
  built({ w, floor, nav, find, wide }) {
    const g = find("#ask");
    const names = [
      "coral",
      "yellow",
      "lime",
      "teal",
      "sky",
      "violet",
      "pink",
      "orange",
    ];
    return {
      ribbons: names.map((color, i) => {
        const f = (i + 0.5) / 8;
        const x = g.x + g.w * (0.09 + 0.82 * f);
        const from = wide ? w * (0.48 + 0.52 * f) : w * f;
        const out = from + (from - g.x - g.w / 2) * 0.35;
        return {
          color,
          width: g.w * 0.115,
          points: [
            [from, -40, -40],
            [from, nav + 6, -40],
            [(from + x) / 2, nav + (g.y - nav) * 0.5, -40 + i * 5, 0.7],
            [x, g.y - 8, -30],
            [x, g.y + g.h / 2, -30],
            [x, g.bottom + 10, -30],
            [(out + x) / 2, (g.bottom + floor) / 2, -40 - i * 5, 0.8],
            [out, floor, -40],
          ],
        };
      }),
      behind: [g],
      wire: g.y + g.h / 2,
    };
  },
  // Two lines grow into an application: each loop is bigger and broader.
  start({ w, x, y, s, left, wide }) {
    const from = wide ? Math.max(left + 80, x - s * 0.62) : w * 0.06;
    const base = y + s * 0.42;
    const points = coil(4.4, from, (f) => ({
      x: s * (wide ? 1.35 : 0.98) * f ** 1.5,
      y: base,
      r: s * (0.05 + 0.4 * f),
      scale: 0.12 + 0.95 * f ** 1.3,
    }));
    points.unshift([from - 60, base - 30, -20, 0, 0.1]);
    points.unshift([from - (wide ? 70 : 90), -40, -30, 0, 0.1]);
    return {
      ribbons: [
        { color: "coral", width: s * 0.3, points, axis: [0.62, 0.1, 0.78] },
      ],
    };
  },
};

const SILK_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 place;
layout(location=1) in vec4 side;   // unit direction across, half width
layout(location=2) in vec3 normal;
layout(location=3) in vec4 run;    // length so far, across, total length, loose
layout(location=4) in vec4 paint;  // color, order
uniform vec2 size;
uniform float time, stir, shadow;
out vec3 n, base;
out vec4 along;
out float order, depth, broad;
void main() {
  float wide = side.w * (1. + shadow * .3);
  vec3 p = place + side.xyz * run.y * 2. * wide;
  float f = run.x / 90.;
  p.xy += run.w * (1.2 + 5. * stir) * vec2(sin(f + time * 1.7 + paint.w), cos(f * .8 - time * 1.3 + paint.w));
  n = normal + vec3(.1, .06, 0.) * stir * run.w * sin(f * 1.6 - time * 2.);
  base = paint.rgb; along = run; order = paint.w; broad = side.w; depth = p.z;
  gl_Position = vec4(p.x / size.x * 2. - 1., 1. - p.y / size.y * 2., -(p.z - shadow * 4.) / 2000., 1.);
}`;
const SILK_FRAGMENT = `#version 300 es
precision highp float;
in vec3 n, base;
in vec4 along;
in float order, depth, broad;
uniform float time, grow, shadow, notch;
uniform vec2 size;
uniform float ratio, wire, nav;
uniform vec4 behind[3];
out vec4 color;
float hash(float n) { return fract(sin(n * 91.345) * 47453.5453); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  float a = i.x + i.y * 57.;
  return mix(mix(hash(a), hash(a + 1.), f.x), mix(hash(a + 57.), hash(a + 58.), f.x), f.y);
}
void main() {
  float v = along.y, end = along.z * clamp(grow * 1.35 - order * .05, 0., 1.);
  // Swallowtail: the end is cut to a V, wherever it has reached.
  float left = end - along.x - notch * (1. - 2. * abs(v)) * .9;
  float edge = clamp(left / max(fwidth(along.x), .5), 0., 1.);
  if (edge <= 0.) discard;
  if (depth < 0.) {
    vec2 at = vec2(gl_FragCoord.x, size.y * ratio - gl_FragCoord.y) / ratio;
    for (int i = 0; i < 3; i++)
      if (all(greaterThan(at, behind[i].xy)) && all(lessThan(at, behind[i].zw))) discard;
  }
  bool bare = size.y - gl_FragCoord.y / ratio > wire;
  if (bare) {
    // Below the line the silk is gone and its wires show.
    if (shadow > 0.) discard;
    float wide = 1. / max(fwidth(v), 1e-4);
    vec2 g = vec2(along.x / 13., v * 4.);
    vec2 d = abs(fract(g - .5) - .5) / max(fwidth(g), 1e-4);
    float line = max(1. - min(d.x, d.y), 1. - (.5 - abs(v)) * wide * .7);
    if (line <= 0.) discard;
    line = clamp(line, 0., 1.) * edge;
    color = vec4(mix(base, vec3(1.), .25) * line, line);
    return;
  }
  if (shadow > 0.) {
    color = vec4(0., 0., 0., .42 * (1. - smoothstep(.3, .5, abs(v))) * edge);
    return;
  }
  vec3 m = normalize(n);
  bool back = m.z < 0.;
  if (back) m = -m;
  float x = v * max(46., broad * 1.1) + order * 71.;
  float grain = clamp(1.4 - fwidth(x) * 1.6, 0., 1.);
  float thread = (noise(vec2(x, along.x * .012)) - .5) * grain;
  float fold = noise(vec2(v * 4. + order * 9., along.x * .009 - time * .1)) - .5;
  float facing = dot(m, normalize(vec3(-.35, -.45, .82)));
  float light = (.52 + .6 * facing) * (1. + thread * .2 + fold * .1);
  light *= .8 + .2 * smoothstep(0., min(.14, 14. * fwidth(v)), .5 - abs(v));
  if (back) light *= .8;
  float gloss = pow(max(dot(m, normalize(vec3(-.18, -.62, .76))), 0.), 22.);
  float shine = (along.x - (fract(time * .11 + order * .37) * 1.6 - .3) * along.z) / 70.;
  vec3 c = base * light;
  c = mix(c, c * c * 1.12, .35);
  c += (1. - c) * clamp(gloss * .42 * (.75 + thread) + exp(-shine * shine) * .3, 0., .9);
  // Behind the menu the silk lies flat, so its labels stay readable.
  c = mix(base, c, smoothstep(nav - 4., nav + 40., size.y - gl_FragCoord.y / ratio));
  color = vec4(c * edge, edge);
}`;

function silk(canvas) {
  const figure = figures[canvas.dataset.figure];
  const gl = figure && canvas.getContext("webgl2", { antialias: true });
  if (!gl) return;
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, SILK_VERTEX],
    [gl.FRAGMENT_SHADER, SILK_FRAGMENT],
  ]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS))
    return console.warn(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const uniform = Object.fromEntries(
    "size time stir shadow grow notch ratio wire nav behind"
      .split(" ")
      .map((name) => [name, gl.getUniformLocation(program, name)]),
  );
  const vertices = gl.createBuffer();
  const faces = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, faces);
  [3, 4, 3, 4, 4].reduce((offset, count, i) => {
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i, count, gl.FLOAT, false, 72, offset * 4);
    return offset + count;
  }, 0);
  canvas.classList.add("on");
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);

  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  let count = 0;
  let time = 3;
  let grow = reduce.matches ? 2 : 0;
  let stir = 1;
  let last = 0;
  let request = 0;
  let visible = true;

  function build() {
    const box = canvas.getBoundingClientRect();
    const w = box.width;
    const h = box.height;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
    gl.viewport(0, 0, canvas.width, canvas.height);
    const find = (selector) => {
      const r = document.querySelector(selector).getBoundingClientRect();
      const x = r.left - box.left;
      const y = r.top - box.top;
      return {
        x,
        y,
        w: r.width,
        h: r.height,
        right: x + r.width,
        bottom: y + r.height,
      };
    };
    const nav = find("header").bottom;
    const lead = document.querySelector(".lead") && find(".lead");
    const space = lead ? room(w, h, nav, lead) : {};
    // Loose ends hang past the picture, but never over words below it.
    space.floor =
      lead && !space.wide && lead.y > nav + 150
        ? lead.y - 22 - w * 0.03
        : h + 55;
    const {
      ribbons,
      behind = [],
      notch = 18,
      wire = 1e6,
    } = figure({
      w,
      h,
      nav,
      find,
      ...space,
    });
    const data = [];
    const index = [];
    ribbons.forEach((ribbon, order) => weave(ribbon, order, data, index));
    count = index.length;
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    gl.bufferData(
      gl.ELEMENT_ARRAY_BUFFER,
      new Uint32Array(index),
      gl.STATIC_DRAW,
    );
    const masks = new Float32Array(12).fill(-9);
    behind.forEach((r, i) => masks.set([r.x, r.y, r.right, r.bottom], i * 4));
    gl.uniform4fv(uniform.behind, masks);
    gl.uniform2f(uniform.size, w, h);
    gl.uniform1f(uniform.ratio, ratio);
    gl.uniform1f(uniform.notch, notch);
    gl.uniform1f(uniform.wire, wire);
    gl.uniform1f(uniform.nav, nav);
    paint();
  }
  function paint() {
    gl.uniform1f(uniform.time, time);
    gl.uniform1f(uniform.stir, stir);
    gl.uniform1f(uniform.grow, grow);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniform1f(uniform.shadow, 0);
    gl.depthMask(true);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, 0);
    // Shadows fall on ribbons that lie further back, never on the sky.
    gl.uniform1f(uniform.shadow, 1);
    gl.depthMask(false);
    gl.blendFuncSeparate(gl.ZERO, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE);
    gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, 0);
    gl.depthMask(true);
  }
  function tick(now) {
    const dt = Math.min(0.1, Math.max(0, now - last) / 1000);
    last = now;
    time += dt;
    grow = Math.min(2, grow + dt * 0.8);
    stir *= Math.exp(-dt * 0.9);
    paint();
    request = 0;
    if (grow < 1.5 || stir > 0.03) wake();
  }
  function wake() {
    if (request || !visible || reduce.matches) return;
    if (document.body.classList.contains("paused")) {
      grow = 2;
      stir = 0;
      return paint();
    }
    if (!last || performance.now() - last > 200) last = performance.now();
    request = requestAnimationFrame(tick);
  }
  new ResizeObserver(build).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible && grow < 1.5) wake();
  }).observe(canvas);
  canvas.parentElement.addEventListener("pointermove", () => {
    stir = Math.min(1, stir + 0.06);
    wake();
  });
  document.fonts.ready.then(build);
  wake();
  canvas.redraw = build;
  canvas.pour = () => {
    if (!reduce.matches) grow = 0;
    stir = 1;
    build();
    wake();
  };
  canvas.stir = () => {
    stir = 1;
    wake();
  };
}

// Points are [x, y, depth, twist, width]. Twist turns the strip around its own
// length, so a half turn shows the reverse side. An axis instead winds the strip
// like a coil around that direction.
function weave(
  { color, width, points, axis, upright, swap = 0.5, loose = 1 },
  order,
  data,
  index,
) {
  // A pair of colors blends from one to the other around "swap".
  const [from, to = from] = [color]
    .flat()
    .map((name) =>
      (COLORS[name] ?? name).match(/\w\w/g).map((c) => parseInt(c, 16) / 255),
    );
  const full = points.map(([x, y, z = 0, turn = 0, scale = 1]) => [
    x,
    y,
    z,
    turn,
    scale,
  ]);
  const at = (i) => full[Math.max(0, Math.min(full.length - 1, i))];
  const steps = 26;
  const line = [];
  for (let i = 0; i < full.length - 1; i++)
    for (let j = 0; j < steps; j++) {
      const f = j / steps;
      const [a, b, c, d] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
      line.push(
        b.map(
          (_, k) =>
            0.5 *
            (2 * b[k] +
              (c[k] - a[k]) * f +
              (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * f * f +
              (3 * b[k] - a[k] - 3 * c[k] + d[k]) * f * f * f),
        ),
      );
    }
  line.push(full.at(-1));
  const lengths = [0];
  for (let i = 1; i < line.length; i++)
    lengths.push(
      lengths[i - 1] +
        Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]),
    );
  const total = lengths.at(-1);
  const first = data.length / 18;
  line.forEach(([x, y, z, turn, scale], i) => {
    const p = line[Math.max(0, i - 1)];
    const q = line[Math.min(line.length - 1, i + 1)];
    const t = [q[0] - p[0], q[1] - p[1], (q[2] - p[2]) * 1.6];
    const size = Math.hypot(t[0], t[1]) || 1;
    const c = Math.cos(turn);
    const s = Math.sin(turn);
    let across = [(-t[1] / size) * c, (t[0] / size) * c, s];
    if (upright) across = [0, c, s];
    if (axis) {
      const length = Math.hypot(...t) || 1;
      const u = t.map((n) => n / length);
      const dot = u[0] * axis[0] + u[1] * axis[1] + u[2] * axis[2];
      const v = axis.map((n, k) => n - dot * u[k]);
      const l = Math.hypot(...v) || 1;
      across = v.map((n) => n / l);
    }
    const normal = [
      t[1] * across[2] - t[2] * across[1],
      t[2] * across[0] - t[0] * across[2],
      t[0] * across[1] - t[1] * across[0],
    ];
    const rest = Math.sin((Math.PI * i) / (line.length - 1)) * loose;
    const f = lengths[i] / total;
    const blend = Math.max(0, Math.min(1, (f - swap) * 9 + 0.5));
    const rgb = from.map((c, k) => c + (to[k] - c) * blend);
    for (const v of [-0.5, 0.5])
      data.push(
        x,
        y,
        z,
        ...across,
        (width * scale) / 2,
        ...normal,
        lengths[i],
        v,
        total,
        rest,
        ...rgb,
        order,
      );
    if (i) {
      const k = first + i * 2;
      index.push(k - 2, k, k - 1, k - 1, k, k + 1);
    }
  });
}
const picture = document.querySelector(".silk");
if (picture) silk(picture);
