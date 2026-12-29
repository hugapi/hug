import {
  componentKey,
  editLink,
  imageDialog,
  extractSection,
  insertComponent,
  moveComponent,
  publicColumns,
  repairField,
} from "./insert.js";
import {
  clearExample,
  exampleEditor,
  exampleNumber,
  displayNumber,
  numeric,
  repairExample,
  fillExample,
  illustrate,
} from "./examples.js";
import { suggestPage } from "./suggest.js";
import { inspectPreview } from "./checks.js";
import { tableFilters, planDraft } from "./filters.js";
import { tableOptions } from "./table.js";
import { formSuccess } from "./success.js";
import { startFunction } from "./functions.js";
import * as management from "./management.js";
import * as compose from "./compose.js";
import { $, el, icon, button, row } from "./controls.js";
import { inspectPage, layers } from "./layout.js";
import { api } from "./api.js";
import {
  browseProject,
  resolveChoice,
  matchesRegistration,
  setRegistrationChoices,
} from "./project_tree.js";
import {
  formOverview,
  markForm,
  projectLayout,
  renderOverview,
  showScopes,
  visibleEntries,
} from "./overview.js";
const frame = $("preview");
let targets = [],
  target,
  model,
  draft,
  selection,
  undo = [],
  redo = [],
  group = null;
let repaintExample;
let trying = false,
  width = 0,
  zoom = 1,
  timer,
  epoch = 0,
  conflict = false,
  saving = false;
let tree,
  clipboard,
  editing = false,
  arranging = false,
  layoutAttempt = 0;
let fieldsByName = new Map();
let formRows;
const field = (key) => fieldsByName.get(key);
const order = () => draft.order ?? model.defaults.order.value;
const label = (k) =>
  draft.fields?.[k]?.label ?? model.defaults.fields[k].label.value;
const formTitle = () => model.defaults.button.value;
const resultProperties = ["result_label", "result_hint", "wrap_result"];
const caption = () => draft.button ?? model.defaults.button.value;
const equal = (a, b) =>
  a === b ||
  (!!a &&
    !!b &&
    typeof a === "object" &&
    typeof b === "object" &&
    Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every((k) => Object.hasOwn(b, k) && equal(a[k], b[k])));
const dirty = () => model && (model.create || !equal(model.overrides, draft));
const payload = () => ({ target, revision: model.revision, overrides: draft });
function send(mode, data) {
  if (model.attachment)
    return api("manage", {
      ...model.attachment,
      mode,
      digest: data.digest,
      acknowledged: data.acknowledged,
      operation: {
        kind: "attach",
        ...planDraft(data.overrides),
        actor: model.actor,
      },
    });
  if (model.create)
    return api("create", {
      mode,
      ...planDraft(data.overrides),
      actor: model.actor,
      digest: data.digest,
      acknowledged: data.acknowledged,
      remember: data.remember,
    });
  if (model.repair) {
    const { target, revision, overrides, digest } = data;
    const { stale, order } = model.repair;
    if (
      Object.keys(stale).some(
        (k) => !Object.hasOwn(overrides.fields ?? {}, k),
      ) ||
      (order && !overrides.order)
    )
      throw Error(
        "Choose an action for each stale field and saved order before review.",
      );
    return api("repair", {
      target,
      revision,
      mode,
      digest,
      plan: { fields: {}, ...overrides },
    });
  }
  if (!model.page) return api(mode, data);
  const { target, revision, overrides, digest } = data;
  return api("layout", {
    target,
    revision,
    edits: overrides.edits,
    actor: model.actor
      ? { name: model.actor.name, path: model.actor.path }
      : undefined,
    mode,
    digest,
  });
}
function projectPage(result) {
  tree = layers(result.page.root);
  if (!tree.has(selection)) selection = "0";
  display(result.html);
}
function notice(message = "", external = false) {
  if (conflict && !external) return;
  conflict = external;
  enableChecks();
  runLabel();
  $("problem").textContent = message;
  $("compare").hidden = !conflict;
  $("notice").hidden = !message;
}
function controls(saved = false) {
  enableChecks();
  $("manage").disabled = Boolean(dirty() || saving || conflict);
  $("discard").disabled = saving || arranging;
  runLabel();
  $("undo").disabled = !undo.length;
  $("redo").disabled = !redo.length;
  $("review").disabled = !dirty() || saving || arranging;
  $("status").textContent = saved
    ? "Saved"
    : model?.repair
      ? "Repair needed"
      : dirty()
        ? "Unsaved changes"
        : model
          ? "Up to date"
          : "";
  $("status").classList.toggle("dirty", Boolean(dirty()));
}
function remember() {
  return { draft, selection };
}
function edit(fn, key = null) {
  const next = structuredClone(draft);
  fn(next);
  if (next.fields && Object.keys(next.fields).length === 0) delete next.fields;
  if (equal(draft, next)) return;
  if (key === null || group !== key) {
    undo.push(remember());
    if (undo.length > 150) undo.shift();
  }
  group = key;
  redo = [];
  draft = next;
  redraw(key === null);
}
function travel(from, to) {
  if (!from.length) return;
  const focus = document.activeElement.id;
  to.push(remember());
  ({ draft, selection } = from.pop());
  group = null;
  redraw(true);
  if (focus.startsWith("prop-")) $(focus)?.focus();
  else if (!focus) selectedRow()?.focus();
}
function redraw(rebuild) {
  if (model.source_only) return controls();
  if (model.repair) return repairPanel();
  if (model.page) {
    controls();
    if (!model.create && !draft.edits.length) {
      ++epoch;
      clearTimeout(timer);
      projectPage(model);
      outline();
      inspector();
      notice();
      return;
    }
  } else {
    outline();
    controls();
    if (rebuild) inspector();
    else syncOrigins();
  }
  const request = ++epoch;
  const attempt = layoutAttempt;
  clearTimeout(timer);
  timer = setTimeout(
    async () => {
      try {
        const result = await send("preview", payload());
        if (request !== epoch) return;
        // A queued property preview can still refresh the canvas after a
        // failed structural edit. Keep the more recent denial visible.
        if (attempt === layoutAttempt) notice();
        if (model.page) {
          const focus = document.activeElement.id;
          // Rebuilding Layers removes its focused button. Check after the
          // preview arrives so a user who moved elsewhere keeps focus.
          const inLayers = $("tree").contains(document.activeElement);
          projectPage(result);
          outline();
          if (inLayers) selectedRow()?.focus();
          if (rebuild) {
            inspector();
            if (focus?.startsWith("prop-")) $(focus)?.focus();
          }
        } else display(result.html);
      } catch (e) {
        if (request === epoch) notice("Preview out of date. " + e.message);
      }
    },
    rebuild ? 0 : 90,
  );
}
async function changeLayout(
  op,
  nextSelection,
  property = null,
  candidate = null,
) {
  if (!editing || arranging || conflict) return;
  if (property) {
    const key = selection + "." + property;
    edit((next) => {
      if (group === key) next.edits.pop();
      next.edits.push(op);
    }, key);
    return;
  }
  // Avoid speculative index changes. Reject a failed operation without
  // losing prior edits or adding a failed change to the history.
  group = null;
  const before = draft,
    original = model;
  ++layoutAttempt;
  const next = candidate ?? { edits: [...draft.edits, op] };
  arranging = true;
  controls();
  $("properties").inert = true;
  try {
    const result = await send("preview", { ...payload(), overrides: next });
    if (draft !== before || model !== original || conflict) return;
    ++epoch;
    clearTimeout(timer);
    undo.push(remember());
    if (undo.length > 150) undo.shift();
    redo = [];
    draft = next;
    selection = nextSelection;
    if (clipboard?.cut) {
      clipboard = null;
      $("filter").value = "";
    }
    projectPage(result);
    notice();
    outline();
    inspector();
  } catch (e) {
    if (model === original) notice(e.message);
  } finally {
    arranging = false;
    $("properties").inert = false;
    controls();
    if (draft === next) {
      if (op?.op === "insert") $("prop-text")?.select();
      else selectedRow()?.focus();
    }
  }
}
function move(key, index) {
  if (model.create) return arrange("move", index, key);
  if (model.page) {
    const entry = tree.get(key);
    if (
      !model.shared &&
      !editing &&
      entry?.parent &&
      (!model.readonly || model.actor)
    ) {
      const owner = tree.get(entry.parent);
      if (
        index < 0 ||
        index === entry.index ||
        index >= owner.node.children.length
      )
        return;
      return reviewOperation({
        kind: "move_component",
        path: entry.path,
        parent: owner.path,
        index: index + (index > entry.index ? 1 : 0),
      });
    }
    if (
      model.actor ||
      model.shared ||
      !entry?.movable ||
      index < 0 ||
      index === entry.index ||
      index >= tree.get(entry.parent).node.children.length
    )
      return;
    changeLayout(
      { op: "move", path: entry.path, to: index },
      entry.parent + "." + index,
    );
    return;
  }
  const list = order().slice();
  if (index < 0 || index >= list.length || list.indexOf(key) < 0) return;
  const target = list[index];
  if (key === target) return;
  // Move siblings at the first differing segment. All fields below a
  // record share one fieldset and must stay contiguous at every depth.
  const from = key.split(".");
  const to = target.split(".");
  const depth = from.findIndex((name, i) => name !== to[i]);
  const block = (path, at) => {
    if (depth === path.length - 1) return [at, at + 1];
    const prefix = path.slice(0, depth + 1).join(".") + ".";
    let start = at,
      end = at + 1;
    while (list[start - 1]?.startsWith(prefix)) start--;
    while (list[end]?.startsWith(prefix)) end++;
    return [start, end];
  };
  const [first, end] = block(from, list.indexOf(key));
  const [before, after] = block(to, index);
  const moved = list.splice(first, end - first);
  list.splice(first < index ? after - moved.length : before, 0, ...moved);
  selection = key;
  edit((next) => {
    if (equal(list, model.defaults.order.value)) delete next.order;
    else next.order = list;
  });
  selectedRow()?.focus();
}
const selectedRow = () => $("tree").querySelector('[aria-current="true"]');
function choose(key, reveal = true) {
  if (model.page && (!tree.has(key) || arranging)) return;
  selection = key;
  group = null;
  if ($("filter").value) {
    $("filter").value = "";
    outline();
  }
  selectedRow()?.setAttribute("aria-current", "false");
  const row =
    formRows?.buttons.get(key) ??
    Array.from($("tree").children).find((b) => b.dataset.key === key);
  row?.setAttribute("aria-current", "true");
  inspector();
  highlight(reveal);
  // Keep the selected layer visible beside the canvas. On a stacked
  // screen, tapping the canvas should take the author to Properties.
  if (reveal || !matchMedia("(max-width:850px)").matches)
    row?.scrollIntoView({ block: "nearest" });
}
const glyph = (f) => f.control?.replace(/^nullable_/, "") || "text";
function labelRow(b, key, text) {
  b.querySelector(".tree-label").textContent = text;
  b.title = text;
  if (key === "@button")
    b.setAttribute("aria-label", text + " · Submit button");
  if (key === "@form") b.setAttribute("aria-label", text + " · Form");
}
// Ordinary form edits cannot change control types. Reuse their buttons
// while the model, field order and unfiltered view stay the same.
function updateFormRows() {
  const { buttons } = formRows;
  function refresh(key, text) {
    const b = buttons.get(key);
    if (b.title !== text) labelRow(b, key, text);
  }
  refresh("@form", draft.title ?? formTitle());
  refresh("@result", draft.result_label ?? "Result");
  refresh("@button", caption());
  for (const k of order()) refresh(k, label(k));
  const previous = selectedRow();
  if (previous?.dataset.key !== selection) {
    previous?.setAttribute("aria-current", "false");
    buttons.get(selection)?.setAttribute("aria-current", "true");
  }
}
// Both Layers and the canvas use the same destinations and review paths.
// A group receives an item at the end. A sibling takes its current slot.
function draggableLayer(key) {
  if (!model || model.repair) return false;
  if (!model.page) return Boolean(field(key));
  const entry = tree.get(key);
  if (!entry?.parent || model.shared) return false;
  if (editing) return model.create || (!model.actor && entry.movable);
  return (
    (!model.readonly || model.actor) &&
    tree.get(entry.parent).node.children.length > 1
  );
}
function layerDrop(from, to) {
  if (
    !from ||
    from === to ||
    !draggableLayer(from) ||
    conflict ||
    saving ||
    arranging ||
    trying ||
    modal.open
  )
    return;
  const entry = tree?.get(to);
  if (model.page) {
    if (!entry) return;
    if ((model.create || !editing) && compose.canTransfer(tree, from, to))
      return {
        edge: "inside",
        apply: () =>
          model.create
            ? arrange("transfer", to, from)
            : reviewOperation({
                kind: "move_component",
                path: tree.get(from).path,
                parent: entry.path,
                index: entry.node.children.length,
              }),
      };
    if (tree.get(from).parent !== entry.parent) return;
  } else if (!field(to)) return;
  const position = (key) =>
    entry ? tree.get(key).index : order().indexOf(key);
  const index = position(to);
  return {
    edge: position(from) < index ? "after" : "before",
    apply: () => move(from, index),
  };
}
function outline() {
  if (!model || model.repair) return;
  const list = $("tree"),
    query = $("filter").value.trim().toLowerCase();
  if (!model.page && !query && formRows && equal(formRows.order, order()))
    return updateFormRows();
  formRows =
    !model.page && !query ? { order: order(), buttons: new Map() } : null;
  list.replaceChildren();
  let dragging;
  function add(key, text, kind) {
    const entry = tree?.get(key);
    const placement = entry?.node.properties.key?.value;
    if (placement && placement !== text) text += " · " + placement;
    if (
      query &&
      ![text, key, kind, entry?.node.binding]
        .join(" ")
        .toLowerCase()
        .includes(query)
    )
      return;
    const b = button(
      "",
      () => choose(key),
      key === "@form" || key === "0" ? "" : "child",
      kind,
    );
    b.dataset.key = key;
    b.append(el("span", "tree-label"));
    labelRow(b, key, text);
    formRows?.buttons.set(key, b);
    b.setAttribute("aria-current", String(selection === key));
    if (entry) {
      b.style.setProperty("--depth", Math.min(5, entry.path.length));
      b.setAttribute("aria-label", text + " · " + kind);
      if (entry.parent) {
        const parent = tree.get(entry.parent);
        b.setAttribute(
          "aria-description",
          `${entry.index + 1} of ${parent.node.children.length} in ${parent.title}, level ${entry.path.length + 1}`,
        );
      }
    }
    if (draggableLayer(key)) {
      b.draggable = true;
      b.append(icon("grip", 14));
      b.ondragstart = (e) => {
        dragging = key;
        e.dataTransfer.setData("text/plain", key);
        e.dataTransfer.effectAllowed = "move";
      };
      b.ondragend = () => {
        dragging = null;
      };
    }
    if (entry || field(key)) {
      const clear = () => b.classList.remove("dragging-over", "dragging-after");
      b.ondragover = (e) => {
        const drop = layerDrop(dragging, key);
        if (drop) {
          e.preventDefault();
          b.classList.add(
            drop.edge === "before" ? "dragging-over" : "dragging-after",
          );
        }
      };
      b.ondragleave = clear;
      b.ondrop = (e) => {
        clear();
        const drop = layerDrop(dragging, key);
        if (drop) {
          e.preventDefault();
          drop.apply();
        }
      };
    }
    b.onkeydown = (e) => {
      if (
        !model.create &&
        entry &&
        !e.altKey &&
        !e.isComposing &&
        (e.ctrlKey || e.metaKey)
      ) {
        const op = { c: "copy", v: "paste", d: "duplicate" }[
          e.key.toLowerCase()
        ];
        if (op && canCopySaved()) {
          e.preventDefault();
          if (!e.repeat) savedLayer(op, key);
          return;
        }
      }
      if (model.create && !trying && !e.altKey && !e.isComposing) {
        const op =
          e.ctrlKey || e.metaKey
            ? { x: "cut", c: "copy", v: "paste", d: "duplicate" }[
                e.key.toLowerCase()
              ]
            : e.key === "Escape" && clipboard?.cut
              ? "cancel-cut"
              : e.key === "Delete"
                ? "remove"
                : null;
        if (op) {
          e.preventDefault();
          if (!e.repeat) arrange(op, null, key);
          return;
        }
      }
      if (e.key === "Enter") {
        e.preventDefault();
        choose(key);
        $("properties")
          .querySelector("input,textarea,select,button:enabled")
          ?.focus();
        return;
      }
      if (
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        !e.shiftKey &&
        !e.isComposing
      ) {
        let destination;
        if (e.key === "Home") destination = list.firstElementChild.dataset.key;
        if (e.key === "End") destination = list.lastElementChild.dataset.key;
        if (entry && e.key === "ArrowLeft") destination = entry.parent;
        if (entry?.node.children.length && e.key === "ArrowRight")
          destination = key + ".0";
        if (destination) {
          e.preventDefault();
          choose(destination);
          selectedRow()?.focus();
          return;
        }
      }
      const delta = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
      if (!delta) return;
      e.preventDefault();
      if (e.altKey)
        move(key, (entry ? entry.index : order().indexOf(key)) + delta);
      else {
        const other =
          delta < 0 ? b.previousElementSibling : b.nextElementSibling;
        if (other) {
          choose(other.dataset.key);
          selectedRow()?.focus();
        }
      }
    };
    list.append(b);
  }
  if (model.page) {
    for (const [key, { title, node }] of tree) add(key, title, node.kind);
  } else {
    add("@form", draft.title ?? formTitle(), "form");
    add("@result", draft.result_label ?? "Result", "result");
    for (const key of order()) add(key, label(key), glyph(field(key)));
    add("@button", caption(), "button");
  }
  $("count").textContent = list.childElementCount;
  if (!list.childElementCount)
    list.append(el("p", "note", "No matching layers."));
}
$("filter").oninput = outline;
$("undo").onclick = () => travel(undo, redo);
$("redo").onclick = () => travel(redo, undo);

