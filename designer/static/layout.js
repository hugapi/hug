// Addresses refer to the current hug preview. A structural edit always
// waits for a new inspection before permitting the next move.
import { el, button, row, icon } from "./controls.js";

const titles = {
  heading: "Heading",
  text: "Text",
  row: "Row",
  column: "Column",
  form: "Form",
  table: "Table",
  section: "Shared section",
  table_section: "Shared table",
  form_section: "Shared form",
  link: "Page link",
  image: "Image",
  opaque: "Read-only section",
};
export const address = (key) => key.split(".").slice(1).map(Number);
const movable = (node) => node.kind === "text" || node.kind === "heading";
const container = (node) => node.kind === "column" || node.kind === "row";
const get = (node, key) => node.properties[key]?.value;

export function sectionDetails(panel, { reader, writer, root }) {
  if (writer) {
    const form = root.children[1];
    panel.append(
      row(
        "Writer",
        writer.target +
          " · " +
          writer.path +
          (writer.line ? ":" + writer.line : ""),
      ),
      row("Inputs", form.fields.join(", ")),
      row("Form key", get(form, "key")),
    );
    for (const [key, label] of [
      ["button", "Submit"],
      ["clear_on_success", "Clear on success"],
      ["focus_on_success", "Focus on success"],
    ])
      if (get(form, key)) panel.append(row(label, get(form, key)));
    panel.append(
      el(
        "p",
        "note",
        writer.receives_actor
          ? "The writer receives the current account as _actor. Check permissions and side effects before running the app."
          : "The writer receives no account. Check who can submit and what the action changes.",
      ),
    );
    return;
  }
  if (!reader) return;
  const table = root.children[1];
  panel.append(
    row(
      "Reader",
      reader.target +
        " · " +
        reader.path +
        (reader.line ? ":" + reader.line : ""),
    ),
    row("Columns", table.fields.join(", ")),
    row("Table key", get(table, "key")),
  );
  if (get(table, "filters"))
    panel.append(row("Filters", get(table, "filters")));
  if (get(table, "page_size"))
    panel.append(row("Rows per page", get(table, "page_size")));
  panel.append(
    el(
      "p",
      "note",
      reader.receives_actor
        ? "The reader receives the current account as _actor. Check which rows it allows before running the app."
        : "The reader receives no account. Check that its rows are appropriate for everyone admitted to this page.",
    ),
  );
}

export function layers(root) {
  const list = new Map();
  function visit(node, key, parent) {
    const title =
      get(node, "text") ||
      get(node, "label") ||
      get(node, "alt") ||
      (node.kind === "image" && get(node, "path")) ||
      get(node, "button") ||
      get(node, "section") ||
      node.target ||
      titles[node.kind];
    const path = address(key);
    const index = path.at(-1);
    list.set(key, {
      node,
      title,
      key,
      parent,
      path,
      index,
      movable: Boolean(parent && movable(node)),
    });
    node.children.forEach((child, i) => visit(child, key + "." + i, key));
  }
  visit(root, "0", null);
  // Relationships use the local event binding. Repeated controls can
  // reference the same Python function without sharing events.
  const owners = new Map();
  for (const entry of list.values()) {
    const { node } = entry;
    if (node.kind !== "form" || !node.binding) continue;
    const event = node.binding + ".success";
    owners.set(event, owners.has(event) ? null : entry);
  }
  if (owners.size)
    for (const reader of list.values()) {
      if (reader.node.kind !== "table") continue;
      for (const effect of ["refresh_on", "invalidate_on"]) {
        const writer = owners.get(get(reader.node, effect));
        if (!writer) continue;
        (writer.links ??= new Map()).set(reader.key, effect);
        (reader.links ??= new Map()).set(writer.key, effect);
      }
    }
  return list;
}

function displayOnly(node) {
  return (
    movable(node) ||
    (container(node) &&
      !node.properties.key &&
      node.children.every(displayOnly))
  );
}
function hasSharedText(node) {
  return Boolean(node.properties.text) || node.children.some(hasSharedText);
}

