// Temporary illustrations in hug's inert document. No app inputs, storage,
// navigation, network requests, validation functions or simulated actions.
import { el, button } from "./controls.js";

const captions = {
  loading: ["Loading", "Waiting for a response…"],
  invalid: ["Invalid input", "Check this field and try again."],
  denied: ["Access denied", "You don’t have access to this content."],
  busy: [
    "Temporarily unavailable",
    "The application is busy. Wait a moment, then submit again.",
  ],
  failed: [
    "Request failed",
    "The result is unknown. Check what happened before submitting again.",
  ],
  empty: ["Empty", "No results to display."],
  long: [
    "Long content",
    "A short description can become several lines on a phone. ".repeat(9) +
      "ExampleReference" +
      "1234567890".repeat(10),
  ],
  rows: ["Sample rows", ""],
};
const total = 1000;
function select(panel, title, choices) {
  const label = el("label", "prop-heading", title);
  const control = el("select");
  for (const [value, text] of choices) control.add(new Option(text, value));
  label.append(control);
  panel.append(label);
  return control;
}
function drawExample(d, target, scenario, page, offset, selection) {
  const table = target.querySelector(".columns");
  const details = target.querySelector(".detail");
  const result = target.querySelector(".result");
  const inputs = target.querySelectorAll(".preview-fields [name]");
  const hidden = [];
  function hide(node) {
    if (node && !node.hidden) {
      node.hidden = true;
      hidden.push(node);
    }
  }
  const block = d.createElement("section");
  block.dataset.example = scenario;
  block.className = page ? "example-state" : "example-state result";
  const title = d.createElement("h2");
  title.textContent = "Example · " + captions[scenario][0];
  block.append(title);
  const message = d.createElement("p");
  message.textContent = captions[scenario][1];
  block.append(message);
  let invalid;
  if (["denied", "failed", "invalid", "busy"].includes(scenario))
    message.className = "issue";
  if (scenario === "busy" && target.querySelector('input[type="file"]'))
    message.textContent += " Select your file again.";
  if (scenario === "rows") {
    const labels = [...table.querySelectorAll("li")].map(
      (item) => item.textContent,
    );
    const generated = d.createElement("table");
    const headings = generated.createTHead().insertRow();
    for (const label of labels) {
      const heading = d.createElement("th");
      heading.scope = "col";
      heading.textContent = label;
      headings.append(heading);
    }
    const body = generated.createTBody();
    for (let n = 1; n <= Math.min(5, total - offset); n++) {
      const row = body.insertRow();
      labels.forEach((_, index) => {
        row.insertCell().textContent =
          index === 0
            ? "Example " + (offset + n)
            : "Value " + (offset + n) + "." + index;
      });
    }
    const region = d.createElement("div");
    region.className = "example-scroll";
    region.tabIndex = 0;
    region.setAttribute("role", "region");
    region.setAttribute("aria-label", "Scrollable example table");
    region.append(generated);
    block.append(region);
    message.textContent =
      "Rows " +
      (offset + 1) +
      "–" +
      Math.min(offset + 5, total) +
      " of 1,000 synthetic rows";
  }
  hide(table);
  hide(details);
  hide(result);
  if (page) target.append(block);
  else if (result) result.after(block);
  else target.append(block);
  if (scenario === "invalid") {
    const selectedFile = [
      ...target.querySelectorAll('input[type="file"]'),
    ].find((file) => file.closest("[data-key]")?.dataset.key === selection);
    invalid =
      selectedFile ??
      [...inputs].find((input) => input.name === selection) ??
      inputs[0];
    if (invalid) {
      const text = invalid.labels?.[0]?.textContent.trim();
      if (text) message.textContent = "Check " + text + " and try again.";
      invalid.setAttribute("aria-invalid", "true");
    }
  }
  return {
    block,
    clean() {
      if (invalid) invalid.removeAttribute("aria-invalid");
      block.remove();
      for (const node of hidden) node.hidden = false;
    },
  };
}

const expectations = {
  input: "Inputs only",
  returns: "Expected return",
  raises: "Expected exception",
};

function scalar(value) {
  return (
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean" ||
    Number.isFinite(value)
  );
}

function expectedText({ kind, value }) {
  if (kind === "input") return "No expectation supplied.";
  if (kind === "raises") return value;
  return JSON.stringify(value);
}

