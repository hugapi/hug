import { api } from "./api.js";
import { button, el, icon } from "./controls.js";

const layouts = {
  auto: "Automatic",
  grid: "Grid",
  stack: "Stack",
  sidebar: "Sidebar",
  single: "Single form",
};
const scopeNames = { project: "Project", package: "Package", module: "Module" };

function layoutReason(plan) {
  const reason = plan.origins?.layout_reason;
  return typeof reason === "string" ? reason.trim() : "";
}

function origins(plan) {
  if (!plan.origins) return "";
  const { layout, order } = plan.origins;
  const reason = layoutReason(plan);
  const details = reason ? [reason] : [];
  if (layout || !reason) {
    const source = layout
      ? layout === plan.scope
        ? " set here"
        : " from " + layout
      : " chosen automatically";
    details.push((layouts[plan.layout] ?? plan.layout) + source);
  }
  details.push(
    order?.length ? "Order from " + order.join(" → ") : "Discovery order",
  );
  return details.join(" · ");
}

// Only the server's published scopes can be visited. In particular a local
// preview for one function doesn't expand a named launch to its siblings.
export function showScopes(root, plan, select, back, description) {
  const scopes = (root.scopes?.filter((s) => s.count > 0) ?? []).sort(
    (a, b) => Number(b.kind === "project") - Number(a.kind === "project"),
  );
  select.replaceChildren();
  const current = plan.scope ?? "project";
  const level = scopes.find((s) => s.scope === current)?.kind ?? "project";
  for (const item of scopes) {
    const label =
      item.kind === "project"
        ? "Whole project"
        : scopeNames[item.kind] + " · " + item.scope;
    select.add(new Option(label + " (" + item.count + ")", item.scope));
  }
  select.value = current;
  const selectable = scopes.length > 1;
  select.closest("label").hidden = !selectable;
  back.hidden = !selectable || level === "project";
  description.textContent = selectable ? origins(plan) : layoutReason(plan);
  select.closest(".overview-scopes").hidden =
    !selectable && !description.textContent;
  return scopeNames[level] + " layout";
}

// Never infer a grouping from filenames or the number of Python symbols. Only
// the server can decide which public forms belong in a simultaneous preview.
export function formOverview({ adaptive, targets, recovery }, scoped = false) {
  if (
    recovery?.length ||
    (!["grid", "stack", "sidebar"].includes(adaptive?.layout) &&
      !(
        adaptive?.layout === "single" &&
        (scoped || adaptive.origins?.organization?.hidden?.length)
      ))
  )
    return;
  const entries = adaptive.entries;
  if (
    !Array.isArray(entries) ||
    entries.filter((e) => e.eligible).length < (scoped ? 1 : 2)
  )
    return;
  if (
    !entries.every(({ target, file, name }) => {
      const t = targets[target];
      return t && !t.removed && t.file === file && t.name === name;
    })
  )
    return;
  return adaptive;
}

// Settings IDs use / on every host. A saved module can be projected in
// several scopes. Only its own Module layout dialog can change these IDs.
function identity(entry) {
  return entry.file.replaceAll("\\", "/") + ":" + entry.name;
}

// Run checks membership independently of how sections are presented.
export function visibleEntries(plan) {
  const hidden = new Set(plan.origins?.organization?.hidden);
  return hidden.size
    ? plan.entries.filter(
        (entry) => !entry.eligible || !hidden.has(identity(entry)),
      )
    : plan.entries;
}

// The service supplies module sections in the order shared with both apps.
// Preserve the full inventory in the settings dialog for later restoration.
function presented(plan) {
  const visible = visibleEntries(plan);
  const excluded = new Set(plan.origins?.organization?.hidden);
  const hidden = excluded.size
    ? plan.entries.filter(
        (entry) => entry.eligible && excluded.has(identity(entry)),
      )
    : [];
  if (!plan.sections?.some((section) => section.label))
    return { entries: visible, hidden };
  const forms = new Map(
    visible
      .filter((entry) => entry.eligible)
      .map((entry) => [entry.name, entry]),
  );
  const entries = [];
  for (const { label, names } of plan.sections)
    for (const name of names) {
      const entry = forms.get(name);
      if (entry) entries.push({ ...entry, group: label });
    }
  for (const entry of visible) if (!entry.eligible) entries.push(entry);
  return { entries, hidden };
}

