// Use the framework's structured authoring intent for unsaved pages.
// No Python tokens or snippets come from controls.
import { $, el, row, button, icon } from "./controls.js";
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
export function nextBinding(intent, name) {
  const used = new Set(forms(intent.root).map((f) => f.binding));
  const base = name + "_form";
  let i = 2,
    value = base;
  while (used.has(value)) value = base + "_" + i++;
  return value;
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
  if (kind === "heading") return { kind, level: 2, text: "New heading" };
  if (kind === "text") return { kind, text: "New text" };
  return { kind, children: [{ kind: "text", text: "New text" }] };
}

export function palette(catalog, insert) {
  const list = $("palette-list");
  const search = $("palette-filter");
  search.value = "";
  function draw() {
    list.replaceChildren();
    const query = search.value.toLowerCase().trim();
    function add(kind, name, detail, fn) {
      if (!(name + " " + detail + " " + kind).toLowerCase().includes(query))
        return;
      const b = button("", () => insert({ kind, fn }), "component", kind);
      const description = el("div");
      description.append(
        el("span", "tree-label", name),
        el("small", "tree-label", detail),
      );
      b.append(description, icon("plus", 14));
      b.setAttribute(
        "aria-label",
        "Add " + kind + (fn ? " · " + fn.name + " in " + fn.file : ""),
      );
      pointerDrag(b, { kind, fn });
      list.append(b);
    }
    for (const [name, detail] of Object.entries(descriptions))
      add(name, title(name), detail);
    const available = catalog.filter(
      (f) => !f.surfaces.length && !/[\\/]/.test(f.file),
    );
    for (const fn of available) {
      if (list.childElementCount >= 80) {
        list.append(
          el("p", "note", "Narrow the search to see more functions."),
        );
        break;
      }
      add("form", fn.name, fn.file + " · Form", fn);
      if (fn.fields.every((k) => ["limit", "cursor"].includes(k)))
        add("table", fn.name, fn.file + " · Table", fn);
    }
    if (!list.childElementCount)
      list.append(el("p", "note", "No matching components."));
  }
  search.oninput = draw;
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

// Controls change structured choices only. Hug validates every proposal.
export function properties({
  intent,
  actor,
  selection,
  tree,
  block,
  catalog,
  choose,
  update,
  arrange,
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
  if (node.kind === "form") {
    const fn = catalog.find(
      (f) => f.name === node.target.name && f.file === node.target.path,
    );
    const fields = fn.fields;
    edit(
      "button",
      "Button caption",
      node.button,
      null,
      (v) => v || null,
    ).placeholder = "From " + node.target.name;
    basic.append(
      row("Binding", node.binding),
      row("Inputs", fields.join(", ") || "None"),
    );
    if (fields.length) {
      const clear = el("fieldset");
      clear.append(el("legend", "", "Clear on success"));
      const boxes = [];
      for (const name of fields) {
        const c = el("input");
        c.type = "checkbox";
        c.value = name;
        c.checked = node.clear_on_success.includes(name);
        boxes.push(c);
        c.onchange = () => {
          update(
            "clear_on_success",
            boxes.filter((b) => b.checked).map((b) => b.value),
          );
          finish();
        };
        const l = el("label");
        l.append(c, document.createTextNode(name));
        clear.append(l);
      }
      basic.append(clear);
      edit(
        "focus_on_success",
        "Focus on success",
        node.focus_on_success,
        [["", "No target"], ...fields.map((k) => [k, k])],
        (v) => v || null,
      );
    }
  }
  if (node.kind === "table") {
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
