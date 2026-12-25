const $ = (id) => document.getElementById(id);
const paths = {
  down: "m6 9 6 6 6-6",
  right: "m9 6 6 6-6 6",
  undo: "M3 12h12a5 5 0 0 1 0 10h-3 M8 6l-6 6 6 6",
  redo: "M21 12H9a5 5 0 0 0 0 10h3 M16 6l6 6-6 6",
  diff: "M5 2h10l4 4v16H5z M9 10h6m-3-3v6m-3 4h6",
  close: "M6 6l12 12M6 18 18 6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  code: "m7 6-6 6 6 6m10-12 6 6-6 6M14 4l-4 16",
  keyboard:
    "M2 5h20v14H2z M6 9h.1m4 0h.1m4 0h.1m4 0h.1M6 12h.1m4 0h.1m4 0h.1m4 0h.1M9 15h6",
  pointer: "m4 3 16 8-7 2-3 7Z",
  play: "M6 4l13 8-13 8Z",
  desktop: "M2 4h20v13H2z M12 17v4m-5 0h10",
  tablet: "M4 2h16v20H4z M11 18h2",
  phone: "M6 2h12v20H6z M11 18h2",
  shield: "m12 2 8 3v6q0 7-8 11-8-4-8-11V5z M8 12l3 3 5-6",
  reset: "M3 4v6h6 M3 10a9 9 0 1 1 2 8",
  form: "M3 3h18v18H3z M3 9h18 M7 13h4M7 17h8",
  number: "M10 3 6 21M18 3l-4 18M3 9h18M2 15h18",
  checkbox: "M3 3h18v18H3z M7 12l4 4 6-8",
  text: "M4 7V4h16v3M12 4v16M8 20h8",
  select: "M3 5h18v14H3z M9 11l3 3 3-3",
  button: "M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2 M9 12h6",
  result: "M4 4h16v16H4z M8 9h8m-8 5h4",
  grip: "M9 5h.3m6 0h.3M9 12h.3m6 0h.3M9 19h.3m6 0h.3",
  up: "M12 20V4m-7 7 7-7 7 7",
  lower: "M12 4v16m-7-7 7 7 7-7",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7.5h.01",
};
function el(tag, cls = "", text = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function icon(name, size = 17) {
  const i = el("i");
  i.setAttribute("aria-hidden", "true");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[name] || paths.text);
  for (const [key, value] of Object.entries({
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": name === "grip" ? 3 : 1.8,
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
  }))
    svg.setAttribute(key, value);
  svg.append(path);
  i.append(svg);
  return i;
}
document
  .querySelectorAll("[data-icon]")
  .forEach((i) => i.replaceWith(icon(i.dataset.icon)));
function button(text, fn, cls = "", glyph = "") {
  const b = el("button", cls, text);
  if (glyph) b.prepend(icon(glyph));
  b.onclick = fn;
  return b;
}
function row(label, value) {
  const r = el("div", "row");
  r.append(
    el("span", "", label),
    value instanceof Node ? value : el("code", "", value),
  );
  return r;
}
const token = /^#[a-f0-9]{64}$/.test(location.hash)
  ? location.hash.slice(1)
  : sessionStorage.getItem("session");
if (token) sessionStorage.setItem("session", token);
history.replaceState(null, "", "/");
async function api(op, data = {}) {
  const response = await fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-GuiBuilder": token },
    body: JSON.stringify({ op, ...data }),
  });
  if (response.status === 403)
    throw Error(
      "Use the private link printed by hug design to open this session.",
    );
  const result = await response.json().catch(() => {
    throw Error(
      "Could not complete the request. Check the local server and draft size.",
    );
  });
  if (!response.ok) throw Error(result.error);
  return result;
}

const frame = $("preview");
let targets = [],
  target,
  model,
  draft,
  selection,
  undo = [],
  redo = [],
  group = null;
let trying = false,
  width = 0,
  zoom = 1,
  timer,
  epoch = 0,
  conflict = false,
  saving = false;