// Both design surfaces map the exact same synthetic leaf controls. A file
// picker has no name and a record fieldset is a group, not a field.
export function markForm(doc, fields, model) {
  doc.querySelector("header").dataset.key = "@form";
  doc.querySelector(".result").dataset.key = "@result";
  const upload = model.fields?.find((item) => item.file);
  for (const node of fields.querySelectorAll(
    ":is(.preview-fields, fieldset.record) > :not(fieldset.record, legend)",
  )) {
    const input = node.querySelector("[name]");
    if (input) node.dataset.key = input.name;
    else if (upload && node.querySelector('input[type="file"]:disabled'))
      node.dataset.key = upload.name;
    else if (node.tagName === "BUTTON") node.dataset.key = "@button";
  }
}

function preview(article, entry, model, visit, sizes) {
  const frame = el("iframe");
  frame.title = entry.name + " in " + entry.file + " preview";
  frame.setAttribute("sandbox", "allow-same-origin");
  frame.onload = () => {
    const doc = frame.contentDocument;
    const fields = doc?.querySelector(".preview-fields");
    if (!frame.isConnected || !fields) return;
    const css = doc.createElement("style");
    css.textContent = `
      body.hug { padding:0; min-height:0; background:none; --hug-space:clamp(1rem,5vw,1.75rem) }
      .hug main { width:100%; border:0; border-radius:0; box-shadow:none }
      .hug header { padding:0; margin:var(--hug-space) var(--hug-space) 0 }
      .hug h1 { font-size:1.45rem }
      .hug .preview-notice { display:none }
      .hug .preview-fields { gap:1rem }
      .hug [data-key] { position:relative }
      .hug button.edit-layer {
        position:absolute; inset:0; width:100%; height:100%; margin:0; padding:0;
        background:transparent; border:0; border-radius:.625rem;
      }
      .hug button.edit-layer:hover { outline:2px dashed var(--hug-accent); outline-offset:3px }
      .hug button.edit-layer:focus-visible { outline:3px solid var(--hug-accent); outline-offset:3px }
    `;
    doc.head.append(css);
    markForm(doc, fields, model);
    for (const item of doc.querySelectorAll("[data-key]")) {
      const key = item.dataset.key;
      const edit = doc.createElement("button");
      const label =
        key === "@form"
          ? "form title"
          : key === "@result"
            ? "result"
            : key === "@button"
              ? "submit button"
              : (model.overrides.fields?.[key]?.label ??
                model.defaults.fields[key].label.value);
      edit.setAttribute("aria-label", "Edit " + label);
      edit.className = "edit-layer";
      edit.onclick = () => visit(entry.target, key, model.revision);
      // Leave every sample inert, including the synthetic submit button.
      // The only interactive element for a layer is its edit action.
      let layer = item;
      if (item.tagName === "BUTTON") {
        layer = doc.createElement("div");
        item.replaceWith(layer);
        layer.append(item);
        layer.dataset.key = key;
        delete item.dataset.key;
      }
      for (const child of layer.children) child.inert = true;
      layer.append(edit);
    }
    const main = doc.querySelector("main");
    const size = new ResizeObserver(() => {
      if (article.isConnected)
        frame.style.height =
          Math.ceil(main.getBoundingClientRect().height) + "px";
    });
    sizes.push(size);
    size.observe(main);
  };
  frame.srcdoc = model.html;
  article.lastElementChild.replaceWith(frame);
}

// Leave room for interactive requests while a manual grid is opening.
// Queued previews can be discarded if a different scope has been chosen.
const previewLanes = [Promise.resolve(), Promise.resolve()];