function syncOrigins() {
  const f = field(selection),
    props = f ? draft.fields?.[selection] : draft;
  document.querySelectorAll("[data-prop]").forEach((b) => {
    const prop = b.dataset.prop;
    b.disabled = props?.[prop] === undefined;
    b.textContent = b.disabled ? "Inferred" : "Reset";
    if (!b.disabled) {
      const saved = f
        ? model.overrides.fields?.[selection]?.[prop]
        : model.overrides[prop];
      const origin = el(
        "span",
        "prop-source",
        saved === props[prop] ? "Saved" : "Edited",
      );
      b.prepend(origin, icon("reset", 13));
    }
  });
  $("reset").disabled = f
    ? !props
    : selection === "@form"
      ? !Object.keys(draft).length
      : selection === "@result"
        ? resultProperties.every((prop) => draft[prop] === undefined)
        : selection !== "@button" || (!draft.button && draft.button !== "");
}
function displayChoice(panel, prop, title, choices) {
  const k = selection;
  const fieldSetting = prop === "rows";
  const selected = fieldSetting ? draft.fields?.[k]?.[prop] : draft[prop];
  const entry = el("div");
  const header = el("div", "prop-heading");
  const label = el("label", "", title);
  const control = el("select");
  control.id = label.htmlFor = "prop-" + prop;
  for (const [value, description] of choices)
    control.add(new Option(description, String(value)));
  control.value = String(selected ?? "");
  function set(raw) {
    edit((next) => {
      if (fieldSetting) {
        if (raw === "") {
          if (next.fields?.[k]) {
            delete next.fields[k].rows;
            if (!Object.keys(next.fields[k]).length) delete next.fields[k];
          }
        } else {
          next.fields ??= {};
          if (!Object.hasOwn(next.fields, k)) next.fields[k] = {};
          next.fields[k].rows = Number(raw);
        }
      } else if (raw === "") delete next.wrap_result;
      else next.wrap_result = raw === "true";
    });
    $(control.id)?.focus();
  }
  const reset = button("", () => set(""));
  reset.dataset.prop = prop;
  reset.title = "Restore " + title.toLowerCase() + " from hug";
  reset.setAttribute("aria-label", reset.title);
  control.onchange = () => set(control.value);
  header.append(label, reset);
  entry.append(header, control);
  panel.append(entry);
}
function property(block, prop, title, placeholder) {
  const key = selection;
  const global = key.startsWith("@");
  const hint = prop === "hint" || prop === "result_hint";
  const inferred = global
    ? {
        title: formTitle(),
        button: model.defaults.button.value,
        result_label: "Result",
        result_hint: "",
      }[prop]
    : model.defaults.fields[key][prop].value;
  const entry = el("div"),
    head = el("div", "prop-heading"),
    input = el(hint ? "textarea" : "input");
  if (hint) input.rows = 2;
  const l = el("label", "", title);
  l.htmlFor = input.id = "prop-" + prop;
  input.value =
    (global ? draft[prop] : draft.fields?.[key]?.[prop]) ?? inferred ?? "";
  input.placeholder = placeholder;
  input.autocomplete = "off";
  const set = (next, value) => {
    const remove = value === inferred || value === null || (hint && !value);
    if (global) {
      if (remove) delete next[prop];
      else next[prop] = value;
    } else {
      next.fields ??= {};
      if (!Object.hasOwn(next.fields, key)) next.fields[key] = {};
      if (remove) delete next.fields[key][prop];
      else next.fields[key][prop] = value;
      if (!Object.keys(next.fields[key]).length) delete next.fields[key];
    }
  };
  const reset = button("", () => {
    edit((next) => set(next, null));
    $(input.id).focus();
  });
  reset.dataset.prop = prop;
  reset.title = "Restore " + title.toLowerCase() + " from hug";
  reset.setAttribute("aria-label", reset.title);
  input.oninput = () =>
    edit((next) => set(next, input.value), key + "." + prop);
  input.onblur = () => {
    group = null;
  };
  head.append(l, reset);
  entry.append(head, input);
  block.append(entry);
}
function inspector() {
  const panel = $("properties"),
    f = field(selection),
    k = selection;
  const block = () => {
    const b = el("div", "block");
    panel.append(b);
    return b;
  };
  panel.replaceChildren();
  $("reset").hidden = Boolean(model.page || trying);
  clearExample();
  repaintExample = undefined;
  if (trying) {
    repaintExample = illustrate(
      panel,
      frame,
      tree,
      selection,
      tree ? null : sourceExamples(),
    );
    block().append(
      button("Return to design", () => mode(false), "secondary", "pointer"),
    );
    return;
  }
  if (model.create) {
    $("reset").onclick = null;
    return compose.properties({
      intent: draft,
      actor: model.actor,
      routes: model.site_routes,
      editImage: () =>
        imageDialog(pageActions(), (image) => {
          const next = structuredClone(draft);
          Object.assign(compose.locate(next, selection), image);
          changeLayout(null, selection, null, next);
        }),
      selection,
      tree,
      block,
      catalog: catalog(),
      choose,
      arrange,
      clipboard,
      update: (prop, value) =>
        edit(
          (next) => {
            compose.locate(next, selection)[prop] = value;
          },
          selection + "." + prop,
        ),
      finish: () => {
        group = null;
      },
    });
  }
  if (model.page) {
    $("reset").onclick = null;
    if (model.field_repairs?.length) {
      const repair = block();
      repair.append(
        el("h3", "", "Input changed"),
        el(
          "p",
          "note",
          model.field_batch
            ? model.field_batch.items.length +
                " form references need review after a Python change."
            : "Success settings still refer to a missing input.",
        ),
        button(
          "Repair form references",
          () => repairField(pageActions()),
          "primary",
          "diff",
        ),
      );
    }
    return inspectPage({
      model,
      insert: startInsertion,
      relocate: () => moveComponent(pageActions()),
      clip: canCopySaved() ? tree.get(clipboard) : null,
      savedLayer: canCopySaved() ? savedLayer : null,
      extract: () => extractSection(pageActions()),
      changeKey: () => componentKey(pageActions()),
      changeLink: () => editLink(pageActions()),
      changeImage: () => imageDialog(pageActions()),
      changeTable: () => tableOptions(pageActions()),
      changeFilters: () => tableFilters(pageActions()),
      changeSuccess: () => formSuccess(pageActions()),
      followSection,
      sectionSource: (name) => {
        dialog(
          "Shared section source",
          row("Function", name),
          el(
            "p",
            "note",
            "Changes to the definition affect every page using this section.",
          ),
        );
        addEditorLink(name);
      },
      editSection: (section, placement) =>
        management.editSection({ ...pageActions(), section, placement }),
      reviewOperation,
      tree,
      selection,
      editing,
      pending: dirty(),
      enable: () => {
        editing = true;
        outline();
        inspector();
        $("properties").querySelector("input,select,button")?.focus();
      },
      block,
      choose,
      change: changeLayout,
      move,
      finish: () => {
        group = null;
      },
    });
  }
  const info = block(),
    header = el("div", "selection"),
    summary = el("div");
  const text = ["text", "nullable_text"].includes(f?.control);
  const kind = f
    ? text && draft.fields?.[k]?.rows
      ? "textarea"
      : glyph(f)
    : k.slice(1);
  const types = {
    number: "Number input",
    text: "Text input",
    select: "Select",
    checkbox: "Checkbox",
    button: "Submit button",
    form: "Form",
    result: "Result",
    email: "Email input",
    textarea: "Text area",
    repeatable_text: "Text list",
  };
  summary.append(
    el("h3", "", types[kind] || kind),
    el("code", "", f ? k : model.name),
  );
  header.append(icon(kind, 20), summary);
  info.append(header);
  if (f) {
    property(info, "label", "Label", "Field label");
    property(info, "hint", "Hint", "Add a helpful description");
    if (text)
      displayChoice(info, "rows", "Visible rows", [
        ["", "Single line · default"],
        ...Array.from({ length: 39 }, (_, i) => [i + 2, i + 2 + " rows"]),
      ]);
    const layout = block(),
      position = order().indexOf(k);
    const actions = el("div", "row");
    const up = button(
      "Move up",
      () => move(k, position - 1),
      "secondary",
      "up",
    );
    const down = button(
      "Move down",
      () => move(k, position + 1),
      "secondary",
      "lower",
    );
    up.disabled = position === 0;
    down.disabled = position === order().length - 1;
    actions.append(up, down);
    layout.append(
      row(
        "Field order",
        el("span", "tag", position + 1 + " of " + order().length),
      ),
      actions,
    );
    if (k.includes("."))
      layout.append(
        el("p", "hint", "Moving outside a record moves its fields together."),
      );
    if (draft.order)
      layout.append(
        button(
          "Restore signature order",
          () => edit((next) => delete next.order),
          "",
          "reset",
        ),
      );
    const binding = block();
    binding.append(
      el("h3", "", "Python binding"),
      row("Parameter", k),
      row("Type", f.type ?? "Unknown"),
      row("Required", f.required ? "Yes" : "No"),
    );
    if (f.default !== null) binding.append(row("Default", f.default));
    if (f.file)
      binding.append(
        row("Limit", f.file.max_bytes + " bytes"),
        row("Picker hint", f.file.accept ?? "Any file type"),
        el(
          "p",
          "note",
          "File selection is disabled in previews. Run the standalone form to choose a file. Submitting sends the file and its name to the local server. Check the contents in Python.",
        ),
      );
    const reason = el("div", "origin");
    reason.append(
      icon("info", 15),
      el(
        "span",
        "",
        f.type == null
          ? f.reason
          : text && draft.fields?.[k]?.rows
            ? "hug inferred a text input from " +
              f.reason +
              ". Visible rows makes it multiline."
            : "hug chose this control from " + f.reason + ".",
      ),
    );
    binding.append(reason);
  } else if (k === "@button") {
    property(info, "button", "Button caption", "Submit");
    info.append(
      el(
        "p",
        "note",
        "The caption changes only the visible text. In the running app, submitting calls " +
          model.name +
          " after validation.",
      ),
    );
  } else if (k === "@form") {
    property(info, "title", "Form title", "Title");
    info.append(
      el(
        "p",
        "note",
        "The title also appears in the browser tab. The description comes from the Python docstring.",
      ),
      row("Fields", String(order().length)),
      row("Order", draft.order ? "Custom" : "Signature"),
      button(
        "Edit submit button",
        () => choose("@button"),
        "secondary",
        "button",
      ),
    );
  } else {
    property(info, "result_label", "Result heading", "Result");
    property(
      info,
      "result_hint",
      "Result hint",
      "Explain how to use the result",
    );
    displayChoice(info, "wrap_result", "Line wrapping", [
      ["", "Wrap · default"],
      [false, "Keep lines together"],
      [true, "Always wrap"],
    ]);
    const input = el("textarea");
    input.id = "sample";
    input.rows = 4;
    input.placeholder = "Example result";
    const l = el("label", "", "Sample output");
    l.htmlFor = "sample";
    input.value = sample;
    input.oninput = () => {
      loadedExample = undefined;
      sample = input.value;
      showSample();
    };
    info.append(
      l,
      input,
      el(
        "p",
        "note",
        "This sample stays in this tab. No application code runs. hug formats actual results at runtime.",
      ),
    );
  }
  const note = block();
  note.append(
    el("h3", "", "Source"),
    row("Defined in", targets[target].file + ":" + model.line),
    row("Presentation", model.settings),
  );
  if (model.surfaces?.length) {
    note.append(
      row("Registered in Python", model.surfaces.join(", ")),
      el(
        "p",
        "note",
        "This is a synthetic form. Settings cannot add a web route or grant access. Check the registered interfaces before running.",
      ),
    );
  }
  for (const warning of model.warnings)
    note.append(el("p", "warning", warning));
  $("reset").onclick = () => {
    edit((next) => {
      if (f && next.fields) delete next.fields[k];
      if (k === "@button") delete next.button;
      if (k === "@result")
        for (const prop of resultProperties) delete next[prop];
      if (k === "@form") for (const p of Object.keys(next)) delete next[p];
    });
    selectedRow()?.focus();
  };
  syncOrigins();
}

let sample = "",
  html = "",
  preserved = new Map();
let loadedExample,
  omittedInputs = new Set(),
  inputVersion = 0;

function resetPreviewInputs() {
  loadedExample = undefined;
  sample = "";
  omittedInputs.clear();
  preserved.clear();
  html = "";
}

function previewProperty(node) {
  if (node.type === "checkbox") return "checked";
  return node.tagName === "SELECT" ? "selectedIndex" : "value";
}

function confirmExample() {
  return new Promise((resolve) => {
    let replace = false;
    dialog(
      "Replace preview inputs?",
      el(
        "p",
        "",
        "Loading this example replaces your trial inputs and clears sample output for this function. Design changes stay in your draft.",
      ),
    );
    const keep = button("Keep inputs", close, "secondary");
    buttons.append(
      keep,
      button(
        "Replace inputs",
        () => {
          replace = true;
          close();
        },
        "primary",
      ),
    );
    modal.addEventListener("close", () => resolve(replace), { once: true });
    keep.focus();
  });
}

// Example history is one reviewed file change, independent of presentation
// undo. A token belongs to one target, source and companion snapshot.
let exampleUndo;

function previewValues() {
  const nodes = new Map(
    [...frame.contentDocument.querySelectorAll(".preview-fields [name]")].map(
      (n) => [n.name, n],
    ),
  );
  const values = Object.create(null);
  for (const field of model.fields) {
    const key = field.name;
    const node = nodes.get(key);
    if (!node || omittedInputs.has(key)) continue;
    if (nodes.get("_hug_null." + key)?.checked) values[key] = null;
    else if (node.type === "checkbox") values[key] = node.checked;
    else if (node.tagName === "SELECT") {
      const option = node.selectedOptions[0];
      if (!option || option.disabled) continue;
      values[key] = field.choices?.length
        ? option.value
        : option.value === "true";
    } else values[key] = node.value;
  }
  return values;
}

function exampleDialog(title, waiting) {
  dialog(title, waiting);
  // Remove the draft, review, approval handler and verdict when dismissed.
  modal.addEventListener(
    "close",
    () => {
      if (!modal.open) {
        body.replaceChildren();
        buttons.replaceChildren();
      }
    },
    { once: true },
  );
}

function exampleConflict() {
  if (!conflict) return false;
  dialog(
    "Check files on disk",
    el(
      "p",
      "",
      "The source or examples changed. Resolve the file changes before using examples.",
    ),
  );
  buttons.append(button("Back to design", close, "secondary"));
  return true;
}

// JSON.parse can round large integer receipts. Never show a rounded value
// as the answer from Python or as the saved expectation.
function exampleReturn(value) {
  return Number.isInteger(value) && !Number.isSafeInteger(value)
    ? "Withheld"
    : JSON.stringify(value);
}

function observedExample({ observed, passed }, expected) {
  const { kind, value } = observed ?? {};
  if (
    kind === "raises" &&
    typeof value === "string" &&
    /^[A-Za-z][A-Za-z0-9_]*$/.test(value)
  )
    return row("Observed exception", value);
  if (
    kind === "returns" &&
    (value === null ||
      typeof value === "boolean" ||
      numeric(value) ||
      (typeof value === "string" &&
        passed &&
        expected.kind === "returns" &&
        expected.value === value))
  )
    return row("Observed return", exampleReturn(value));
  return row("Observed result", "Withheld");
}