const field = (key) => model.fields.find((f) => f.name === key);
const order = () => draft.order ?? model.defaults.order.value;
const label = (k) =>
  draft.fields?.[k]?.label ?? model.defaults.fields[k].label.value;
const caption = () => draft.button ?? model.defaults.button.value;
const equal = (a, b) =>
  a === b ||
  (!!a &&
    !!b &&
    typeof a === "object" &&
    typeof b === "object" &&
    Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every((k) => Object.hasOwn(b, k) && equal(a[k], b[k])));
const dirty = () => model && !equal(model.overrides, draft);
const payload = () => ({ target, revision: model.revision, overrides: draft });
function notice(message = "", external = false) {
  if (conflict && !external) return;
  conflict = external;
  $("problem").textContent = message;
  $("compare").hidden = !conflict;
  $("notice").hidden = !message;
}
function controls() {
  $("undo").disabled = !undo.length;
  $("redo").disabled = !redo.length;
  $("review").disabled = !dirty() || saving;
  $("status").textContent = dirty()
    ? "Unsaved changes"
    : model
      ? "Up to date"
      : "";
  $("status").classList.toggle("dirty", Boolean(dirty()));
}
function remember() {
  return { draft, selection };
}
function edit(fn, key = null) {
  const next = structuredClone(draft);
  fn(next);
  if (next.fields && Object.keys(next.fields).length === 0) delete next.fields;
  if (equal(draft, next)) return;
  if (key === null || group !== key) {
    undo.push(remember());
    if (undo.length > 150) undo.shift();
  }
  group = key;
  redo = [];
  draft = next;
  redraw(key === null);
}
function travel(from, to) {
  if (!from.length) return;
  const focus = document.activeElement.id;
  to.push(remember());
  ({ draft, selection } = from.pop());
  group = null;
  redraw(true);
  if (focus.startsWith("prop-")) $(focus)?.focus();
  else if (!focus) selectedRow()?.focus();
}
function redraw(rebuild) {
  outline();
  controls();
  if (rebuild) inspector();
  else syncOrigins();
  const request = ++epoch;
  clearTimeout(timer);
  timer = setTimeout(
    async () => {
      try {
        const { html } = await api("preview", payload());
        if (request !== epoch) return;
        notice();
        display(html);
      } catch (e) {
        if (request === epoch) notice("Preview out of date. " + e.message);
      }
    },
    rebuild ? 0 : 90,
  );
}
function move(key, index) {
  const list = order().slice();
  if (index < 0 || index >= list.length || list.indexOf(key) < 0) return;
  list.splice(list.indexOf(key), 1);
  list.splice(index, 0, key);
  selection = key;
  edit((next) => {
    if (equal(list, model.defaults.order.value)) delete next.order;
    else next.order = list;
  });
  selectedRow()?.focus();
}
const selectedRow = () => $("tree").querySelector('[aria-current="true"]');
function choose(key, reveal = true) {
  selection = key;
  group = null;
  if ($("filter").value) {
    $("filter").value = "";
    outline();
  }
  for (const b of $("tree").children)
    b.setAttribute("aria-current", String(b.dataset.key === key));
  inspector();
  highlight(reveal);
  if (reveal) selectedRow()?.scrollIntoView({ block: "nearest" });
}
const glyph = (f) => f.control?.replace(/^nullable_/, "") || "text";
function outline() {
  if (!model) return;
  const tree = $("tree"),
    query = $("filter").value.trim().toLowerCase();
  tree.replaceChildren();
  let dragging;
  function add(key, text, kind) {
    if (query && !(text + " " + key + " " + kind).toLowerCase().includes(query))
      return;
    const b = button(
      "",
      () => choose(key),
      key === "@form" ? "" : "child",
      kind,
    );
    b.dataset.key = key;
    b.append(el("span", "tree-label", text));
    b.title = text;
    if (key === "@button")
      b.setAttribute("aria-label", text + " · Submit button");
    if (key === "@form") b.setAttribute("aria-label", text + " · Form");
    b.setAttribute("aria-current", String(selection === key));
    if (field(key)) {
      b.draggable = true;
      b.append(icon("grip", 14));
      b.ondragstart = (e) => {
        dragging = key;
        e.dataTransfer.setData("text/plain", key);
        e.dataTransfer.effectAllowed = "move";
      };
      b.ondragover = (e) => {
        if (dragging) {
          e.preventDefault();
          b.classList.add(
            order().indexOf(dragging) < order().indexOf(key)
              ? "dragging-after"
              : "dragging-over",
          );
        }
      };
      b.ondragleave = () =>
        b.classList.remove("dragging-over", "dragging-after");
      b.ondrop = (e) => {
        if (dragging) {
          e.preventDefault();
          b.classList.remove("dragging-over", "dragging-after");
          move(dragging, order().indexOf(key));
        }
      };
      b.ondragend = () => {
        dragging = null;
      };
    }
    b.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        choose(key);
        $("properties").querySelector("input,textarea,button:enabled")?.focus();
        return;
      }
      const delta = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
      if (!delta) return;
      e.preventDefault();
      if (e.altKey) move(key, order().indexOf(key) + delta);
      else {
        const other =
          delta < 0 ? b.previousElementSibling : b.nextElementSibling;
        if (other) {
          other.focus();
          choose(other.dataset.key);
        }
      }
    };
    tree.append(b);
  }
  add("@form", model.defaults.button.value, "form");
  add("@result", "Result", "result");
  for (const key of order()) add(key, label(key), glyph(field(key)));
  add("@button", caption(), "button");
  $("count").textContent = tree.childElementCount;
  if (!tree.childElementCount)
    tree.append(el("p", "note", "No matching layers."));
}
$("filter").oninput = outline;
$("undo").onclick = () => travel(undo, redo);
$("redo").onclick = () => travel(redo, undo);

