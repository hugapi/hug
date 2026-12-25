// Placement and source are explicit. Hug verifies all names, imports,
// provider identity and the resulting layout before showing the diff.
import { el, row, button } from "./controls.js";
import { makeComponent } from "./compose.js";
function field(panel, label, options, value = "") {
  const group = el("label", "prop-heading", label);
  const control = el(options ? "select" : "input");
  if (options) {
    for (const [key, title] of options) control.add(new Option(title, key));
  }
  if (!options || value !== "") control.value = value;
  control.autocomplete = "off";
  group.append(control);
  panel.append(group);
  return control;
}

// Positions use gaps in the original layout, even for a later sibling.
export function moveComponent({
  model,
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const item = tree.get(selection);
  const targets = [...tree.values()].filter(
    ({ key, node }) =>
      node.children.length &&
      key !== selection &&
      !key.startsWith(selection + "."),
  );
  const panel = el("div", "insert-location");
  const parent = field(
    panel,
    "Destination",
    targets.map((t) => [t.key, t.key + " · " + t.title]),
    item.parent,
  );
  const gap = field(panel, "Position", []);
  const note = el(
    "p",
    "note",
    "Review keyboard order, headings and when readers run. Form bindings and event connections will stay in place.",
  );
  const review = button(
    "Review move",
    () =>
      reviewOperation({
        kind: "move_component",
        path: item.path,
        parent: tree.get(parent.value).path,
        index: Number(gap.value),
      }),
    "primary",
    "diff",
  );
  function positions() {
    const group = tree.get(parent.value);
    gap.replaceChildren();
    const total = group.node.children.length;
    for (let i = 0; i <= total; i++) {
      if (
        parent.value === item.parent &&
        (i === item.index || i === item.index + 1)
      )
        continue;
      const title =
        i === 0
          ? "First"
          : "After " + tree.get(group.key + "." + (i - 1)).title + " · " + i;
      gap.add(new Option(title, i));
    }
    review.disabled = !gap.options.length;
  }
  parent.onchange = positions;
  positions();
  dialog(
    "Move component",
    row("Moving", item.title),
    row("Page", model.name),
    panel,
    note,
  );
  buttons.append(button("Cancel", close, "secondary"), review);
  parent.focus();
}

export function componentKey({
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const { node, path } = tree.get(selection);
  const current = node.properties.key?.value;
  const panel = el("div", "insert-panel");
  const input = field(panel, "New key", null, current ?? node.target);
  input.autocomplete = "off";
  const submit = button(
    "Review key",
    () =>
      reviewOperation({ kind: "set_component_key", path, key: input.value }),
    "primary",
    "diff",
  );
  input.oninput = () => {
    submit.disabled =
      !/^[a-zA-Z0-9_-]+$/.test(input.value) || input.value === current;
  };
  input.oninput();
  dialog(
    "Component key",
    row("Function", node.target),
    row("Current key", current ?? node.target + " · inferred"),
    panel,
    el(
      "p",
      "note",
      "Use letters A–Z, numbers, hyphens or underscores. Making the default explicit preserves its identity.",
    ),
    el(
      "p",
      "warning",
      node.kind === "table"
        ? "Changing the key may invalidate saved pagination links."
        : "Changing the key separates this form from its old feedback. Reload open forms before submitting.",
    ),
  );
  buttons.append(button("Cancel", close, "secondary"), submit);
  input.select();
}
export function insertComponent({
  model,
  catalog,
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const panel = el("div", "insert-panel");
  const summary = el(
    "p",
    "note",
    model.actor
      ? "This page uses " +
          model.actor.name +
          " from " +
          model.actor.path +
          ". Review access to the new action or data independently."
      : "No access provider is selected. Verify who can use every action and see the displayed data.",
  );
  const location = el("div", "insert-location");
  const groups = [...tree.values()].filter(({ node }) =>
    ["row", "column"].includes(node.kind),
  );
  if (!groups.length) groups.push(tree.get("0"));
  const parent = field(
    location,
    "Parent",
    groups.map((g) => [g.key, g.key + " · " + g.title]),
  );
  const selected = tree.get(selection);
  parent.value = groups.includes(selected)
    ? selection
    : (selected?.parent ?? "0");
  const at = field(location, "Position", []);
  function place() {
    const entry = tree.get(parent.value);
    const nodes = entry.node.children.length
      ? entry.node.children
      : [entry.node];
    at.replaceChildren(new Option("First", "0"));
    nodes.forEach((node, i) =>
      at.add(
        new Option(
          "After " +
            (node.properties.text?.value ??
              node.binding ??
              node.target ??
              node.kind) +
            " · " +
            (i + 1),
          String(i + 1),
        ),
      ),
    );
    at.value = String(
      selected?.parent === entry.key ? selected.index + 1 : nodes.length,
    );
  }
  parent.onchange = place;
  place();
  const sections = model.sections ?? [];
  const kind = field(panel, "Component", [
    ...(model.shared
      ? []
      : [
          ["form", "Form"],
          ["table", "Table"],
          ["heading", "Heading"],
          ["text", "Text"],
          ["row", "Row"],
          ["column", "Column"],
        ]),
    ...(sections.length ? [["section", "Shared section"]] : []),
  ]);
  const details = el("div", "insert-details");
  const warning = el("p", "warning");
  warning.setAttribute("role", "alert");
  warning.hidden = true;
  panel.append(details, location, summary, warning);
  let read, repeat;
  const submit = button(
    "Review insertion",
    () => {
      try {
        const position = {
          parent: tree.get(parent.value).path,
          index: Number(at.value),
        };
        reviewOperation(
          kind.value === "section"
            ? { kind: "insert_section", ...position, section: read() }
            : {
                kind: "insert",
                ...position,
                repeat: Boolean(repeat?.checked),
                component: read(),
              },
        );
      } catch (e) {
        warning.hidden = false;
        warning.textContent = e.message;
      }
    },
    "primary",
    "diff",
  );
  const local = catalog.filter(
    (t) => !t.surfaces.length && !/[\\/]/.test(t.file),
  );
  const forms = [...tree.values()]
    .map((entry) => entry.node)
    .filter((n) => n.kind === "form" && n.binding);
  const taken = new Set(forms.map((n) => n.binding));
  function configure() {
    const type = kind.value;
    repeat = undefined;
    details.replaceChildren();
    warning.hidden = true;
    submit.disabled = false;
    if (type === "section") {
      const helper = field(details, "Section function", [
        ["", "Choose a section"],
        ...sections.map((s) => [
          s.name,
          s.name + " · " + model.settings + ":" + s.line,
        ]),
      ]);
      const detail = el("div", "insert-details");
      details.append(detail);
      helper.onchange = () => {
        detail.replaceChildren();
        const chosen = sections.find((s) => s.name === helper.value);
        submit.disabled = !chosen;
        if (!chosen) return;
        detail.append(
          row(
            "Used on",
            [...new Set(chosen.uses.map((use) => use.page))].join(", ") ||
              "No selected pages",
          ),
          el(
            "p",
            "note",
            "This adds a call to the same Python function. Review its content on every page that uses it.",
          ),
        );
      };
      helper.onchange();
      read = () => helper.value;
    } else if (type === "row" || type === "column") {
      const text = field(details, "First text", null, "New text");
      read = () => ({
        kind: type,
        children: [{ kind: "text", text: text.value }],
      });
    } else if (type === "heading" || type === "text") {
      const text = field(
        details,
        "Text",
        null,
        type === "heading" ? "New heading" : "New text",
      );
      const level =
        type === "heading" &&
        field(
          details,
          "Heading level",
          [1, 2, 3, 4, 5, 6].map((i) => [String(i), "Heading " + i]),
          "2",
        );
      read = () =>
        type === "heading"
          ? { kind: type, text: text.value, level: Number(level.value) }
          : { kind: type, text: text.value };
    } else {
      const functions = local.filter(
        (f) =>
          type === "form" ||
          f.fields.every((k) => ["cursor", "limit"].includes(k)),
      );
      const target = field(
        details,
        type === "form" ? "Form action" : "Table reader",
        [
          ["", "Choose a function"],
          ...functions.map((f) => [String(f.id), f.name + " · " + f.file]),
        ],
      );
      const options = el("div", "insert-details");
      details.append(options);
      function action() {
        options.replaceChildren();
        repeat = undefined;
        const fn = functions.find((f) => String(f.id) === target.value);
        submit.disabled = !fn;
        if (!fn) {
          if (!functions.length)
            options.append(
              el(
                "p",
                "note",
                "Open the full project to choose functions in this directory.",
              ),
            );
          return;
        }
        if (
          [...tree.values()].some(
            ({ node }) => node.kind === type && node.target === fn.name,
          )
        ) {
          const label = el("label", "ack repeat-choice");
          repeat = el("input");
          repeat.type = "checkbox";
          repeat.onchange = () => {
            submit.disabled = !repeat.checked;
          };
          label.append(repeat, document.createTextNode("Use another copy"));
          options.append(
            label,
            el(
              "p",
              "note",
              "This function is already placed. The diff may make an existing key explicit to keep its identity. Check the new placement and all success events.",
            ),
          );
          submit.disabled = true;
        }
        if (type === "form") {
          const base = fn.name + "_form";
          let binding = base;
          for (let i = 2; taken.has(binding); i++) binding = base + "_" + i;
          const key = field(options, "Local binding", null, binding);
          const caption = field(options, "Button caption", null);
          caption.placeholder = "From " + fn.name;
          options.append(row("Public inputs", fn.fields.join(", ") || "None"));
          read = () => ({
            ...makeComponent(
              type,
              { root: { kind: "column", children: [] } },
              fn,
            ),
            binding: key.value.trim(),
            button: caption.value || null,
          });
        } else {
          const columns = field(options, "Public columns", null);
          columns.placeholder = "created, text";
          const size = field(options, "Rows per page", null, "20");
          size.type = "number";
          size.min = "1";
          size.max = "100";
          const refresh = field(options, "Refresh after", [
            ["", "No event"],
            ...forms.map((n) => [n.binding, n.binding + ".success"]),
          ]);
          read = () => {
            const names = columns.value.split(",").map((k) => k.trim());
            if (names.some((n) => !n))
              throw Error("Enter the public column names separated by commas.");
            if (!size.checkValidity() || !size.value)
              throw Error("Choose 1 to 100 rows per page.");
            return {
              ...makeComponent(type, null, fn, names),
              page_size: Number(size.value),
              refresh_on: refresh.value || null,
            };
          };
        }
      }
      target.onchange = action;
      action();
    }
  }
  if (!model.shared && !local.length) kind.value = "text";
  kind.onchange = configure;
  configure();
  dialog(
    "Insert component",
    row("Page", model.name + " · " + model.settings),
    panel,
  );
  buttons.append(button("Cancel", close, "secondary"), submit);
  kind.focus();
}

export function repairField({
  model,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const panel = el("div", "insert-panel");
  const previous = field(
    panel,
    "Previous input",
    model.field_repairs.map((item, i) => [
      String(i),
      item.binding + " · " + item.old,
    ]),
  );
  const replacement = field(panel, "Replacement input", []);
  const note = el("p", "note");
  panel.append(note);
  const review = button(
    "Review repair",
    () => {
      const { binding, baseline, old } =
        model.field_repairs[Number(previous.value)];
      if (replacement.value)
        reviewOperation({
          kind: "repair_field",
          binding,
          baseline,
          old,
          new: replacement.value,
        });
    },
    "primary",
    "diff",
  );
  previous.onchange = () => {
    const item = model.field_repairs[Number(previous.value)];
    replacement.replaceChildren(new Option("Choose the matching input", ""));
    for (const name of item.choices) replacement.add(new Option(name, name));
    const properties = [
      item.clear && "clear_on_success",
      item.focus && "focus_on_success",
    ].filter(Boolean);
    note.textContent =
      "Confirm the new input has the same purpose. This changes " +
      properties.join(" and ") +
      " on " +
      item.binding +
      ". The function " +
      item.function +
      " and its stored data stay unchanged.";
    review.disabled = true;
  };
  previous.onchange();
  replacement.onchange = () => {
    review.disabled = !replacement.value;
  };
  dialog(
    "Repair form references",
    row("Page", model.name + " · " + model.settings),
    panel,
  );
  buttons.append(button("Cancel", close, "secondary"), review);
  previous.focus();
}