// The overview is a read-only snapshot. Opening a layer always goes back to
// the server, never promotes this projection to an editable draft.
function renderEntry(list, entry, current, visit, deferred) {
  const sizes = [];
  const { target, file, name, eligible, reason } = entry;
  const article = el("article");
  article.dataset.target = target;
  const title = el("h3");
  title.append(el("code", "", name), el("span", "", file));
  const bar = el("div", "overview-bar");
  const edit = button("Edit form", () => visit(target), "secondary");
  edit.setAttribute("aria-label", "Edit form " + name + " in " + file);
  bar.append(icon("form", 20), title, edit);
  const state = el("p", "note", "Loading preview…");
  article.append(bar, state);
  list.append(article);
  if (current === target) edit.focus();
  const separate = (message) => {
    edit.textContent = "Open";
    edit.setAttribute("aria-label", "Open " + name + " in " + file);
    state.textContent = message || "Open separately to inspect this function.";
  };
  if (!eligible) {
    separate(reason);
    return () => {};
  }
  // A manual grid or stack can span hundreds of tools. Keep all edit
  // buttons reachable but retain only nearby frames and the focused frame.
  let request;
  const release = () => {
    for (const size of sizes) size.disconnect();
    sizes.length = 0;
  };
  function load() {
    if (request || !article.isConnected) return;
    const pending = previewLanes
      .shift()
      .then(async () => {
        if (pending !== request || !article.isConnected) return;
        const opened = await api("open", { target });
        if (pending !== request || !article.isConnected) return;
        if (opened.repair || opened.source_only || opened.page || !opened.html)
          return separate(
            opened.repair ? "Review the saved settings for this form." : null,
          );
        preview(article, entry, opened, visit, sizes);
      })
      .catch((e) => {
        if (pending === request) separate(e.message);
      });
    request = pending;
    previewLanes.push(pending);
  }
  if (!deferred) load();
  else {
    state.style.height = "18rem";
    article.addEventListener("focusin", load);
    deferred.set(article, (visible) => {
      if (visible) return load();
      // Firefox can omit :focus-within on the card while its iframe
      // owns the keyboard. Keep it alive through Space keyup.
      if (article.contains(document.activeElement)) return;
      // Discard a pending open as well as an already mounted frame.
      request = null;
      const frame = article.querySelector("iframe");
      if (!frame) return;
      release();
      // Keep the exact scroll position, even with a mix of form sizes.
      state.style.height = frame.offsetHeight + "px";
      frame.replaceWith(state);
    });
  }
  return release;
}