async function testExample(entry) {
  if (saving || entry.expectation === "input" || exampleConflict()) return;
  const current = model;
  const selection = { target, revision: current.revision, id: entry.id };
  const ready = (node) =>
    modal.open &&
    node.isConnected &&
    current === model &&
    target === selection.target;
  const waiting = el("p", "", "Checking the saved example…");
  exampleDialog("Review one example", waiting);
  const cancel = button("Cancel", close, "secondary");
  buttons.append(cancel);
  cancel.focus();

  function finish(message, error, comparison = []) {
    const verdict = el("p", "", message);
    verdict.setAttribute("role", "status");
    dialog("Example test", row("Example", entry.name), verdict, ...comparison);
    if (error) failure(error);
    const back = button("Back to preview", close, "primary");
    buttons.append(back);
    back.focus();
  }

  try {
    const review = await api("exampletest", selection, displayNumber);
    if (!ready(waiting)) return;
    if (
      !review.approval ||
      !review.file ||
      review.name !== current.name ||
      !review.review ||
      !review.inputs ||
      review.expectation?.kind !== entry.expectation
    )
      throw Error("Could not verify this example. Reopen the function.");
    const expected = row(
      entry.expectation === "raises" ? "Expected exception" : "Expected return",
      entry.expectation === "raises"
        ? review.expectation.value
        : exampleReturn(review.expectation.value),
    );
    const disclosure = el(
      "p",
      "note",
      "Results may reveal private data in this browser. Text appears only when it matches the saved return and the test passes. Only recognized built-in exception types are shown. Closing this dialog clears the display without changing the example.",
    );
    disclosure.id = "example-disclosure";
    const reveal = el("input");
    reveal.type = "checkbox";
    reveal.autocomplete = "off";
    reveal.setAttribute("aria-describedby", disclosure.id);
    const option = el("label", "ack");
    option.append(reveal, "Show the observed result for this test");
    const label = el("label", "ack");
    const trust = el("input");
    trust.type = "checkbox";
    trust.autocomplete = "off";
    label.append(
      trust,
      "I trust this Python project and authorize one test with the saved inputs.",
    );
    body.replaceChildren(
      row("File", review.file),
      row("Function", review.name),
      row("Example", entry.name),
      el("h3", "", "Saved inputs"),
      el("pre", "", JSON.stringify(review.inputs, null, 2)),
      expected,
      el("p", "warning", review.review),
      el(
        "p",
        "note",
        "This checks the saved example. Any changes to preview inputs stay in this tab.",
      ),
      option,
      disclosure,
      label,
    );
    const run = button(
      "Trust and test",
      async () => {
        if (!ready(run) || !trust.checked || run.disabled || saving) return;
        const showResult = reveal.checked;
        const progress = el("p", "", "Running the selected example once…");
        progress.setAttribute("role", "status");
        saving = $("close").disabled = true;
        dialog("Example test", progress);
        try {
          const result = await api(
            "exampletest",
            {
              ...selection,
              approval: review.approval,
              trust: true,
              ...(showResult ? { show_result: true } : {}),
            },
            displayNumber,
          );
          if (!ready(progress)) return;
          if (typeof result.passed !== "boolean")
            throw Error("No verified verdict was returned.");
          finish(
            result.passed
              ? "Example passed."
              : "Example failed. Check the saved expectation and the Python implementation.",
            null,
            showResult
              ? [expected, observedExample(result, review.expectation)]
              : [],
          );
        } catch (e) {
          if (ready(progress))
            finish("Check for effects before starting a new test.", e.message);
        } finally {
          saving = $("close").disabled = false;
        }
      },
      "primary",
      "play",
    );
    run.disabled = true;
    trust.onchange = () => {
      run.disabled = !trust.checked;
    };
    buttons.append(run);
  } catch (e) {
    if (ready(waiting)) {
      waiting.remove();
      failure(e.message);
    }
  }
}

const interfaceAdapters = {
  python: ["Python", "Call the function with the saved Python arguments."],
  cli: ["CLI", "Check the command line with the saved arguments."],
  http: ["HTTP", "Check the request and response inside a test worker."],
  tui: ["Terminal", "Check a terminal session without a live terminal."],
  mcp: ["MCP", "Check a local MCP tool over stdio. Requires hug[mcp]."],
  flutter: [
    "Flutter",
    "Check a Flutter session without a window. Requires hug[app].",
  ],
  flutter_web: [
    "Flutter web",
    "Check the Flutter loopback session without drawing widgets. Requires hug[app].",
  ],
  native: [
    "Desktop",
    "Check an offscreen desktop Flutter session without a window. Requires hug[app].",
  ],
  browser: [
    "Browser",
    "Check a form in a fresh headless browser. Requires browser support.",
  ],
};

$("interfaces").onclick = async () => {
  if ($("interfaces").disabled || $("interfaces").hidden) return;
  const current = model;
  const request = { target, revision: current.revision };
  const file = targets[target].file;
  const fixture = file.replace(/\.py$/, "") + "." + current.name + ".hug.json";
  const active = (node) =>
    modal.open &&
    node.isConnected &&
    current === model &&
    target === request.target;
  const waiting = el("p", "", "Reading the saved interface cases…");
  waiting.setAttribute("role", "status");
  exampleDialog("Check interfaces", waiting);
  const cancel = button("Cancel", close, "secondary");
  buttons.append(cancel);
  cancel.focus();

  try {
    const plan = await api("interfacetest", request);
    if (!active(waiting)) return;
    if (!plan.approval || !plan.review || !plan.cases?.length)
      throw Error("No verified cases. Check the saved fixture.");

    const cases = el("select");
    cases.add(new Option("Choose a case", ""));
    for (const item of plan.cases) {
      const source = item.source === "example" ? "Example" : "Explicit inputs";
      const check = item.expectation === "error" ? "Error" : "Return";
      cases.add(
        new Option(`Case ${item.index} · ${source} · ${check}`, item.index),
      );
    }
    const adapter = el("select");
    const field = (name, input) => {
      const label = el("label");
      label.append(el("span", "prop-heading", name), input);
      return label;
    };
    const details = el("p", "note");
    details.setAttribute("role", "status");
    const consent = el("label", "ack");
    const trust = el("input");
    trust.type = "checkbox";
    trust.autocomplete = "off";
    consent.append(trust, "I trust this project and authorize this one check.");
    const other = [
      plan.docs && "documentation",
      plan.doctest && "doctest discovery",
    ].filter(Boolean);
    body.replaceChildren(
      row("Function", current.name),
      row("Fixture", fixture),
      row("Form settings", plan.presentation ? "Saved" : "Defaults"),
      ...(other.length ? [row("Full suite only", other.join(", "))] : []),
      field("Case", cases),
      field("Adapter", adapter),
      details,
      el("p", "warning", plan.review),
      consent,
    );

    const selected = () => plan.cases[Number(cases.value) - 1];
    const run = button(
      "Trust and test",
      async () => {
        const item = selected();
        const key = adapter.value;
        if (
          !active(run) ||
          saving ||
          run.disabled ||
          !trust.checked ||
          !item?.adapters.includes(key)
        )
          return;
        const title = `Case ${item.index} · ${interfaceAdapters[key][0]}`;
        const progress = el("p", "", "Running " + title + "…");
        progress.setAttribute("role", "status");
        saving = $("close").disabled = true;
        dialog("Interface check", progress);
        try {
          const result = await api("interfacetest", {
            ...request,
            approval: plan.approval,
            case: item.index,
            adapter: key,
            trust: true,
          });
          if (!active(progress)) return;
          if (
            result.case !== item.index ||
            result.adapter !== key ||
            typeof result.passed !== "boolean"
          )
            throw Error("Could not verify the selected case and adapter.");
          progress.textContent =
            title + (result.passed ? " passed." : " failed.");
          if (!result.passed)
            body.append(
              el(
                "p",
                "note",
                "Check the saved inputs and expectation against your function.",
              ),
            );
        } catch (e) {
          if (!active(progress)) return;
          progress.textContent =
            "Check the saved files and any external effects before starting a new review.";
          failure(e.message);
        } finally {
          saving = $("close").disabled = false;
          if (active(progress)) {
            const back = button("Back to editor", close, "primary");
            buttons.append(back);
            back.focus();
          }
        }
      },
      "primary",
      "play",
    );
    buttons.append(run);

    function resetConsent() {
      trust.checked = false;
      run.disabled = true;
      trust.disabled = !adapter.value;
      details.textContent = adapter.value
        ? interfaceAdapters[adapter.value][1]
        : "Choose one case and one adapter. Inputs and expected values stay in the saved files.";
    }
    function selectCase() {
      const item = selected();
      adapter.replaceChildren(new Option("Choose an adapter", ""));
      adapter.disabled = !item;
      for (const key of item?.adapters ?? [])
        adapter.add(new Option(interfaceAdapters[key][0], key));
      resetConsent();
    }
    trust.onchange = () => {
      run.disabled = !trust.checked;
    };
    cases.onchange = selectCase;
    adapter.onchange = resetConsent;
    selectCase();
    cases.focus();
  } catch (e) {
    if (!active(waiting)) return;
    dialog("Check interfaces", row("Fixture", fixture));
    failure(e.message);
    buttons.append(cancel);
    cancel.focus();
  }
};

async function authorExample(kind, selected) {
  const repair = model?.example_repair;
  if (
    saving ||
    !(
      model?.example_editable ||
      (repair && ["repair", "undo"].includes(kind))
    ) ||
    exampleConflict()
  )
    return;
  const current = model;
  const base = { target, revision: current.revision };
  const entry =
    selected && current.examples.find((item) => item.id === selected.id);
  const reverse = kind === "undo";
  const action = reverse
    ? (exampleUndo.redo ? "Redo" : "Undo") + " example change"
    : kind === "remove"
      ? "Delete example"
      : "Save example";
  const ready = (node) =>
    modal.open &&
    node.isConnected &&
    current === model &&
    target === base.target;
  const waiting = el("p", "", "Checking example…");
  exampleDialog("Companion example", waiting);
  let form;
  function edit() {
    dialog(
      kind === "repair"
        ? "Repair example inputs"
        : entry
          ? "Edit example"
          : "New example",
      row("Function", current.name),
      form.panel,
    );
    const review = button(
      "Review example",
      () => {
        try {
          check(form.edit());
        } catch (e) {
          failure(e.message);
        }
      },
      "primary",
      "diff",
    );
    buttons.append(button("Cancel", close, "secondary"), review);
    form.focus.focus();
  }

  async function check(change) {
    const op = reverse ? "exampleundo" : "examplechange";
    const payload = reverse
      ? { target, token: exampleUndo.token }
      : { ...base, example_revision: current.example_revision, edit: change };
    const back = button(
      form ? "Back to inputs" : "Cancel",
      form ? edit : close,
      "secondary",
    );
    dialog("Review example change", waiting);
    buttons.append(back);
    back.focus();
    try {
      if (reverse) {
        const status = await api("status", { target: base.target });
        if (!ready(back)) return;
        if (
          status.revision !== base.revision ||
          status.example_revision !== current.example_revision
        )
          throw Error(
            "The source or examples changed. Reopen this function before reviewing an undo.",
          );
      }
      const result = await api(op, payload);
      if (!ready(back)) return;
      const summary = el("div", "change-summary");
      summary.append(
        row("Function", current.name),
        el(
          "p",
          "",
          result.delete
            ? "This removes the companion file."
            : "Only the companion file changes.",
        ),
        el("p", "note", result.review),
        el(
          "p",
          "note",
          "No code runs. Check the authored expectation independently.",
        ),
      );
      body.replaceChildren(
        el("h3", "", result.file),
        showDiff(result.diff),
        summary,
      );
      const consent = el("label", "ack");
      const acknowledge = el("input");
      acknowledge.type = "checkbox";
      consent.append(
        acknowledge,
        "I checked the change, including the inputs and expectation. These values are safe to share.",
      );
      summary.append(consent);
      const save = button(
        action,
        async () => {
          if (!acknowledge.checked || saving || !ready(back)) return;
          saving =
            save.disabled =
            back.disabled =
            acknowledge.disabled =
            $("close").disabled =
              true;
          let saved;
          try {
            saved = await api(op, {
              ...payload,
              digest: result.digest,
              acknowledged: true,
            });
            const fresh = await api("open", { target: base.target });
            if (
              !ready(back) ||
              fresh.revision !== base.revision ||
              !saved.reverse
            )
              throw Error();
            const caseId = reverse
              ? exampleUndo.caseId
              : (entry?.case_id ?? change.id);
            exampleUndo = {
              target,
              revision: fresh.revision,
              companion: fresh.example_revision,
              token: saved.reverse,
              caseId,
              redo: reverse && !exampleUndo.redo,
            };
            // Keep the presentation draft, manual samples, selection and undo
            // stack. Only values from an obsolete case become invalid.
            if (loadedExample) sourceExamples().clear();
            model = fresh;
            close();
            inspector();
            notice();
            $("status").textContent = dirty()
              ? "Example saved · Unsaved design"
              : "Example saved";
            (
              $("properties").querySelector(".source-examples select") ??
              $("properties").querySelector(".source-examples button")
            )?.focus();
          } catch (e) {
            if (saved) {
              close();
              notice(
                "The example file changed. Reopen this function to check the saved version.",
                true,
              );
            } else
              failure(
                e.message + " Check the files on disk before reviewing again.",
              );
          } finally {
            saving = $("close").disabled = back.disabled = false;
          }
        },
        "primary",
      );
      save.disabled = true;
      acknowledge.onchange = () => {
        save.disabled = !acknowledge.checked;
      };
      buttons.append(save);
      if (document.activeElement === back) acknowledge.focus();
    } catch (e) {
      if (ready(back)) {
        if (form) edit();
        else waiting.remove();
        failure(e.message);
      }
    }
  }

  if (reverse) return check();
  if (kind === "repair") {
    form = repairExample(repair);
    return edit();
  }
  if (kind === "remove") return check({ kind, selection: entry.id });
  try {
    const data = entry
      ? await api("examplepreview", { ...base, id: entry.id }, exampleNumber)
      : null;
    if (!ready(waiting)) return;
    form = exampleEditor(
      current.fields,
      entry,
      data,
      previewLoaded && shownDraft === draft ? previewValues : null,
    );
    edit();
  } catch (e) {
    if (ready(waiting)) {
      waiting.remove();
      failure(e.message);
    }
  }
}

function sourceExamples() {
  const current = model;
  const id = target;
  return {
    editable:
      current.example_editable &&
      current.fields.every((f) =>
        /^(?:nullable_)?(?:number|text|select|checkbox|email|textarea)$/.test(
          f.control,
        ),
      ),
    repair: current.example_repair,
    change: authorExample,
    test: testExample,
    reverse:
      exampleUndo?.target === id &&
      exampleUndo.revision === current.revision &&
      exampleUndo.companion === current.example_revision
        ? exampleUndo
        : null,
    examples: (current.examples ?? []).map((entry, index) => ({
      ...entry,
      name:
        entry.name ||
        entry.case_id ||
        (entry.line
          ? entry.source + " · line " + entry.line
          : "Example " + (index + 1)),
    })),
    issues: current.example_issues ?? [],
    loaded: () => loadedExample,
    clear() {
      loadedExample = undefined;
      omittedInputs.clear();
      preserved.clear();
      for (const node of frame.contentDocument.querySelectorAll(
        ".preview-fields [name]",
      )) {
        if (node.tagName === "SELECT")
          node.selectedIndex = [...node.options].findIndex(
            (option) => option.defaultSelected,
          );
        else if (node.type === "checkbox") node.checked = node.defaultChecked;
        else node.value = node.defaultValue;
      }
    },
    async load(entry, active) {
      const doc = frame.contentDocument;
      const version = inputVersion;
      function ready() {
        if (!active() || model !== current || target !== id) return false;
        if (
          conflict ||
          modal.open ||
          !previewLoaded ||
          doc !== frame.contentDocument ||
          version !== inputVersion ||
          shownDraft !== draft
        )
          throw Error(
            "The preview changed. Check your inputs before loading this example again.",
          );
        return true;
      }
      if (!ready()) return false;
      if (
        (sample || (preserved.size && !loadedExample)) &&
        !(await confirmExample())
      )
        return false;
      if (!ready()) return false;
      const data = await api(
        "examplepreview",
        {
          target: id,
          revision: current.revision,
          id: entry.id,
        },
        displayNumber,
      );
      if (!ready()) return false;
      loadedExample = fillExample(doc, entry, data);
      omittedInputs = new Set(loadedExample.omitted);
      preserved.clear();
      for (const input of doc.querySelectorAll(".preview-fields [name]"))
        preserved.set(input.id, input[previewProperty(input)]);
      sample = "";
      showSample();
      return true;
    },
  };
}

function showSample() {
  const result = frame.contentDocument?.getElementById("hug-result");
  if (result) result.textContent = sample || "Example result";
}
function sizeCanvas() {
  const stage = $("stage"),
    outer = $("framebox");
  if ($("zoom").value === "fit") {
    zoom = Math.min(
      1,
      Math.max(0.7, stage.clientHeight / 810),
      width ? stage.clientWidth / width : 1,
    );
  }
  const w = width || Math.max(240, Math.floor(stage.clientWidth / zoom));
  const h = Math.max(300, Math.floor(stage.clientHeight / zoom));
  Object.assign(frame.style, {
    width: w + "px",
    height: h + "px",
    transform: "scale(" + zoom + ")",
  });
  outer.style.width = Math.round(w * zoom) + "px";
  outer.style.height = Math.round(h * zoom) + "px";
  $("size").textContent =
    w + " × " + h + "  ·  " + Math.round(zoom * 100) + "%";
}
new ResizeObserver(sizeCanvas).observe($("stage"));
$("sizes").onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  width = Number(b.dataset.width);
  for (const other of $("sizes").children)
    other.setAttribute("aria-pressed", String(b === other));
  sizeCanvas();
};
$("zoom").onchange = (e) => {
  if (e.target.value !== "fit") zoom = Number(e.target.value);
  sizeCanvas();
};
function highlight(reveal) {
  const d = frame.contentDocument;
  if (!d?.body) return;
  for (const node of d.querySelectorAll("[data-selected], [data-effect]")) {
    node.removeAttribute("data-selected");
    node.removeAttribute("data-effect");
  }
  frame.tabIndex = trying ? 0 : -1;
  d.body.classList.toggle("editing", !trying);
  for (const input of d.querySelectorAll("input,textarea,select"))
    input.tabIndex = trying && !input.disabled ? 0 : -1;
  if (trying) return;
  const layers = Array.from(d.querySelectorAll("[data-key]"));
  const node = layers.find((n) => n.dataset.key === selection);
  const links = tree?.get(selection)?.links;
  if (links)
    for (const layer of layers) {
      const effect = links.get(layer.dataset.key);
      if (effect) layer.dataset.effect = effect;
    }
  if (node) {
    node.dataset.selected = "";
    if (reveal) {
      const bounds = node.getBoundingClientRect();
      if (bounds.top < 8 || bounds.bottom > d.documentElement.clientHeight - 8)
        d.defaultView.scrollBy(
          0,
          bounds.top - (d.documentElement.clientHeight - bounds.height) / 2,
        );
    }
  }
}
let shownDraft,
  previewLoaded = false;
