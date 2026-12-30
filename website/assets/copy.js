const es = document.documentElement.lang === "es";
const t = (en, spanish) => (es ? spanish : en);
function copyButton(button, read) {
  const label = button.textContent;
  let timer;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(read());
      button.textContent = t("Copied!", "¡Copiado!");
      clearTimeout(timer);
      timer = setTimeout(() => (button.textContent = label), 1600);
    } catch {
      window.prompt(t("Copy this text", "Copia este texto"), read());
    }
  };
}
function copies(root) {
  for (const code of root.querySelectorAll("pre > code")) {
    const button = document.createElement("button");
    button.textContent = t("Copy", "Copiar");
    copyButton(button, () => code.textContent);
    code.after(button);
  }
}
copies(document);
const filter = document.querySelector(".filter");
if (filter) {
  filter.hidden = false;
  const entries = [...document.querySelectorAll(".index li")];
  filter.querySelector("input").oninput = (event) => {
    const query = event.target.value.trim().toLowerCase();
    let count = 0;
    for (const entry of entries) {
      entry.hidden = !entry.textContent.toLowerCase().includes(query);
      if (!entry.hidden) count++;
    }
    document.querySelector('[role="status"]').textContent = count
      ? count + " matches"
      : "No matches. Try a shorter search.";
  };
}
for (const select of document.querySelectorAll(".trial select")) {
  select.hidden = false;
  select.onchange = () =>
    (select.closest(".trial").querySelector("output").textContent =
      "→ " + select.value);
  select.onchange();
}

// Showcase: a page folds back from its lower right corner. The fold is a line
// x + y = k, and everything past it is mirrored to make the flap.
for (const look of document.querySelectorAll(".look")) {
  const page = look.querySelector(".peel");
  const picture = page.querySelector("img");
  const flap = page.querySelector(".flap");
  const slider = look.querySelector("input");
  slider.parentElement.hidden = false;
  page.classList.add("live");
  const px = (points) =>
    `polygon(${points.map(([x, y]) => `${x}px ${y}px`).join(",")})`;
  function fold() {
    const w = page.clientWidth;
    const h = page.clientHeight;
    const k = (w + h) * (1 - slider.value / 100);
    const cut = (keep) => {
      const corners = [
        [0, 0],
        [w, 0],
        [w, h],
        [0, h],
      ];
      const side = ([x, y]) => (keep ? k - x - y : x + y - k);
      return corners.flatMap((a, i) => {
        const b = corners[(i + 1) % 4];
        const [p, q] = [side(a), side(b)];
        const edge = [
          a[0] + ((b[0] - a[0]) * p) / (p - q),
          a[1] + ((b[1] - a[1]) * p) / (p - q),
        ];
        return [...(p >= 0 ? [a] : []), ...(p * q < 0 ? [edge] : [])];
      });
    };
    picture.style.clipPath = px(cut(true));
    flap.style.clipPath = px(cut(false).map(([x, y]) => [k - y, k - x]));
    flap.style.setProperty("--k", `${(k / (w + h)) * 100}%`);
  }
  slider.oninput = fold;
  new ResizeObserver(fold).observe(page);
  const reach = (event) => {
    const box = page.getBoundingClientRect();
    const x = event.clientX - box.left;
    const y = event.clientY - box.top;
    const total = box.width + box.height;
    slider.value = 100 * (1 - (x + y + total) / 2 / total);
    fold();
  };
  for (const part of [picture, flap]) {
    part.onpointerdown = (event) => {
      part.setPointerCapture(event.pointerId);
      event.preventDefault();
    };
    part.onpointermove = (event) => {
      if (part.hasPointerCapture(event.pointerId)) reach(event);
    };
  }
}
// Phone: the same whole-number sum the surface document describes.
const load = document.querySelector("#load");
if (load) {
  load.disabled = false;
  load.oninput = () => {
    document.querySelector("#load-text").textContent = load.value + " kg";
    document.querySelector("#cents").textContent = load.value * 125;
  };
  load.oninput();
}
// Extend: whatever you type becomes a Python name.
const own = document.querySelector("#own");
if (own)
  own.oninput = () => {
    own.value = own.value
      .toLowerCase()
      .replace(/[\s-]+/g, "_")
      .replace(/[^a-z0-9_]|^[0-9]+/g, "");
    own.size = Math.max(3, own.value.length);
  };
// Built: the button really does read the recorded table.
const ask = document.querySelector("#ask");
if (ask && typeof samples !== "undefined") {
  let weight = 4;
  ask.disabled = false;
  ask.onclick = () => {
    weight = (weight % 20) + 1;
    ask.textContent = `shipping(${weight})`;
    document.querySelector("#found").textContent = samples.rows[weight][0];
    document.querySelector("#where").textContent =
      `Row ${weight} of 20 in samples.js. Nothing was sent.`;
    document.querySelector(".silk").stir?.();
  };
}