function syncOrigins() {
  const f = field(selection),
    props = f ? draft.fields?.[selection] : draft;
  document.querySelectorAll("[data-prop]").forEach((b) => {
    const prop = b.dataset.prop;
    b.disabled = props?.[prop] === undefined;
    b.textContent = b.disabled ? "Inferred" : "Reset";
    if (!b.disabled) {
      const saved = f
        ? model.overrides.fields?.[selection]?.[prop]
        : model.overrides[prop];
      const origin = el(
        "span",
        "prop-source",
        saved === props[prop] ? "Saved" : "Edited",
      );
      b.prepend(origin, icon("reset", 13));
    }
  });
  $("reset").disabled = f
    ? !props
    : selection === "@form"
      ? !Object.keys(draft).length
      : selection !== "@button" || (!draft.button && draft.button !== "");
}
function property(block, prop, title, placeholder) {
  const key = selection;
  const isButton = prop === "button";
  const inferred = isButton
    ? model.defaults.button.value
    : model.defaults.fields[key][prop].value;
  const entry = el("div"),
    head = el("div", "prop-heading"),
    input = el(prop === "hint" ? "textarea" : "input");
  if (prop === "hint") input.rows = 2;
  const l = el("label", "", title);
  l.htmlFor = input.id = "prop-" + prop;
  input.value =
    (isButton ? draft.button : draft.fields?.[key]?.[prop]) ?? inferred ?? "";
  input.placeholder = placeholder;
  input.autocomplete = "off";
  const set = (next, value) => {
    const remove =
      value === inferred || value === null || (prop === "hint" && !value);
    if (isButton) {
      if (remove) delete next.button;
      else next.button = value;
    } else {
      next.fields ??= {};
      if (!Object.hasOwn(next.fields, key)) next.fields[key] = {};
      if (remove) delete next.fields[key][prop];
      else next.fields[key][prop] = value;
      if (!Object.keys(next.fields[key]).length) delete next.fields[key];
    }
  };
  const reset = button("", () => {
    edit((next) => set(next, null));
    $(input.id).focus();
  });
  reset.dataset.prop = prop;
  reset.title = "Restore " + title.toLowerCase() + " from Hug";
  reset.setAttribute("aria-label", reset.title);
  input.oninput = () =>
    edit((next) => set(next, input.value), key + "." + prop);
  input.onblur = () => {
    group = null;
  };
  head.append(l, reset);
  entry.append(head, input);
  block.append(entry);
}
function inspector() {
  const panel = $("properties"),
    f = field(selection),
    k = selection;
  const block = () => {
    const b = el("div", "block");
    panel.append(b);
    return b;
  };
  panel.replaceChildren();
  const info = block(),
    header = el("div", "selection"),
    summary = el("div");
  const kind = f ? glyph(f) : k.slice(1);
  const types = {
    number: "Number input",
    text: "Text input",
    select: "Select",
    checkbox: "Checkbox",
    button: "Submit button",
    form: "Form",
    result: "Result",
    email: "Email input",
    textarea: "Text area",
    repeatable_text: "Text list",
  };
  summary.append(
    el("h3", "", types[kind] || kind),
    el("code", "", f ? k : model.name),
  );
  header.append(icon(kind, 20), summary);
  info.append(header);
  if (f) {
    property(info, "label", "Label", "Field label");
    property(info, "hint", "Hint", "Add a helpful description");
    const layout = block(),
      position = order().indexOf(k);
    const actions = el("div", "row");
    const up = button(
      "Move up",
      () => move(k, position - 1),
      "secondary",
      "up",
    );
    const down = button(
      "Move down",
      () => move(k, position + 1),
      "secondary",
      "lower",
    );
    up.disabled = position === 0;
    down.disabled = position === order().length - 1;
    actions.append(up, down);
    layout.append(
      row(
        "Field order",
        el("span", "tag", position + 1 + " of " + order().length),
      ),
      actions,
    );
    if (draft.order)
      layout.append(
        button(
          "Restore signature order",
          () => edit((next) => delete next.order),
          "",
          "reset",
        ),
      );
    const binding = block();
    binding.append(
      el("h3", "", "Python binding"),
      row("Parameter", k),
      row("Type", f.type ?? "Inferred"),
      row("Required", f.required ? "Yes" : "No"),
    );
    if (f.default !== null) binding.append(row("Default", f.default));
    const reason = el("div", "origin");
    reason.append(
      icon("info", 15),
      el("span", "", "Hug chose this control from " + f.reason + "."),
    );
    binding.append(reason);
  } else if (k === "@button") {
    property(info, "button", "Button caption", "Submit");
    info.append(
      el(
        "p",
        "note",
        "The caption changes only the visible text. In the running app, submitting calls " +
          model.name +
          " after validation.",
      ),
    );
  } else if (k === "@form") {
    info.append(
      el(
        "p",
        "note",
        "Title and description come from the Python function and its docstring.",
      ),
      row("Fields", String(order().length)),
      row("Order", draft.order ? "Custom" : "Signature"),
      button(
        "Edit submit button",
        () => choose("@button"),
        "secondary",
        "button",
      ),
    );
  } else {
    const input = el("textarea");
    input.id = "sample";
    input.rows = 4;
    input.placeholder = "Example result";
    const l = el("label", "", "Sample output");
    l.htmlFor = "sample";
    input.value = sample;
    input.oninput = () => {
      sample = input.value;
      showSample();
    };
    info.append(
      l,
      input,
      el(
        "p",
        "note",
        "This sample stays in this tab. No application code runs. Hug formats actual results at runtime.",
      ),
    );
  }
  const note = block();
  note.append(
    el("h3", "", "Source"),
    row("Defined in", targets[target].file + ":" + model.line),
    row("Presentation", model.settings),
  );
  for (const warning of model.warnings)
    note.append(el("p", "warning", warning));
  $("reset").onclick = () => {
    edit((next) => {
      if (f && next.fields) delete next.fields[k];
      if (k === "@button") delete next.button;
      if (k === "@form") for (const p of Object.keys(next)) delete next[p];
    });
    selectedRow()?.focus();
  };
  syncOrigins();
}