// Stage the entire replacement before touching the document. Use actual
// control names and select values, never selectors built from source text.
export function fillExample(doc, entry, { inputs, expectation }) {
  const invalid = () => {
    throw Error(
      "This example no longer matches the preview. Check the source and reopen the function.",
    );
  };
  if (
    !inputs ||
    Array.isArray(inputs) ||
    typeof inputs !== "object" ||
    expectation?.kind !== entry.expectation ||
    !Object.hasOwn(expectations, expectation.kind) ||
    (expectation.kind === "returns" && !scalar(expectation.value)) ||
    (expectation.kind === "raises" && typeof expectation.value !== "string")
  )
    invalid();
  const nodes = [...doc.querySelectorAll(".preview-fields [name]")];
  const fields = new Map(nodes.map((node) => [node.name, node]));
  if (
    fields.size !== nodes.length ||
    doc.querySelector('.preview-fields input[type="file"]')
  )
    invalid();
  for (const [key, value] of Object.entries(inputs)) {
    if (
      key.split(".").some((part) => !part || part.startsWith("_")) ||
      !fields.has(key) ||
      !scalar(value) ||
      (value === null && !fields.has("_hug_null." + key))
    )
      invalid();
  }
  const omitted = [];
  const updates = [];
  for (const [key, node] of fields) {
    if (key.startsWith("_hug_null.")) {
      const name = key.slice("_hug_null.".length);
      updates.push([
        node,
        "checked",
        Object.hasOwn(inputs, name) && inputs[name] === null,
      ]);
      continue;
    }
    const present = Object.hasOwn(inputs, key);
    if (!present) omitted.push(key);
    const value = present ? inputs[key] : undefined;
    const blank = !present || value === null;
    if (node.type === "checkbox") {
      if (!blank && typeof value !== "boolean") invalid();
      updates.push([node, "checked", value === true]);
    } else if (node.tagName === "SELECT") {
      const index = blank
        ? -1
        : [...node.options].findIndex(
            (option) => !option.disabled && option.value === String(value),
          );
      if (!blank && index < 0) invalid();
      updates.push([node, "selectedIndex", index]);
    } else {
      const text = blank ? "" : String(value);
      const probe = node.cloneNode();
      probe.value = text;
      if (probe.value !== text) invalid();
      updates.push([node, "value", text]);
    }
  }
  for (const [node, property, value] of updates) node[property] = value;
  return { entry, text: expectedText(expectation), omitted };
}

function showExpectation(doc, { entry, text, omitted }) {
  const result = doc.querySelector(".result");
  if (!result) return;
  const block = doc.createElement("section");
  block.className = "example-state result";
  block.dataset.expectation = entry.expectation;
  block.setAttribute("role", "status");
  function add(tag, value) {
    const node = doc.createElement(tag);
    node.textContent = value;
    block.append(node);
  }
  add("h2", expectations[entry.expectation] + " · " + entry.name);
  add("pre", text);
  if (omitted.length) add("p", "Omitted inputs · " + omitted.join(", "));
  add("p", "Source example only. No Python ran.");
  result.hidden = true;
  result.after(block);
  return {
    block,
    clean() {
      block.remove();
      result.hidden = false;
    },
  };
}

function sourcePicker(panel, source, applied) {
  const { examples, issues } = source;
  if (!examples.length && !issues.length) return;
  const box = el("div", "block preview-options");
  box.append(el("h3", "", "Source examples"));
  panel.append(box);
  if (issues.length) {
    box.append(el("p", "note", "Unavailable examples"));
    for (const issue of issues) box.append(el("p", "warning", issue));
  }
  if (!examples.length) return;
  const picker = select(
    box,
    "Source example",
    examples.map((entry) => [entry.id, entry.name]),
  );
  if (source.loaded()) picker.value = source.loaded().entry.id;
  const origin = el("p", "note");
  const status = el("p", "note");
  status.setAttribute("role", "status");
  const item = () => examples[picker.selectedIndex];
  let attempt = 0;
  const load = button(
    "Load example",
    async () => {
      if (load.getAttribute("aria-disabled") === "true") return;
      const current = ++attempt;
      const active = () => box.isConnected && current === attempt;
      load.setAttribute("aria-disabled", "true");
      status.textContent = "Checking example…";
      try {
        const loaded = await source.load(item(), active);
        if (!active()) return;
        if (loaded) applied(true);
        else update();
      } catch (e) {
        if (active()) status.textContent = e.message;
      } finally {
        if (active()) load.removeAttribute("aria-disabled");
      }
    },
    "secondary",
  );
  const clear = button(
    "Clear example",
    () => {
      ++attempt;
      load.removeAttribute("aria-disabled");
      source.clear();
      applied(false);
      load.focus();
    },
    "secondary",
  );
  function update() {
    const loaded = source.loaded();
    clear.hidden = !loaded;
    status.textContent = loaded
      ? "Loaded “" + loaded.entry.name + "”. No code ran."
      : "Load inputs without running Python.";
  }
  function describe() {
    const entry = item();
    origin.textContent =
      entry.source +
      (entry.line ? " · line " + entry.line : "") +
      " · " +
      expectations[entry.expectation];
    update();
  }
  picker.onchange = () => {
    ++attempt;
    load.removeAttribute("aria-disabled");
    if (source.loaded()) {
      source.clear();
      applied(false);
    }
    describe();
  };
  box.append(origin, load, clear, status);
  describe();
  return update;
}

