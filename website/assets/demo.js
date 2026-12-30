const $ = (selector) => document.querySelector(selector);
const modes = {
  cli: [
    "run",
    t(
      "Edit the command and press Enter to run it.",
      "Edita el comando y pulsa Intro para ejecutarlo.",
    ),
  ],
  http: [
    "serve",
    t(
      "Send JSON to a local endpoint and read its response.",
      "Envía JSON a un servidor local y lee la respuesta.",
    ),
  ],
  desktop: [
    "ui",
    t(
      "Open a native form with the Hug app package (Flutter).",
      "Abre un formulario nativo con el paquete Hug para Flutter.",
    ),
  ],
  web: [
    "web",
    t(
      "Use a browser form with the Hug app package (Flutter).",
      "Usa un formulario web con el paquete Hug para Flutter.",
    ),
  ],
  tui: [
    "tui",
    t(
      "Move with ↑ ↓ and press Enter to edit, apply or run Shipping.",
      "Usa ↑ ↓ e Intro para editar, aplicar o ejecutar Shipping.",
    ),
  ],
  phone: [
    "build",
    t(
      "This Android slider needs a separate surface.json and Flutter.",
      "Este control de Android requiere surface.json y Flutter.",
    ),
  ],
  mcp: [
    "mcp",
    t(
      "A local agent finds the tool and calls it over stdio.",
      "Un agente local descubre la herramienta y la usa por stdio.",
    ),
  ],
};
const keys = [...document.querySelectorAll("[data-mode]")];
const kg = $("#kg");
const out = $("#answer");
const params = new URLSearchParams(location.search);
const language = new URL($("#language").href);
let weight = Number(params.get("kg"));
if (!samples.rows[weight]) weight = 4;
let mode, ran, field;
const label = t("Weight", "Peso");
const run = t("Run", "Ejecutar");
const number =
  '<input aria-label="' + label + '" type="number" min="1" max="20" required>';
const views = {
  cli: `<div class="terminal"><div class="line"><input aria-label="CLI" spellcheck="false"></div>
        <div class="actions"><button id="go">▶ ${run}</button><button id="copyPrompt">${t("Copy", "Copiar")}</button></div></div>`,
  http: `<div class="line"><code>POST /shipping</code><button id="go">${t("Send", "Enviar")}</button></div><code>Content-Type: application/json<br><span id="args"></span></code>`,
  desktop: `<div class="window"><strong>Shipping</strong><label><span>${label} (${t("required", "obligatorio")})</span>${number}</label><button id="go">Shipping</button></div>`,
  web: `<div class="browser"><small>◎　localhost　/　Shipping</small><form><label>${label}${number}</label><button id="go">Shipping →</button></form></div>`,
  tui: `<fieldset><legend>┤ Shipping ├</legend><button id="edit"></button>${number}<button id="go">▸ Shipping</button></fieldset>`,
  phone: `<div class="handset"><strong>Parcel</strong><label>${label} · <span id="reading"></span> kg<input type="range" min="1" max="20"></label></div>`,
  mcp: `<details><summary>tools/list → shipping</summary><code>${JSON.stringify(samples.schema)}</code></details><div class="line"><code>tools/call · shipping <span id="args"></span></code><button id="go">${t("Call", "Llamar")}</button></div>`,
};
for (const el of [$(".keys"), $(".weight"), $("#share")]) el.hidden = false;
copyButton($("#share"), () => location.href);
for (const key of keys) key.onclick = () => selectMode(key);
function step(delta) {
  if (!samples.rows[weight + delta]) return;
  ran = true;
  update(weight + delta);
  out.scrollIntoView({ block: "nearest" });
}
$("#minus").onclick = () => step(-1);
$("#plus").onclick = () => step(1);
kg.oninput = () => {
  ran = true;
  update(kg.valueAsNumber, kg);
};

