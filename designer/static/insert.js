// Placement and source are explicit. hug verifies all names, imports,
// provider identity and the resulting layout before showing the diff.
import { el, row, button } from "./controls.js";
import { sectionDetails } from "./layout.js";
import { reader } from "./filters.js";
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

// Only the editable list is sent for review. A declaration suggests
// spelling, but the author still chooses every column and its position.
export function publicColumns(panel, fn) {
  const group = el("div", "insert-panel");
  panel.append(group);
  const columns = field(group, "Public columns", null);
  columns.placeholder = "created, text";
  const warning = el(
    "p",
    "warning",
    "Choose at least one public column and remove any empty names.",
  );
  warning.hidden = true;
  warning.id = "column-warning";
  warning.setAttribute("role", "alert");
  group.append(warning);
  const names = () => columns.value.split(",").map((key) => key.trim());
  function read() {
    const result = names();
    if (!result.includes("")) return result;
    warning.hidden = false;
    columns.setAttribute("aria-invalid", "true");
    columns.setAttribute("aria-describedby", warning.id);
    columns.focus();
    return null;
  }
  columns.addEventListener("input", () => {
    if (warning.hidden || names().includes("")) return;
    warning.hidden = true;
    columns.removeAttribute("aria-invalid");
    columns.removeAttribute("aria-describedby");
  });
  if (!fn.table_columns?.length) return { columns, read };

  columns.placeholder = "Names separated by commas";
  const controls = el("div", "project-filter");
  const choice = el("select");
  choice.setAttribute("aria-label", "Declared field");
  choice.add(new Option("Choose a declared field", ""));
  for (const name of fn.table_columns) choice.add(new Option(name, name));
  const status = el("p", "note");
  status.setAttribute("role", "status");
  const add = button(
    "Add column",
    () => {
      const name = choice.value;
      const current = columns.value.trimEnd();
      const separator = !current ? "" : current.endsWith(",") ? " " : ", ";
      columns.value = current + separator + name;
      choice.value = "";
      columns.dispatchEvent(new Event("input"));
      status.textContent = "Added " + name + " to Public columns.";
      choice.focus();
    },
    "secondary",
    "plus",
  );
  function sync() {
    const used = new Set(names());
    for (const option of choice.options)
      option.disabled = Boolean(option.value) && used.has(option.value);
    add.disabled = !choice.value || used.has(choice.value);
    status.textContent =
      "Add a field from the reader’s return type or type column names above.";
  }
  columns.oninput = choice.onchange = sync;
  controls.append(choice, add);
  group.append(controls, status);
  sync();
  return { columns, read };
}

function imageFields(panel, mounts, submit, node) {
  const previous = node?.properties;
  const path = previous?.path.value ?? "";
  const prefix = mounts.find((m) => path.startsWith(m + "/"));
  const mount = field(
    panel,
    "Asset mount",
    mounts.map((m) => [m, m]),
    prefix,
  );
  const file = field(
    panel,
    "Image file",
    null,
    prefix ? path.slice(prefix.length + 1) : "",
  );
  file.placeholder = "photos/desk.png";
  const alt = field(panel, "Text alternative", null, previous?.alt.value);
  const decorative = el("input");
  decorative.type = "checkbox";
  decorative.checked = previous?.alt.value === "";
  const label = el("label", "repeat-choice");
  label.append(decorative, "Decorative image");
  panel.append(
    label,
    el(
      "p",
      "note",
      "Enter a relative PNG, JPEG, WebP or GIF file name. No file is loaded or verified. The page guard does not protect the asset mount.",
    ),
  );
  function read() {
    return {
      kind: "image",
      path: mount.value + "/" + file.value,
      alt: decorative.checked ? "" : alt.value,
    };
  }
  function update() {
    alt.disabled = decorative.checked;
    const next = read();
    submit.disabled =
      !mount.value ||
      !file.value.trim() ||
      (!decorative.checked && !alt.value.trim()) ||
      (next.path === path && next.alt === previous?.alt.value);
  }
  mount.onchange = file.oninput = alt.oninput = decorative.onchange = update;
  update();
  return read;
}

