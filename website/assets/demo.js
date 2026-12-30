const $ = selector => document.querySelector(selector);
const modes = {
  cli: ["run", t("Edit the command and press Enter to run it.", "Edita el comando y pulsa Intro para ejecutarlo.")],
  http: ["serve", t("Send JSON to a local endpoint and read its response.", "Envía JSON a un servidor local y lee la respuesta.")],
  desktop: ["ui", t("Open a native form with the matching Flutter wheel.", "Abre un formulario nativo con el paquete Flutter.")],
  web: ["web", t("Use a browser form with the matching Flutter wheel.", "Usa un formulario web con el paquete Flutter.")],
  tui: ["tui", t("Use ↑ and ↓ to edit, then Enter to submit in the terminal.", "Cambia el peso con ↑ y ↓ y pulsa Intro en la terminal.")],
  mcp: ["mcp", t("A local agent finds the tool and calls it over stdio.", "Un agente local descubre la herramienta y la usa por stdio.")]
};
const keys = [...document.querySelectorAll("[data-mode]")];
const screenBox = $("#screen");
const kg = $("#kg");
const params = new URLSearchParams(location.search);
let mode = keys.find(k => k.dataset.mode === params.get("view"))?.dataset.mode || "cli";
let weight = Number(params.get("kg"));
if (!samples.rows[weight]) weight = 4;
for (const el of document.querySelectorAll("#demo [hidden]")) el.hidden = false;
copyButton($("#share"), () => location.href);
for (const key of keys) key.onclick = () => {
  mode = key.dataset.mode;
  render();
};
$("#minus").onclick = () => change(weight - 1);
$("#plus").onclick = () => change(weight + 1);
kg.oninput = () => { if (kg.value && kg.validity.valid) change(kg.valueAsNumber); };
kg.onchange = () => { if (!kg.value || !kg.validity.valid) kg.reportValidity(); };
kg.required = true;
function change(value) {
  if (!samples.rows[value]) return;
  weight = value;
  render();
}
function render() {
  const url = new URL(location.href);
  url.searchParams.set("view", mode);
  url.searchParams.set("kg", weight);
  history.replaceState(null, "", url);
  kg.value = weight;
  $("#minus").disabled = weight === 1;
  $("#plus").disabled = weight === 20;
  for (const key of keys) {
    const active = key.dataset.mode === mode;
    key.setAttribute("aria-pressed", active);
    if (active) {
      document.documentElement.style.setProperty("--accent", getComputedStyle(key).getPropertyValue("--color"));
      $("#name").replaceChildren(...key.cloneNode(true).childNodes);
    }
  }
  const [action, description] = modes[mode];
  $("#explain").textContent = description;
  const command = "hug " + action + " app.py";
  const cli = command + " shipping " + weight;
  const args = JSON.stringify({weight});
  const label = t("Weight", "Peso");
  const field = '<input aria-label="'+label+'" type="number" min="1" max="20" required value="'+weight+'">';
  const run = t("Run", "Ejecutar");
  const [value, http, mcp] = samples.rows[weight];
  const previews = {
    cli: `<div class="terminal"><div class="line"><input aria-label="CLI" spellcheck="false" value="${cli}"><button>${run}</button></div></div>`,
    http: `<div class="line"><code>POST /shipping</code><button>${t("Send","Enviar")}</button></div><code>Content-Type: application/json<br>${args}</code>`,
    desktop: `<div class="window"><strong>Shipping</strong> <span aria-hidden="true">−　□　×</span><label>${label}${field}</label><button>Shipping</button></div>`,
    web: `<div class="browser"><small>◎　localhost　/　Shipping</small><form><label>${label}${field}</label><button>Shipping →</button></form></div>`,
    tui: `<fieldset><legend>┤ Shipping ├</legend><div class="line">❯ ${label} ${field}<button>↵ ${run}</button></div></fieldset>`,
    mcp: `<details><summary>tools/list → shipping</summary><code>${JSON.stringify(samples.schema)}</code></details><div class="line"><code>tools/call · shipping ${args}</code><button>${t("Call","Llamar")}</button></div>`
  };
  screenBox.className = mode;
  screenBox.innerHTML = previews[mode] + '<output aria-live="polite"></output><pre><code></code></pre>';
  const recorded = ["cli","mcp","http"].includes(mode);
  $("#badge").textContent = recorded ? t("Recording","Grabación") : t("Simulation","Simulación");
  $("#kind").textContent = (recorded ? "" : t("CLI output · ","Resultado CLI · ")) + "Hug 3.0.0a2 · 1–20 kg";
  const out = $("#screen output");
  const result = mode === "mcp" ? mcp : mode === "http" ? "200 OK　"+http : value;
  out.textContent = result;
  $("#screen pre code").textContent = mode === "cli" ? cli : command;
  copies(screenBox);
  const input = $("#screen input");
  function submit(event) {
    event.preventDefault();
    if (input) {
      if (mode === "cli") {
        const match = /^hug run app\.py shipping (\d+)$/.exec(input.value.trim());
        if (!match || !samples.rows[Number(match[1])]) {
          out.textContent = "hug run app.py shipping [1–20]";
          return;
        }
        change(Number(match[1]));
      } else {
        if (!input.reportValidity()) return;
        change(input.valueAsNumber);
      }
      $("#screen input").focus();
    }
    $("#screen output").textContent = "✓ " + resultForCurrentWeight();
  }
  function resultForCurrentWeight() {
    return input ? samples.rows[weight][0] : result;
  }
  $("#screen button").onclick = submit;
  if (input) input.onkeydown = event => { if (event.key === "Enter") submit(event); };
}
render();
