// Use the framework's structured authoring intent for unsaved pages.
// No Python tokens or snippets come from controls.
import { $, el, row, button, icon } from "./controls.js";
import { choices, reader } from "./filters.js";
import { address } from "./layout.js";

const descriptions = {
  heading: "Section or page title",
  text: "A line of instructions",
  row: "Place items side by side",
  column: "Stack items vertically",
};
const title = (s) => s[0].toUpperCase() + s.slice(1);
function input(parent, label, value, id, options = null) {
  const group = el("div"),
    l = el("label", "prop-heading", label);
  const control = el(options ? "select" : "input");
  l.htmlFor = control.id = id;
  if (options)
    for (const [key, name] of options) control.add(new Option(name, key));
  control.value = value;
  control.autocomplete = "off";
  group.append(l, control);
  parent.append(group);
  return control;
}
export function access(parent, providers) {
  const select = input(parent, "Page access", "", "new-actor", [
    ["", "No access provider"],
    ...providers.map((p) => [
      String(p.target),
      p.name + " · " + p.file + ":" + p.line,
    ]),
  ]);
  const hint = el("p", "note");
  parent.append(hint);
  select.onchange = () => {
    hint.textContent = select.value
      ? "Check that the provider authenticates each request and raises PermissionError on denial. Verify access to every action and reader."
      : "Anyone who can reach this page may submit its forms and read its tables." +
        (providers.length
          ? ""
          : " No matching identity function was found in the selection.");
  };
  select.onchange();
  return () => {
    if (select.value === "") return undefined;
    const selected = providers.find((p) => String(p.target) === select.value);
    if (!selected) throw Error("Choose the identity provider again.");
    return { path: selected.file, name: selected.name };
  };
}
export function createForm(parent, entry = null) {
  const heading = input(parent, "Page heading", "Welcome", "new-heading");
  const file = input(
    parent,
    entry ? "Existing Python file" : "New Python file",
    entry ?? "app.py",
    "new-file",
  );
  file.readOnly = Boolean(entry);
  const name = input(
    parent,
    "Page function",
    entry ? "archive" : "home",
    "new-name",
  );
  const route = input(parent, "Route", entry ? "/archive" : "/", "new-route");
  parent.append(
    el(
      "p",
      "note",
      "Review the proposed Python, imports and access before saving. Running the app is separate.",
    ),
  );
  heading.select();
  return () => ({
    kind: "create_page",
    path: file.value.trim(),
    name: name.value.trim(),
    route: route.value.trim(),
    root: {
      kind: "column",
      children: [{ kind: "heading", level: 1, text: heading.value }],
    },
  });
}