export function inspectPage({
  model,
  tree,
  selection,
  editing,
  pending,
  insert,
  relocate,
  savedLayer,
  clip,
  extract,
  changeKey,
  changeTable,
  changeLink,
  changeImage,
  changeFilters,
  changeSuccess,
  followSection,
  sectionSource,
  editSection,
  reviewOperation,
  enable,
  block,
  choose,
  change,
  move,
  finish,
}) {
  const { node, parent, index, path } = tree.get(selection);
  const { kind, properties } = node;
  const info = block();
  const header = el("div", "selection");
  const summary = el("div");
  summary.append(
    el("h3", "", titles[kind]),
    el(
      "code",
      "",
      get(node, "section") ||
        get(node, "path") ||
        node.binding ||
        node.target ||
        model.name + " " + (model.page.route ?? ""),
    ),
  );
  header.append(icon(kind, 20), summary);
  info.append(header);
  if (kind === "image") {
    info.append(
      row("Text alternative", get(node, "alt") || "Decorative"),
      el(
        "p",
        "note",
        "No file loaded. The page guard does not protect files in a public asset mount.",
      ),
    );
    if (
      !pending &&
      !editing &&
      !model.site_repair &&
      model.asset_prefixes?.length &&
      (!model.readonly || model.actor)
    )
      info.append(button("Edit image", changeImage, "primary", "image"));
  }
  if (kind === "link") {
    const destination = get(node, "path");
    const route = model.site_routes?.find((r) => r.route === destination);
    info.append(
      row("Link text", get(node, "label")),
      row("Destination", route?.name ?? "Check in Python"),
      el(
        "p",
        "note",
        route?.guarded
          ? "The destination declares a provider. Anyone viewing this page can see the address. Check access at the destination."
          : "The preview stays on this page. Review access in Python before sharing the address.",
      ),
    );
  }
  if (
    kind === "link" &&
    !pending &&
    !editing &&
    !model.site_repair &&
    model.site_routes?.length &&
    (!model.readonly || model.actor)
  )
    info.append(button("Edit page link", changeLink, "primary", "link"));
  const sourceControl = model.controls?.find(
    (c) => c.node.join(".") === path.join("."),
  );
  if (sourceControl) {
    info.append(
      row("Python", sourceControl.path + ":" + sourceControl.line),
      row(
        "Account",
        sourceControl.receives_actor ? "Passed as _actor" : "Shared function",
      ),
      el(
        "p",
        "note",
        sourceControl.receives_actor
          ? "Check how this function uses the account to limit access."
          : "This function receives no account. Check that its data is appropriate for everyone admitted to this page.",
      ),
    );
  }
  const sharedSection = ["section", "table_section", "form_section"].includes(
    kind,
  );
  if (sharedSection) {
    const name = get(node, "section");
    const definition = model.sections?.find((s) => s.name === name);
    info.append(
      el(
        "p",
        "note",
        definition?.parameters.length
          ? "Each use has its own inputs. Text in the Python definition is shared."
          : "This page uses a shared Python function. Changes to its contents affect every page that uses it.",
      ),
    );
    if (definition) {
      info.append(row("Definition", model.settings + ":" + definition.line));
      if (!model.create && !pending)
        info.append(
          button(
            "View section source",
            () => sectionSource(name),
            "secondary",
            "code",
          ),
        );
      sectionDetails(info, definition);
      if (definition.help) info.append(el("p", "note", definition.help));
      if (definition.parameters.length) {
        const local = block();
        local.append(el("h3", "", "This use"));
        for (const { name } of definition.parameters) {
          const value = get(node, "arg." + name);
          local.append(
            row(name, value.length > 120 ? value.slice(0, 120) + "…" : value),
          );
        }
        if (!pending && !model.site_error)
          local.append(
            button(
              "Edit this use",
              () => editSection(definition, tree.get(selection)),
              "primary",
              "text",
            ),
          );
      }
      if (pending)
        info.append(
          el(
            "p",
            "note",
            "Save or undo local edits before changing shared text.",
          ),
        );
      else if (
        !definition.reader &&
        !definition.writer &&
        hasSharedText(definition.root) &&
        !definition.partial &&
        !model.site_repair
      )
        info.append(
          button(
            "Edit shared text",
            () => editSection(definition),
            definition.parameters.length ? "secondary" : "primary",
            "text",
          ),
        );
      else if (
        !definition.reader &&
        !definition.writer &&
        hasSharedText(definition.root)
      )
        info.append(
          el(
            "p",
            "note",
            model.site_repair
              ? "Repair navigation before editing this text."
              : "Open the full file to review all pages using this section.",
          ),
        );
      const uses = block();
      uses.append(el("h3", "", "Uses in this selection"));
      for (const use of definition.uses) {
        const key = [0, ...use.path].join(".");
        const title = use.page + " · " + key;
        if (use.page === model.name && key === selection)
          uses.append(row("Here", title));
        else if (pending) uses.append(row("Also used in", title));
        else
          uses.append(
            button(
              title,
              () => followSection(use.page, key, name),
              "secondary",
              "right",
            ),
          );
      }
    } else
      info.append(
        el(
          "p",
          "note",
          "Open the file to inspect the shared definition and other uses.",
        ),
      );
  }
  if (model.site_error) info.append(el("p", "note", model.site_error));
  if (model.readonly) {
    if (!sharedSection || !model.shared)
      info.append(el("p", model.shared ? "note" : "warning", model.readonly));
    if (model.edit_display && !editing && !sharedSection)
      info.append(button("Edit display text", enable, "primary", "code"));
    else if (editing && !sharedSection)
      info.append(
        el(
          "p",
          "note",
          "Editing captions, headings and text. Check the Python diff before saving.",
        ),
      );
  } else if (!editing) {
    info.append(
      el(
        "p",
        "note",
        "Inspect this page without running it. Editing a layout changes Python after you review and save.",
      ),
      button("Edit layout", enable, "primary", "code"),
    );
  } else {
    info.append(
      el(
        "p",
        "note",
        "Editing " +
          model.settings +
          " · Review the Python diff before saving.",
      ),
    );
  }
  if (
    !editing &&
    !model.site_repair &&
    (model.shared ? model.sections?.length : !model.readonly || model.actor)
  )
    info.append(
      button(
        model.shared ? "Insert shared section" : "Insert component",
        insert,
        "secondary",
        "plus",
      ),
    );
  if (savedLayer && kind !== "opaque" && (parent || clip)) {
    const actions = block();
    actions.append(el("h3", "", "Reuse on this page"));
    if (parent) {
      const pair = el("div", "row");
      pair.append(
        button("Copy", () => savedLayer("copy"), "secondary"),
        button("Duplicate", () => savedLayer("duplicate"), "secondary"),
      );
      actions.append(pair);
    }
    if (clip) {
      const message = el(
        "p",
        "note",
        "Copied " + clip.title + " · " + clip.key,
      );
      message.setAttribute("role", "status");
      actions.append(
        message,
        button(
          container(node) ? "Paste inside" : "Paste after",
          () => savedLayer("paste"),
          "secondary",
        ),
      );
    }
    if (parent && !model.actor && container(node) && displayOnly(node))
      actions.append(
        button("Create reusable section", extract, "secondary", "code"),
      );
  }
  const canMove =
    !model.shared &&
    !editing &&
    (!model.readonly || model.actor) &&
    parent &&
    tree.get(parent).node.children.length > 1;
  if (canMove)
    info.append(button("Move component", relocate, "secondary", "right"));
  if (
    canMove &&
    (kind === "form" ||
      kind === "table" ||
      kind === "link" ||
      kind === "image" ||
      movable(node))
  ) {
    const invalidated =
      kind === "form" &&
      node.binding &&
      [...tree.values()].some(
        ({ node: other }) =>
          other.kind === "table" &&
          get(other, "invalidate_on") === node.binding + ".success",
      );
    const linked =
      kind === "form" &&
      node.binding &&
      [...tree.values()].some(
        ({ node: other }) =>
          other.kind === "table" &&
          get(other, "refresh_on") === node.binding + ".success",
      );
    if (
      kind === "table" &&
      (get(node, "refresh_on") || get(node, "invalidate_on"))
    )
      info.append(
        el(
          "p",
          "note",
          get(node, "invalidate_on")
            ? "Remove the invalidation link in Python before removing this table."
            : "Disconnect the table refresh in Manage page before removing this table.",
        ),
      );
    else if (invalidated)
      info.append(
        el(
          "p",
          "note",
          "Remove the invalidation link in Python before removing this form.",
        ),
      );
    else if (linked)
      info.append(
        el(
          "p",
          "note",
          "Disconnect the table refresh in Manage page before removing this form.",
        ),
      );
    else
      info.append(
        button(
          "Remove component",
          () => reviewOperation({ kind: "remove_component", path }),
          "secondary",
          "close",
        ),
      );
  }
  const hint = model.connection_hints?.find(
    (item) => item.table.join(".") === path.join("."),
  );
  if (hint && !editing) {
    const suggestion = block();
    suggestion.append(
      el("h3", "", "Possible refresh"),
      el("p", "note", hint.explanation),
      button(
        "Review " + hint.form + ".success",
        () =>
          reviewOperation({
            kind: "connect",
            binding: hint.form,
            path: hint.table,
          }),
        "secondary",
        "diff",
      ),
    );
  }
  function property(op, label, placeholder) {
    const entry = el("div");
    const l = el("label", "prop-heading", label);
    const input = el(op === "level" ? "select" : "input");
    l.htmlFor = input.id = "prop-" + op;
    if (op === "level") {
      for (let i = 1; i <= 6; i++) input.add(new Option("Heading " + i, i));
      input.value = get(node, op) ?? "1";
      input.onchange = () =>
        change({ op, path, value: Number(input.value) }, selection, op);
    } else {
      input.placeholder = placeholder;
      input.value = get(node, op) ?? "";
      input.autocomplete = "off";
      input.oninput = () =>
        change({ op, path, value: input.value }, selection, op);
    }
    input.onblur = finish;
    entry.append(l, input);
    info.append(entry);
  }
  if (editing) {
    if (movable(node)) property("text", titles[kind], "Enter text");
    if (kind === "heading") property("level", "Level");
    if (kind === "form")
      property("button", "Button caption", "From " + node.target);
  } else if (movable(node)) {
    info.append(row("Text", get(node, "text")));
    if (kind === "heading")
      info.append(row("Level", get(node, "level") ?? "1"));
  }
  if (editing && !model.actor && !model.shared && (container(node) || parent)) {
    const group = container(node) ? selection : parent;
    const total = tree.get(group).node.children.length;
    const insert = block();
    const where = el("select");
    where.setAttribute("aria-label", "Insert position");
    for (let i = 0; i < total; i++)
      where.add(new Option("Before " + tree.get(group + "." + i).title, i));
    where.add(new Option("At end", total));
    where.value = String(group === parent ? index + 1 : total);
    function add(kind) {
      const at = Number(where.value);
      change(
        {
          op: "insert",
          kind,
          path: address(group),
          at,
          value: kind === "heading" ? "New heading" : "New text",
        },
        group + "." + at,
      );
    }
    const actions = el("div", "row");
    for (const kind of ["heading", "text"])
      actions.append(button(titles[kind], () => add(kind), "secondary", kind));
    insert.append(
      el("h3", "", "Insert into " + tree.get(group).node.kind),
      where,
      actions,
    );
  }
  if (editing && !model.actor && !model.shared && movable(node)) {
    const layout = block();
    layout.append(el("h3", "", "Arrange"));
    if (parent) {
      const last = tree.get(parent).node.children.length - 1;
      const actions = el("div", "row");
      const up = button(
        "Move up",
        () => move(selection, index - 1),
        "secondary",
        "up",
      );
      const down = button(
        "Move down",
        () => move(selection, index + 1),
        "secondary",
        "lower",
      );
      up.disabled = index === 0;
      down.disabled = index === last;
      actions.append(up, down);
      const tools = el("div", "row");
      tools.append(
        button(
          "Duplicate",
          () => change({ op: "duplicate", path }, parent + "." + (index + 1)),
          "secondary",
        ),
        button(
          "Remove",
          () => change({ op: "remove", path }, parent),
          "secondary",
        ),
      );
      layout.append(actions, tools);
    }
    const wrap = el("div", "row");
    for (const kind of ["row", "column"])
      wrap.append(
        button(
          "Wrap in " + kind,
          () => change({ op: "wrap", path, kind }, selection),
          "secondary",
          kind,
        ),
      );
    layout.append(wrap);
  }
  if (kind === "form" || kind === "table") {
    const details = block();
    const form = kind === "form";
    details.append(
      el("h3", "", form ? "On submit" : "Data source"),
      row(form ? "Calls" : "Reads", node.target),
      ...(node.library_target
        ? [row("Library import", node.library_target)]
        : []),
      row(form ? "Inputs" : "Columns", node.fields.join(", ") || "None shown"),
    );
    const labels = {
      key: "Key",
      clear_on_success: "Clear on success",
      focus_on_success: "Focus on success",
      page_size: "Rows per page",
      refresh_every: "Refresh every (s)",
      refresh_on: "Refresh on",
      filters: "Visitor filters",
      invalidate_on: "Mark stale on",
    };
    for (const [prop, label] of Object.entries(labels)) {
      if (properties[prop]) details.append(row(label, get(node, prop)));
    }
    if (!model.shared && !editing && (!model.readonly || model.actor)) {
      if (!pending && !model.site_repair && node.target) {
        if (!form) {
          if (node.fields.length)
            details.append(button("Table options", changeTable, "secondary"));
          if (model.available_filters?.[selection]?.length)
            details.append(button("Table filters", changeFilters, "secondary"));
        } else {
          const inputs = model.success_inputs?.[selection] ?? [];
          const existing = [
            ...(get(node, "clear_on_success")?.split(", ") ?? []),
            get(node, "focus_on_success"),
          ].filter(Boolean);
          if (inputs.length && existing.every((name) => inputs.includes(name)))
            details.append(
              button("Success settings", changeSuccess, "secondary"),
            );
          if (
            inputs.length !== node.fields.length ||
            existing.some((name) => !inputs.includes(name))
          )
            details.append(
              el(
                "p",
                "note",
                "Review nested or unresolved inputs in Python. Only known individual controls can be cleared or focused here.",
              ),
            );
        }
      }
      details.append(button("Component key", changeKey, "secondary", "code"));
    }
    const links = tree.get(selection).links;
    if (links)
      details.append(
        el(
          "p",
          "note",
          "A dashed outline means refresh on success. A dotted outline means mark stale.",
        ),
      );
    for (const [key, effect] of links ?? []) {
      const other = tree.get(key).node;
      const placement = get(other, "key");
      const action =
        effect === "invalidate_on"
          ? form
            ? "On success, mark stale "
            : "Marked stale by "
          : form
            ? "On success, refresh "
            : "After success of ";
      details.append(
        button(
          action + other.target + (placement ? " · " + placement : ""),
          () => choose(key),
          "secondary",
          "right",
        ),
      );
    }
    details.append(
      el(
        "p",
        "note",
        "Bindings and access rules live in Python. This sketch never calls the application.",
      ),
    );
  }
  const source = block();
  source.append(
    el("h3", "", "Page"),
    row("Defined in", model.settings + ":" + model.line),
    row("Route", model.page.route ?? "Unknown"),
  );
  if (model.actor)
    source.append(
      row("Identity provider", model.actor.name),
      row("Provider source", model.actor.path + ":" + model.actor.line),
      el(
        "p",
        "note",
        "Check the provider’s denial path and the access checks in each action.",
      ),
    );
  if (parent)
    source.append(
      button("Select parent", () => choose(parent), "secondary", "up"),
    );
}