let sample = "",
  html = "",
  preserved = new Map();
function showSample() {
  const result = frame.contentDocument?.getElementById("hug-result");
  if (result) result.textContent = sample || "Example result";
}
function sizeCanvas() {
  const stage = $("stage"),
    outer = $("framebox");
  if ($("zoom").value === "fit") {
    zoom = Math.min(
      1,
      Math.max(0.7, stage.clientHeight / 810),
      width ? stage.clientWidth / width : 1,
    );
  }
  const w = width || Math.max(240, Math.floor(stage.clientWidth / zoom));
  const h = Math.max(300, Math.floor(stage.clientHeight / zoom));
  Object.assign(frame.style, {
    width: w + "px",
    height: h + "px",
    transform: "scale(" + zoom + ")",
  });
  outer.style.width = Math.round(w * zoom) + "px";
  outer.style.height = Math.round(h * zoom) + "px";
  $("size").textContent =
    w + " × " + h + "  ·  " + Math.round(zoom * 100) + "%";
}
new ResizeObserver(sizeCanvas).observe($("stage"));
$("sizes").onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  width = Number(b.dataset.width);
  for (const other of $("sizes").children)
    other.setAttribute("aria-pressed", String(b === other));
  sizeCanvas();
};
$("zoom").onchange = (e) => {
  if (e.target.value !== "fit") zoom = Number(e.target.value);
  sizeCanvas();
};
function highlight(reveal) {
  const d = frame.contentDocument;
  if (!d?.body) return;
  d.querySelectorAll("[data-selected]").forEach((node) =>
    node.removeAttribute("data-selected"),
  );
  frame.tabIndex = trying ? 0 : -1;
  d.body.classList.toggle("editing", !trying);
  for (const input of d.querySelectorAll("input,textarea,select"))
    input.tabIndex = trying ? 0 : -1;
  if (trying) return;
  const node = Array.from(d.querySelectorAll("[data-key]")).find(
    (n) => n.dataset.key === selection,
  );
  if (node) {
    node.dataset.selected = "";
    if (reveal) {
      const bounds = node.getBoundingClientRect();
      if (bounds.top < 8 || bounds.bottom > d.documentElement.clientHeight - 8)
        d.defaultView.scrollBy(
          0,
          bounds.top - (d.documentElement.clientHeight - bounds.height) / 2,
        );
    }
  }
}
function display(nextHtml) {
  if (html === nextHtml) {
    highlight(false);
    return;
  }
  html = nextHtml;
  const scroll = frame.contentWindow?.scrollY || 0;
  frame.onload = () => {
    const d = frame.contentDocument;
    const fields = d.querySelector(".preview-fields");
    if (!fields || !model) return;
    const css = d.createElement("style");
    css.textContent = `
      .editing [data-key] { cursor:pointer; border-radius:10px; }
      .editing [data-key] * { pointer-events:none }
      .editing [data-key]:hover { outline:1px dashed #3578ba; outline-offset:5px }
      .editing [data-key][data-selected] { outline:2px solid #146fc2; outline-offset:6px; box-shadow:0 0 0 6px #e2effd }
      .editing .preview-fields>button { pointer-events:auto }
      @media(forced-colors:active){ .editing [data-key][data-selected] { outline:3px solid Highlight } }
    `;
    d.head.append(css);
    d.querySelector("header").dataset.key = "@form";
    d.querySelector(".result").dataset.key = "@result";
    for (const node of fields.children) {
      const input = node.querySelector("[name]");
      if (input) node.dataset.key = input.name;
      else if (node.tagName === "BUTTON") node.dataset.key = "@button";
    }
    for (const input of fields.querySelectorAll("[name]")) {
      const attr = input.type === "checkbox" ? "checked" : "value";
      if (preserved.has(input.id)) input[attr] = preserved.get(input.id);
      input.oninput = () => preserved.set(input.id, input[attr]);
    }
    d.addEventListener(
      "pointerdown",
      (e) => {
        const picked = e.target.closest("[data-key]");
        if (!picked || trying) return;
        e.preventDefault();
        choose(picked.dataset.key, false);
        if (matchMedia("(max-width:850px)").matches)
          $("inspector").scrollIntoView({ block: "start" });
      },
      true,
    );
    d.addEventListener("keydown", (e) => {
      if (e.key === "Escape") mode(false);
      else if (!trying) shortcuts(e);
    });
    showSample();
    highlight(false);
    frame.contentWindow.scrollTo(0, scroll);
  };
  frame.srcdoc = html;
}
function mode(value) {
  trying = value;
  $("try").setAttribute("aria-pressed", String(value));
  $("design").setAttribute("aria-pressed", String(!value));
  highlight(false);
  if (value)
    frame.contentDocument?.querySelector("input,textarea,select")?.focus();
  else $("design").focus();
}
$("design").onclick = () => mode(false);
$("try").onclick = () => mode(true);

