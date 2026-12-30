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
const stripes = [...document.querySelectorAll(".keys > *")];
const still = () =>
  document.body.classList.contains("paused") ||
  matchMedia("(prefers-reduced-motion: reduce)").matches;
let ribbons;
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
  // A line you can type on, straight on the ribbon.
  cli: `<div class="line"><span aria-hidden="true">$</span><input aria-label="CLI" spellcheck="false" autocapitalize="off"></div>
        <div class="actions"><button id="go">${run}</button><button id="copyPrompt">${t("Copy", "Copiar")}</button></div>`,
  // An airmail letter goes out and a card comes back.
  http: `<div class="letter"><code><b>POST /shipping</b><br>Content-Type: application/json<br><br><span id="args"></span></code><button id="go">${t("Send", "Enviar")}</button></div>`,
  desktop: `<div class="window"><strong>Shipping</strong><label><span>${label} (${t("required", "obligatorio")})</span>${number}</label><button id="go">Shipping</button></div>`,
  web: `<div class="browser"><p>localhost/Shipping</p><form><label>${label}${number}</label><button id="go">Shipping</button></form></div>`,
  tui: `<fieldset><legend>┤ Shipping ├</legend><button id="edit"></button>${number}<button id="go">▸ Shipping</button></fieldset>`,
  phone: `<div class="handset"><strong>Parcel</strong><label>${label} · <span id="reading"></span> kg<input type="range" min="1" max="20"></label></div>`,
  // Two voices, taking turns.
  mcp: `<details><summary>tools/list</summary><code>${JSON.stringify(samples.schema)}</code></details><p class="said">shipping</p><div class="line"><code>tools/call shipping <span id="args"></span></code><button id="go">${t("Call", "Llamar")}</button></div>`,
};
for (const el of [$(".keys"), $(".weight"), $("#share")]) el.hidden = false;
copyButton($("#share"), () => location.href);
for (const key of keys) key.onclick = () => selectMode(key);
// The chosen stripe widens from its own label until it fills the page.
function flood(key, color) {
  const pool = $(".flood");
  const wave = pool.firstElementChild;
  for (const running of wave.getAnimations()) running.cancel();
  if (still()) return;
  const { left, right } = key.getBoundingClientRect();
  pool.style.background = getComputedStyle(pool).backgroundColor;
  wave.style.background = color;
  wave.animate(
    [
      { clipPath: `inset(0 ${innerWidth - right}px 100% ${left}px)` },
      {
        clipPath: `inset(0 ${innerWidth - right}px 40% ${left}px)`,
        offset: 0.35,
      },
      { clipPath: "inset(0)" },
    ],
    { duration: 620, easing: "cubic-bezier(.6,0,.2,1)" },
  ).onfinish = () => (pool.style.background = "");
}
// The parcel rides the belt into the interface, and another takes its place.
function deliver() {
  const parcel = $(".parcel");
  for (const running of parcel.getAnimations()) running.cancel();
  if (still()) return;
  const from = parcel.getBoundingClientRect();
  const stage = $(".stage").getBoundingClientRect();
  const way =
    (stage.top > from.top ? innerWidth : stage.left + from.width * 0.4) -
    from.left;
  const size = getComputedStyle(parcel).transform;
  const at = (x) => `translateX(${x}px) ${size === "none" ? "" : size}`;
  parcel.animate(
    [
      { transform: at(0) },
      { transform: at(way), offset: 0.55, easing: "step-end" },
      { transform: at(-from.right), offset: 0.56, easing: "ease-out" },
      { transform: at(0) },
    ],
    { duration: 1100, easing: "cubic-bezier(.5,0,.6,1)" },
  );
}
function send() {
  deliver();
  $(".bench .silk").stir?.();
  ribbons?.send(stripes.findIndex((key) => key.dataset.mode === mode));
}
function step(delta) {
  if (!samples.rows[weight + delta]) return;
  ran = true;
  update(weight + delta);
  send();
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
  $(".parcel").style.setProperty("--kg", weight);
  const url = new URL(location.href);
  url.searchParams.set("view", mode);
  url.searchParams.set("kg", weight);
  language.search = url.search;
  for (const link of document.querySelectorAll(".ask-change"))
    link.search = new URLSearchParams({ view: mode, kg: weight });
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
  send();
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
  ran = mode === "phone";
  for (const button of keys)
    button.setAttribute("aria-pressed", key === button);
  const color = getComputedStyle(key).getPropertyValue("--color");
  if (!initial) flood(key, color);
  document.documentElement.style.setProperty("--accent", color);
  document.documentElement.style.setProperty(
    "--deep",
    getComputedStyle(key).getPropertyValue("--dark"),
  );
  ribbons?.select(stripes.indexOf(key), initial);
  $("#name").replaceChildren(...key.cloneNode(true).childNodes);
  const [action, description] = modes[mode];
  $("#explain").textContent = description;
  $("#screen").className = mode;
  // Keep a single live region, including when it belongs inside the native form.
  $("#screen").append(out);
  $("#controls").innerHTML = views[mode];
  const shell = { desktop: ".window", phone: ".handset", web: ".browser" };
  if (shell[mode]) $(shell[mode]).append(out);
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
        : t("CLI output · ", "Resultado CLI · ")) + "Hug 3.0.0a3 · 1–20 kg";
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
  $(".bench .silk").pour?.();
}
selectMode(
  keys.find((key) => key.dataset.mode === params.get("view")) ||
    $('[data-mode="cli"]'),
  true,
);

const motion = $("#motion");
motion.hidden = false;
motion.onclick = () => {
  const paused = document.body.classList.toggle("paused");
  motion.setAttribute("aria-pressed", String(paused));
  motion.querySelector("span").textContent = paused
    ? t("Resume ribbons", "Reanudar cintas")
    : t("Pause ribbons", "Pausar cintas");
  motion
    .querySelector("path")
    .setAttribute("d", paused ? "M7 4l12 8-12 8Z" : "M8 5v14M16 5v14");
  ribbons?.sync();
};

// Everything above works without WebGL. The ribbons join once the cutout loads.
const koala = $(".koala");
koala
  .decode()
  .then(() => {
    ribbons = ribbonField($(".ribbons"), koala, stripes);
    if (!ribbons) return $(".home").classList.add("ready");
    $(".again").hidden = false;
    $(".again").onclick = ribbons.replay;
    ribbons.select(
      stripes.findIndex((key) => key.dataset.mode === mode),
      true,
    );
    $(".ribbons").classList.add("on");
    ribbons.sync();
  })
  .catch(() => $(".home").classList.add("ready"));

// The stripe you pick at the end of the page opens into that page's sky.
for (const path of document.querySelectorAll(".paths a"))
  path.addEventListener("click", () => {
    path.style.viewTransitionName = "chosen";
  });
addEventListener("pageshow", () => {
  for (const path of document.querySelectorAll(".paths a"))
    path.style.viewTransitionName = "";
});