// Build the tree from public projected paths, never from local filesystem
// access. Buttons carry server indices even when search changes the order.
function hierarchy(list, entries, current, visit, state, cancelOpening) {
  const panel = el("section", "overview-nav");
  panel.setAttribute("aria-label", "Project functions");
  const input = el("input");
  input.type = "search";
  input.placeholder = "Search functions";
  input.setAttribute("aria-label", input.placeholder);
  input.setAttribute("aria-describedby", "search-help");
  const help = el(
    "p",
    "note",
    entries[0].group != null
      ? "Search groups, files, names, signatures and documentation."
      : "Search files, names, signatures and documentation.",
  );
  help.id = "search-help";
  const tree = el("div", "overview-tree");
  const count = el("p", "note");
  count.setAttribute("role", "status");
  const detail = el("div", "overview-detail");
  const crumbs = el("div", "overview-path");
  crumbs.setAttribute("role", "navigation");
  crumbs.setAttribute("aria-label", "Function path");
  const slot = el("div");
  detail.append(crumbs, slot);
  const skip = button(
    "Go to selected form",
    () => slot.querySelector("button").focus(),
    "skip",
  );
  panel.append(input, help, skip, tree, count);
  list.append(panel, detail);

  const index = entries.map((entry) => ({
    entry,
    text: [
      entry.file,
      entry.name,
      entry.signature,
      entry.doc,
      entry.group ?? "",
    ]
      .join(" ")
      .toLowerCase(),
  }));
  const expanded = (state.expanded ??= new Set());
  let active =
    entries.find((e) => e.target === current) ??
    entries.find((e) => e.eligible);
  let dispose, branches, selected;
  const paths = (entry) => {
    let key = "";
    const result = entry.file.split(/[\\/]/).map((name) => {
      key = key ? key + "/" + name : name;
      return { key, name };
    });
    if (entry.group != null)
      result.push({ key: key + "\0" + entry.group, name: entry.group });
    return result;
  };
  const reveal = (entry) => {
    for (const { key } of paths(entry)) expanded.add(key);
  };
  const change = (entry, trigger) => {
    cancelOpening();
    active = entry;
    dispose?.();
    slot.replaceChildren();
    dispose = renderEntry(slot, entry, null, visit);
    if (trigger) {
      selected?.removeAttribute("aria-current");
      selected = trigger;
      selected.setAttribute("aria-current", "true");
    }
    crumbs.replaceChildren();
    for (const { name, key } of paths(entry)) {
      const link = button(name, () => {
        reveal(entry);
        input.value = state.query = "";
        render();
        branches.get(key).querySelector("summary").focus();
      });
      crumbs.append(link, icon("right", 14));
    }
    crumbs.append(el("code", "", entry.name));
    if (trigger && matchMedia("(max-width: 760px)").matches)
      slot.querySelector("button").focus();
  };

  function render() {
    const query = input.value.trim().toLowerCase();
    state.query = input.value;
    branches = new Map();
    selected = null;
    tree.replaceChildren();
    let matches = 0;
    for (const { entry, text } of index) {
      if (query && !text.includes(query)) continue;
      matches++;
      let owner = tree;
      for (const { name, key } of paths(entry)) {
        let branch = branches.get(key);
        if (!branch) {
          branch = el("details");
          branch.open = Boolean(query) || expanded.has(key);
          branch.append(el("summary", "", name));
          branch.ontoggle = () => {
            if (!branch.isConnected || query) return;
            if (branch.open) expanded.add(key);
            else expanded.delete(key);
          };
          owner.append(branch);
          branches.set(key, branch);
        }
        owner = branch;
      }
      const action = button(
        entry.name,
        () => change(entry, action),
        "",
        entry.eligible ? "form" : "code",
      );
      action.dataset.target = entry.target;
      action.title = entry.name + entry.signature;
      if (entry === active) {
        action.setAttribute("aria-current", "true");
        selected = action;
      }
      owner.append(action);
    }
    count.textContent = matches
      ? matches + (matches === 1 ? " function" : " functions")
      : "No matches. Try another search.";
  }
  input.oninput = render;
  input.onkeydown = (e) => {
    if (e.key === "ArrowDown") tree.querySelector("summary")?.focus();
    else if (e.key === "Enter") {
      const first = tree.querySelector("button");
      if (first) {
        first.click();
        slot.querySelector("button").focus();
      }
    } else return;
    e.preventDefault();
  };
  tree.onkeydown = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const focus = e.target;
    const branch = focus.closest("details");
    if (!branch) return;
    if (e.key === "ArrowLeft") {
      if (focus.tagName === "SUMMARY" && branch.open) branch.open = false;
      else
        (focus.tagName === "SUMMARY"
          ? branch.parentElement.closest("details")
          : branch
        )
          ?.querySelector("summary")
          .focus();
    } else if (e.key === "ArrowRight" && focus.tagName === "SUMMARY") {
      if (!branch.open) branch.open = true;
      else {
        const child = focus.nextElementSibling;
        (child?.tagName === "BUTTON"
          ? child
          : child?.querySelector("summary")
        )?.focus();
      }
    } else if (["Home", "End", "ArrowUp", "ArrowDown"].includes(e.key)) {
      const items = [...tree.querySelectorAll("summary, button")].filter(
        (n) => n.getClientRects().length,
      );
      const i = items.indexOf(focus);
      const next =
        e.key === "Home"
          ? 0
          : e.key === "End"
            ? items.length - 1
            : i + (e.key === "ArrowUp" ? -1 : 1);
      if (next < 0) input.focus();
      else items[next]?.focus();
    } else return;
    e.preventDefault();
  };

  reveal(active);
  input.value = state.query ?? "";
  render();
  if (!selected && current != null) {
    input.value = "";
    render();
  }
  change(active, null);
  if (current != null) selected?.focus();
  return () => dispose?.();
}

