// Sample values and synthetic illustrations remain in the inert preview.
// A single-example test is a separate, explicitly trusted editor action.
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

// JSON.stringify drops the sign of zero and the decimal in 10.0. Keep
// those tokens intact for preview controls and the consent dialog too.
// Large integers must still follow the ordinary withholding path.
export function displayNumber(_key, value, context) {
  if (
    Number.isSafeInteger(value) &&
    typeof JSON.rawJSON === "function" &&
    context?.source &&
    (Object.is(value, -0) || /[.eE]/.test(context.source))
  )
    return JSON.rawJSON(context.source);
  return value;
}

export function numeric(value) {
  return Number.isFinite(value) || JSON.isRawJSON?.(value);
}

function scalar(value) {
  return (
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean" ||
    numeric(value)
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
      const text = blank
        ? ""
        : numeric(value)
          ? JSON.stringify(value)
          : String(value);
      const probe = node.cloneNode();
      probe.value = text;
      if (probe.value !== text) invalid();
      updates.push([node, "value", text]);
    }
  }
  for (const [node, property, value] of updates) node[property] = value;
  return { entry, text: expectedText(expectation), omitted };
}

// Keep the draft iframe sandbox opaque. Only parse the original Rust sketch.
// Form properties do not survive serialization, so reflect them in this
// disposable copy. Neither the Python signature nor the saved form changes.
export function draftExample(html, entry, data) {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const sample = fillExample(doc, entry, data);
  if (!showExpectation(doc, sample, "Original example · "))
    throw Error("This preview cannot show an example expectation.");
  for (const node of doc.querySelectorAll(".preview-fields [name]")) {
    node.disabled = true;
    if (node.type === "checkbox") node.toggleAttribute("checked", node.checked);
    else if (node.tagName === "SELECT") {
      const index = node.selectedIndex;
      for (const option of node.options)
        option.toggleAttribute("selected", option.index === index);
      if (index < 0) node.prepend(new Option("", "", true, true));
    } else if (node.tagName === "TEXTAREA") node.textContent = node.value;
    else node.setAttribute("value", node.value);
  }
  return "<!doctype html>" + doc.documentElement.outerHTML;
}