function enableChecks() {
  $("checks").disabled =
    !previewLoaded ||
    !model ||
    Boolean(model.repair) ||
    conflict ||
    arranging ||
    saving ||
    draft !== shownDraft;
}
$("checks").onclick = () => {
  if ($("checks").disabled) return;
  inspectPreview({
    doc: frame.contentDocument,
    tree,
    fields: fieldsByName,
    sections: model.sections,
    dialog,
    buttons,
    close,
    jump: (key) => {
      close();
      if (trying) mode(false);
      choose(key);
      selectedRow()?.focus();
    },
  });
};
// Capture inside the preview so zoom, scrolling and hit testing use one
// coordinate system. Never resolve an old address against a new snapshot.
function canvasDrag(start, source) {
  const doc = source.ownerDocument;
  const from = source.dataset.key;
  if (
    !start.isTrusted ||
    !start.isPrimary ||
    start.button !== 0 ||
    !draggableLayer(from) ||
    draft !== shownDraft ||
    !previewLoaded
  )
    return;
  const snapshot = draft,
    original = model;
  const capture = doc.documentElement;
  capture.setPointerCapture(start.pointerId);
  const events = new AbortController();
  const options = { signal: events.signal };
  let marked,
    moved = false;
  function clear() {
    marked?.removeAttribute("data-drop");
    events.abort();
  }
  function destination(e) {
    if (
      snapshot !== draft ||
      original !== model ||
      !previewLoaded ||
      doc !== frame.contentDocument ||
      draft !== shownDraft
    )
      return;
    let target = doc
      .elementFromPoint(e.clientX, e.clientY)
      ?.closest("[data-key]");
    if (!target) return;
    let drop = layerDrop(from, target.dataset.key);
    // A group can be completely filled by its children. Highlight the
    // enclosing group only if it can actually receive this layer.
    if (!drop && model.page && target !== source) {
      target = target.parentElement?.closest("[data-key]");
      if (!target) return;
      drop = layerDrop(from, target.dataset.key);
      if (drop?.edge !== "inside") return;
    }
    if (!drop) return;
    let edge = drop.edge;
    if (
      edge !== "inside" &&
      tree?.get(tree.get(from)?.parent)?.node.kind === "row"
    ) {
      const a = source.getBoundingClientRect(),
        b = target.getBoundingClientRect();
      if (a.top < b.bottom && b.top < a.bottom)
        edge = edge === "before" ? "left" : "right";
    }
    marked = target;
    marked.dataset.drop = edge;
    return drop;
  }
  capture.addEventListener(
    "pointermove",
    (e) => {
      if (e.pointerId !== start.pointerId) return;
      if (
        !moved &&
        Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY) < 6
      )
        return;
      moved = true;
      marked?.removeAttribute("data-drop");
      destination(e);
    },
    options,
  );
  capture.addEventListener(
    "pointerup",
    (e) => {
      if (e.pointerId !== start.pointerId) return;
      marked?.removeAttribute("data-drop");
      const drop = moved && destination(e);
      clear();
      if (drop) drop.apply();
    },
    options,
  );
  for (const name of ["lostpointercapture", "pointercancel"])
    capture.addEventListener(
      name,
      (e) => {
        if (e.pointerId === start.pointerId) clear();
      },
      options,
    );
  doc.defaultView.addEventListener("pagehide", clear, options);
  for (const root of [document, doc])
    root.addEventListener(
      "keydown",
      (e) => {
        if (e.key === "Escape") clear();
      },
      options,
    );
}
function display(nextHtml) {
  shownDraft = draft;
  if (html === nextHtml) {
    enableChecks();
    highlight(false);
    return;
  }
  previewLoaded = false;
  enableChecks();
  html = nextHtml;
  const scroll = frame.contentWindow?.scrollY || 0;
  frame.onload = () => {
    const d = frame.contentDocument;
    const fields = d.querySelector(".preview-fields");
    if (!model || (!fields && !model.page)) return;
    const css = d.createElement("style");
    css.textContent = `
      [hidden] { display:none !important; }
      .example-state {padding:1rem; background:#e9f3fd; border-radius:.75rem; margin-top:1rem; overflow-wrap:anywhere;}
      .example-state h2 {font-size:1rem; color:var(--hug-accent); margin-bottom:.4rem}
      .example-scroll {max-width:100%; overflow:auto; margin-top:.5rem;}
      .example-scroll table {width:100%; text-align:left; border-collapse:collapse; background:white;}
      .example-scroll :is(th,td) {padding:.45rem .75rem; border-bottom:1px solid #d2e1ef; min-width:8rem;}
      .editing [data-key] { cursor:pointer; border-radius:10px; }
      .editing [data-key]:not([data-hug-node]) * { pointer-events:none }
      .editing [data-key]:hover:not([data-selected],[data-effect],:has([data-key]:hover)) { outline:1px dashed #3578ba; outline-offset:5px }
      .editing [data-key][data-effect] { outline:2px dashed #176965; outline-offset:4px }
      .editing [data-key][data-effect=invalidate_on] { outline:3px dotted #935318 }
      @media(forced-colors:active){ .editing [data-key][data-effect] {outline-color:CanvasText} }
      .editing [data-key][data-selected] { outline:2px solid #146fc2; outline-offset:6px; box-shadow:0 0 0 6px #e2effd }
      .editing .preview-fields>button { pointer-events:auto }
      .editing [data-drop], .editing [data-key].drop {background:#e2effd; --edge: #146fc2}
      .editing [data-drop=before] {box-shadow:inset 0 4px var(--edge)}
      .editing [data-drop=after], .editing [data-key].drop {box-shadow:inset 0 -4px var(--edge)}
      .editing [data-drop=inside] {box-shadow:inset 0 0 0 3px var(--edge)}
      .editing [data-drop=left] {box-shadow:inset 4px 0 var(--edge)}
      .editing [data-drop=right] {box-shadow:inset -4px 0 var(--edge)}
      @media(forced-colors:active){ .editing [data-drop], .editing [data-key].drop {outline:3px dashed Highlight} }
      @media(forced-colors:active){ .editing [data-key][data-selected] { outline:3px solid Highlight } }
    `;
    d.head.append(css);
    if (model.page) {
      if (!$("palette").hidden)
        compose.dropTarget(d, (choice, key) => {
          if (!trying) insert(choice, key);
        });
      for (const node of d.querySelectorAll("[data-hug-node]"))
        node.dataset.key = node.dataset.hugNode;
    } else {
      markForm(d, fields, model);
      for (const input of fields.querySelectorAll("[name]")) {
        const attr = previewProperty(input);
        if (preserved.has(input.id)) input[attr] = preserved.get(input.id);
        input.oninput = () => {
          ++inputVersion;
          // Any edit clears the expectation, but only a touched input
          // becomes present. Its Use null checkbox belongs to the same field.
          omittedInputs.delete(input.name.replace(/^_hug_null\./, ""));
          preserved.set(input.id, input[attr]);
          if (loadedExample) {
            loadedExample = undefined;
            repaintExample?.();
          }
        };
      }
    }
    d.addEventListener(
      "pointerdown",
      (e) => {
        const picked = e.target.closest("[data-key]");
        if (!picked || trying || model.repair) return;
        e.preventDefault();
        choose(picked.dataset.key, false);
        canvasDrag(e, picked);
        if (matchMedia("(max-width:850px)").matches)
          $("inspector").scrollIntoView({ block: "start" });
      },
      true,
    );
    d.addEventListener("keydown", (e) => {
      if (e.key === "Escape") mode(false);
      else if (!trying) shortcuts(e);
    });
    showSample();
    repaintExample?.();
    highlight(false);
    frame.contentWindow.scrollTo(0, scroll);
    previewLoaded = true;
    enableChecks();
  };
  frame.srcdoc = html;
}
function mode(value) {
  if (!model || model.repair || model.source_only) return;
  trying = value;
  $("palette").inert = trying;
  inspector();
  $("inspector").scrollTop = 0;
  $("try").setAttribute("aria-pressed", String(value));
  $("design").setAttribute("aria-pressed", String(!value));
  highlight(false);
  if (value)
    frame.contentDocument
      ?.querySelector("input:enabled,textarea:enabled,select:enabled")
      ?.focus();
  else $("design").focus();
}
$("design").onclick = () => mode(false);
$("try").onclick = () => mode(true);

const modal = $("modal"),
  body = $("body"),
  buttons = $("buttons");
function prepareDialog(title, ...content) {
  $("title").textContent = title;
  body.replaceChildren(...content);
  buttons.replaceChildren();
}
function dialog(title, ...content) {
  prepareDialog(title, ...content);
  if (!modal.open) modal.showModal();
}
const close = () => modal.close();
$("close").onclick = close;
function failure(message) {
  body.querySelector(".warning")?.remove();
  const p = el("p", "warning", message);
  p.setAttribute("role", "alert");
  body.prepend(p);
}
async function addEditorLink(section) {
  const current = model;
  const selection = { target, revision: model.revision, section };
  const panel = el("div", "editor-link");
  body.append(panel);
  try {
    const { editor, file, line } = await api("location", selection);
    if (!panel.isConnected || model !== current) return;
    const where = el("input");
    where.setAttribute("aria-label", "Source location");
    where.readOnly = true;
    where.value = file + ":" + line;
    where.onfocus = () => where.select();
    panel.append(where);
    if (!editor) {
      panel.append(
        el(
          "p",
          "note",
          "Set HUG_DESIGNER_EDITOR and HUG_DESIGNER_EDITOR_KIND before launch to open this location in your editor.",
        ),
      );
      return;
    }
    const jump = button(
      "Open in " + editor,
      async () => {
        jump.disabled = true;
        try {
          await api("jump", selection);
          if (panel.isConnected) close();
        } catch (e) {
          if (panel.isConnected) failure(e.message);
        } finally {
          jump.disabled = false;
        }
      },
      "secondary",
      "code",
    );
    panel.append(
      jump,
      el(
        "p",
        "note",
        "This launches your configured editor. Check its workspace trust settings before opening unfamiliar code.",
      ),
    );
  } catch (e) {
    if (panel.isConnected) panel.append(el("p", "note", e.message));
  }
}
function source() {
  if (!model) return;
  if (model.create) {
    dialog(
      "Draft source",
      row(model.attachment ? "Existing file" : "New file", draft.path),
      row("Page", draft.name),
      row("Route", draft.route),
      el(
        "p",
        "",
        "This page is still a draft. Review changes to see the proposed Python.",
      ),
    );
    buttons.append(button("Review changes", review, "primary"));
    return;
  }
  const file = targets[target].file;
  const localTarget =
    /^[a-zA-Z0-9_./-]+$/.test(file) && !file.startsWith("-")
      ? file + ":" + model.name
      : "FILE.py:" + model.name;
  if (model.page) {
    dialog(
      "Source details",
      row("Location", file + ":" + model.line),
      row("Page", model.name),
      el(
        "p",
        "",
        "hug studio reads the layout from source. The sketch contains no live rows or submission controls.",
      ),
      el("h3", "", "Run separately in a trusted terminal"),
      el(
        "p",
        "note",
        "This imports the module. Loading a page can call data readers and submitting can change stored data.",
      ),
      el("pre", "", "hug web " + localTarget.split(":")[0]),
    );
    return;
  }
  if (model.surfaces?.length) {
    dialog(
      "Source details",
      row("Location", file + ":" + model.line),
      row("Function", model.name),
      row("Registrations", model.surfaces.join(", ")),
      el(
        "p",
        "",
        model.source_only ??
          "This temporary form shows the public signature. Its settings do not register a web interface or change existing routes. Review Python for access rules and side effects.",
      ),
      el("h3", "", "Inspect without importing"),
      el("pre", "", "hug inspect " + localTarget + " --presentation"),
    );
    return;
  }
  dialog(
    "Source details",
    row("Location", file + ":" + model.line),
    row("Function", model.name),
    el(
      "p",
      "",
      "hug reads public annotations and displays synthetic values. Database reads, permissions and side effects depend on your Python code.",
    ),
    el("h3", "", "Inspect without importing"),
    el("pre", "", "hug inspect " + localTarget + " --presentation"),
    el("h3", "", "Run separately in a trusted terminal"),
    el(
      "p",
      "note",
      "This command imports the module. Submitting the live form calls the function.",
    ),
    el("pre", "", "hug web " + localTarget),
  );
}
$("source").onclick = () => {
  source();
  if (model && !model.create) addEditorLink();
};
let running = null;
function runLabel() {
  const runnable =
    overviewPlan?.run_scope &&
    !running &&
    visibleEntries(overviewPlan).some((entry) => entry.eligible);
  $("module-native").hidden = $("module-web").hidden = !runnable;
  $("module-running").hidden = !running;

  $("overview-button").disabled = Boolean(saving || arranging || running);
  $("overview-button").title = running
    ? "Stop the app before returning to the overview"
    : "Return to forms overview";
  const b = $("run");
  const routeOnly = model?.source_only && !model.surfaces?.includes("ui");
  b.disabled =
    !running &&
    (!model ||
      dirty() ||
      Boolean(model.repair) ||
      conflict ||
      Boolean(routeOnly));
  const check = $("interfaces");
  check.hidden = Boolean(
    !model ||
    model.page ||
    model.create ||
    model.repair ||
    model.source_only ||
    model.surfaces?.length,
  );
  check.disabled = b.disabled || saving || Boolean(running);
  check.title = running
    ? "Stop the app before checking interfaces"
    : check.disabled
      ? "Save your work before checking interfaces"
      : "Review one saved case and adapter";
  b.replaceChildren(
    icon(running ? "stop" : "play", 14),
    document.createTextNode(running ? "Running · Stop" : "Run locally"),
  );
  b.title = running
    ? "View the running app or stop it"
    : routeOnly
      ? "Check the route and its inputs in Python"
      : b.disabled
        ? "Save your work before starting a local run"
        : "Review and start the trusted application";
}
function describeRun(state) {
  const native = state.kind === "native";
  const details = [
    row("Module", state.file),
    row(
      "Run on",
      native ? "Desktop" : state.kind === "dev" ? "Web with reload" : "Web",
    ),
  ];
  if (native) {
    if (state.route) details.push(row("Page", state.route));
    details.push(
      el(
        "p",
        "",
        "The desktop process has started. Check its window on the computer running hug studio. Restart to pick up changes.",
      ),
      el(
        "p",
        "note",
        "Stopping can interrupt work in progress. Finish any writes first.",
      ),
    );
  } else {
    const link = el("a", "app-link", "Open running app");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.href = state.url;
    details.push(
      row("Address", state.url),
      el(
        "p",
        "note",
        state.kind === "dev"
          ? "hug reloads code changes. Reload your app tab to use the new version. Stop this run before saving Python changes in hug studio."
          : "Stop and restart to pick up changes to this app.",
      ),
      link,
    );
  }
  dialog("Running locally", ...details);
  const stop = button(
    "Stop app",
    async () => {
      stop.disabled = true;
      try {
        await api("stop", { id: state.id });
        running = null;
        runLabel();
        if (modal.open && stop.isConnected) close();
        $("status").textContent = "Stopped";
      } catch (e) {
        if (modal.open && stop.isConnected) failure(e.message);
        stop.disabled = false;
      }
    },
    "secondary",
    "stop",
  );
  const back = button("Back to design", close, "primary");
  buttons.append(stop, back);
  back.focus();
  return stop;
}

function trackRun(state, show) {
  running = state;
  runLabel();
  const stop = show ? describeRun(state) : null;
  // Starting a native process does not prove its window opened. Check for
  // launch failures and ordinary exits, even after returning to design.
  if (state.kind !== "native") return;
  async function check() {
    if (running !== state) return;
    let error;
    try {
      const current = await api("runstatus");
      if (current.running && current.id === state.id)
        return setTimeout(check, 1000);
    } catch (e) {
      error = e.message;
    }
    if (running !== state) return;
    if (stop?.disabled) return setTimeout(check, 1000);
    running = null;
    runLabel();
    if (modal.open && stop?.isConnected) {
      dialog(
        "Desktop status",
        el(
          "p",
          "",
          error
            ? "Check the application before running it again."
            : "The desktop app has closed.",
        ),
      );
      if (error) failure(error);
      const back = button("Back to design", close, "primary");
      buttons.append(back);
      back.focus();
    } else if (error) runNotice(error);
  }
  setTimeout(check, 1000);
}

