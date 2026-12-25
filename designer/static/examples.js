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

let shown;
export function clearExample() {
  shown?.clean();
  shown = null;
}
export function illustrate(panel, frame, tree, selection) {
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
    if (!state.value || !controls.isConnected) return;
    const d = frame.contentDocument;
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