export function imageDialog(
  { model, tree, selection, dialog, buttons, close, reviewOperation },
  apply,
  adding = false,
) {
  const { node, path } = tree.get(selection);
  const panel = el("div", "insert-panel");
  const submit = button(
    apply ? (adding ? "Add image" : "Apply image") : "Review image",
    () => {
      const image = read();
      if (apply) {
        close();
        apply(image);
        return;
      }
      reviewOperation(
        { kind: "set_image", path, image_path: image.path, alt: image.alt },
        undefined,
        show,
        "Back to image",
      );
    },
    "primary",
  );
  const read = imageFields(
    panel,
    model.asset_prefixes,
    submit,
    adding ? undefined : node,
  );
  function show() {
    dialog(adding ? "Add image" : "Edit image", panel);
    buttons.append(button("Cancel", close, "secondary"), submit);
    panel.querySelector("input").focus();
  }
  show();
}

function linkFields(panel, routes, submit, node) {
  const original = node?.properties;
  const label = field(panel, "Link text", null, original?.label.value ?? "");
  const target = field(
    panel,
    "Destination page",
    [
      ["", "Choose a page"],
      ...routes.map((r) => [
        r.route,
        r.name + " · " + r.route + (r.guarded ? " · Guarded" : ""),
      ]),
    ],
    original?.path.value,
  );
  const exposure = el("p", "note");
  exposure.setAttribute("role", "status");
  panel.append(exposure);
  function update() {
    const route = routes.find((r) => r.route === target.value);
    submit.disabled =
      !route ||
      !label.value.trim() ||
      (label.value === original?.label.value &&
        target.value === original.path.value);
    exposure.textContent = route?.guarded
      ? "This destination declares a provider. The link reveals its address to everyone who can see this page. Check access at the destination."
      : "Anyone viewing this page will see the label and address. Check access in Python.";
  }
  label.oninput = target.onchange = update;
  update();
  return () => ({ kind: "link", label: label.value, path: target.value });
}