function runNotice(message) {
  if ($("overview").hidden) return notice(message);
  $("overview-status").hidden = false;
  $("overview-status").textContent = message;
}

async function launchApproved(op, request, start, cancel) {
  start.disabled = true;
  cancel.textContent = "Back to design";
  const label = el("p", "note", "Starting the saved application…");
  body.append(label);
  try {
    const result = await api(op, { ...request, trust: true });
    trackRun(result, modal.open && label.isConnected);
  } catch (e) {
    if (modal.open && label.isConnected) {
      label.remove();
      failure(e.message);
    } else runNotice(e.message);
  }
}

async function reviewModule(plan, surface) {
  const scope = plan.run_scope;
  const checking = el("p", "", "Checking the saved module…");
  checking.setAttribute("role", "status");
  dialog("Run trusted module?", checking);
  const cancel = button("Cancel", close, "secondary");
  buttons.append(cancel);
  cancel.focus();
  const active = () =>
    modal.open &&
    checking.isConnected &&
    plan === overviewPlan &&
    !$("overview").hidden;
  try {
    const info = await api("adaptive_run_review", { scope, surface });
    if (!active()) return;
    const expected = new Set(
      visibleEntries(plan)
        .filter((entry) => entry.eligible)
        .map((entry) => entry.name),
    );
    if (
      info.kind !== surface ||
      info.file !== scope ||
      info.name !== scope.slice(0, -3).replaceAll("/", ".") ||
      (info.route != null && info.route !== "/") ||
      !info.approval ||
      !Array.isArray(info.functions) ||
      !expected.size ||
      info.functions.length !== expected.size ||
      !info.functions.every((name) => expected.delete(name))
    )
      throw Error(
        "The selected module or run option could not be verified. Refresh the project.",
      );
    const native = surface === "native";
    const tools = el("ul", "module-tools");
    tools.setAttribute("aria-label", "Included functions");
    tools.tabIndex = 0;
    for (const name of info.functions) tools.append(el("li", "", name));
    const consent = el("label", "ack");
    const trust = el("input");
    trust.type = "checkbox";
    consent.append(
      trust,
      "I trust this module and its dependencies and authorize this run with all listed functions.",
    );
    checking.replaceWith(
      row("Run on", native ? "Desktop" : "Browser"),
      row("File", info.file),
      row("Module", info.name),
      el("h3", "", "Included functions (" + info.functions.length + ")"),
      tools,
      el(
        "p",
        "",
        native
          ? "hug opens a desktop app on this computer. Restart it to pick up changes."
          : "hug serves the app on loopback. Restart it to pick up changes.",
      ),
      el(
        "p",
        "warning",
        "Starting Python can execute package initializers, module code and imported dependencies with your permissions. They can read files, change data or contact other services.",
      ),
      el(
        "p",
        "note",
        "Discovery gives no permission to run this code. The preview cannot predict all effects of starting the app or submitting a form.",
      ),
      consent,
    );
    const start = button(
      "Trust and run",
      async () => {
        if (
          !trust.checked ||
          trust.disabled ||
          !modal.open ||
          !consent.isConnected ||
          plan !== overviewPlan
        )
          return;
        trust.disabled = true;
        await launchApproved(
          "adaptive_run",
          { scope, approval: info.approval },
          start,
          cancel,
        );
      },
      "primary",
      "play",
    );
    start.disabled = true;
    trust.onchange = () => {
      start.disabled = !trust.checked;
    };
    buttons.append(start);
  } catch (e) {
    if (!active()) return;
    checking.remove();
    failure(e.message);
  }
  cancel.focus();
}

function reviewRun(previous) {
  const request = { target, revision: previous.revision };
  const registered = !previous.page && previous.surfaces?.includes("ui");
  const choice = el("select");
  choice.setAttribute("aria-label", "Run on");
  choice.add(new Option("Web", "web"));
  choice.add(new Option("Desktop", "native"));
  if (previous.page) choice.add(new Option("Web with reload", "dev"));
  const control = row("Run on", registered ? "Web with reload" : choice);
  const cancel = button("Cancel", close, "secondary");
  async function review() {
    const surface = choice.value;
    const checking = el("p", "", "Checking the selected files…");
    checking.setAttribute("role", "status");
    // Remove the old approval before a different surface can be trusted.
    choice.disabled = true;
    dialog("Run trusted Python?", control, checking);
    buttons.append(cancel);
    try {
      const info = await api("runreview", { ...request, surface });
      if (!modal.open || !checking.isConnected || previous !== model) return;
      if (info.kind !== (registered ? "dev" : surface))
        throw Error(
          "The requested run option could not be verified. Reopen Run locally.",
        );
      const details = [row("File", info.file), row("Function", info.name)];
      if (info.route) details.push(row("Route", info.route));
      if (info.unfinished) details.push(el("p", "warning", info.unfinished));
      for (const name of info.libraries ?? [])
        details.push(row("Library import", name));
      if (info.sign_in)
        details.push(
          el(
            "p",
            "",
            "This page requests sign-in. The Python provider checks access.",
          ),
        );
      const scope =
        info.kind === "native"
          ? "hug opens a desktop window on this computer. Opening a page can read data. Changes require a restart."
          : info.kind === "dev"
            ? "hug serves every registered route in this module on loopback and reloads local edits. Opening a page can read data."
            : info.route
              ? "hug serves all registered pages and mounted assets in this module on loopback. Opening a page can read data. Changes require a restart."
              : "hug serves a live form on loopback. Submitting it calls your function.";
      checking.replaceWith(
        ...details,
        el(
          "p",
          "warning",
          "Running imports Python and its dependencies. Module code can access files, the network and other resources with your user permissions.",
        ),
        el("p", "", scope),
        el(
          "p",
          "note",
          "Submitting forms can change data. Only continue if you trust this project and its dependencies. A local run does not publish the application.",
        ),
      );
      const start = button(
        "Trust and run",
        async () => {
          choice.disabled = true;
          await launchApproved(
            "run",
            { ...request, approval: info.approval },
            start,
            cancel,
          );
        },
        "primary",
        "play",
      );
      buttons.append(start);
    } catch (e) {
      if (!modal.open || !checking.isConnected) return;
      checking.remove();
      failure(e.message);
    }
    choice.disabled = false;
    cancel.focus();
  }
  choice.onchange = review;
  review();
}

async function checkRun(surface) {
  const plan = overviewPlan;
  if (surface && (!plan?.run_scope || $("overview").hidden || saving)) return;
  if (!$("overview").hidden) epoch++;
  const previous = model;
  const checking = el("p", "", "Checking the selected files…");
  dialog("Run locally", checking);
  try {
    const state = await api("runstatus");
    if (!modal.open || !checking.isConnected || previous !== model) return;
    if (state.running) return trackRun(state, true);
    running = null;
    runLabel();
    if (surface && plan === overviewPlan && !$("overview").hidden)
      return reviewModule(plan, surface);
    if (!previous || $("run").disabled) return close();
    reviewRun(previous);
  } catch (e) {
    if (modal.open && checking.isConnected) {
      running = null;
      runLabel();
      checking.remove();
      failure(e.message);
    }
  }
}
$("run").onclick = () => checkRun();
$("module-running").onclick = () => checkRun();
$("module-native").onclick = () => checkRun("native");
$("module-web").onclick = () => checkRun("web");

async function extensionPanels() {
  const loading = el("p", "note", "Reading extension panels…");
  dialog("Extension panels", loading);
  try {
    const { panels, warning } = await api("extensionpanels");
    if (!modal.open || !loading.isConnected) return;
    loading.textContent = panels.length
      ? "Installed extensions when this session opened. Reopen Studio after changing packages."
      : "No extension panels available.";
    if (panels.length) {
      const choices = el("select");
      choices.setAttribute("aria-label", "Choose an extension panel");
      const contents = el("pre");
      contents.tabIndex = 0;
      contents.setAttribute("role", "region");
      contents.setAttribute("aria-label", "Panel contents");
      contents.setAttribute("aria-live", "polite");
      for (const [title] of panels) choices.append(el("option", "", title));
      const show = () => {
        contents.textContent = panels[choices.selectedIndex][1];
        contents.scrollTop = 0;
      };
      choices.onchange = show;
      body.append(choices, contents);
      show();
      choices.focus();
    }
    if (warning)
      failure("Some extensions need attention. Run hug extensions check.");
  } catch (error) {
    if (!modal.open || !loading.isConnected) return;
    loading.remove();
    failure(error.message);
  }
}
$("extension-panels").onclick = extensionPanels;
$("guide").onclick = () => {
  const topics = [
    [
      "Customize a function",
      "Select a field in Layers. Change its label or hint, then select the button to change its caption. Review changes shows the .hug.toml settings alongside your Python file. Save changes writes those settings.",
    ],
    [
      "Start in an empty project",
      "Choose New function to design a form. To add a page, select Create a page for this function. Anyone who can reach that page can submit the form. Review both files before saving and replace the placeholder in your Python editor before running.",
    ],
    [
      "Build a page",
      "Choose New page, enter a heading and check the module and route. Search for a function, then press Tab and Enter to add it. Before saving the Python diff, check imports, who can open the page, every submitted field and each visible column.",
    ],
    [
      "Connect a form to a table",
      "Add a form and a table. Select the table and choose the form that should refresh it after success. Select the form to choose which fields clear and where focus returns. Check both behaviors in the running app.",
    ],
    [
      "Reuse text and style",
      "On a saved page, open Manage page and choose Site appearance for navigation and colors. Editing a shared section changes its definition for every use. Change an argument on one placement to give only that copy different wording.",
    ],
    [
      "Understand a read-only layer",
      "Open View source details to find the Python. The editor leaves code it cannot safely interpret alone. If a file changes while you work, compare your draft with the latest files before saving.",
    ],
    [
      "Check a function across interfaces",
      "Save the function and its interface cases, for example file.calculate_shipping.hug.json. Choose Check interfaces, select one case and one adapter, then review what it will run. Only test trusted code with disposable resources. Changing the selection clears your consent.",
    ],
    [
      "Preview or run",
      "Preview uses sample values and never submits a form. To test real data, review and save first. Run locally lets you review Web or Desktop before starting Python. Pages also offer Web with reload. Registered web forms run with reload. Any run can change data or contact other services. Only run projects and environments you trust.",
    ],
  ];
  dialog(
    "Using hug studio",
    ...topics.map(([title, text]) => {
      const detail = el("details", "guide-topic");
      detail.append(el("summary", "", title), el("p", "", text));
      return detail;
    }),
  );
};
function keys() {
  dialog(
    "Keyboard shortcuts",
    ...[
      ["Choose adjacent layer", "↑ / ↓"],
      ["First or last listed layer", "Home / End"],
      ["Parent or first child on a page", "← / →"],
      ["Move focused layer", "Alt + ↑ / ↓"],
      ["Copy or paste in page Layers", "Ctrl + C / V"],
      ["Cut a draft layer or cancel the cut", "Ctrl + X / Esc"],
      ["Duplicate page layer", "Ctrl + D"],
      ["Remove draft layer", "Delete"],
      ["Undo", "Ctrl + Z"],
      ["Redo", "Ctrl + Shift + Z"],
      ["Review changes", "Ctrl + S"],
      ["Extension panels", "F8"],
      ["Leave preview or close dialog", "Esc"],
    ].map(([name, key]) => row(name, el("kbd", "", key))),
    el("p", "note", "Use Command instead of Ctrl on macOS."),
  );
}
$("keys").onclick = keys;
function shortcuts(e) {
  if (
    e.key === "F8" &&
    !modal.open &&
    !e.isComposing &&
    !e.altKey &&
    !e.ctrlKey &&
    !e.metaKey &&
    !e.shiftKey
  ) {
    e.preventDefault();
    extensionPanels();
    return;
  }
  if (e.target.closest?.("#project-browser")) return;
  if (modal.open || e.isComposing || e.altKey || !(e.ctrlKey || e.metaKey))
    return;
  const key = e.key.toLowerCase();
  if (key === "s") {
    e.preventDefault();
    $("review").click();
  }
  if (key === "z" || key === "y") {
    if (trying && e.target.ownerDocument === frame.contentDocument) return;
    if (["sample", "filter", "palette-filter"].includes(e.target.id)) return;
    e.preventDefault();
    $(key === "y" || e.shiftKey ? "redo" : "undo").click();
  }
}
document.addEventListener("keydown", shortcuts);
function showDiff(diff) {
  const pre = el("pre");
  pre.tabIndex = 0;
  pre.setAttribute("role", "region");
  pre.setAttribute("aria-label", "Proposed changes");
  for (const line of diff.trimEnd().split("\n"))
    pre.append(
      el(
        "span",
        line.startsWith("+") ? "plus" : line.startsWith("-") ? "minus" : "",
        line,
      ),
    );
  return pre;
}
async function review() {
  if (conflict) return compare();
  if ((!dirty() && !model?.repair) || saving) return;
  group = null;
  const data = payload();
  const cancel = button("Back to design", close, "secondary");
  cancel.autofocus = true;
  prepareDialog("Review changes", el("p", "", "Checking with hug…"));
  buttons.append(cancel);
  if (modal.open) cancel.focus();
  else modal.showModal();
  try {
    const result = await send("review", data);
    const { diff, digest } = result;
    if (!modal.open || !cancel.isConnected || data.overrides !== draft) return;
    if (model.page) projectPage(result);
    if (model.repair) {
      $("empty").hidden = true;
      $("framebox").hidden = false;
      sizeCanvas();
      display(result.html);
    }
    body.replaceChildren(
      el("h3", "", model.settings),
      showDiff(diff),
      el(
        "p",
        "note",
        model.create
          ? model.attachment
            ? "Saving adds this page to the selected module. Stop other servers before changing its registrations."
            : "Saving creates a new module. Stop other development servers first. No application code runs here."
          : model.page
            ? "Saving changes the selected layout in your Python file. The page has not been executed."
            : "Only presentation changes. Your Python file stays untouched.",
      ),
    );
    let acknowledged, keep;
    if (model.create) {
      const items = el("ul", "review-block");
      items.tabIndex = 0;
      for (const line of result.review) items.append(el("li", "", line));
      const label = el("label", "ack");
      acknowledged = el("input");
      acknowledged.type = "checkbox";
      label.append(
        acknowledged,
        document.createTextNode(
          "I reviewed the imports, access and effects of this new page.",
        ),
      );
      const summary = el("div", "change-summary");
      summary.append(
        el("h3", "", "Access and effects"),
        items,
        body.querySelector(".note"),
        label,
      );
      if (result.history_available) {
        const option = el("label", "ack");
        keep = el("input");
        keep.type = "checkbox";
        option.append(
          keep,
          document.createTextNode(
            "Remember this creation after closing. Store page text, names, connections and routes in private local history, replacing any earlier record for this project.",
          ),
        );
        summary.append(option);
      }
      body.append(summary);
    }
    const save = button(
      "Save changes",
      async () => {
        saving = true;
        save.disabled = true;
        $("close").disabled = true;
        cancel.disabled = true;
        try {
          const saved = await send("save", {
            ...data,
            digest,
            acknowledged: acknowledged?.checked,
            remember: keep?.checked,
          });
          if (model.create) {
            const attached = Boolean(model.attachment);
            rememberCatalog(await api("project"));
            await open(saved.target);
            if (target !== saved.target)
              throw Error(
                "Module saved. Reopen the project to inspect the new page.",
              );
            if (attached) reversalButton(saved);
            else historyButton(target);
            if (saved.history_warning) notice(saved.history_warning);
          } else apply(saved, !model.page && !model.repair);
          close();
          $("status").textContent = "Saved";
          selectedRow()?.focus();
        } catch (e) {
          failure(e.message + " Check the file on disk before retrying.");
        } finally {
          saving = false;
          $("close").disabled = false;
          cancel.disabled = false;
          controls(!modal.open);
        }
      },
      "primary",
    );
    save.disabled = !diff || Boolean(acknowledged);
    if (acknowledged)
      acknowledged.onchange = () => {
        save.disabled = !acknowledged.checked || !diff;
      };
    buttons.append(save);
    if (acknowledged && document.activeElement === cancel) acknowledged.focus();
  } catch (e) {
    if (!modal.open || !cancel.isConnected) return;
    body.replaceChildren();
    failure(e.message);
  }
}
modal.oncancel = (e) => {
  if (saving) e.preventDefault();
};
$("review").onclick = review;
// A field rename is a developer decision. No preselected mapping and no
// values from unvalidated settings enter the inspector.
function repairPanel() {
  const { stale, fields, candidates, order } = model.repair;
  selection = null;
  $("filter").disabled = true;
  $("tree").replaceChildren(...fields.map((k) => el("p", "parameter", k)));
  $("count").textContent = fields.length;
  $("reset").hidden = true;
  $("reset").onclick = null;
  $("properties").replaceChildren();
  empty(
    "Repair saved settings",
    "The Python signature changed. Choose what to keep in " +
      model.settings +
      ". Review the preview and diff before saving.",
  );
  const block = el("div", "block");
  block.append(
    el(
      "h3",
      "",
      Object.keys(stale).some((k) => fields.includes(k))
        ? "Review changed fields"
        : "Match renamed fields",
    ),
    el(
      "p",
      "note",
      "Each choice applies to the saved properties shown below. Your Python stays unchanged.",
    ),
  );
  function picker(label, options, value, update) {
    const select = el("select");
    select.setAttribute("aria-label", label);
    select.add(new Option("Choose an action", ""));
    for (const [id, title] of options) select.add(new Option(title, id));
    select.value = value ?? "";
    select.onchange = () => {
      const next = structuredClone(draft);
      update(next, select.value);
      undo.push(remember());
      redo = [];
      draft = next;
      controls();
      if (!$("framebox").hidden)
        empty(
          "Review the new choices",
          "Review changes to refresh this preview.",
        );
    };
    const entry = el("div");
    entry.append(el("span", "prop-heading", label), select);
    block.append(entry);
  }
  for (const [name, properties] of Object.entries(stale)) {
    picker(
      name + " · " + properties.join(", "),
      fields.includes(name)
        ? [["-", "Remove incompatible row count"]]
        : [
            ...candidates.map((k) => [k, "Use " + k]),
            ["-", "Discard settings"],
          ],
      draft.fields?.[name] === null ? "-" : draft.fields?.[name],
      (next, value) => {
        next.fields ??= {};
        if (value) next.fields[name] = value === "-" ? null : value;
        else delete next.fields[name];
      },
    );
  }
  if (order)
    picker(
      "Saved order",
      [
        ["remap", "Keep order with new names"],
        ["reset", "Use Python order"],
      ],
      draft.order,
      (next, value) => {
        if (value) next.order = value;
        else delete next.order;
      },
    );
  block.append(button("Review repair", () => review(), "primary", "diff"));
  $("properties").append(block);
  controls();
}