export function locate(intent, key) {
  return address(key).reduce(
    (node, index) => node.children[index],
    intent.root,
  );
}
function forms(root) {
  const found = [];
  function visit(node) {
    if (node.kind === "form") found.push(node);
    node.children?.forEach(visit);
  }
  visit(root);
  return found;
}
function nextBinding(intent, name) {
  return uniqueBinding(new Set(forms(intent.root).map((f) => f.binding)), name);
}
function uniqueBinding(used, name) {
  const base = name + "_form";
  let i = 2,
    value = base;
  while (used.has(value)) value = base + "_" + i++;
  return value;
}
// Keep external event targets for comparison, without sample input.
export function copyLayer(intent, key) {
  const node = structuredClone(locate(intent, key));
  const writers = new Map(forms(intent.root).map((f) => [f.binding, f.target]));
  return { node, writers };
}
export function pasteLayer(intent, clip) {
  const node = structuredClone(clip.node);
  const current = new Map(forms(intent.root).map((f) => [f.binding, f.target]));
  const used = new Set(current.keys());
  const aliases = new Map();
  for (const form of forms(node)) {
    const fresh = uniqueBinding(used, form.target.name);
    used.add(fresh);
    aliases.set(form.binding, fresh);
    form.binding = fresh;
  }
  function reconnect(item) {
    const event = item.refresh_on;
    if (event && aliases.has(event)) item.refresh_on = aliases.get(event);
    else if (event) {
      const before = clip.writers.get(event),
        after = current.get(event);
      if (
        !before ||
        !after ||
        before.path !== after.path ||
        before.name !== after.name
      )
        throw Error(
          "The copied table’s refresh source changed. Copy it again with the form.",
        );
    }
    item.children?.forEach(reconnect);
  }
  reconnect(node);
  return node;
}
export function canTransfer(tree, from, to) {
  const entry = tree.get(from);
  return (
    entry?.parent &&
    to !== entry.parent &&
    from !== to &&
    !to.startsWith(from + ".") &&
    tree.get(entry.parent).node.children.length > 1 &&
    ["column", "row"].includes(tree.get(to)?.node.kind)
  );
}
// The insertion position is a gap in the layout before removing the source.
export function transfer(intent, tree, key, to, position) {
  const { parent, index } = tree.get(key);
  if (parent !== to && !canTransfer(tree, key, to)) return;
  const target = locate(intent, to);
  let at = position ?? target.children.length;
  if (parent === to) {
    if (at > index) at--;
    if (at === index) return;
  }
  const [node] = locate(intent, parent).children.splice(index, 1);
  target.children.splice(at, 0, node);
  // Removing a preceding sibling may have moved the destination.
  const path = address(to);
  const depth = address(parent).length;
  if (to.startsWith(parent + ".") && path[depth] > index) path[depth]--;
  return [0, ...path, at].join(".");
}
export function makeComponent(kind, intent, fn, columns) {
  if (kind === "form")
    return {
      kind,
      target: { path: fn.file, name: fn.name },
      binding: nextBinding(intent, fn.name),
      button: null,
      clear_on_success: [],
      focus_on_success: null,
    };
  if (kind === "table")
    return {
      kind,
      target: { path: fn.file, name: fn.name },
      columns,
      page_size: 20,
      refresh_on: null,
      refresh_every: null,
    };
  if (kind === "link") return { kind, path: fn.route, label: title(fn.name) };
  if (kind === "heading") return { kind, level: 2, text: "New heading" };
  if (kind === "text") return { kind, text: "New text" };
  return { kind, children: [{ kind: "text", text: "New text" }] };
}

function selectable(fn) {
  return !fn.standalone_only && !fn.surfaces.length && !/[\\/]/.test(fn.file);
}

export function palette(
  catalog,
  insert,
  sections = null,
  routes = [],
  mounts = [],
) {
  const list = $("palette-list");
  const search = $("palette-filter");
  search.value = "";
  const pageSize = 8;
  function draw(offset = 0, focus = false) {
    let matches = 0;
    list.replaceChildren();
    const query = search.value.toLowerCase().trim();
    function add(kind, name, detail, fn) {
      if (
        ![
          name,
          detail,
          kind,
          fn?.help,
          ...(fn?.parameters ?? []).flatMap((p) => [p.name, p.help]),
        ]
          .join(" ")
          .toLowerCase()
          .includes(query)
      )
        return;
      const position = matches++;
      if (position < offset || position >= offset + pageSize) return;
      const b = button("", () => insert({ kind, fn }), "component", kind);
      const description = el("div");
      description.append(
        el("span", "tree-label", name),
        el("small", "tree-label", detail),
      );
      b.append(description, icon("plus", 14));
      b.setAttribute(
        "aria-label",
        "Add " +
          kind +
          (fn ? " · " + fn.name + (fn.file ? " in " + fn.file : "") : ""),
      );
      pointerDrag(b, { kind, fn });
      list.append(b);
    }
    if (sections) {
      for (const s of sections) {
        add(
          "section",
          s.name,
          s.reader || s.writer
            ? (s.writer ? "Form · " : "Table · ") +
                (s.writer || s.reader).target +
                " · " +
                s.root.children[1].fields.join(", ")
            : s.help ||
                s.parameters.map((p) => p.name).join(", ") ||
                "Shared text",
          s,
        );
      }
    } else
      for (const [name, detail] of Object.entries(descriptions))
        add(name, title(name), detail);
    if (mounts.length) add("image", "Image", "Existing public asset");
    for (const route of routes)
      add(
        "link",
        route.name,
        route.route + (route.guarded ? " · Guarded page link" : " · Page link"),
        route,
      );
    const available = catalog.filter(selectable);
    for (const fn of available) {
      add("form", fn.name, fn.file + " · Form", fn);
      if (reader(fn)) add("table", fn.name, fn.file + " · Table", fn);
    }
    if (!list.childElementCount)
      list.append(el("p", "note", "No matching components."));
    if (matches > pageSize) {
      const pager = el("div", "row");
      const previous = button(
        "Previous",
        () => draw(offset - pageSize, true),
        "secondary",
      );
      const next = button(
        "Next",
        () => draw(offset + pageSize, true),
        "secondary",
      );
      previous.setAttribute("aria-label", "Previous components");
      next.setAttribute("aria-label", "Next components");
      previous.disabled = offset === 0;
      next.disabled = offset + pageSize >= matches;
      const range = el(
        "p",
        "note",
        offset +
          1 +
          "–" +
          Math.min(offset + pageSize, matches) +
          " of " +
          matches,
      );
      range.setAttribute("role", "status");
      pager.append(previous, next);
      list.append(range, pager);
    }
    if (focus) list.querySelector(".component")?.focus();
  }
  search.oninput = () => draw();
  draw();
}

