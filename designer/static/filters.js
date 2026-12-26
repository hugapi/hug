import { button, el, row } from "./controls.js";

// Keep choices on the component as it moves. hug accepts a plain intent and
// a separate list of explicit choices against that intent's final layout.
export function planDraft(value) {
  const filters = [];
  function visit(node, path) {
    if (node.children)
      return {
        ...node,
        children: node.children.map((child, i) => visit(child, [...path, i])),
      };
    if (node.kind !== "table" || !node.filters) return node;
    const { filters: names, ...table } = node;
    if (names.length) filters.push({ path, names });
    return table;
  }
  const intent = { ...value, root: visit(value.root, []) };
  return { intent, filters };
}

export function reader(fn) {
  return fn.fields.every(
    (name) => ["limit", "cursor"].includes(name) || fn.filters?.includes(name),
  );
}

export function choices(panel, available, current, change) {
  const list = el("fieldset", "filter-choices");
  list.append(el("legend", "", "Visitor filters"));
  const names = [...current];
  const summary = el("p", "note");
  summary.setAttribute("role", "status");
  function describe() {
    summary.textContent = names.length
      ? "Display order · " + names.join(", ")
      : "No filters selected. The reader uses its defaults.";
  }
  const missing = current.filter(
    (name) => !available.some((item) => (item.name ?? item) === name),
  );
  for (const item of [...available, ...missing]) {
    const label = el("label");
    const name = typeof item === "string" ? item : item.name;
    const unavailable = missing.includes(name);
    const box = el("input");
    box.type = "checkbox";
    box.checked = names.includes(name);
    box.onchange = () => {
      if (unavailable) box.disabled = true;
      if (box.checked) names.push(name);
      else names.splice(names.indexOf(name), 1);
      describe();
      change([...names]);
    };
    label.append(box, unavailable ? name + " (unavailable)" : name);
    list.append(label);
    if (item.choices)
      list.append(
        el(
          "p",
          "note",
          "Default · " +
            item.choices[item.selected] +
            " · Choices · " +
            item.choices.join(", "),
        ),
      );
  }
  describe();
  panel.append(
    list,
    summary,
    el(
      "p",
      "note",
      "Check filters in display order. Visitors can see the choices and defaults. Selections appear in URLs, bookmarks and logs. Check access in the reader for every choice.",
    ),
  );
}

export function tableFilters({
  model,
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const { node, path } = tree.get(selection);
  const current =
    node.properties.filters?.value.split(", ").filter(Boolean) ?? [];
  const panel = el("div", "insert-panel");
  let filters = current;
  const review = button(
    "Review filters",
    () =>
      reviewOperation(
        { kind: "set_table_filters", path, filters },
        undefined,
        show,
        "Back to filters",
      ),
    "primary",
    "diff",
  );
  review.disabled = true;
  panel.append(row("Reader", node.target));
  if (model.actor) panel.append(row("Identity provider", model.actor.name));
  choices(panel, model.available_filters[selection], current, (names) => {
    filters = names;
    review.disabled = names.join(", ") === current.join(", ");
  });
  function show() {
    dialog("Table filters", panel);
    buttons.append(button("Cancel", close, "secondary"), review);
    panel.querySelector("input").focus();
  }
  show();
}