const modal = $("modal"),
  body = $("body"),
  buttons = $("buttons");
function dialog(title, ...content) {
  $("title").textContent = title;
  body.replaceChildren(...content);
  buttons.replaceChildren();
  if (!modal.open) modal.showModal();
}
const close = () => modal.close();
$("close").onclick = close;
function failure(message) {
  body.querySelector(".warning")?.remove();
  const p = el("p", "warning", message);
  p.setAttribute("role", "alert");
  body.prepend(p);
}
function source() {
  if (!model) return;
  const file = targets[target].file;
  const localTarget =
    /^[a-zA-Z0-9_./-]+$/.test(file) && !file.startsWith("-")
      ? file + ":" + model.name
      : "FILE.py:" + model.name;
  dialog(
    "Source details",
    row("Location", file + ":" + model.line),
    row("Function", model.name),
    el(
      "p",
      "",
      "Hug reads public annotations and displays synthetic values. Database reads, permissions and side effects depend on your Python code.",
    ),
    el("h3", "", "Inspect without importing"),
    el("pre", "", "hug inspect " + localTarget + " --presentation"),
    el("h3", "", "Run separately in a trusted terminal"),
    el(
      "p",
      "note",
      "This command imports the module. Submitting the live form calls the function.",
    ),
    el("pre", "", "hug ui " + localTarget),
  );
}
$("source").onclick = source;
function keys() {
  dialog(
    "Keyboard shortcuts",
    ...[
      ["Choose adjacent layer", "↑ / ↓"],
      ["Move focused field", "Alt + ↑ / ↓"],
      ["Undo", "Ctrl + Z"],
      ["Redo", "Ctrl + Shift + Z"],
      ["Review changes", "Ctrl + S"],
      ["Leave preview or close dialog", "Esc"],
    ].map(([name, key]) => row(name, el("kbd", "", key))),
    el("p", "note", "Use Command instead of Ctrl on macOS."),
  );
}
$("keys").onclick = keys;
function shortcuts(e) {
  if (modal.open || e.isComposing || e.altKey || !(e.ctrlKey || e.metaKey))
    return;
  const key = e.key.toLowerCase();
  if (key === "s") {
    e.preventDefault();
    $("review").click();
  }
  if (key === "z" || key === "y") {
    if (trying && e.target.ownerDocument === frame.contentDocument) return;
    if (["sample", "filter"].includes(e.target.id)) return;
    e.preventDefault();
    $(key === "y" || e.shiftKey ? "redo" : "undo").click();
  }
}
document.addEventListener("keydown", shortcuts);
function showDiff(diff) {
  const pre = el("pre");
  pre.tabIndex = 0;
  for (const line of diff.trimEnd().split("\n"))
    pre.append(
      el(
        "span",
        line.startsWith("+") ? "plus" : line.startsWith("-") ? "minus" : "",
        line,
      ),
    );
  return pre;
}
async function review() {
  if (conflict) return compare();
  if (!dirty() || saving) return;
  group = null;
  const data = payload();
  dialog("Review changes", el("p", "", "Checking with Hug…"));
  try {
    const { diff, digest } = await api("review", data);
    if (!modal.open || data.overrides !== draft) return;
    body.replaceChildren(
      el("h3", "", model.settings),
      showDiff(diff),
      el(
        "p",
        "note",
        "Only presentation changes. Your Python file stays untouched.",
      ),
    );
    const save = button(
      "Save changes",
      async () => {
        saving = true;
        save.disabled = true;
        $("close").disabled = true;
        cancel.disabled = true;
        try {
          const saved = await api("save", { ...data, digest });
          apply(saved, true);
          close();
          $("status").textContent = "Saved";
          selectedRow()?.focus();
        } catch (e) {
          failure(e.message + " Check the file on disk before retrying.");
        } finally {
          saving = false;
          $("close").disabled = false;
          cancel.disabled = false;
          $("review").disabled = !dirty();
        }
      },
      "primary",
    );
    const cancel = button("Back to design", close, "secondary");
    save.disabled = !diff;
    buttons.append(cancel, save);
    cancel.focus();
  } catch (e) {
    body.replaceChildren();
    failure(e.message);
    buttons.append(button("Back to design", close, "secondary"));
  }
}
modal.oncancel = (e) => {
  if (saving) e.preventDefault();
};
$("review").onclick = review;
function apply(next, keepHistory = false) {
  clearTimeout(timer);
  epoch++;
  model = next;
  draft = structuredClone(model.overrides);
  if (!keepHistory) {
    undo = [];
    redo = [];
  }
  if (!field(selection) && !selection?.startsWith("@"))
    selection = model.fields[0]?.name ?? "@button";
  $("source").disabled = false;
  $("file").textContent = targets[target].file;
  $("function").textContent = model.name;
  document.title = model.name + " · GuiBuilder";
  $("empty").hidden = true;
  $("framebox").hidden = false;
  $("filter").value = "";
  conflict = false;
  notice();
  outline();
  inspector();
  controls();
  sizeCanvas();
  display(model.html);
}
function empty(title, text) {
  $("framebox").hidden = true;
  $("empty").hidden = false;
  $("empty").replaceChildren(el("h1", "", title), el("p", "", text));
}
async function open(id) {
  const request = ++epoch;
  try {
    const next = await api("open", { target: id });
    if (request !== epoch) return;
    target = id;
    sample = "";
    preserved.clear();
    html = "";
    selection = null;
    close();
    apply(next);
  } catch (e) {
    if (request !== epoch) return;
    if (modal.open) failure(e.message);
    else {
      empty("Can’t preview this form", e.message);
      $("empty").append(button("Try again", () => open(id), "secondary"));
    }
  }
}
function project() {
  const input = el("input"),
    list = el("div");
  input.placeholder = "Search files and functions";
  input.setAttribute("aria-label", input.placeholder);
  input.type = "search";
  dialog("Choose a function", input, list);
  const render = () => {
    list.replaceChildren();
    let shown = 0;
    targets.forEach(({ name, file, line }, i) => {
      if (
        !(name + " " + file).toLowerCase().includes(input.value.toLowerCase())
      )
        return;
      if (shown++ >= 100) return;
      const b = button(
        name,
        () => {
          if (i === target) return close();
          if (dirty()) {
            dialog(
              "Unsaved changes",
              el(
                "p",
                "",
                "Discard your edits to " +
                  model.name +
                  " before opening " +
                  name +
                  "?",
              ),
            );
            buttons.append(
              button("Keep editing", close, "secondary"),
              button("Discard and open", () => open(i), "primary"),
            );
          } else open(i);
        },
        "target",
        "form",
      );
      b.append(el("code", "", file + ":" + line), icon("right"));
      list.append(b);
    });
    if (!shown) list.append(el("p", "note", "No matching public functions."));
    if (shown > 100)
      list.append(
        el("p", "note", "Showing the first 100 matches. Narrow your search."),
      );
  };
  input.oninput = render;
  render();
  input.focus();
}
$("project").onclick = project;
window.onbeforeunload = (e) => {
  if (dirty()) {
    e.preventDefault();
    e.returnValue = true;
  }
};