export function renderOverview(
  list,
  plan,
  current,
  visit,
  state,
  cancelOpening,
) {
  list.replaceChildren();
  list.className = "overview-forms " + plan.layout;
  const { entries, hidden } = presented(plan);
  if (hidden.length) {
    const restore = !plan.editable
      ? "Open the project folder and choose this module to restore forms."
      : plan.scope.endsWith(".py")
        ? "Restore forms in Module layout."
        : "Choose the module under Show to restore forms in Module layout.";
    list.append(
      el(
        "p",
        "overview-hidden",
        hidden.length +
          (hidden.length === 1 ? " form hidden. " : " forms hidden. ") +
          restore,
      ),
    );
  }
  let dispose;
  if (plan.layout === "sidebar" && entries.some((entry) => entry.eligible))
    dispose = hierarchy(list, entries, current, visit, state, cancelOpening);
  else {
    const deferred =
      entries.filter((e) => e.eligible).length > 4 ? new Map() : null;
    const cards = entries.map((entry, index) => {
      if (entry.group !== entries[index - 1]?.group)
        list.append(
          el("h2", "overview-group", entry.group ?? "Open separately"),
        );
      return renderEntry(list, entry, current, visit, deferred);
    });
    let observer;
    if (deferred) {
      observer = new IntersectionObserver(
        (records) => {
          for (const { target, isIntersecting } of records)
            deferred.get(target)(isIntersecting);
        },
        { rootMargin: "200px" },
      );
      for (const card of deferred.keys()) observer.observe(card);
    }
    dispose = () => {
      observer?.disconnect();
      cards.forEach((remove) => remove());
    };
  }
  return () => {
    dispose();
    list.replaceChildren();
  };
}

// Work on a draft keyed by stable function IDs, independent of the
// current selection or order. Leaving review to edit preserves this draft.
function moduleOptions(plan, list, forms) {
  const original = plan.origins?.organization ?? {};
  const groups = new Map(Object.entries(original.groups ?? {}));
  const hidden = new Set(original.hidden);
  const options = new Map();
  for (const [i, form] of forms.entries()) options.set(list.options[i], form);

  const panel = el("fieldset", "layout-options");
  const title = el("legend");
  const label = el("label", "layout-group", "Group label");
  const group = el("input");
  group.placeholder = "Ungrouped";
  label.append(group);
  const shown = el("input");
  shown.type = "checkbox";
  const visibility = el("label");
  visibility.append(shown, "Show in this module");
  const restore = button(
    "Show all forms",
    () => {
      hidden.clear();
      for (const option of options.keys()) describe(option);
      refresh();
      shown.focus();
    },
    "secondary",
  );
  const actions = el("div", "layout-moves");
  actions.append(visibility, restore);
  const help = el("p", "note");
  panel.append(title, label, actions, help);

  function describe(option) {
    const entry = options.get(option);
    const key = identity(entry);
    option.text =
      entry.name +
      (groups.has(key) ? " · " + groups.get(key) : "") +
      (hidden.has(key) ? " · Hidden" : "");
  }
  for (const option of options.keys()) describe(option);
  function refresh() {
    const entry = options.get(list.selectedOptions[0]);
    panel.hidden = !entry;
    if (!entry) return;
    const key = identity(entry);
    title.textContent = entry.name;
    group.value = groups.get(key) ?? "";
    shown.checked = !hidden.has(key);
    shown.disabled = shown.checked && hidden.size === forms.length - 1;
    restore.disabled = !hidden.size;
    help.textContent =
      (shown.disabled || hidden.size === forms.length
        ? "Keep at least one form visible. "
        : "") +
      "Forms sharing a label appear together. The first visible form sets the group’s position. Hiding affects this module’s preview and app. Python access is unchanged.";
  }
  group.oninput = () => {
    const option = list.selectedOptions[0];
    const key = identity(options.get(option));
    if (group.value) groups.set(key, group.value);
    else groups.delete(key);
    describe(option);
  };
  shown.onchange = () => {
    const option = list.selectedOptions[0];
    const key = identity(options.get(option));
    if (shown.checked) hidden.delete(key);
    else hidden.add(key);
    describe(option);
    refresh();
  };
  // A stale setting triggers an automatic projection with no old IDs.
  // Explicit reset must still clear the module’s order, groups and hidden
  // list together. Otherwise each stale ID can block the other repairs.
  const configured = Boolean(
    plan.warning ||
    original.hidden?.length ||
    Object.keys(original.groups ?? {}).length,
  );
  function changes(reset) {
    if (reset) return configured ? { hidden: [], groups: {} } : null;
    const sameVisibility =
      hidden.size === (original.hidden?.length ?? 0) &&
      (original.hidden ?? []).every((key) => hidden.has(key));
    if (
      !sameVisibility ||
      forms.some(
        (entry) =>
          groups.get(identity(entry)) !== original.groups?.[identity(entry)],
      )
    )
      return {
        hidden: sameVisibility ? (original.hidden ?? []) : [...hidden],
        groups: Object.fromEntries(groups),
      };
  }
  return { panel, refresh, changes, configured };
}