function showExpectation(doc, { entry, text, omitted }, prefix = "") {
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
  add("h2", prefix + expectations[entry.expectation] + " · " + entry.name);
  add("pre", text);
  if (omitted.length) add("p", "Omitted inputs · " + omitted.join(", "));
  add("p", "Loading this preview does not call Python.");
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

// An example is a separate JSON draft. No input values leave this dialog
// until Review, and the preview never supplies an expected result.
function entryText(panel, title, multiline = false) {
  const group = el("label", "prop-heading", title);
  const input = el(multiline ? "textarea" : "input");
  input.autocomplete = "off";
  input.spellcheck = false;
  if (multiline) input.rows = 2;
  group.append(input);
  panel.append(group);
  return input;
}

function invalid(control, message) {
  control.focus();
  throw Error(message);
}

// An edit must distinguish a JSON float like 10.0 from an integer 10,
// even if the only change is to the example name.
class ExampleNumber {
  constructor(text) {
    this.text = text;
  }
}
export function exampleNumber(_key, value, context) {
  return typeof value === "number" ? new ExampleNumber(context?.source) : value;
}
const unsupportedNumber =
  "This browser cannot preserve the example’s numbers. Use a newer browser or edit this example in the desktop editor.";

function scalarEditor(panel, title, type, choices = []) {
  if (type === "boolean" || choices.length) {
    const values = choices.length ? choices : [true, false];
    const input = select(panel, title, [
      ["", "Choose a value"],
      ...values.map((value, i) => [
        String(i),
        typeof value === "string" ? JSON.stringify(value) : String(value),
      ]),
    ]);
    return {
      set(value) {
        input.selectedIndex = values.indexOf(value) + 1;
      },
      read() {
        if (input.selectedIndex < 1)
          invalid(input, "Choose a value for " + title + ".");
        return values[input.selectedIndex - 1];
      },
    };
  }
  const input = entryText(panel, title, type === "text");
  if (type === "text") input.placeholder = "Leave blank for empty text";
  const whole = type === "integer";
  if (type === "number" || whole)
    input.inputMode = whole ? "numeric" : "decimal";
  return {
    set(value) {
      if (value instanceof ExampleNumber && !value.text)
        throw Error(unsupportedNumber);
      input.value = value instanceof ExampleNumber ? value.text : String(value);
    },
    read() {
      const text = input.value;
      if (type === "text") return text;
      if (type === "raises") {
        if (!/^[a-zA-Z][a-zA-Z0-9_]{0,79}$/.test(text))
          invalid(
            input,
            "Enter an exception type such as ValueError, without a message.",
          );
        return text;
      }
      const format = whole
        ? /^[+-]?\d+$/
        : /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
      const value = Number(text);
      if (
        !format.test(text) ||
        !Number.isFinite(value) ||
        (Number.isInteger(value) && !Number.isSafeInteger(value)) ||
        (value === 0 && /[1-9]/.test(text.split(/[eE]/)[0]))
      )
        invalid(
          input,
          "Check " +
            title +
            ". Enter " +
            (whole
              ? "an exact integer."
              : "a finite number with a decimal point if needed."),
        );
      if (!whole && (/[.eE]/.test(text) || Object.is(value, -0))) {
        if (typeof JSON.rawJSON !== "function")
          invalid(input, unsupportedNumber);
        // Only serialize a validated, finite number. JSON.stringify alone
        // would drop both the sign of zero and an integral float's suffix.
        const token = Object.is(value, -0) ? "-0" : String(value);
        return JSON.rawJSON(/[.e]/.test(token) ? token : token + ".0");
      }
      return value;
    },
  };
}

function inputEditor(panel, field) {
  const nullable = field.control.startsWith("nullable_");
  const kind = field.control.replace(/^nullable_/, "");
  const options = [["value", "Supply a value"]];
  if (!field.required) options.unshift(["omit", "Omit this input"]);
  if (nullable) options.push(["null", "Supply None"]);
  const mode =
    options.length > 1 ? select(panel, field.name + " input", options) : null;
  const slot = el("div");
  panel.append(slot);
  const type =
    kind === "number"
      ? field.type.startsWith("int")
        ? "integer"
        : "number"
      : kind === "checkbox" || kind === "select"
        ? "boolean"
        : "text";
  const control = scalarEditor(
    slot,
    field.name + " · " + field.type,
    type,
    field.choices,
  );
  if (mode)
    mode.onchange = () => {
      slot.hidden = mode.value !== "value";
    };
  return {
    set(value) {
      if (mode) {
        mode.value =
          value === undefined && !field.required
            ? "omit"
            : value === null
              ? "null"
              : "value";
        mode.onchange();
      }
      if (value !== undefined && value !== null) control.set(value);
    },
    read() {
      if (mode?.value === "omit") return undefined;
      return mode?.value === "null" ? null : control.read();
    },
  };
}

function expectationEditor(panel, initial) {
  const kind = select(panel, "Expected outcome", [
    ["", "Choose an outcome"],
    ["input", "Inputs only"],
    ["number", "Return a number"],
    ["text", "Return text"],
    ["boolean", "Return a boolean"],
    ["null", "Return None"],
    ["raises", "Raise an exception"],
  ]);
  const controls = new Map();
  for (const type of ["number", "text", "boolean", "raises"]) {
    const slot = el("div");
    panel.append(slot);
    const control = scalarEditor(
      slot,
      type === "raises" ? "Exception type" : "Expected value",
      type,
    );
    controls.set(type, { slot, control });
  }
  kind.onchange = () => {
    for (const [type, { slot }] of controls) slot.hidden = kind.value !== type;
  };
  if (initial) {
    kind.value =
      initial.kind !== "returns"
        ? initial.kind
        : initial.value === null
          ? "null"
          : initial.value instanceof ExampleNumber
            ? "number"
            : typeof initial.value === "string"
              ? "text"
              : typeof initial.value;
    controls.get(kind.value)?.control.set(initial.value);
  }
  kind.onchange();
  return () => {
    if (!kind.value)
      invalid(kind, "Choose the expected outcome or select Inputs only.");
    if (kind.value === "input") return { kind: "input" };
    const value =
      kind.value === "null" ? null : controls.get(kind.value).control.read();
    return { kind: kind.value === "raises" ? "raises" : "returns", value };
  };
}

export function repairExample(repair) {
  const panel = el("div");
  panel.append(
    el("h3", "", "Repair " + repair.case_id),
    el(
      "p",
      "note",
      "Match every old input to a different required field. Review the saved values and expectation in the diff.",
    ),
  );
  const rows = repair.previous.map((old) => [
    old,
    select(panel, "Move " + old + " to", [
      ["", "Choose a field"],
      ...repair.missing.map((key) => [key, key]),
    ]),
  ]);
  return {
    panel,
    focus: rows[0][1],
    edit() {
      const names = Object.create(null);
      for (const [old, control] of rows) {
        if (!control.value || Object.values(names).includes(control.value))
          invalid(control, "Choose a different required field for each input.");
        names[old] = control.value;
      }
      return { kind: "repair", selection: repair.id, names };
    },
  };
}

export function exampleEditor(fields, entry, initial, capture) {
  const panel = el("div", "manage preview-options");
  panel.append(
    el(
      "p",
      "note",
      "Use public sample values only. The companion file can be shared with this project. Python examples stay in Python.",
    ),
  );
  const id = entryText(panel, "Example ID");
  id.value = entry?.case_id ?? "";
  id.readOnly = Boolean(entry);
  id.placeholder = "letters, digits, _ or -";
  const name = entryText(panel, "Example name (optional)");
  name.value = entry?.name ?? "";
  const inputs = new Map();
  const fieldsPanel = el("div", "manage");
  const assign = (values) => {
    for (const [key, control] of inputs)
      control.set(Object.hasOwn(values, key) ? values[key] : undefined);
  };
  if (!initial && fields.length && capture) {
    const copy = button(
      "Use preview inputs",
      () => {
        assign(capture());
        copy.disabled = true;
      },
      "secondary",
    );
    fieldsPanel.oninput = () => {
      copy.disabled = true;
    };
    panel.append(
      copy,
      el(
        "p",
        "note",
        "Copies the values shown, including samples. Check each input and omit any optional values you don't want to share.",
      ),
    );
  }
  panel.append(fieldsPanel);
  for (const field of fields)
    inputs.set(field.name, inputEditor(fieldsPanel, field));
  assign(initial?.inputs ?? {});
  panel.append(
    el("h3", "", "Expectation"),
    el(
      "p",
      "note",
      "Enter an independent expectation. Saving never runs this function.",
    ),
  );
  const expected = expectationEditor(panel, initial?.expectation);
  return {
    panel,
    focus: entry ? name : id,
    edit() {
      if (!/^[a-zA-Z0-9_-]{1,80}$/.test(id.value))
        invalid(
          id,
          "Choose an example ID of 1 to 80 letters, digits, underscores or hyphens.",
        );
      const values = Object.create(null);
      for (const [key, control] of inputs) {
        const value = control.read();
        if (value !== undefined) values[key] = value;
      }
      const draft = {
        name: name.value || null,
        inputs: values,
        expectation: expected(),
      };
      return entry
        ? { kind: "replace", selection: entry.id, case: draft }
        : { kind: "create", id: id.value, case: draft };
    },
  };
}

function sourcePicker(panel, source, applied) {
  const { examples, issues } = source;
  if (!examples.length && !issues.length && !source.editable) return;
  const box = el("div", "block preview-options source-examples");
  box.append(el("h3", "", "Source examples"));
  panel.append(box);
  if (issues.length) {
    box.append(el("p", "note", "Unavailable examples"));
    for (const issue of issues) box.append(el("p", "warning", issue));
  }
  const actions = el("div", "manage");
  if (source.repair)
    actions.append(
      button(
        "Repair example inputs",
        () => source.change("repair"),
        "secondary",
      ),
    );
  if (source.editable) {
    actions.append(
      button("New example", () => source.change("create"), "secondary", "plus"),
    );
  }
  if (source.editable || source.repair) {
    if (source.reverse)
      actions.append(
        button(
          (source.reverse.redo ? "Redo" : "Undo") + " example change",
          () => source.change("undo"),
          "secondary",
          source.reverse.redo ? "redo" : "undo",
        ),
      );
    box.append(actions);
  }
  if (!examples.length) return;
  const picker = select(
    box,
    "Source example",
    examples.map((entry) => [entry.id, entry.name]),
  );
  const active =
    source.loaded()?.entry ??
    (source.reverse &&
      examples.find((c) => c.case_id === source.reverse.caseId));
  if (active) picker.value = active.id;
  const companion = el("div", "manage");
  const origin = el("p", "note");
  const status = el("p", "note");
  status.setAttribute("role", "status");
  const item = () => examples[picker.selectedIndex];
  const test = button(
    "Test example",
    () => source.test(item()),
    "secondary",
    "play",
  );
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
      ? "Loaded “" + loaded.entry.name + "” as a preview."
      : "Load inputs without running Python.";
  }
  function describe() {
    const entry = item();
    test.hidden = entry.expectation === "input";
    companion.replaceChildren();
    companion.hidden = !source.editable || !entry.case_id;
    if (!companion.hidden) {
      companion.append(
        button(
          "Edit example",
          () => source.change("replace", entry),
          "secondary",
        ),
        button(
          "Delete example",
          () => source.change("remove", entry),
          "secondary",
        ),
      );
    }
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
  box.append(origin, load, clear, status, test, companion);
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
      "These states use simulated content to illustrate the layout. Switching states never runs Python or saves files.",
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