// Native drag events can disappear when the pointer enters a sandboxed
// iframe. Keep the choice on the originating button and hit-test the
// visible canvas using CSS pixels in the preview's own coordinate system.
const destinations = new WeakMap();

export function dropTarget(doc, insert) {
  destinations.set(doc, insert);
}

function pointerDrag(button, choice) {
  let start, marked, moved;
  const activate = button.onclick;
  button.onclick = (e) => {
    if (!moved || !e.detail) activate(e);
  };
  button.style.touchAction = "pan-y";
  button.onpointerdown = (e) => {
    if (!e.isPrimary || e.button !== 0) return;
    moved = false;
    start = e;
    button.focus({ preventScroll: true });
    button.setPointerCapture(e.pointerId);
  };
  function find(e) {
    const frame = $("preview");
    const doc = frame.contentDocument;
    const { clientX: x, clientY: y } = e;
    if (!destinations.has(doc) || document.elementFromPoint(x, y) !== frame)
      return;
    const rect = frame.getBoundingClientRect();
    return doc
      .elementFromPoint(
        ((x - rect.left) * frame.clientWidth) / rect.width,
        ((y - rect.top) * frame.clientHeight) / rect.height,
      )
      ?.closest("[data-hug-node]");
  }
  function clear() {
    marked?.classList.remove("drop");
    marked = start = null;
  }
  button.onpointermove = (e) => {
    if (start?.pointerId !== e.pointerId) return;
    if (
      !moved &&
      Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY) < 5
    )
      return;
    moved = true;
    marked?.classList.remove("drop");
    marked = find(e);
    marked?.classList.add("drop");
  };
  button.onpointerup = (e) => {
    if (start?.pointerId !== e.pointerId) return;
    const target = moved && find(e);
    clear();
    if (target)
      destinations.get(target.ownerDocument)(choice, target.dataset.hugNode);
  };
  button.onlostpointercapture = clear;
  button.onkeydown = (e) => {
    if (e.key === "Escape" && start) {
      moved = true;
      clear();
    }
  };
}