let shown;
export function clearExample() {
  shown?.clean();
  shown = null;
}
export function illustrate(panel, frame, tree, selection, source) {
  clearExample();
  const controls = el("div", "block preview-options");
  controls.append(
    el("h3", "", "Preview states"),
    el(
      "p",
      "note",
      "These examples illustrate layout only. Nothing runs or saves. Check real behavior with Run locally.",
    ),
  );
  const updatePicker =
    source &&
    sourcePicker(panel, source, (reveal) => {
      state.value = "";
      paint(reveal);
    });
  panel.append(controls);
  const choices = tree
    ? [...tree.values()].filter((v) =>
        ["form", "table", "table_section", "form_section"].includes(
          v.node.kind,
        ),
      )
    : [];
  if (tree && !choices.length) {
    controls.append(
      el(
        "p",
        "note",
        "Use the width controls to check this page. Add a form or table for more examples.",
      ),
    );
    return;
  }
  let component;
  if (tree) {
    component = select(
      controls,
      "Example for",
      choices.map((item) => [item.key, item.title + " · " + item.key]),
    );
    if (choices.some((item) => item.key === selection))
      component.value = selection;
  }
  const state = select(controls, "Preview state", []);
  const pager = el("div", "sample-pages");
  const previous = button(
    "Previous",
    () => {
      offset = Math.max(0, offset - 5);
      paint(true);
    },
    "secondary",
  );
  const more = button(
    "Next",
    () => {
      offset = Math.min(total - 5, offset + 5);
      paint(true);
    },
    "secondary",
  );
  const progress = el("p", "note");
  progress.setAttribute("role", "status");
  pager.append(previous, more);
  controls.append(pager, progress);
  let offset = 0;
  function paint(reveal = false) {
    clearExample();
    pager.hidden = state.value !== "rows";
    progress.textContent = "";
    if (!controls.isConnected) return;
    const d = frame.contentDocument;
    updatePicker?.();
    if (!state.value) {
      if (source?.loaded()) shown = showExpectation(d, source.loaded());
      if (reveal) shown?.block.scrollIntoView({ block: "nearest" });
      return;
    }
    const target = tree
      ? [...d.querySelectorAll("[data-hug-node]")].find(
          (item) => item.dataset.hugNode === component.value,
        )
      : d.querySelector("main");
    if (!target) return;
    if (state.value === "rows" && !target.querySelector(".columns li")) return;
    shown = drawExample(
      d,
      target,
      state.value,
      Boolean(tree),
      offset,
      selection,
    );
    if (!pager.hidden) {
      previous.disabled = offset === 0;
      more.disabled = offset + 5 >= total;
      progress.textContent =
        "Showing " +
        (offset + 1) +
        "–" +
        (offset + 5) +
        " of 1,000 examples. Your saved page size stays unchanged.";
    }
    if (reveal) shown.block.scrollIntoView({ block: "nearest" });
  }
  function reset() {
    const table =
      tree &&
      ["table", "table_section"].includes(tree.get(component.value)?.node.kind);
    state.replaceChildren(new Option("Default", ""));
    for (const [key, [name]] of Object.entries(captions)) {
      if (["invalid", "busy"].includes(key) && table) continue;
      if (key === "rows" && !table) continue;
      state.add(new Option(name, key));
    }
    paint();
  }
  if (component) component.onchange = reset;
  state.onchange = () => {
    offset = 0;
    paint(true);
  };
  reset();
  return () => paint();
}
