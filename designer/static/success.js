// Change only the success behavior of this placement.
import { button, el, row } from "./controls.js";

export function formSuccess({
  model,
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const { node, path } = tree.get(selection);
  const fields = model.success_inputs[selection];
  const cleared =
    node.properties.clear_on_success?.value.split(", ").filter(Boolean) ?? [];
  const focused = node.properties.focus_on_success?.value ?? "";
  const panel = el("div", "insert-panel");
  panel.append(row("Action", node.target));
  if (model.actor) panel.append(row("Identity provider", model.actor.name));
  panel.append(el("h3", "", "Clear after success"));
  const checks = new Map();
  const label = el("label", "prop-heading", "Focus after success");
  const focus = el("select");
  focus.add(new Option("No explicit focus", ""));
  for (const name of fields) {
    const field = el("label", "repeat-choice");
    const input = el("input");
    input.type = "checkbox";
    input.checked = cleared.includes(name);
    input.onchange = update;
    checks.set(name, input);
    field.append(input, name);
    panel.append(field);
    focus.add(new Option(name, name));
  }
  focus.value = focused;
  focus.onchange = update;
  label.append(focus);
  panel.append(
    label,
    el(
      "p",
      "note",
      "These settings apply only after a successful submission. Clearing inputs leaves stored data and browser autofill history intact.",
    ),
  );
  function selected() {
    // Preserve the existing order when only focus changes.
    return [...new Set([...cleared, ...fields])].filter(
      (name) => checks.get(name)?.checked,
    );
  }
  const review = button(
    "Review success settings",
    () =>
      reviewOperation(
        {
          kind: "set_form_success",
          path,
          clear_on_success: selected(),
          focus_on_success: focus.value || null,
        },
        undefined,
        show,
        "Back to success settings",
      ),
    "primary",
    "diff",
  );
  function update() {
    review.disabled =
      focus.value === focused && selected().join(", ") === cleared.join(", ");
  }
  function show() {
    dialog(
      "After successful submission",
      row("Page", model.name + " · " + model.settings),
      panel,
    );
    buttons.append(button("Cancel", close, "secondary"), review);
    checks.values().next().value.focus();
  }
  update();
  show();
}