// Controls change structured choices only. hug validates every proposal.
export function properties({
  editImage,
  routes,
  intent,
  actor,
  selection,
  tree,
  block,
  catalog,
  choose,
  update,
  arrange,
  clipboard,
  finish,
}) {
  const node = locate(intent, selection);
  const entry = tree.get(selection);
  const basic = block();
  const header = el("div", "selection");
  const summary = el("div");
  summary.append(
    el("h3", "", title(node.kind)),
    el("code", "", node.target?.name ?? intent.name),
  );
  header.append(icon(node.kind, 20), summary);
  basic.append(header);
  function edit(
    prop,
    label,
    value = node[prop],
    options = null,
    parse = (v) => v,
  ) {
    const field = input(basic, label, value ?? "", "prop-" + prop, options);
    const set = () => update(prop, parse(field.value));
    if (options) field.onchange = set;
    else field.oninput = set;
    field.onblur = finish;
    return field;
  }
  if (node.kind === "image") {
    basic.append(
      row("Image file", node.path),
      row("Text alternative", node.alt || "Decorative"),
      button("Edit image", editImage, "secondary", "image"),
    );
  }
  if (node.kind === "link") {
    edit("label", "Link text");
    edit(
      "path",
      "Destination page",
      node.path,
      routes.map((r) => [
        r.route,
        r.name + " · " + r.route + (r.guarded ? " · Guarded" : ""),
      ]),
    );
    basic.append(
      el(
        "p",
        "note",
        "Everyone viewing this page can see the address. Check the destination’s access policy.",
      ),
    );
  }
  if (node.kind === "heading" || node.kind === "text")
    edit("text", title(node.kind));
  if (node.kind === "heading")
    edit(
      "level",
      "Level",
      node.level,
      [1, 2, 3, 4, 5, 6].map((n) => [n, "Heading " + n]),
      Number,
    );
  // Refresh can retire a function without changing the user's draft.
  // Match the original file and name only. Keep structural actions available.
  const fn =
    node.target &&
    catalog.find(
      (f) =>
        f.name === node.target.name &&
        f.file === node.target.path &&
        selectable(f),
    );
  if (node.target && (!fn || (node.kind === "table" && !reader(fn)))) {
    const warning = el(
      "p",
      "warning",
      node.target.name +
        " in " +
        node.target.path +
        " is unavailable. Restore the function and refresh the list, or remove this layer and add another.",
    );
    warning.setAttribute("role", "alert");
    basic.append(warning);
  } else if (node.kind === "form") {
    const fields = fn.success_inputs ?? fn.fields;
    edit(
      "button",
      "Button caption",
      node.button,
      null,
      (v) => v || null,
    ).placeholder = "From " + node.target.name;
    basic.append(
      row("Binding", node.binding),
      row("Inputs", fn.fields.join(", ") || "None"),
    );
    const missing = node.clear_on_success.filter(
      (name) => !fields.includes(name),
    );
    const focus = node.focus_on_success;
    const missingFocus = focus && !fields.includes(focus);
    if (fields.length || missing.length || missingFocus) {
      const clear = el("fieldset");
      clear.append(el("legend", "", "Clear on success"));
      const boxes = [];
      for (const name of [...fields, ...missing]) {
        const unavailable = missing.includes(name);
        const c = el("input");
        c.type = "checkbox";
        c.value = name;
        c.checked = node.clear_on_success.includes(name);
        boxes.push(c);
        c.onchange = () => {
          if (unavailable) c.disabled = true;
          update(
            "clear_on_success",
            boxes.filter((b) => b.checked).map((b) => b.value),
          );
          finish();
        };
        const l = el("label");
        l.append(
          c,
          document.createTextNode(unavailable ? name + " (unavailable)" : name),
        );
        clear.append(l);
      }
      basic.append(clear);
      const options = [["", "No target"], ...fields.map((k) => [k, k])];
      if (missingFocus) options.push([focus, focus + " (unavailable)"]);
      const select = edit(
        "focus_on_success",
        "Focus on success",
        focus,
        options,
        (v) => v || null,
      );
      if (missingFocus) select.options[select.length - 1].disabled = true;
    }
  } else if (node.kind === "table") {
    if (fn.filters?.length || node.filters?.length)
      choices(basic, fn.filters ?? [], node.filters ?? [], (names) => {
        update("filters", names);
        finish();
      });
    edit("columns", "Public columns", node.columns.join(", "), null, (v) =>
      v.split(",").map((k) => k.trim()),
    );
    edit("page_size", "Rows per page", node.page_size, null, Number).type =
      "number";
    const options = forms(intent.root).map((f) => [
      f.binding,
      f.binding + ".success",
    ]);
    edit(
      "refresh_on",
      "Refresh after",
      node.refresh_on,
      [["", "No connection"], ...options],
      (v) => v || null,
    );
    edit(
      "refresh_every",
      "Refresh interval in seconds",
      node.refresh_every,
      null,
      (v) => (v ? Number(v) : null),
    ).type = "number";
  }
  if (node.target)
    basic.append(
      el(
        "p",
        "note",
        "This imports " +
          node.target.path +
          " when run. Check permissions and side effects in Python.",
      ),
    );
  const group = node.children ? selection : entry.parent;
  const siblings = locate(intent, group).children;
  const location = block();
  location.append(el("h3", "", "Insert into " + tree.get(group).node.kind));
  const where = input(
    location,
    "Position",
    node.children ? siblings.length : entry.index + 1,
    "at",
    [
      ...siblings.map((_, i) => [
        i,
        "Before " + tree.get(group + "." + i).title,
      ]),
      [siblings.length, "At end"],
    ],
  );
  where.title = "Choose a component from the Insert panel";
  const clip = el("div", "row");
  if (entry.parent) {
    const cut = button("Cut", () => arrange("cut"), "secondary");
    cut.disabled = locate(intent, entry.parent).children.length === 1;
    clip.append(
      cut,
      button("Copy", () => arrange("copy"), "secondary"),
    );
  }
  if (clipboard)
    clip.append(
      button(
        "Paste " + clipboard.node.kind,
        () => arrange("paste"),
        "secondary",
      ),
    );
  if (clipboard?.cut) {
    location.append(
      el(
        "p",
        "note",
        "Paste to move the " +
          clipboard.node.kind +
          ". Press Esc in Layers to cancel.",
      ),
    );
    clip.append(button("Cancel cut", () => arrange("cancel-cut"), "secondary"));
  }
  if (clip.childElementCount) location.append(clip);
  if (entry.parent) {
    const order = block();
    const actions = el("div", "row");
    const last = locate(intent, entry.parent).children.length - 1;
    const up = button(
      "Move up",
      () => arrange("move", entry.index - 1),
      "secondary",
      "up",
    );
    const down = button(
      "Move down",
      () => arrange("move", entry.index + 1),
      "secondary",
      "lower",
    );
    up.disabled = !entry.index;
    down.disabled = entry.index === last;
    actions.append(up, down);
    const tools = el("div", "row");
    const remove = button("Remove", () => arrange("remove"), "secondary");
    remove.disabled = last === 0;
    tools.append(
      button("Duplicate", () => arrange("duplicate"), "secondary"),
      remove,
    );
    const places = [...tree.keys()].filter((to) =>
      canTransfer(tree, selection, to),
    );
    if (places.length) {
      const destination = input(order, "Move into", "", "move-into", [
        ["", "Choose a group"],
        ...places.map((to) => [to, tree.get(to).title + " · " + to]),
      ]);
      const action = button(
        "Move to end",
        () => arrange("transfer", destination.value),
        "secondary",
      );
      action.disabled = true;
      destination.onchange = () => {
        action.disabled = !destination.value;
      };
      order.append(action);
    }
    const wrap = el("div", "row");
    for (const kind of ["row", "column"])
      wrap.append(
        button(
          "Wrap in " + kind,
          () => arrange("wrap", kind),
          "secondary",
          kind,
        ),
      );
    order.append(
      el("h3", "", "Arrange"),
      actions,
      tools,
      wrap,
      button("Select parent", () => choose(entry.parent), "secondary", "up"),
    );
  }
  const page = block();
  page.append(
    el("h3", "", "New page"),
    row("File", intent.path),
    row("Route", intent.route),
    row(
      "Page access",
      actor ? actor.path + " · " + actor.name : "No access provider",
    ),
    el("p", "note", "Review the proposed Python and access before saving."),
  );
}