function draftPalette() {
  compose.palette(
    catalog(),
    insert,
    null,
    model.site_routes,
    model.asset_prefixes,
  );
}
function apply(next, keepHistory = false) {
  leaveOverview();
  clearTimeout(timer);
  epoch++;
  if (
    loadedExample &&
    !next.examples?.some((entry) => entry.id === loadedExample.entry.id)
  )
    resetPreviewInputs();
  model = next.repair ? { ...next, overrides: {} } : next;
  formRows = null;
  fieldsByName = new Map(model.fields?.map((f) => [f.name, f]));
  tree = model.page ? layers(model.page.root) : null;
  clipboard = null;
  $("palette").inert = false;
  if (model.repair || model.create || model.source_only) {
    clearExample();
    repaintExample = undefined;
    trying = false;
    $("try").setAttribute("aria-pressed", "false");
    $("design").setAttribute("aria-pressed", "true");
  }
  editing = Boolean(model.create);
  const sections =
    model.page &&
    !model.create &&
    !model.site_error &&
    (!model.readonly || model.shared || model.actor) &&
    tree.get("0").node.children.length
      ? model.sections
      : null;
  $("palette").hidden = !model.create && !sections?.length;
  $("palette").querySelector("h2").textContent = sections?.length
    ? "Reusable sections"
    : "Insert";
  $("manage").hidden = !model.page || model.create === true;
  $("discard").hidden = !model.create;
  if (model.create) draftPalette();
  else if (sections?.length) compose.palette([], insert, sections);
  group = null;
  frame.title = model.page ? "Page layout preview" : "Synthetic form preview";
  draft = structuredClone(model.overrides);
  if (!keepHistory) {
    undo = [];
    redo = [];
  }
  if (model.page) selection = "0";
  else if (model.source_only) selection = null;
  else if (!model.repair && !field(selection) && !selection?.startsWith("@"))
    selection = model.fields[0]?.name ?? "@button";
  $("source").disabled = false;
  $("file").textContent = model.create ? model.settings : targets[target].file;
  $("function").textContent = model.name;
  const template = document.createElement("template");
  if (model.page) template.innerHTML = model.html;
  const heading = template.content.querySelector("h1")?.textContent.trim();
  document.title = (heading || model.name) + " — hug studio";
  $("empty").hidden = true;
  $("framebox").hidden = false;
  $("filter").value = "";
  conflict = false;
  notice();
  $("filter").disabled = $("try").disabled = Boolean(model.source_only);
  if (model.source_only) {
    frame.onload = null;
    frame.removeAttribute("srcdoc");
    previewLoaded = false;
    html = "";
    $("tree").replaceChildren();
    $("count").textContent = "0";
    $("reset").hidden = true;
    $("reset").onclick = null;
    $("properties").replaceChildren(
      row("Definition", targets[target].file + ":" + model.line),
    );
    empty(
      model.surfaces?.includes("ui") ? "Read-only form" : "Read-only route",
      model.source_only,
    );
    $("empty").append(
      button(
        "View Python location",
        () => $("source").click(),
        "primary",
        "code",
      ),
    );
    controls();
    return;
  }
  if (model.repair) {
    frame.removeAttribute("srcdoc");
    html = "";
    return repairPanel();
  }
  outline();
  inspector();
  controls();
  sizeCanvas();
  display(model.html);
}
function empty(title, text) {
  $("framebox").hidden = true;
  $("empty").hidden = false;
  $("empty").replaceChildren(el("h1", "", title), el("p", "", text));
}
function focusTarget() {
  const destination = model.source_only
    ? $("empty").querySelector("button")
    : model.repair
      ? $("properties").querySelector("select,button")
      : selectedRow();
  destination?.focus();
}
async function open(id, overviewSelection) {
  const request = ++epoch;
  try {
    const next = await api("open", { target: id });
    if (request !== epoch || (overviewSelection && modal.open)) return;
    if (overviewPlan && !overviewPlan.entries.some((e) => e.target === id))
      overviewPlan = overviewRoot;
    target = id;
    resetPreviewInputs();
    selection = null;
    close();
    apply(next);
    if (overviewSelection) {
      const { key, revision } = overviewSelection;
      if (!model.source_only && !model.repair && !model.page) {
        if (revision && revision !== model.revision) {
          choose("@form");
          notice("The form changed. Choose a field from the updated preview.");
        } else if (key.startsWith("@") || field(key)) choose(key);
      }
      focusTarget();
      if (field(selection)) $("prop-label")?.focus();
    }
  } catch (e) {
    if (request !== epoch) return;
    if (overviewSelection && !$("overview").hidden) {
      const error = $("overview-status");
      error.hidden = false;
      error.textContent = e.message;
      error.scrollIntoView({ block: "nearest" });
    } else if (modal.open) failure(e.message);
    else {
      empty("Can’t preview this form", e.message);
      $("empty").append(button("Try again", () => open(id), "secondary"));
    }
  }
}
// New pages use a structured hug intent. The editor never constructs
// Python expressions or simulates a component render.
const catalog = () =>
  targets.map((t, id) => ({ ...t, id })).filter((t) => !t.removed);
async function followSection(page, key, name) {
  if (dirty() || saving || conflict)
    return notice(
      "Review or discard current changes before following a section.",
    );
  if (page !== model.name) {
    const sibling = catalog().find(
      (t) =>
        t.file === targets[target].file &&
        t.name === page &&
        t.surfaces.includes("page"),
    );
    if (!sibling) return notice("Reopen the file to find this page.");
    await open(sibling.id);
    if (target !== sibling.id) return;
  }
  if (tree?.get(key)?.node.properties.section?.value !== name)
    return notice(
      "The shared section moved. Choose its current position in Layers.",
    );
  choose(key);
  selectedRow()?.focus();
}
// A saved page clipboard is a layer address in the current snapshot.
// Applying a different snapshot clears it. No text leaves the tab.
function canCopySaved() {
  return (
    model.page &&
    !model.create &&
    !editing &&
    !trying &&
    !saving &&
    !conflict &&
    !arranging &&
    !dirty() &&
    !model.site_repair &&
    (!model.readonly || model.actor || model.shared)
  );
}
function savedLayer(op, key = selection) {
  if (!canCopySaved()) return;
  const destination = tree.get(key);
  if (op === "copy") {
    if (!destination.parent) return notice("Select a child layer to copy.");
    clipboard = key;
    choose(key);
    selectedRow()?.focus();
    return;
  }
  const source = op === "duplicate" ? destination : tree.get(clipboard);
  if (!source?.parent) return notice("Copy a child layer on this page first.");
  const inside =
    op === "paste" && ["row", "column"].includes(destination.node.kind);
  const parent = inside ? destination : tree.get(destination.parent);
  if (!parent) return;
  reviewOperation({
    kind: "copy_component",
    path: source.path,
    parent: parent.path,
    index: inside ? parent.node.children.length : destination.index + 1,
  });
}
function pageActions() {
  return {
    model,
    tree,
    selection,
    dialog,
    buttons,
    close,
    catalog: catalog(),
    reviewOperation,
  };
}
function acceptCatalog(result) {
  rememberCatalog(result);
  recoveryNotice(result.recovery);
  if (!pendingSaves.length) return true;
  failure("Resolve pending saves before editing the page.");
  return false;
}
async function startInsertion() {
  const current = model;
  const key = selection;
  const progress = el("p", "", "Checking available functions…");
  dialog("Insert component", progress);
  buttons.append(button("Cancel", close, "secondary"));
  try {
    const result = await api("rescan");
    if (!modal.open || !progress.isConnected) return;
    if (model !== current || selection !== key || dirty() || conflict)
      return failure("The page changed. Check the selection and try again.");
    if (acceptCatalog(result)) insertComponent(pageActions());
  } catch (e) {
    if (modal.open && progress.isConnected) failure(e.message);
  }
}
function managePage() {
  if (dirty() || !model?.page || model.create || saving) return;
  const context = { target, revision: model.revision };
  management.managePage({
    model,
    catalog: catalog(),
    previewSite: (operation) =>
      api("manage", { ...context, mode: "preview", operation }),
    tree,
    selection,
    dialog,
    body,
    buttons,
    close,
    attach: () => newPage(true),
    insert: startInsertion,
    repair: () => repairField(pageActions()),
    reviewOperation,
  });
}
$("manage").onclick = managePage;
function reversalLabel(token, redo) {
  return (
    (redo ? "Redo " : "Undo ") +
    (token.startsWith("stub-") ? "function creation" : "page change")
  );
}
function reversalButton(result) {
  if (!result.reverse) return;
  const change = $("reverse");
  change.hidden = false;
  change.textContent = reversalLabel(result.reverse, result.redo);
  change.onclick = () => reviewOperation(null, result.reverse);
}
async function reviewOperation(
  operation,
  token,
  back,
  backLabel = "Back to appearance",
) {
  if (saving) return;
  if (dirty())
    return notice("Save or discard your draft before changing a saved page.");
  const op = token ? "reverse" : "manage";
  const request = token
    ? { token }
    : { target, revision: model.revision, operation, mode: "review" };
  const checking = el("p", "", "Checking references and routes…");
  let title = token ? "Review saved change" : "Review page change";
  if (
    !token &&
    ["copy_component", "move_component"].includes(operation?.kind)
  ) {
    const source = tree.get([0, ...operation.path].join("."));
    const parent = tree.get([0, ...operation.parent].join("."));
    const moving = operation.kind === "move_component";
    // The planner accepts a gap in the original tree. Show the position
    // authors will see after the source has left that group.
    const shifts =
      moving && source.parent === parent.key && source.index < operation.index;
    title =
      (moving ? "Move " : "Copy ") +
      source.node.kind +
      " to position " +
      (operation.index + (shifts ? 0 : 1)) +
      " in " +
      (operation.parent.length
        ? parent.node.kind + " " + parent.key
        : "the outer " + parent.node.kind);
  }
  dialog(title, checking);
  try {
    const result = await api(op, request);
    if (!modal.open || !checking.isConnected) return;
    const ack = management.showOperation(body, result, showDiff, buttons);
    const cancel = button(
      back ? backLabel : "Cancel",
      back || close,
      "secondary",
    );
    const save = button(
      token ? reversalLabel(token, result.redo) : "Save page change",
      async () => {
        if (!ack.checked || saving) return;
        saving = true;
        save.disabled = true;
        cancel.disabled = true;
        $("close").disabled = true;
        try {
          const saved = await api(op, {
            ...request,
            digest: result.digest,
            mode: token ? undefined : "save",
            acknowledged: true,
          });
          reversalButton(saved);
          rememberCatalog(await api("project"));
          if (saved.target === null) {
            if (token?.startsWith("stub-")) {
              clearSelection(
                result.files?.length > 1
                  ? "Function and page creation undone"
                  : "Function creation undone",
                result.files?.length > 1
                  ? "The two new modules were removed. Redo creation to restore both."
                  : "The new module was removed. Redo creation to restore it.",
              );
              if (!catalog().length) newActions($("empty"));
            } else
              clearSelection(
                "Page removed",
                "Check existing links and clients before running this module.",
              );
            close();
          } else {
            await open(saved.target);
            if (saved.function_target != null)
              implementationNotice(saved, targets[saved.function_target].file);
            else if (
              token?.startsWith("stub-") &&
              target === saved.target &&
              model.body_line
            )
              implementationNotice(model, targets[target].file);
          }
          $("status").textContent = "Saved";
        } catch (e) {
          failure(e.message);
        } finally {
          saving = false;
          cancel.disabled = false;
          $("close").disabled = false;
          controls(!modal.open);
        }
      },
      "primary",
    );
    save.disabled = true;
    ack.onchange = () => {
      save.disabled = !ack.checked;
    };
    buttons.append(cancel, save);
    cancel.focus();
  } catch (e) {
    if (!checking.isConnected) return;
    body.replaceChildren();
    failure(e.message);
    buttons.append(
      button(back ? backLabel : "Close", back || close, "secondary"),
    );
  }
}
function clearSelection(title, text) {
  leaveOverview();
  clearExample();
  repaintExample = undefined;
  resetPreviewInputs();
  model = null;
  formRows = null;
  fieldsByName.clear();
  clipboard = null;
  target = null;
  draft = null;
  tree = null;
  undo = [];
  redo = [];
  epoch++;
  clearTimeout(timer);
  shownDraft = null;
  previewLoaded = false;
  enableChecks();
  frame.onload = null;
  frame.removeAttribute("srcdoc");
  html = "";
  $("tree").replaceChildren();
  $("properties").replaceChildren();
  $("count").textContent = "0";
  $("file").textContent = "";
  $("function").textContent = "Open project";
  $("source").disabled = true;
  $("manage").hidden = true;
  $("palette").hidden = true;
  empty(title, text);
  $("empty").append(button("Browse project", project, "primary"));
  $("discard").hidden = true;
  document.title = "hug studio";
  conflict = false;
  notice();
  controls();
}
$("discard").onclick = () => {
  if (!model?.create || saving) return;
  dialog(
    "Discard draft?",
    el(
      "p",
      "",
      "Your draft for " +
        model.name +
        " will be lost. Files on disk will stay unchanged.",
    ),
  );
  buttons.append(
    button("Keep editing", close, "secondary"),
    button(
      "Discard draft",
      () => {
        const previous = model.previous;
        close();
        clearSelection(
          "Draft discarded",
          "Choose another page or start a new one.",
        );
        if (previous != null) open(previous);
        else if (!catalog().length) newActions($("empty"));
      },
      "primary",
    ),
  );
};

async function openDraft(intent, trigger, actor, attachment) {
  const previous = target;
  const result = attachment
    ? await api("manage", {
        ...attachment,
        mode: "preview",
        operation: { kind: "attach", intent, actor },
      })
    : await api("create", { mode: "preview", intent, actor });
  if (!result.page)
    throw Error(
      "Check the new route and component references before creating this page.",
    );
  if (!modal.open || !trigger.isConnected) return;
  target = null;
  resetPreviewInputs();
  close();
  apply({
    ...result,
    create: true,
    site_routes: attachment ? model.site_routes : [],
    asset_prefixes: attachment ? model.asset_prefixes : [],
    overrides: intent,
    actor,
    attachment,
    previous,
  });
  choose("0");
  $("palette-filter").focus();
}