function update(value, source, initial = false) {
  if (!samples.rows[value]) {
    if (source) {
      source.setAttribute("aria-invalid", "true");
      out.className = "error";
      out.textContent = t(
        "Recordings need a whole weight from 1 to 20 kg.",
        "Elige un peso entero entre 1 y 20 kg.",
      );
    }
    return false;
  }
  weight = value;
  const url = new URL(location.href);
  url.searchParams.set("view", mode);
  url.searchParams.set("kg", weight);
  language.search = url.search;
  $("#language").href = language.href;
  if (!initial) history.replaceState(null, "", url);
  kg.removeAttribute("aria-invalid");
  if (source !== kg) kg.value = weight;
  $("#minus").setAttribute("aria-disabled", weight === 1);
  $("#plus").setAttribute("aria-disabled", weight === 20);
  if (field) {
    field.removeAttribute("aria-invalid");
    if (source !== field)
      field.value =
        mode === "cli" ? "hug run app.py shipping " + weight : weight;
  }
  if ($("#args")) $("#args").textContent = JSON.stringify({ weight });
  if ($("#reading")) $("#reading").textContent = weight;
  if ($("#edit")) $("#edit").textContent = label + " ‹ " + weight + " ›";
  const [cli, http, mcp] = samples.rows[weight];
  out.className = ran ? "done" : "ready";
  out.textContent = ran
    ? mode === "phone"
      ? weight * 125 + t(" cents", " centavos")
      : mode === "mcp"
        ? mcp
        : mode === "http"
          ? "200 OK · " + http
          : cli
    : t("Ready · ", "Listo · ") + weight + " kg";
  return true;
}
function readField() {
  if (mode !== "cli") return field.valueAsNumber;
  const match = /^hug run app\.py shipping (\d+)$/.exec(field.value.trim());
  return match ? Number(match[1]) : NaN;
}
function submit(event) {
  event.preventDefault();
  if (kg.hasAttribute("aria-invalid")) return kg.focus();
  ran = true;
  if (!update(field ? readField() : weight, field)) {
    field.focus();
    return;
  }
  if (mode === "tui") endEdit();
  out.scrollIntoView({ block: "nearest" });
}
function endEdit() {
  field.hidden = true;
  $("#edit").hidden = false;
  $("#go").focus();
}
function selectMode(key, initial = false) {
  mode = key.dataset.mode;
  for (const stripe of document.querySelectorAll("[data-stripe]")) {
    stripe.classList.toggle("lit", stripe.dataset.stripe === mode);
  }
  ran = mode === "phone";
  for (const button of keys)
    button.setAttribute("aria-pressed", key === button);
  document.documentElement.style.setProperty(
    "--accent",
    getComputedStyle(key).getPropertyValue("--color"),
  );
  $("#name").replaceChildren(...key.cloneNode(true).childNodes);
  const [action, description] = modes[mode];
  $("#explain").textContent = description;
  $("#screen").className = mode;
  // Keep a single live region, including when it belongs inside the native form.
  $("#command").before(out);
  $("#controls").innerHTML = views[mode];
  if (mode === "desktop") $(".window").append(out);
  $("#command").hidden = mode === "cli";
  for (const link of document.querySelectorAll("[data-next]"))
    link.hidden = link.dataset.next !== mode;
  $("#command code").textContent =
    mode === "phone"
      ? "hug build . --platform android --android-arch android-x64 --unsigned --output phone-build"
      : "hug " + action + " app.py";
  const recorded = ["cli", "mcp", "http"].includes(mode);
  $("#badge").textContent = recorded
    ? t("Recording", "Grabación")
    : t("Simulation", "Simulación");
  $("#kind").textContent =
    (mode === "phone"
      ? "Android · "
      : recorded
        ? ""
        : t("CLI output · ", "Resultado CLI · ")) + "Hug 3.0.0a2 · 1–20 kg";
  field = $("#controls input");
  if ($("#go")) $("#go").onclick = submit;
  if (field) {
    field.oninput = () => {
      update(readField(), field);
    };
    field.onkeydown = (event) => {
      if (event.key === "Enter") {
        if (mode === "tui") {
          if (update(readField(), field)) endEdit();
        } else submit(event);
      }
    };
  }
  if (mode === "cli") copyButton($("#copyPrompt"), () => field.value);
  if (mode === "tui") {
    field.hidden = true;
    const edit = $("#edit");
    edit.onclick = () => {
      edit.hidden = true;
      field.hidden = false;
      field.focus();
      field.select();
    };
    edit.onkeydown = $("#go").onkeydown = (event) => {
      if (event.key === "ArrowUp" || event.key === "ArrowDown") {
        event.preventDefault();
        (event.currentTarget === edit ? $("#go") : edit).focus();
      }
    };
  }
  update(weight, null, initial);
}
selectMode(
  keys.find((key) => key.dataset.mode === params.get("view")) ||
    $('[data-mode="cli"]'),
  true,
);