export function editLink({
  model,
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const { node, path } = tree.get(selection);
  const panel = el("div", "insert-panel");
  const review = button(
    "Review link",
    () => {
      const link = read();
      reviewOperation(
        { kind: "set_link", path, label: link.label, destination: link.path },
        undefined,
        show,
        "Back to link",
      );
    },
    "primary",
    "diff",
  );
  const read = linkFields(panel, model.site_routes, review, node);
  function show() {
    dialog("Edit page link", row("On page", model.name), panel);
    buttons.append(button("Cancel", close, "secondary"), review);
    panel.querySelector("input").focus();
  }
  show();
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

export function extractSection({
  tree,
  selection,
  model,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const item = tree.get(selection);
  const panel = el("div", "insert-panel");
  const name = field(panel, "Section function name", null);
  panel.append(
    el(
      "p",
      "note",
      "Choose a new public Python name starting with a letter. Keep only wording suitable for a public helper. The group becomes a function in this file and this page calls it.",
    ),
  );
  const submit = button(
    "Review section",
    () =>
      reviewOperation(
        { kind: "extract_section", path: item.path, name: name.value },
        undefined,
        show,
        "Back to section name",
      ),
    "primary",
    "diff",
  );
  name.oninput = () => {
    submit.disabled = !/^[a-zA-Z][a-zA-Z0-9_]*$/.test(name.value);
  };
  name.oninput();
  function show() {
    dialog(
      "Create reusable section",
      row("Page", model.name + " · " + model.settings),
      row("Group", item.key),
      panel,
    );
    buttons.append(button("Cancel", close, "secondary"), submit);
    name.focus();
  }
  show();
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
  sectionName,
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
  const routes = model.site_routes ?? [];
  const sections = model.sections ?? [];
  const kind = field(panel, "Component", [
    ...(model.shared
      ? []
      : [
          ["form", "Form"],
          ["table", "Table"],
          ["heading", "Heading"],
          ["text", "Text"],
          ...(routes.length ? [["link", "Page link"]] : []),
          ...(model.asset_prefixes?.length ? [["image", "Image"]] : []),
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
        const component = read();
        if (!component) return;
        const position = {
          parent: tree.get(parent.value).path,
          index: Number(at.value),
        };
        reviewOperation(
          kind.value === "section"
            ? { kind: "insert_section", ...position, ...component }
            : {
                kind: "insert",
                ...position,
                repeat: Boolean(repeat?.checked),
                component,
              },
          undefined,
          kind.value === "section" ? show : undefined,
          "Back to section",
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
    (t) => !t.standalone_only && !t.surfaces.length && !/[\\/]/.test(t.file),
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
      if (sectionName) {
        helper.value = sectionName;
        sectionName = null;
      }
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
        sectionDetails(detail, chosen);
        if (chosen.help) detail.append(el("p", "note", chosen.help));
        const inputs = chosen.parameters.map(({ name, heading, help }) => {
          const label = el(
            "label",
            "prop-heading",
            name + (heading ? " · Heading (required)" : " · Text"),
          );
          const input = el("textarea");
          input.rows = heading ? 2 : 3;
          input.autocomplete = "off";
          input.required = heading;
          input.oninput = validate;
          label.append(input);
          detail.append(label);
          if (help) {
            const note = el("p", "note", help);
            note.id = "parameter-help-" + name;
            input.setAttribute("aria-describedby", note.id);
            detail.append(note);
          }
          return [name, input];
        });
        function validate() {
          submit.disabled = inputs.some(
            ([, input]) => input.required && !input.value.trim(),
          );
        }
        validate();
        read = () => ({
          section: helper.value,
          arguments: Object.fromEntries(
            inputs.map(([name, input]) => [name, input.value]),
          ),
        });
      };
      helper.onchange();
    } else if (type === "row" || type === "column") {
      const text = field(details, "First text", null, "New text");
      read = () => ({
        kind: type,
        children: [{ kind: "text", text: text.value }],
      });
    } else if (type === "image") {
      read = imageFields(details, model.asset_prefixes, submit);
    } else if (type === "link") {
      read = linkFields(details, routes, submit);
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
      const functions = local.filter((f) => type === "form" || reader(f));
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
          const { read: readColumns } = publicColumns(options, fn);
          const size = field(options, "Rows per page", null, "20");
          size.type = "number";
          size.min = "1";
          size.max = "100";
          const refresh = field(options, "Refresh after", [
            ["", "No event"],
            ...forms.map((n) => [n.binding, n.binding + ".success"]),
          ]);
          read = () => {
            const names = readColumns();
            if (!names) return null;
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
  if (sectionName) kind.value = "section";
  else if (!model.shared && !local.length) kind.value = "text";
  kind.onchange = configure;
  configure();
  function show() {
    dialog(
      "Insert component",
      row("Page", model.name + " · " + model.settings),
      panel,
    );
    buttons.append(button("Cancel", close, "secondary"), submit);
    kind.focus();
  }
  show();
}

export function repairField({
  model,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const panel = el("div", "insert-panel");
  const batch = model.field_batch;
  const items = batch?.items ?? model.field_repairs;
  const review = button(
    "Review repair",
    () => {
      if (!complete()) return;
      const { binding, baseline, old } = items[0];
      reviewOperation(
        batch
          ? {
              kind: "repair_fields",
              baseline: batch.baseline,
              choices: replacements.map((input, i) => ({
                id: items[i].id,
                new: input.value,
              })),
            }
          : {
              kind: "repair_field",
              binding,
              baseline,
              old,
              new: replacements[0].value,
            },
        null,
        show,
        "Back to inputs",
      );
    },
    "primary",
    "diff",
  );
  const status = el("p", "note");
  status.setAttribute("role", "status");
  panel.append(
    el(
      "p",
      "note",
      "Choose a replacement with the same purpose for each missing input. This updates what clears or receives focus after success. The functions and stored data stay unchanged.",
    ),
  );
  const replacements = items.map((item, i) => {
    const group = el("div", "repair-entry");
    const heading = el(
      "h3",
      "",
      batch
        ? item.file + " · " + item.page
        : model.settings + " · " + model.name,
    );
    const properties = [
      item.clear && "clear_on_success",
      item.focus && "focus_on_success",
    ].filter(Boolean);
    const details = el(
      "p",
      "note",
      item.binding +
        " calls " +
        item.function +
        " · " +
        properties.join(" and "),
    );
    group.append(heading, details);
    const input = field(
      group,
      "Replacement input for " + item.binding + "." + item.old,
      [
        ["", "Choose the matching input"],
        ...item.choices.map((name) => [name, name]),
      ],
    );
    heading.id = "repair-use-" + i;
    details.id = heading.id + "-options";
    input.setAttribute("aria-describedby", heading.id + " " + details.id);
    input.onchange = refresh;
    panel.append(group);
    return input;
  });
  function complete() {
    return replacements.every((input) => input.value);
  }
  function refresh() {
    review.disabled = !complete();
    if (batch)
      status.textContent =
        replacements.filter((input) => input.value).length +
        " of " +
        items.length +
        " chosen";
  }
  function show() {
    dialog("Repair form references", panel);
    buttons.append(status, button("Cancel", close, "secondary"), review);
    refresh();
    (replacements.find((input) => !input.value) ?? replacements[0]).focus();
  }
  show();
}