function newPage(attach = false) {
  const attachment =
    attach === true ? { target, revision: model.revision } : null;
  if (dirty()) {
    dialog(
      "Finish your current changes",
      el("p", "", "Save or undo the current changes before creating a page."),
    );
    buttons.append(
      button("Back to design", close, "secondary"),
      button("Review changes", review, "primary"),
    );
    return;
  }
  dialog(attachment ? "Add page to " + model.settings : "New page");
  const read = compose.createForm(body, attachment ? model.settings : null);
  const access = el("div", "choose-access");
  body.append(access);
  let readActor;
  const create = button(
    "Create draft",
    async () => {
      const intent = read();
      create.disabled = true;
      try {
        await openDraft(intent, create, readActor(), attachment);
      } catch (e) {
        failure(e.message);
        create.disabled = false;
      }
    },
    "primary",
  );
  create.disabled = true;
  buttons.append(button("Cancel", close, "secondary"), create);
  api("actors")
    .then((result) => {
      if (!modal.open || !create.isConnected || !acceptCatalog(result)) return;
      readActor = compose.access(access, result.actors);
      create.disabled = false;
    })
    .catch((e) => {
      if (create.isConnected) failure(e.message);
    });
}
$("new").onclick = newPage;
function insert({ kind, fn }, atKey = null) {
  if (!model.create && kind === "section") {
    if (trying || arranging || saving || conflict) return;
    if (dirty())
      return notice("Save or undo local edits before inserting a section.");
    return insertComponent({
      ...pageActions(),
      selection: atKey ?? selection,
      sectionName: fn.name,
    });
  }
  if (!model.create || arranging) return;
  const key = atKey ?? selection;
  const entry = tree.get(key);
  if (!entry) return;
  const group = compose.locate(draft, key).children ? key : entry.parent;
  const at = atKey
    ? group === key
      ? compose.locate(draft, key).children.length
      : entry.index + 1
    : Number($("at").value);
  function add(columns, image) {
    const next = structuredClone(draft);
    compose
      .locate(next, group)
      .children.splice(
        at,
        0,
        image ?? compose.makeComponent(kind, next, fn, columns),
      );
    return changeLayout(null, group + "." + at, null, next);
  }
  if (kind === "image")
    return imageDialog(pageActions(), (image) => add(null, image), true);
  if (kind !== "table") return add();
  dialog(
    "Add a table",
    row("Reader", fn.file + " · " + fn.name),
    el(
      "p",
      "note",
      "Enter the public field names to display, separated by commas. Check the reader’s permissions before exposing any data.",
    ),
  );
  const { columns, read } = publicColumns(body, fn);
  buttons.append(
    button("Cancel", close, "secondary"),
    button(
      "Add table",
      () => {
        const names = read();
        if (!names) return;
        close();
        add(names);
      },
      "primary",
    ),
  );
  columns.focus();
}
function arrange(op, value, key = selection) {
  if (!model?.create || trying || arranging || saving || conflict) return;
  const entry = tree.get(key);
  if (!entry) return;
  if (op === "copy" || op === "cut" || op === "cancel-cut") {
    if (clipboard?.cut && clipboard.problem === $("problem").textContent)
      notice();
    if (op === "cancel-cut") clipboard = null;
    else {
      if (!entry.parent) return notice("Choose a child layer first.");
      if (op === "cut" && tree.get(entry.parent).node.children.length === 1)
        return notice(
          "A group needs at least one component. Add another item first.",
        );
      // Keep the layer and its event links in place until hug accepts the move.
      clipboard =
        op === "cut"
          ? { cut: key, root: draft.root, node: entry.node }
          : compose.copyLayer(draft, key);
    }
    choose(key, false);
    selectedRow()?.focus();
    $("status").textContent = !clipboard
      ? "Cut canceled"
      : clipboard.cut
        ? "Cut " + clipboard.node.kind
        : "Copied " + clipboard.node.kind;
    return;
  }
  const next = structuredClone(draft);
  if (op === "paste" || op === "duplicate") {
    if (op === "duplicate" && !entry.parent) return;
    const clip = op === "paste" ? clipboard : compose.copyLayer(draft, key);
    if (!clip) return;
    if (clip.cut && clip.root !== draft.root) {
      clip.problem = "The draft changed. Cut the layer again before pasting.";
      return notice(clip.problem);
    }
    const group =
      op === "paste" && compose.locate(next, key).children ? key : entry.parent;
    const items = compose.locate(next, group).children;
    const at =
      op === "paste" && key === selection
        ? Number($("at").value)
        : group === key
          ? items.length
          : entry.index + 1;
    if (clip.cut) {
      const moved = compose.transfer(next, tree, clip.cut, group, at);
      if (!moved) {
        clip.problem = "Choose a different position outside the cut layer.";
        return notice(clip.problem);
      }
      return changeLayout(null, moved, null, next);
    }
    try {
      items.splice(at, 0, compose.pasteLayer(next, clip));
    } catch (error) {
      notice(error.message);
      return;
    }
    return changeLayout(null, group + "." + at, null, next);
  }
  if (!entry.parent) return;
  if (op === "transfer") {
    const moved = compose.transfer(next, tree, key, value);
    if (moved) return changeLayout(null, moved, null, next);
    return;
  }
  const items = compose.locate(next, entry.parent).children;
  const node = items[entry.index];
  let selected = key;
  if (op === "move") {
    if (value < 0 || value >= items.length || value === entry.index) return;
    items.splice(entry.index, 1);
    items.splice(value, 0, node);
    selected = entry.parent + "." + value;
  } else if (op === "wrap") {
    items[entry.index] = { kind: value, children: [node] };
  } else if (op === "remove") {
    if (items.length === 1)
      return notice(
        "A group needs at least one component. Add another item first.",
      );
    items.splice(entry.index, 1);
    selected = entry.parent;
  }
  return changeLayout(null, selected, null, next);
}
function forgetHistory() {
  dialog(
    "Forget page history?",
    el(
      "p",
      "",
      "Remove this project's last creation record from memory and configured local history. Your files will stay unchanged.",
    ),
  );
  const forget = button(
    "Forget history",
    async () => {
      forget.disabled = true;
      try {
        await api("forgethistory");
        $("saved-history").hidden = true;
        $("old-history")?.remove();
        if (forget.isConnected) close();
      } catch (e) {
        if (forget.isConnected) failure(e.message);
        forget.disabled = false;
      }
    },
    "primary",
  );
  buttons.append(button("Cancel", close, "secondary"), forget);
}
let savedTarget;
function historyButton(id, removed = false) {
  savedTarget = id;
  $("saved-history").hidden = false;
  $("saved-history").textContent = removed
    ? "Redo page creation"
    : "Undo page creation";
}
$("saved-history").onclick = async () => {
  if (dirty())
    return notice("Review or undo your draft before changing a saved file.");
  const id = savedTarget;
  const checking = el("p", "", "Checking the file and its callers…");
  dialog("Review saved change", checking);
  try {
    const change = await api("history", { target: id });
    if (!checking.isConnected || !modal.open) return;
    const label = change.removing
      ? "Remove created file"
      : "Restore created file";
    dialog(label);
    const ack = management.showOperation(body, change, showDiff, buttons);
    const confirm = button(
      label,
      async () => {
        if (!ack.checked || saving) return;
        confirm.disabled = true;
        saving = true;
        $("close").disabled = true;
        cancel.disabled = true;
        try {
          const result = await api("history", {
            target: id,
            digest: change.digest,
          });
          historyButton(id, result.removed);
          targets[id].removed = result.removed;
          if (!result.removed) await open(id);
          else {
            close();
            if (target === id)
              clearSelection(
                "Page creation undone",
                "Your original functions are unchanged. Reopen a function or redo the creation.",
              );
          }
          if (result.history_warning) notice(result.history_warning);
        } catch (e) {
          failure(e.message);
        } finally {
          saving = false;
          $("close").disabled = false;
          cancel.disabled = false;
          controls();
        }
      },
      "primary",
    );
    const cancel = button("Cancel", close, "secondary");
    confirm.disabled = true;
    ack.onchange = () => {
      confirm.disabled = !ack.checked;
    };
    buttons.append(
      button("Forget history", forgetHistory, "secondary"),
      cancel,
      confirm,
    );
    cancel.focus();
  } catch (e) {
    if (!checking.isConnected || !modal.open) return;
    body.replaceChildren();
    failure(e.message);
    buttons.append(button("Forget history", forgetHistory, "secondary"));
  }
};

function implementationNotice(result, path) {
  const id = result.function_target;
  const message =
    "Replace the placeholder on line " +
    result.body_line +
    " in " +
    path +
    " before running.";
  if (id == null) {
    notice(message + " Use View source details to open your editor.");
    $("source").focus();
    return;
  }
  notice(message);
  const action = button(
    "Go to function",
    async () => {
      if (dirty() || saving || conflict)
        return notice(
          "Review your current page changes before switching to the function.",
        );
      await open(id);
      if (target === id) $("source").click();
    },
    "secondary",
    "code",
  );
  $("problem").append(" ", action);
  action.focus();
}
function newFunction() {
  if (dirty() || saving) {
    dialog(
      "Finish your current changes",
      el(
        "p",
        "",
        "Save or discard the current draft before starting a new function.",
      ),
    );
    buttons.append(
      button("Back to design", close, "secondary"),
      button("Review changes", review, "primary"),
    );
    return;
  }
  const entry = loadedExample?.entry;
  const example =
    entry &&
    model?.example_editable &&
    !model.source_only &&
    !model.surfaces?.length &&
    !model.page &&
    !model.repair &&
    !conflict &&
    !targets[target]?.removed &&
    model.examples?.some((item) => item.id === entry.id)
      ? { entry, name: model.name, target, revision: model.revision }
      : null;
  startFunction({
    api,
    example,
    dialog,
    buttons,
    close,
    showDiff,
    failure,
    body,
    save: async (plan, digest) => {
      saving = true;
      $("close").disabled = true;
      try {
        const result = await api("stub", {
          ...plan,
          mode: "save",
          digest,
          acknowledged: true,
        });
        reversalButton(result);
        rememberCatalog(await api("project"));
        await open(result.target);
        if (target !== result.target)
          throw Error(
            "The new function was saved. Reopen its module to continue.",
          );
        implementationNotice(result, plan.signature.path);
      } finally {
        saving = false;
        $("close").disabled = false;
        controls(!modal.open);
      }
    },
  });
}
function newActions(panel, first = false) {
  if (catalog().length && !dirty() && !saving) {
    panel.append(
      button(
        "Start from functions",
        () =>
          suggestPage({
            catalog: catalog(),
            api,
            dialog,
            buttons,
            close,
            openDraft,
          }),
        "secondary",
        "form",
      ),
    );
  }
  const create = button(
    "New function",
    newFunction,
    first ? "primary" : "secondary",
    "code",
  );
  panel.append(
    create,
    button("New page", newPage, first ? "secondary" : "primary", "plus"),
  );
  return create;
}

let overviewPlan, disposeOverview;
const navigation = new Map();
let overviewRoot;
const scopeSelect = $("overview-scope");
async function readScope(scope) {
  if (scope === "project") return overviewRoot;
  if (
    !overviewRoot?.scopes?.some(
      (item) => item.scope === scope && item.count > 0,
    )
  )
    throw Error("This selection is no longer available. Refresh the project.");
  const { adaptive } = await api("adaptive_scope", {
    scope,
    scope_revision: overviewRoot.scope_revision,
  });
  const next = formOverview({ adaptive, targets }, true);
  if (!next || next.scope !== scope)
    throw Error(
      "The project changed. Refresh the list before choosing a package or module.",
    );
  return next;
}
async function switchScope(scope) {
  if ($("overview").hidden || !overviewRoot || saving) return;
  const request = ++epoch;
  const previous = overviewPlan;
  const active = () =>
    request === epoch &&
    previous === overviewPlan &&
    !modal.open &&
    !$("overview").hidden;
  scopeSelect.value = previous.scope ?? "project";
  try {
    const next = await readScope(scope);
    if (!active()) return;
    overviewPlan = next;
    showOverview();
    scopeSelect.focus();
  } catch (e) {
    if (active()) {
      $("overview-status").hidden = false;
      $("overview-status").textContent = e.message;
      scopeSelect.focus();
    }
  }
}
scopeSelect.onchange = () => switchScope(scopeSelect.value);
$("back-project").onclick = () => switchScope("project");

function rememberCatalog(result) {
  targets = result.targets;
  overviewRoot = overviewPlan = formOverview(result);
  $("overview-button").hidden = !overviewPlan;
}
function leaveOverview() {
  if (!disposeOverview) return;
  disposeOverview();
  disposeOverview = null;
  document.body.classList.remove("browsing");
  $("overview").hidden = true;
}
function showOverview() {
  const current = target;
  clearSelection("Choose a form", "Open a form to edit its presentation.");
  trying = false;
  $("try").setAttribute("aria-pressed", "false");
  $("design").setAttribute("aria-pressed", "true");
  document.body.classList.add("browsing");
  $("function").textContent = "Browse project";
  $("overview").hidden = false;
  $("overview-status").hidden = true;
  $("overview-status").textContent = "";
  const { editable, history, warning } = overviewPlan;
  $("overview-warning").hidden = !warning;
  $("overview-warning").textContent = warning ?? "";
  const title = showScopes(
    overviewRoot,
    overviewPlan,
    scopeSelect,
    $("back-project"),
    $("scope-origin"),
  );
  $("project-layout").replaceChildren(
    icon("column"),
    document.createTextNode(title),
  );
  $("project-layout").hidden =
    !editable || overviewPlan.entries.filter((e) => e.eligible).length < 2;
  $("layout-history").hidden = !editable || !history;
  $("layout-history").textContent =
    history === "redo" ? "Redo layout" : "Undo layout";
  document.title = "Forms overview — hug studio";
  const scope = overviewPlan.scope ?? "project";
  if (!navigation.has(scope)) navigation.set(scope, {});
  disposeOverview = renderOverview(
    $("overview-list"),
    overviewPlan,
    current,
    (id, key = "@form", revision) => open(id, { key, revision }),
    navigation.get(scope),
    () => epoch++,
  );
}
function arrangeProject(history) {
  const plan = overviewPlan;
  if (!plan?.editable || saving || $("overview").hidden) return;
  epoch++;
  projectLayout(plan, history, {
    dialog,
    buttons,
    close,
    showDiff,
    failure,
    heading: $("project-layout").textContent.trim(),
    lock(value) {
      saving = value;
      $("close").disabled = value;
    },
    async reload() {
      const result = await api("rescan");
      if (result.version !== 1)
        throw Error("Reopen hug studio with a matching version of hug.");
      rememberCatalog(result);
      recoveryNotice(result.recovery);
      let warning;
      if (overviewRoot && plan.scope && plan.scope !== "project") {
        try {
          overviewPlan = await readScope(plan.scope);
        } catch (e) {
          warning = e.message;
        }
      }
      close();
      if (overviewPlan) {
        showOverview();
        if (warning) {
          $("overview-status").hidden = false;
          $("overview-status").textContent = "Layout saved. " + warning;
        }
        if ($("project-layout").hidden) scopeSelect.focus();
        else $("project-layout").focus();
      } else {
        clearSelection(
          "Project updated",
          "Choose a function or page to inspect it.",
        );
        project();
      }
    },
  });
}
$("project-layout").onclick = () => arrangeProject(null);
$("layout-history").onclick = () => arrangeProject(overviewPlan.history);

$("overview-button").onclick = () => {
  if (!overviewPlan || saving || arranging || running) return;
  if (!dirty()) return showOverview();
  dialog(
    "Unsaved changes",
    el(
      "p",
      "",
      "Discard your edits to " +
        model.name +
        " before returning to the overview?",
    ),
  );
  const keep = button("Keep editing", close, "secondary");
  buttons.append(
    keep,
    button(
      "Discard and return",
      () => {
        close();
        showOverview();
      },
      "secondary",
    ),
    button("Review changes", review, "primary", "diff"),
  );
  keep.focus();
};