$(".spectrum").hidden = false;
const motion = $("#motion");
motion.hidden = false;
motion.onclick = () => {
  const paused = document.body.classList.toggle("paused");
  motion.setAttribute("aria-pressed", String(paused));
  motion.querySelector("span").textContent = paused
    ? t("Resume light", "Reanudar luz")
    : t("Pause light", "Pausar luz");
  motion
    .querySelector("path")
    .setAttribute("d", paused ? "M7 4l12 8-12 8Z" : "M8 5v14M16 5v14");
};

// A small color field is enough for soft gradients at any display density.
// The bottom edge stays registered with the controls as the upper bands bend.
function lightField(canvas) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const { width, height } = canvas;
  const frame = ctx.createImageData(width, height);
  const lanes = [...document.querySelectorAll(".lane")];
  const selected = () =>
    lanes.findIndex((el) => el.classList.contains("lit")) + 0.5;
  const colors = lanes.map((el) =>
    getComputedStyle(el).backgroundColor.match(/\d+/g).map(Number),
  );
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  let phase = 0,
    last = 0,
    request,
    visible = true,
    focus = selected();
  const clamp = (n) => Math.max(0, Math.min(1, n));
  function paint() {
    const target = selected();
    focus += (target - focus) * 0.08;
    let i = 0;
    for (let row = 0; row < height; row++) {
      const y = 1 - row / (height - 1);
      const flow = Math.sin(y * 1.55);
      const drift =
        1.45 * Math.sin(y * 3.7 + phase) + 0.5 * Math.sin(phase * 1.3 - y * 6);
      for (let col = 0; col < width; col++) {
        const x = (colors.length * (col + 0.5)) / width;
        const fold = Math.sin(x * 1.08 + y * 5.3 - phase * 1.2);
        const u =
          x +
          flow *
            (drift + 0.78 * fold + 0.34 * Math.cos(x * 1.9 - y * 4 + phase));
        // Blend only the neighbors of the nearest stripe boundary.
        const band = Math.floor(u + 0.5);
        const soft = 0.04 + Math.sqrt(flow) * (0.4 + 0.06 * fold);
        const f = clamp((u - band + soft) / (2 * soft));
        const mix = f * f * (3 - 2 * f);
        const left = colors[Math.max(0, Math.min(colors.length - 1, band - 1))];
        const right = colors[Math.max(0, Math.min(colors.length - 1, band))];
        const crest = Math.sin(x * 0.76 + 4.8 * y + phase * 0.87);
        const ridge = crest * crest * crest * crest;
        const shine =
          flow *
          (0.04 + 0.34 * ridge * ridge + 0.18 / (1 + 5 * (u - focus) ** 2));
        for (let c = 0; c < 3; c++) {
          const value = left[c] + (right[c] - left[c]) * mix;
          frame.data[i++] = value + (255 - value) * shine;
        }
        frame.data[i++] = 255;
      }
    }
    ctx.putImageData(frame, 0, 0);
  }
  function tick(now) {
    if (now - last >= 1000 / 30) {
      phase += Math.min(80, now - last) * 0.00062;
      last = now;
      paint();
    }
    request = requestAnimationFrame(tick);
  }
  function sync() {
    cancelAnimationFrame(request);
    if (
      visible &&
      !document.hidden &&
      !reduce.matches &&
      !document.body.classList.contains("paused")
    ) {
      last = performance.now();
      request = requestAnimationFrame(tick);
    }
  }
  paint();
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(canvas);
  reduce.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  motion.addEventListener("click", sync);
}
lightField($(".spectrum canvas"));
