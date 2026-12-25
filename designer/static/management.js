import { el, button, row } from "./controls.js";
import { appearance } from "./site.js";
// A use remains a single address in Layers. Literal paths in the
// definition are separate and can only be reviewed as a shared edit.
export function editSection({
  section,
  placement,
  model,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const entries = [];
  function collect(node, path) {
    if (
      (node.kind === "heading" || node.kind === "text") &&
      node.properties.text
    )
      entries.push({ kind: node.kind, path, text: node.properties.text.value });
    node.children.forEach((child, i) => collect(child, [...path, i]));
  }
  if (placement) {
    for (const { name, heading, help } of section.parameters)
      entries.push({
        name,
        help,
        kind: heading ? "heading" : "text",
        text: placement.node.properties["arg." + name].value,
      });
  } else collect(section.root, []);
  const panel = el("div", "manage");
  const choice = el("select");
  const field = el("textarea");
  const help = el("p", "note");
  help.id = "section-input-help";
  field.rows = 5;
  field.autocomplete = "off";
  const property = el(
    "label",
    "prop-heading",
    placement ? "Input to change" : "Text to change",
  );
  const label = el(
    "label",
    "prop-heading",
    placement ? "Text for this use" : "Shared text",
  );
  property.htmlFor = choice.id = "section-part";
  label.htmlFor = field.id = "section-text";
  for (const [i, entry] of entries.entries())
    choice.add(
      new Option(
        i +
          1 +
          " · " +
          (entry.name ?? (entry.kind === "heading" ? "Heading" : "Text")) +
          " · " +
          entry.text.slice(0, 65),
        String(i),
      ),
    );
  const makeLocal = el("input");
  makeLocal.type = "checkbox";
  const toggle = el("label", "prop-heading local-choice");
  toggle.append(makeLocal, " Give each use its own text");
  const newName = el("input");
  newName.autocomplete = "off";
  const naming = el("label", "prop-heading local-name", "New Python parameter");
  naming.append(newName);
  const consequence = el(
    "p",
    "note",
    "This adds a required keyword-only input. Known calls keep their text. Check external callers.",
  );
  const review = button(
    placement ? "Review this use" : "Review shared change",
    () => {
      const entry = entries[choice.selectedIndex];
      reviewOperation(
        makeLocal.checked
          ? {
              kind: "parameterize_section",
              section: section.name,
              path: entry.path,
              parameter: newName.value.trim(),
            }
          : placement
            ? {
                kind: "set_section_argument",
                path: placement.path,
                parameter: entry.name,
                value: field.value,
              }
            : {
                kind: "set_section_text",
                section: section.name,
                path: entry.path,
                value: field.value,
              },
        undefined,
        show,
        placement ? "Back to this use" : "Back to shared text",
      );
    },
    "primary",
    "diff",
  );
  field.oninput = () => {
    const entry = entries[choice.selectedIndex];
    const dirty = field.value !== entry.text;
    const local = makeLocal.checked;
    makeLocal.disabled = dirty;
    reset.hidden = local;
    field.readOnly = local;
    field.rows = local ? 2 : 5;
    naming.hidden = consequence.hidden = !local;
    review.disabled = local
      ? !newName.value.trim()
      : !dirty || (entry.kind === "heading" && !field.value.trim());
    choice.disabled = dirty || local;
    reset.disabled = !dirty;
  };
  const reset = button(
    "Reset wording",
    () => choice.onchange(),
    "secondary",
    "reset",
  );
  choice.onchange = () => {
    const entry = entries[choice.selectedIndex];
    field.value = entry.text;
    help.textContent = entry.help ?? "";
    help.hidden = !entry.help;
    if (entry.help) field.setAttribute("aria-describedby", help.id);
    else field.removeAttribute("aria-describedby");
    field.oninput();
  };
  panel.append(
    row(
      "Definition",
      model.settings +
        ":" +
        section.line +
        " · " +
        section.name +
        (section.parameters.length ? "(…)" : "()"),
    ),
    el(
      "p",
      "note",
      placement
        ? "Only this call changes. Anyone who can view this page can read the text."
        : "This changes every use of the function. Review the affected pages and who can read this text. Check for callers outside the project.",
    ),
    placement
      ? row("Page and layer", model.name + " · " + placement.key)
      : row(
          "Used on",
          [...new Set(section.uses.map((u) => u.page))].join(", "),
        ),
    property,
    choice,
    label,
    field,
    help,
    reset,
  );
  if (!placement) {
    panel.append(toggle, naming, consequence);
    makeLocal.onchange = () => {
      field.oninput();
      if (makeLocal.checked) focusParameter();
    };
    newName.oninput = field.oninput;
  }
  function focusParameter() {
    // Keep the new input and its explanation above the sticky dialog actions.
    consequence.style.scrollMarginBottom = buttons.offsetHeight + 8 + "px";
    consequence.scrollIntoView({ block: "nearest" });
    newName.focus();
  }
  function show() {
    dialog(placement ? "Edit this use" : "Edit shared text", panel);
    buttons.append(button("Cancel", close, "secondary"), review);
    if (makeLocal.checked) focusParameter();
    else if (entries.length > 1 && !choice.disabled) choice.focus();
    else field.focus();
  }
  choice.onchange();
  show();
}

export function managePage({
  catalog,
  previewSite,
  model,
  tree,
  selection,
  dialog,
  body,
  buttons,
  close,
  attach,
  insert,
  repair,
  reviewOperation,
}) {
  function show() {
    let label = "Manage " + model.name;
    dialog(
      label,
      row("File", model.settings),
      row("Route", model.page.route ?? "Unknown"),
      el(
        "p",
        "note",
        "Changes to registrations and data refreshes require separate review. Python handlers and stored records remain in place.",
      ),
    );
    function ask(kind, title, make) {
      const panel = el("div", "manage");
      dialog(title, row("Current page", model.name), panel);
      const read = make(panel);
      const submit = button(
        "Review change",
        () => reviewOperation({ kind, ...read() }),
        "primary",
        "diff",
      );
      buttons.append(button("Back", show, "secondary"), submit);
      panel.querySelector("input,select")?.focus();
    }
    function input(panel, label, value) {
      const l = el("label", "prop-heading", label);
      const field = el("input");
      field.value = value;
      field.autocomplete = "off";
      field.id = l.htmlFor = "manage-" + panel.childElementCount;
      panel.append(l, field);
      return field;
    }
    const route = button(
      "Change route",
      () =>
        ask("route", "Change route", (panel) => {
          const path = input(panel, "New route", model.page.route);
          path.select();
          return () => ({ route: path.value });
        }),
      "secondary",
      "right",
    );
    const duplicate = button(
      "Duplicate page",
      () =>
        ask("duplicate", "Duplicate page", (panel) => {
          const name = input(panel, "New page function", model.name + "_copy");
          const route = input(panel, "New route", "/" + model.name + "-copy");
          return () => ({ name: name.value, route: route.value });
        }),
      "secondary",
      "column",
    );
    const remove = button(
      "Remove page",
      () =>
        ask("remove", "Remove page", (panel) => {
          panel.append(
            el(
              "p",
              "warning",
              "Review references to this route in other pages and clients before removing the registration.",
            ),
          );
          return () => ({});
        }),
      "secondary",
      "close",
    );
    const add = button("Add page to this file", attach, "secondary", "plus");
    const rename = button(
      "Rename page function",
      () =>
        ask("rename", "Rename page function", (panel) => {
          const name = input(panel, "New page function", model.name);
          panel.append(
            el(
              "p",
              "note",
              "The route stays the same. Check imports and callers outside this directory.",
            ),
          );
          return () => ({ name: name.value });
        }),
      "secondary",
      "code",
    );
    const helpers = catalog.filter(
      (t) => t.file === model.settings && !t.surfaces.length,
    );
    if (
      helpers.length &&
      [...tree.values()].some((t) => t.node.kind === "opaque")
    ) {
      body.append(
        button(
          "Repair shared form",
          () =>
            ask("repair_form_section", "Repair shared form", (panel) => {
              panel.append(
                el(
                  "p",
                  "note",
                  "If a writer input was renamed in Python, update its clear and focus settings across every verified use. Review the writer, permissions and all pages before saving.",
                ),
              );
              const label = el("label", "prop-heading", "Python helper");
              const choice = el("select");
              choice.add(new Option("Choose a function", ""));
              for (const helper of helpers)
                choice.add(new Option(helper.name, helper.name));
              label.append(choice);
              panel.append(label);
              const old = input(panel, "Missing input name", "");
              const replacement = input(panel, "New input name", "");
              return () => ({
                section: choice.value,
                old: old.value.trim(),
                new: replacement.value.trim(),
              });
            }),
          "secondary",
          "diff",
        ),
      );
    }
    if (model.field_repairs?.length)
      body.append(button("Repair form references", repair, "primary", "diff"));
    if (model.site_repair) body.append(el("p", "warning", model.site_error));
    else if (model.shared && model.sections?.length)
      body.append(
        button("Insert shared section", insert, "secondary", "section"),
      );
    else if (!model.shared && (!model.readonly || model.actor))
      body.append(button("Insert component", insert, "secondary", "plus"));
    if (model.site_routes?.length)
      body.append(
        button(
          "Site appearance",
          () =>
            appearance({
              model,
              dialog,
              buttons,
              back: show,
              preview: previewSite,
              reviewOperation,
            }),
          "secondary",
          "desktop",
        ),
      );
    else if (model.site_error)
      body.append(el("p", "warning", model.site_error));
    else if (model.site_unavailable)
      body.append(el("p", "note", model.site_unavailable));
    if (model.site_repair) {
      buttons.append(button("Cancel", close, "secondary"));
      return;
    }
    body.append(route, rename, duplicate, add);
    const tables = [...tree.values()].filter((t) => t.node.kind === "table");
    if (!model.shared && tables.length)
      body.append(
        button(
          "Change table refresh",
          () =>
            ask("connect", "Change table refresh", (panel) => {
              const table = el("select"),
                binding = el("select");
              table.setAttribute("aria-label", "Table");
              binding.setAttribute("aria-label", "Refresh after");
              for (const t of tables)
                table.add(new Option(t.node.target + " · " + t.key, t.key));
              if (tree.get(selection)?.node.kind === "table")
                table.value = selection;
              binding.add(new Option("Disconnect", ""));
              for (const { node } of tree.values())
                if (node.kind === "form" && node.binding)
                  binding.add(
                    new Option(node.binding + ".success", node.binding),
                  );
              table.onchange = () => {
                binding.value =
                  tree
                    .get(table.value)
                    .node.properties.refresh_on?.value.split(".")[0] ?? "";
              };
              table.onchange();
              panel.append(
                el("span", "prop-heading", "Table"),
                table,
                el("span", "prop-heading", "Refresh after"),
                binding,
                el(
                  "p",
                  "note",
                  "A successful form submission can trigger a read. This leaves polling and permissions unchanged.",
                ),
              );
              return () => ({
                path: tree.get(table.value).path,
                binding: binding.value || null,
              });
            }),
          "secondary",
          "table",
        ),
      );
    body.append(remove);
    buttons.append(button("Cancel", close, "secondary"));
  }
  show();
}

export function showOperation(body, result, showDiff, buttons) {
  const summary = el("div", "change-summary");
  const items = el("ul", "review-block");
  items.tabIndex = 0;
  for (const line of result.review) items.append(el("li", "", line));
  const label = el("label", "ack");
  const ack = el("input");
  ack.type = "checkbox";
  label.append(
    ack,
    document.createTextNode(
      result.body_line && result.files?.length > 1
        ? "I reviewed both files, the unfinished function and the unguarded page route."
        : result.body_line
          ? "I reviewed the function and the change to its file."
          : "I reviewed the affected routes, connections and access rules.",
    ),
  );
  summary.append(el("h3", "", "Access and effects"), items);
  buttons.append(label);
  const file = el("div", "proposed-file");
  const entries = result.files ?? [
    { path: result.settings, diff: result.diff },
  ];
  for (const entry of entries) {
    const heading = el("h3", "", entry.path);
    const diff = showDiff(entry.diff);
    diff.setAttribute("aria-label", "Changes in " + entry.path);
    file.append(heading, diff);
  }
  if (result.html) {
    const example = el("iframe", "example");
    example.title = "Proposed page layout";
    example.setAttribute("sandbox", "");
    if (result.affected?.length) {
      const pages = [
        {
          name: result.name ?? result.page.name,
          file: result.settings,
          html: result.html,
        },
        ...result.affected,
      ];
      const toggle = el("select");
      const field = el("label", "prop-heading", "Preview affected page");
      field.htmlFor = toggle.id = "shared-preview-page";
      const separate = pages.some((p) => p.file && p.file !== result.settings);
      pages.forEach(({ name, file }, i) =>
        toggle.add(
          new Option(separate ? file + " · " + name : name, String(i)),
        ),
      );
      toggle.onchange = () => {
        example.srcdoc = pages[toggle.selectedIndex].html;
      };
      summary.append(field, toggle);
    }
    example.srcdoc = result.html;
    summary.append(example);
  }
  body.replaceChildren(file, summary);
  return ack;
}