function project({ reviewRecovery = false, warning } = {}) {
  if (!$("overview").hidden) epoch++;
  const recovery = el("section", "recovery");
  const updateRecovery = (expanded) => {
    showRecovery(recovery, expanded);
    if (recovery.hidden) input.removeAttribute("aria-describedby");
    else input.setAttribute("aria-describedby", "recovery-message");
  };
  const input = el("input"),
    list = el("div", "project-results");
  input.placeholder = "Search files and functions";
  input.setAttribute("aria-label", input.placeholder);
  input.type = "search";
  const bar = el("div", "project-filter");
  const registration = el("select");
  function syncRegistration() {
    const groups = new Set();
    for (const item of targets)
      if (!item.removed)
        for (const surface of item.surfaces ?? []) groups.add(surface);
    setRegistrationChoices(registration, groups);
  }
  const summary = el("p", "note");
  summary.setAttribute("role", "status");
  const changes = new Map();
  const refresh = button(
    "Refresh list",
    async () => {
      // The footer is shared by every dialog. A slow refresh must not
      // disable controls that replace this picker after Escape.
      const actions = [...buttons.children];
      for (const action of actions) action.disabled = true;
      refresh.disabled = list.inert = true;
      summary.className = "note";
      summary.textContent = "Checking Python files…";
      try {
        const result = await api("rescan");
        if (!modal.open || !bar.isConnected) return;
        if (result.version !== 1)
          throw Error("Reopen hug studio with a matching version of hug.");
        // A second window can have refreshed first. Compare this tab's
        // last visible catalog with the new one using stable server IDs.
        let added = 0,
          updated = 0,
          removed = 0;
        changes.clear();
        result.targets.forEach((item, id) => {
          const previous = targets[id];
          if (item.removed) {
            if (previous && !previous.removed) removed++;
          } else if (!previous || previous.removed) {
            added++;
            changes.set(id, "New");
          } else if (!equal(item, previous)) {
            updated++;
            changes.set(id, "Updated");
          }
        });
        const inOverview = !$("overview").hidden;
        rememberCatalog(result);
        if (inOverview) {
          if (overviewPlan) showOverview();
          else
            clearSelection(
              "Project updated",
              "Choose a function or page to inspect it.",
            );
        }
        if (model?.create) {
          draftPalette();
          inspector();
          redraw(false);
        }
        summary.textContent =
          added + " added · " + updated + " updated · " + removed + " removed";
        if (targets[target]?.removed) {
          summary.className = "warning";
          summary.textContent +=
            ". " +
            model.name +
            " is no longer available." +
            (dirty()
              ? " Your draft is still in this tab."
              : " Choose another item.");
        }
        const wasPending = pendingSaves.length > 0;
        recoveryNotice(result.recovery);
        updateRecovery(recovery.querySelector("details")?.open);
        if (wasPending && !pendingSaves.length)
          summary.textContent +=
            " No pending saves found. Review your changes before retrying.";
        buttons.replaceChildren();
        newActions(buttons);
        syncRegistration();
        render();
      } catch (error) {
        summary.className = "warning";
        summary.textContent = error.message;
      } finally {
        if (bar.isConnected) {
          refresh.disabled = list.inert = false;
          for (const action of actions) action.disabled = false;
          if (modal.open) input.focus();
        }
      }
    },
    "secondary",
    "reset",
  );
  syncRegistration();
  bar.append(input, refresh, registration);
  summary.textContent =
    "Refresh after adding, renaming or removing Python functions in your editor.";
  if (warning) {
    summary.className = "warning";
    summary.textContent = warning;
  }
  updateRecovery(reviewRecovery);
  dialog("Choose a function or page", bar, summary, recovery, list);
  newActions(buttons);
  async function openChoice(id) {
    await open(id);
    if (modal.open || target !== id) return;
    focusTarget();
  }
  const render = () => {
    list.replaceChildren();
    let shown = 0;
    targets.forEach(
      ({ name, file, line, surfaces = [], removed = false }, i) => {
        if (removed || !matchesRegistration(registration.value, surfaces))
          return;
        if (
          !(name + " " + file + " " + surfaces.join(" "))
            .toLowerCase()
            .includes(input.value.toLowerCase())
        )
          return;
        if (shown++ >= 100) return;
        const b = button(
          "",
          () => {
            if (i === target) return close();
            if (dirty()) {
              dialog(
                "Unsaved changes",
                el(
                  "p",
                  "",
                  "Discard your edits to " +
                    model.name +
                    " before opening " +
                    name +
                    "?",
                ),
              );
              buttons.append(
                button("Keep editing", close, "secondary"),
                button("Discard and open", () => openChoice(i), "primary"),
              );
            } else openChoice(i);
          },
          "target",
          surfaces.includes("page") ? "column" : "form",
        );
        const details = el("span", "target-details");
        const title = el("span", "target-name");
        title.append(el("span", "", name));
        if (surfaces.length)
          title.append(el("span", "tag", surfaces.join(", ")));
        if (changes.has(i)) title.append(el("span", "tag", changes.get(i)));
        details.append(title, el("code", "", file + ":" + line));
        b.append(details, icon("right"));
        list.append(b);
      },
    );
    if (!shown) list.append(el("p", "note", "No matching public functions."));
    if (shown > 100)
      list.append(
        el("p", "note", "Showing the first 100 matches. Narrow your search."),
      );
  };
  input.oninput = render;
  registration.onchange = render;
  render();
  if (reviewRecovery && !recovery.hidden)
    recovery.querySelector("summary").focus();
  else input.focus();
}
$("project").onclick = project;
window.onbeforeunload = (e) => {
  if (dirty()) {
    e.preventDefault();
    e.returnValue = true;
  }
};

// Apply only changes relative to our old baseline. Unrelated disk edits win.
function merge(base, local, disk, path = "", collisions = []) {
  if (equal(base, local) || equal(local, disk)) return disk;
  if (equal(base, disk)) return local;
  if (
    [base, local, disk].every(
      (v) =>
        v === undefined || (v && typeof v === "object" && !Array.isArray(v)),
    )
  ) {
    const obj = {};
    for (const key of new Set(
      [base, local, disk].flatMap((v) => Object.keys(v ?? {})),
    )) {
      const value = merge(
        base?.[key],
        local?.[key],
        disk?.[key],
        path ? path + "." + key : key,
        collisions,
      );
      if (value !== undefined) obj[key] = value;
    }
    return Object.keys(obj).length ? obj : undefined;
  }
  collisions.push(path);
  return local;
}
// Only reuse display edits on an unchanged public projection. The server
// resolves paths on the new source and requires a fresh reviewed diff.
function canReapplyPage(current) {
  if (
    !model.page ||
    !current.page ||
    model.create ||
    model.actor ||
    current.actor ||
    model.readonly ||
    current.readonly ||
    model.shared ||
    current.shared ||
    model.name !== current.name ||
    model.settings !== current.settings ||
    model.page.route !== current.page.route ||
    model.html !== current.html ||
    !equal(model.success_inputs, current.success_inputs) ||
    !equal(model.available_filters, current.available_filters) ||
    !draft.edits?.length ||
    !draft.edits.every(({ op }) => ["text", "level", "button"].includes(op))
  )
    return false;
  // Lines and byte offsets may shift when editing a different function.
  function same(a, b) {
    return (
      ["column", "row", "heading", "text", "form", "table"].includes(a.kind) &&
      a.kind === b.kind &&
      a.target === b.target &&
      a.binding === b.binding &&
      Boolean(a.reference) === Boolean(b.reference) &&
      equal(a.fields, b.fields) &&
      Object.keys(a.properties).length === Object.keys(b.properties).length &&
      Object.entries(a.properties).every(
        ([key, prop]) =>
          Object.hasOwn(b.properties, key) &&
          prop.value === b.properties[key].value,
      ) &&
      a.children.length === b.children.length &&
      a.children.every((child, i) => same(child, b.children[i]))
    );
  }
  return same(model.page.root, current.page.root);
}
function reapplyButton(current, overrides) {
  const previous = draft;
  const reapply = button(
    "Reapply and review",
    async () => {
      reapply.disabled = true;
      const selected = selection;
      try {
        await send("preview", {
          target,
          revision: current.revision,
          overrides,
        });
        if (!modal.open || !reapply.isConnected || draft !== previous) return;
        apply(current);
        if (current.page) {
          editing = true;
          selection = selected;
        }
        edit((next) => {
          for (const key in next) delete next[key];
          Object.assign(next, overrides);
        });
        close();
        review();
      } catch (e) {
        if (modal.open && reapply.isConnected) failure(e.message);
      } finally {
        reapply.disabled = false;
      }
    },
    "primary",
  );
  return reapply;
}
async function compare() {
  if (targets[target]?.removed) {
    dialog(
      "Selection unavailable",
      el(
        "p",
        "warning",
        model.name +
          " is no longer listed in " +
          targets[target].file +
          ". Restore the same public name in Python and refresh the list to continue here.",
      ),
      el(
        "h3",
        "",
        dirty() ? "Your unsaved changes" : "Last inspected settings",
      ),
      el("pre", "", JSON.stringify(draft, null, 2)),
    );
    buttons.append(
      button("Return to canvas", close, "secondary"),
      button("Browse project", project, "primary"),
    );
    return;
  }
  const loading = el("p", "", "Reading current files…");
  dialog("Compare with disk", loading);
  try {
    const current = await api("open", { target });
    if (!modal.open || !loading.isConnected) return;
    if (
      model.page ||
      current.page ||
      model.repair ||
      current.repair ||
      current.source_only ||
      model.source_only
    ) {
      const canReapply = canReapplyPage(current);
      body.replaceChildren(
        el(
          "p",
          "warning",
          canReapply
            ? "The visible layout still matches. Python behavior may have changed. Check the source before running the app. Reapply your wording and heading levels to review a new diff."
            : (current.source_only ??
                (model.repair || current.repair
                  ? "Field names changed. Review these drafts before reopening."
                  : "The layout may have moved. Reopen the current file before redoing your changes.")),
        ),
        el("h3", "", "Current source on disk"),
        el(
          "pre",
          "",
          current.page
            ? Array.from(
                layers(current.page.root).values(),
                (entry) => entry.key + "  " + entry.title,
              ).join("\n")
            : (current.repair?.fields.join(", ") ?? current.name),
        ),
        el("h3", "", "Your unsaved changes"),
        el("pre", "", JSON.stringify(draft, null, 2)),
      );
      buttons.append(
        button("Keep draft", close, "secondary"),
        button(
          "Discard draft and reopen",
          () => {
            apply(current);
            close();
          },
          canReapply ? "secondary" : "primary",
        ),
      );
      if (canReapply) buttons.append(reapplyButton(current, draft));
      return;
    }
    const conflicts = [];
    const merged =
      merge(model.overrides, draft, current.overrides, "", conflicts) ?? {};
    body.replaceChildren(
      el(
        "p",
        "",
        "Your draft is still here. Review both versions before continuing.",
      ),
      el("h3", "", "Current settings on disk"),
      el("pre", "", JSON.stringify(current.overrides, null, 2)),
      el("h3", "", "Your draft"),
      el("pre", "", JSON.stringify(draft, null, 2)),
    );
    if (conflicts.length)
      body.append(
        el(
          "p",
          "warning",
          "Both versions changed " +
            conflicts.join(", ") +
            ". Reapplying uses your values on these properties.",
        ),
      );
    buttons.append(
      button("Keep editing", close),
      button(
        "Discard draft",
        () => {
          apply(current);
          close();
        },
        "secondary",
      ),
      reapplyButton(current, merged),
    );
  } catch (e) {
    if (!modal.open || !loading.isConnected) return;
    body.replaceChildren();
    failure(e.message + " Fix the source or settings, then compare again.");
    body.append(el("pre", "", JSON.stringify(draft, null, 2)));
  }
}
$("compare").onclick = compare;
// A short burst follows a change. Back off between unchanged reads. One
// outstanding chain per tab, including checks requested on return to the tab.
const activeDelay = 150,
  idleDelay = 1600;
let delay = activeDelay,
  checkTimer,
  checking = false,
  queued = false,
  failed;
function wake() {
  clearTimeout(checkTimer);
  if (document.hidden) return;
  delay = activeDelay;
  if (checking) queued = true;
  else checkTimer = setTimeout(watch, 0);
}
async function watch() {
  checking = true;
  const original = model,
    id = target;
  const current = () =>
    model === original &&
    target === id &&
    !document.hidden &&
    !modal.open &&
    !saving &&
    !arranging;
  let revision, exampleRevision;
  delay = Math.min(idleDelay, delay * 2);
  try {
    if (!original || original.create || !current()) return;
    ({ revision, example_revision: exampleRevision } = await api("status", {
      target: id,
    }));
    if (!current()) return;
    if (
      revision === original.revision &&
      exampleRevision === original.example_revision
    ) {
      failed = null;
      if (conflict) {
        conflict = false;
        notice();
        redraw(false);
      }
      return;
    }
    if (!dirty()) {
      // Continue checking for repairs without parsing the same invalid
      // document on every short poll. Transient read failures still retry.
      if (
        failed?.target === id &&
        failed.revision === revision &&
        failed.exampleRevision === exampleRevision &&
        performance.now() < failed.retryAt
      )
        return;
      const fresh = await api("open", { target: id });
      if (!current()) return;
      if (!dirty()) {
        failed = null;
        delay = activeDelay;
        // A companion-only update invalidates a loaded example. The same
        // form can keep hand-entered trial values and keyboard focus.
        if (loadedExample || fresh.revision !== original.revision)
          resetPreviewInputs();
        // Read focus after the request. Moving to search while it was
        // pending should not hand the keyboard back to Layers.
        const inLayers = $("tree").contains(document.activeElement);
        const key = document.activeElement.dataset.key;
        const before = inLayers && tree?.get(key);
        apply(fresh);
        if (inLayers) {
          const after = tree?.get(key);
          if (
            before &&
            after &&
            before.node.kind === after.node.kind &&
            before.title === after.title &&
            before.node.target === after.node.target &&
            before.node.binding === after.node.binding
          )
            choose(key);
          focusTarget();
        }
        if (!fresh.repair) $("status").textContent = "Reloaded from disk";
        return;
      }
    }
    if (!conflict) {
      delay = activeDelay;
      notice(
        "Files changed outside hug studio. Your draft is preserved.",
        true,
      );
    }
  } catch (e) {
    if (current()) {
      if (
        !conflict ||
        failed?.revision !== revision ||
        failed?.exampleRevision !== exampleRevision
      )
        delay = activeDelay;
      failed = {
        target: id,
        revision,
        exampleRevision,
        retryAt: performance.now() + idleDelay,
      };
      notice("Preview out of date. " + e.message, true);
    }
  } finally {
    checking = false;
    if (!document.hidden) checkTimer = setTimeout(watch, queued ? 0 : delay);
    queued = false;
  }
}
checkTimer = setTimeout(watch, activeDelay);
window.addEventListener("focus", wake);
document.addEventListener("visibilitychange", wake);
modal.addEventListener("close", wake);
// Only marker names are public. Never interpret a file or review record as
// instructions, and keep unusual directory names on a single logical line.
let pendingSaves = [];
function recoveryPath(name) {
  return name.replace(
    /[\p{Cc}\p{Bidi_Control}\p{Zl}\p{Zp}]/gu,
    (ch) => "\\u" + ch.codePointAt(0).toString(16).padStart(4, "0"),
  );
}
function pendingTitle() {
  return pendingSaves.length === 1
    ? "One save needs review."
    : pendingSaves.length + " saves need review.";
}
function recoveryNotice(names) {
  pendingSaves = names || [];
  $("save-recovery")?.remove();
  if (!pendingSaves.length) return;
  const panel = el("div", "recovery");
  panel.id = "save-recovery";
  const title = el("strong", "", pendingTitle());
  title.setAttribute("role", "alert");
  panel.append(
    title,
    el("code", "", recoveryPath(pendingSaves[0])),
    button(
      "Review recovery steps",
      () => project({ reviewRecovery: true }),
      "secondary",
    ),
  );
  $("layers").prepend(panel);
}
function showRecovery(panel, expanded) {
  panel.replaceChildren();
  panel.hidden = !pendingSaves.length;
  if (panel.hidden) return;
  const details = el("details");
  details.open = !!expanded;
  details.append(
    el("summary", "", "Review recovery steps"),
    el(
      "p",
      "",
      "Stop running apps and automatic reload. Pause writes from other editors. Back up the whole project privately, including hidden files.",
    ),
  );
  const group = (suffix, title, help) => {
    const names = pendingSaves.filter((name) => name.endsWith(suffix));
    if (!names.length) return;
    details.append(
      el("h4", "", title),
      el("pre", "", names.map(recoveryPath).join("\n")),
      el("p", "", help),
    );
  };
  group(
    ".recovery",
    "Grouped saves",
    "Check each module against a trusted copy. The review.json file can be wrong. Never run recovery files or restore them automatically.",
  );
  group(
    ".tmp",
    "Temporary files",
    "Compare each temporary file with the Python or .hug.toml files in its folder. The original may still be intact.",
  );
  details.append(
    el(
      "p",
      "",
      "Keep newer edits. Once you verify the project, move these items to private storage outside it. Choose Refresh list and review again.",
    ),
  );
  const message = el(
    "p",
    "",
    "New saves and runs are blocked. Wait for any active save to finish.",
  );
  message.id = "recovery-message";
  panel.append(el("h3", "", pendingTitle()), message, details);
}
async function startEditor(choice, leave) {
  const receipt = await api("historyinfo").catch((e) => ({ error: e.message }));
  const data = await api("project");
  if (data.version !== 1)
    throw Error("Reopen hug studio with a matching version of hug.");
  leave?.();
  rememberCatalog(data);
  const visible = catalog();
  if (receipt.target != null) historyButton(receipt.target, !receipt.removing);
  if (receipt.error) {
    const stale = el("div", "warning");
    stale.append(
      el("p", "", "Couldn’t restore page history. " + receipt.error),
      button("Forget history", forgetHistory, "secondary"),
    );
    stale.id = "old-history";
    $("layers").prepend(stale);
  }
  recoveryNotice(data.recovery);
  const clear =
    !pendingSaves.length && !receipt.error && receipt.target == null;
  if (choice && clear) {
    const selected = resolveChoice(data, choice);
    if (selected != null) return open(selected, { key: "@form" });
  }
  if (!choice && visible.length === 1) await open(visible[0].id);
  else if (!choice && overviewPlan && clear) showOverview();
  else if (choice || visible.length) {
    empty(
      "Choose a function or page",
      "Select a public function or page to inspect it.",
    );
    $("empty").append(button("Browse project", project, "primary"));
    if (choice)
      project({
        reviewRecovery: Boolean(pendingSaves.length),
        warning: clear
          ? "This definition changed or has no eligible standalone form. Choose a function or page."
          : "Review save or history information before choosing a form.",
      });
    else project();
  } else {
    empty(
      "Start with a function or page",
      "Choose New function to design a form. You can add its page in the same step. New page starts with a heading.",
    );
    const actions = el("div", "first-actions");
    $("empty").append(actions);
    const create = newActions(actions, true);
    $("empty").querySelector("p").id = "first-help";
    create.setAttribute("aria-describedby", "first-help");
    if (
      !pendingSaves.length &&
      !receipt.error &&
      document.activeElement === document.body
    )
      create.focus();
  }
}
try {
  const root = await api("project_tree", { module: "" }).catch((error) => ({
    deferred: true,
    module: "",
    modules: [],
    callables: [],
    warnings: [error.message],
  }));
  if (root.deferred) browseProject(root, startEditor);
  else await startEditor();
} catch (e) {
  empty("Couldn’t open the project", e.message);
}
