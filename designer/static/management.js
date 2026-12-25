import { el, button, row } from "./controls.js";
import { appearance } from "./site.js";
export function managePage({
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
    if (model.field_repairs?.length)
      body.append(button("Repair form references", repair, "primary", "diff"));
    if (!model.readonly || model.actor)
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
    body.append(route, rename, duplicate, add);
    const tables = [...tree.values()].filter((t) => t.node.kind === "table");
    if (tables.length)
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

export function showOperation(body, result, showDiff) {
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
      result.body_line
        ? "I reviewed the function and the change to its file."
        : "I reviewed the affected routes, connections and access rules.",
    ),
  );
  summary.append(el("h3", "", "Access and effects"), items, label);
  const file = el("div", "proposed-file");
  file.append(el("h3", "", result.settings), showDiff(result.diff));
  if (result.html) {
    const example = el("iframe", "example");
    example.title = "Proposed page layout";
    example.setAttribute("sandbox", "");
    example.srcdoc = result.html;
    summary.insertBefore(example, label);
  }
  body.replaceChildren(file, summary);
  return ack;
}