// Project preferences are a separate, reviewed transaction. Neither changing
// a select nor moving a row can write settings or start a form.
export function projectLayout(plan, history, ui) {
  const { dialog, buttons, failure, close, showDiff } = ui;
  const local = plan.scope && plan.scope !== "project";
  const heading = ui.heading;
  const forms = plan.entries.filter((e) => e.eligible);
  let order = plan.order.slice();
  const layout = el("select");
  layout.setAttribute("aria-label", "Layout");
  if (local) layout.add(new Option("Inherit parent layout", "inherit"));
  for (const [key, name] of Object.entries(layouts))
    if (key !== "single") layout.add(new Option(name, key));
  layout.value = plan.preference;
  const list = el("select");
  list.setAttribute("aria-label", "Form order");
  list.size = Math.min(forms.length, 6);
  const name = (e) => e.name + " · " + e.file;
  for (const entry of forms)
    list.add(new Option(name(entry), String(entry.target)));
  const organization = plan.scope?.endsWith(".py")
    ? moduleOptions(plan, list, forms)
    : null;
  const move = (delta) => {
    const from = list.selectedIndex;
    const to = from + delta;
    if (from < 0 || to < 0 || to >= forms.length) return;
    const item = list.options[from];
    list.remove(from);
    list.add(item, to);
    list.selectedIndex = to;
    // Preserve any shorter order already on disk unless more forms moved.
    const end = Math.max(order.length, from + 1, to + 1);
    order = [...list.options].slice(0, end).map((o) => Number(o.value));
    refresh();
    list.focus();
  };
  const up = button("Move up", () => move(-1), "secondary", "up");
  const down = button("Move down", () => move(1), "secondary", "lower");
  const selected = el("p", "note");
  selected.setAttribute("role", "status");
  function refresh() {
    const i = list.selectedIndex;
    up.disabled = i <= 0;
    down.disabled = i < 0 || i === forms.length - 1;
    selected.textContent =
      i < 0
        ? ""
        : i +
          1 +
          " of " +
          forms.length +
          (organization ? "" : " · " + list.options[i].text);
    organization?.refresh();
  }
  list.onchange = refresh;
  list.onkeydown = (event) => {
    if (!event.altKey || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    move(event.key === "ArrowUp" ? -1 : 1);
  };
  list.selectedIndex = 0;
  refresh();
  function edit() {
    const moves = el("div", "layout-moves");
    if (organization) moves.append(selected);
    moves.append(up, down);
    if (plan.order.length)
      moves.append(
        button(
          local ? "Use inherited order" : "Use discovery order",
          () => review({ layout: layout.value, order: [] }),
          "secondary",
        ),
      );
    const introduction = [];
    if (!local && layoutReason(plan))
      introduction.push(el("p", "", layoutReason(plan)));
    if (local)
      introduction.push(
        el("p", "", plan.scope + " · " + origins(plan)),
        el(
          "p",
          "note",
          organization && plan.warning
            ? "Reset module to clear layout, order and groups and restore hidden forms. Review the changes to hug.layout.toml before saving."
            : (organization
                ? "Review changes to hug.layout.toml before saving. "
                : "") +
                "Inherit uses the parent layout. Automatic chooses a layout for these forms.",
        ),
      );
    if (!organization)
      introduction.push(
        el(
          "p",
          "",
          "Save the arrangement in hug.layout.toml. This changes presentation only. Python and access rules stay unchanged.",
        ),
      );
    dialog(
      heading,
      ...introduction,
      el("h3", "", "Layout"),
      layout,
      el("h3", "", "Form order"),
      list,
      ...(organization ? [moves, organization.panel] : [selected, moves]),
    );
    const reset = button(
      organization?.configured ? "Reset module" : "Reset layout and order",
      () => review({ layout: local ? "inherit" : "auto", order: [] }, true),
      "secondary",
      "reset",
    );
    buttons.append(
      reset,
      button("Cancel", close, "secondary"),
      button(
        "Review layout",
        () => review({ layout: layout.value, order }),
        "primary",
        "diff",
      ),
    );
    layout.focus();
  }
  async function review(change, reset = false) {
    const op = history ? "adaptive_undo" : "adaptive_layout";
    if (local && !history) {
      change = { ...change, scope: plan.scope };
      const draft = organization?.changes(reset);
      if (draft) change.organization = draft;
    }
    const label =
      history === "undo"
        ? "Undo layout"
        : history === "redo"
          ? "Redo layout"
          : "Save layout";
    const back = button(
      history ? "Cancel" : "Back to layout",
      history ? close : edit,
      "secondary",
    );
    const pending = el("p", "", "Checking project files…");
    pending.setAttribute("role", "status");
    const title = history
      ? "Review " + label.toLowerCase()
      : "Review " + heading.toLowerCase();
    dialog(title, pending);
    buttons.append(back);
    back.focus();
    try {
      const { adaptive, digest, diff } = await api(op, change);
      if (!pending.isConnected || !pending.closest("dialog[open]")) return;
      if (!diff || !digest) throw Error("No layout changes to save.");
      const parts = [];
      if (adaptive) {
        if (local)
          parts.push(el("p", "", plan.scope + " · " + origins(adaptive)));
        else if (layoutReason(adaptive))
          parts.push(el("p", "", layoutReason(adaptive)));
        const view = el("ol", "layout-sample " + adaptive.layout);
        view.setAttribute("aria-label", "Proposed form order");
        const { entries, hidden } = presented(adaptive);
        for (const entry of entries)
          if (entry.eligible)
            view.append(
              el(
                "li",
                "",
                (entry.group ? entry.group + " · " : "") + name(entry),
              ),
            );
        parts.push(
          el(
            "h3",
            "",
            layouts[adaptive.layout] +
              " · " +
              view.children.length +
              (view.children.length === 1 ? " form" : " forms"),
          ),
          view,
        );
        if (hidden.length) {
          const omitted = el("ul");
          omitted.setAttribute("aria-label", "Hidden forms");
          for (const entry of hidden) omitted.append(el("li", "", name(entry)));
          parts.push(el("h3", "", "Hidden forms"), omitted);
        }
      }
      const confirmation = el(
        "p",
        "",
        "Only the reviewed changes to hug.layout.toml will be saved.",
      );
      pending.replaceWith(...parts, showDiff(diff), confirmation);
      const save = button(
        label,
        async () => {
          if (save.disabled) return;
          save.disabled = back.disabled = true;
          ui.lock(true);
          let saved = false;
          try {
            const result = await api(op, { ...change, digest });
            if (!result.saved)
              throw Error(
                "Could not confirm the layout save. Refresh the project.",
              );
            saved = true;
            await ui.reload();
          } catch (e) {
            if (saved) back.onclick = close;
            if (saved) back.textContent = "Close";
            failure(
              (saved ? "Layout saved. Refresh the project. " : "") + e.message,
            );
          } finally {
            ui.lock(false);
            back.disabled = false;
          }
        },
        "primary",
        "diff",
      );
      buttons.append(save);
    } catch (e) {
      if (!pending.isConnected || !pending.closest("dialog[open]")) return;
      pending.remove();
      failure(e.message);
    }
  }
  if (history) review({});
  else edit();
}