// Apply only changes relative to our old baseline. Unrelated disk edits win.
function merge(base, local, disk, path = "", collisions = []) {
  if (equal(base, local) || equal(local, disk)) return disk;
  if (equal(base, disk)) return local;
  if (
    [base, local, disk].every(
      (v) =>
        v === undefined || (v && typeof v === "object" && !Array.isArray(v)),
    )
  ) {
    const obj = {};
    for (const key of new Set(
      [base, local, disk].flatMap((v) => Object.keys(v ?? {})),
    )) {
      const value = merge(
        base?.[key],
        local?.[key],
        disk?.[key],
        path ? path + "." + key : key,
        collisions,
      );
      if (value !== undefined) obj[key] = value;
    }
    return Object.keys(obj).length ? obj : undefined;
  }
  collisions.push(path);
  return local;
}
async function compare() {
  dialog("Compare with disk", el("p", "", "Reading current files…"));
  try {
    const current = await api("open", { target });
    if (!modal.open) return;
    const conflicts = [];
    const merged =
      merge(model.overrides, draft, current.overrides, "", conflicts) ?? {};
    body.replaceChildren(
      el(
        "p",
        "",
        "Your draft is still here. Review both versions before continuing.",
      ),
      el("h3", "", "Current settings on disk"),
      el("pre", "", JSON.stringify(current.overrides, null, 2)),
      el("h3", "", "Your draft"),
      el("pre", "", JSON.stringify(draft, null, 2)),
    );
    if (conflicts.length)
      body.append(
        el(
          "p",
          "warning",
          "Both versions changed " +
            conflicts.join(", ") +
            ". Reapplying uses your values on these properties.",
        ),
      );
    buttons.append(
      button("Keep editing", close),
      button(
        "Discard draft",
        () => {
          apply(current);
          close();
        },
        "secondary",
      ),
      button(
        "Reapply and review",
        async () => {
          try {
            await api("preview", {
              target,
              revision: current.revision,
              overrides: merged,
            });
            apply(current);
            edit((next) => {
              for (const k in next) delete next[k];
              Object.assign(next, merged);
            });
            close();
            review();
          } catch (e) {
            failure(e.message);
          }
        },
        "primary",
      ),
    );
  } catch (e) {
    body.replaceChildren();
    failure(e.message + " Fix the source or settings, then compare again.");
    body.append(el("pre", "", JSON.stringify(draft, null, 2)));
  }
}
$("compare").onclick = compare;
async function watch() {
  if (!model || document.hidden || modal.open || saving) return;
  const original = model;
  try {
    const state = await api("status", { target });
    if (model !== original || modal.open || saving) return;
    if (state.revision === original.revision) {
      if (conflict) {
        conflict = false;
        notice();
        redraw(false);
      }
      return;
    }
    if (!dirty()) {
      const fresh = await api("open", { target });
      if (model === original && !dirty() && !modal.open && !saving) {
        preserved.clear();
        sample = "";
        apply(fresh);
        $("status").textContent = "Reloaded from disk";
        return;
      }
    }
    if (original === model)
      notice(
        "Files changed outside GuiBuilder. Your draft is preserved.",
        true,
      );
  } catch (e) {
    if (original === model) notice("Preview out of date. " + e.message, true);
  }
}
setInterval(watch, 1600);
window.addEventListener("focus", watch);
try {
  const data = await api("project");
  if (data.version !== 1)
    throw Error("Reopen GuiBuilder with a matching version of Hug.");
  targets = data.targets;
  if (targets.length === 1) await open(0);
  else if (targets.length) {
    empty("Choose a function", "Select a public function to inspect its form.");
    $("empty").append(button("Browse project", project, "primary"));
    project();
  } else
    empty(
      "Start with a Python function",
      "Add a public function to a .py file in this folder, then restart hug design.",
    );
} catch (e) {
  empty("Couldn’t open the project", e.message);
}
