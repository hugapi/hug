import { api } from "./api.js";
import { showOperation } from "./management.js";
import { $, el, button, row } from "./controls.js";

let catalog,
  chosen,
  loading = false;
const content = $("content"),
  search = $("search");
const note = (text) => el("p", "note", text);
const warning = (text) => el("p", "caution", text);

// Long signatures have their own scroll area on small screens.
function signatureBlock(text) {
  const block = el("pre", "", text);
  block.tabIndex = 0;
  block.onfocus = () => block.scrollIntoView({ block: "center" });
  return block;
}

function describe(call) {
  $("details").scrollTop = 0;
  if (chosen !== call) observed = undefined;
  chosen = call;
  updateRun();
  for (const item of $("results").querySelectorAll("[data-target]"))
    item.setAttribute(
      "aria-current",
      String(item.dataset.target === call?.target),
    );
  content.replaceChildren(
    el("h2", "", call?.target ?? catalog.module),
    note(
      signature(call)
        ? "This signature came from a trusted import."
        : "Inspecting source does not run library code.",
    ),
  );
  for (const message of catalog.warnings) content.append(warning(message));
  if (!call) {
    content.append(
      el(
        "p",
        "",
        catalog.modules.length || catalog.callables.length
          ? "Choose a submodule or function to inspect its definition."
          : "No public functions found in source. Compiled libraries may need a matching type stub.",
      ),
    );
    return;
  }
  content.append(
    note(
      "Defined by " +
        call.origin +
        " · " +
        (signature(call) ? "compiled" : call.evidence),
    ),
  );
  if (call.signature != null)
    content.append(signatureBlock(call.name + call.signature));
  if (call.stub_signature)
    content.append(signatureBlock("Stub · " + call.name + call.stub_signature));
  for (const overload of call.overloads)
    content.append(signatureBlock("Overload · " + overload));
  if (call.doc) content.append(el("p", "", call.doc));
  for (const message of call.warnings) content.append(warning(message));
  if (call.evidence === "unverified") return describeCompiled(call);
  if (!call.fields.length) return;
  content.append(el("h3", "", "Inputs"));
  for (const field of call.fields) {
    const box = el("article");
    box.append(
      el("h4", "", field.name),
      note(
        [
          field.binding.replaceAll("_", " "),
          field.required ? "Required" : "Optional",
        ].join(" · "),
      ),
    );
    if (field.type) box.append(el("p", "", "Declared type · " + field.type));
    if (field.stub_type)
      box.append(el("p", "", "Stub type · " + field.stub_type));
    if (field.default != null)
      box.append(el("p", "", "Default · " + field.default));
    box.append(
      el(
        "p",
        "",
        field.control
          ? "Control · " + field.control
          : field.reason || "Unknown control",
      ),
    );
    if (field.control && field.inferred_type) box.append(note(field.reason));
    for (const hint of call.suggestions.filter((h) => h.name === field.name))
      box.append(
        el(
          "p",
          hint.conflict ? "caution" : "note",
          (hint.conflict ? "Conflicting suggestion" : "Suggestion") +
            " · " +
            hint.annotation +
            " — " +
            hint.reason,
        ),
      );
    content.append(box);
  }
}

function filter() {
  const term = search.value.trim().toLowerCase();
  const results = $("results");
  results.replaceChildren();
  for (const child of catalog.modules) {
    if (child.name.toLowerCase().includes(term))
      results.append(button(child.name, () => browse(child.name), "", "right"));
  }
  for (const call of catalog.callables) {
    if (
      ![
        call.name,
        call.origin,
        call.doc,
        call.signature,
        call.stub_signature,
      ].some((s) => s?.toLowerCase().includes(term))
    )
      continue;
    const item = button(
      call.name,
      (event) => {
        describe(call);
        // Keyboard activation should not require tabbing through every sibling.
        if (event.detail === 0) $("details").focus();
      },
      "",
      "code",
    );
    item.dataset.target = call.target;
    dragSource(item, call);
    item.setAttribute("aria-current", String(chosen === call));
    results.append(item);
  }
  const n = results.childElementCount;
  $("notice").textContent =
    n === 0 ? "No matches" : n === 1 ? "1 result" : n + " results";
}

async function browse(module, keep = false) {
  if (loading) return;
  loading = true;
  observed = undefined;
  updateRun();
  $("notice").textContent = "Reading source…";
  try {
    const next = await api("library", { module });
    const name = keep ? chosen?.name : next.selected;
    catalog = next;
    document.title = catalog.module + " — hug studio";
    $("origin").textContent = sources[catalog.kind];
    const trail = $("trail");
    trail.replaceChildren();
    const parts = catalog.module.split(".");
    parts.forEach((part, i) => {
      const target = parts.slice(0, i + 1).join(".");
      if (i) trail.append(" / ");
      trail.append(
        target === catalog.module
          ? el("strong", "", part)
          : button(part, () => browse(target)),
      );
    });
    if (!keep) search.value = "";
    chosen = catalog.callables.find((c) => c.name === name);
    filter();
    describe(chosen);
    $("results")
      .querySelector('[aria-current="true"]')
      ?.scrollIntoView({ block: "nearest" });
    if (!keep) search.focus();
  } catch (error) {
    catalog = chosen = undefined;
    $("results").replaceChildren();
    $("trail").replaceChildren();
    $("notice").textContent = error.message;
    content.replaceChildren(warning("Refresh to inspect the current source."));
  } finally {
    loading = false;
    updateRun();
  }
}
search.oninput = () => {
  if (catalog) filter();
};
search.onkeydown = (e) => {
  if (e.key === "ArrowDown" || e.key === "Enter") {
    const first = $("results").querySelector("button");
    first?.focus();
    if (e.key === "Enter") first?.click();
  }
};
$("details").onkeydown = (event) => {
  if (event.key === "Escape") search.focus();
};
$("refresh").onclick = () => browse(catalog?.module, true);

// A library session can open one trusted form. Browsing and changing type
// choices never fetch the form or start a Python worker.
const sources = {
  project: "Project",
  stdlib: "Standard library",
  installed: "Installed package",
};
const surfaces = { web: "Web", native: "Desktop" };
const run = $("library-run"),
  modal = $("modal"),
  body = $("body"),
  actions = $("buttons");
let running,
  busy = false;

function updateRun() {
  run.disabled = busy || (!running && (loading || !chosen));
  updatePageButtons();
  run.textContent = running ? "Running · Stop" : "Run locally";
}

function dialog(title, ...items) {
  $("title").textContent = title;
  body.replaceChildren(...items);
  actions.replaceChildren();
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
const close = () => modal.close();
$("close").onclick = close;
modal.oncancel = (event) => {
  if (busy) event.preventDefault();
};
modal.onclose = () => {
  if (!modal.open) {
    body.replaceChildren();
    actions.replaceChildren();
  }
};
function lock(value) {
  busy = $("close").disabled = value;
  updateRun();
}
function clearError() {
  const invalid = body.querySelector('[aria-describedby="library-error"]');
  invalid?.removeAttribute("aria-invalid");
  invalid?.removeAttribute("aria-describedby");
  $("library-error")?.remove();
}
body.oninput = (event) => {
  if (event.target.hasAttribute("aria-invalid")) clearError();
};
function error(message, field) {
  clearError();
  const issue = warning(message);
  issue.id = "library-error";
  issue.setAttribute("role", "alert");
  if (field) {
    field.setAttribute("aria-invalid", "true");
    field.setAttribute("aria-describedby", issue.id);
    field.closest("label").after(issue);
  } else {
    issue.tabIndex = -1;
    body.prepend(issue);
  }
  const target = field ?? issue;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "center" });
}
function current(node) {
  return modal.open && node.isConnected;
}

function picker(parent, label, options) {
  const group = el("label", "library-option", label);
  const select = el("select");
  select.add(new Option("Choose…", ""));
  for (const [value, text] of Object.entries(options))
    select.add(new Option(text, value));
  group.append(select);
  parent.append(group);
  return select;
}
const types = {
  str: "str · Text",
  int: "int · Integer",
  float: "float · Decimal",
  bool: "bool · Yes or no",
};

// Keep the observed signature separate from the import-free catalog.
// Consent authorizes one inspection. Run and Save have separate reviews.
let observed;
function signature(call) {
  return observed?.call === call ? observed : undefined;
}

function observedInputs(fields) {
  const section = el("section", "type-list");
  section.setAttribute("aria-label", "Observed signature");
  section.append(el("h3", "", "Observed signature"));
  for (const field of fields)
    section.append(
      row(
        field.name,
        [
          field.binding.replaceAll("_", " "),
          field.required ? "Required" : "Optional",
          field.annotation
            ? "Annotation · " + field.annotation
            : "No scalar annotation",
        ].join(" · "),
      ),
    );
  if (!fields.length) section.append(note("No inputs observed."));
  return section;
}

function describeCompiled(call) {
  const result = signature(call);
  if (result) {
    content.append(
      observedInputs(result.fields),
      note(
        "Run checks the signature again before opening a form. Refresh or choose manual inputs to clear this observation from the tab.",
      ),
      button(
        "Use manual inputs",
        () => {
          observed = undefined;
          describe(call);
          $("inspect").focus();
        },
        "secondary",
      ),
    );
  } else {
    const inspect = button(
      "Inspect signature",
      () => reviewInspection(call),
      "secondary",
      "search",
    );
    inspect.id = "inspect";
    inspect.disabled = busy || loading || Boolean(running);
    content.append(
      inspect,
      note(
        "Review a one-time import to see the inputs, or choose Run locally to enter them manually.",
      ),
    );
  }
}

async function reviewInspection(call, back, resume) {
  const source = catalog;
  const matches = (result) =>
    result.target === call.target &&
    result.origin === call.origin &&
    result.source === source.kind;
  const active = () => chosen === call && source === catalog && !loading;
  const checking = note("Checking this library selection…");
  dialog("Review signature inspection", checking);
  const cancel = back
    ? button("Back to inputs", back, "secondary")
    : button("Cancel", close, "secondary");
  actions.append(cancel);
  cancel.focus();
  try {
    const review = await api("libraryinspectreview", {
      module: source.module,
      name: call.name,
      revision: source.revision,
    });
    if (!current(checking)) return;
    if (!active() || !matches(review) || !review.approval || !review.review)
      throw Error(
        "Refresh the library and review the selected function again.",
      );
    const trust = el("input");
    trust.type = "checkbox";
    const label = el("label", "ack");
    label.append(
      trust,
      "I trust this library for one import and signature check.",
    );
    body.replaceChildren(
      row("Target", review.target),
      row("Defined by", review.origin),
      row("Source", sources[review.source]),
      warning(review.review),
      note(
        "This approval covers one signature check. Run and Save need separate reviews.",
      ),
      ...(back
        ? [
            note(
              "A successful inspection replaces manual inputs. You will still choose each type and review Run separately.",
            ),
          ]
        : []),
      label,
    );
    const inspect = button(
      "Trust and inspect",
      async () => {
        if (busy || !current(inspect) || !trust.checked || !active()) return;
        lock(true);
        dialog(
          "Inspecting signature",
          note("Importing the reviewed library in a separate process…"),
        );
        try {
          const result = await api("libraryinspect", {
            approval: review.approval,
            trust: true,
          });
          if (
            !active() ||
            !matches(result) ||
            !result.inspection ||
            !Array.isArray(result.fields)
          )
            throw Error(
              "Could not verify this signature. Refresh the library before continuing.",
            );
          observed = { call, fields: result.fields, token: result.inspection };
          describe(call);
          if (resume) resume();
          else {
            close();
            $("details").focus();
          }
        } catch (e) {
          message("Could not inspect the signature", e.message);
          if (back && active())
            actions.prepend(button("Back to inputs", back, "secondary"));
        } finally {
          lock(false);
        }
      },
      "primary",
      "search",
    );
    inspect.disabled = true;
    trust.onchange = () => {
      inspect.disabled = !trust.checked;
    };
    actions.append(inspect);
  } catch (e) {
    if (current(checking)) {
      checking.remove();
      error(e.message);
    }
  }
}

function chooseTypes(panel, call, forPage = false) {
  const rows = new Map();
  let index = 0;
  const live = signature(call);
  const manual = call.evidence === "unverified" && !live;
  const none = el("input");
  none.type = "checkbox";
  const list = el("div", "type-list");
  panel.append(list);
  function add(name, allowed = types) {
    const group = el("div", "type-row");
    const row = ++index;
    let input;
    if (manual) {
      clearError();
      none.checked = false;
      none.disabled = true;
      const label = el("label", "library-option", "Input name " + row);
      input = el("input");
      input.autocomplete = "off";
      input.spellcheck = false;
      label.append(input);
      group.append(label);
    }
    const choice = picker(
      group,
      "Type for " + (name ?? "input " + row),
      allowed,
    );
    rows.set(group, { name, input, choice });
    if (manual) {
      const remove = button(
        "Remove",
        () => {
          group.remove();
          rows.delete(group);
          none.disabled = rows.size > 0;
          more.disabled = false;
          more.focus();
        },
        "secondary",
      );
      remove.setAttribute("aria-label", "Remove input " + row);
      group.append(remove);
      more.disabled = rows.size >= 128;
    }
    list.append(group);
    input?.focus();
  }
  const more = button("Add input", () => add(), "secondary", "plus");
  if (manual) {
    panel.prepend(
      warning(
        "The compiled signature is unknown. Add the public input names and types you know. The worker checks the signature after you authorize the import.",
      ),
    );
    const noInputs = el("label", "ack");
    noInputs.append(none, "This function takes no inputs.");
    panel.append(more, noInputs);
  } else {
    for (const field of live?.fields ?? call.fields) {
      if (!forPage && (field.type || field.inferred_type)) continue;
      const declared = field.type ?? field.annotation;
      if (declared && !Object.hasOwn(types, declared))
        throw Error(
          "Choose a function with scalar inputs. " +
            field.name +
            " has a different declared type.",
        );
      add(field.name, declared ? { [declared]: types[declared] } : types);
    }
    if (rows.size)
      panel.prepend(
        note(
          forPage
            ? "Choose a type for every input, including defaults. The form shows all listed inputs."
            : live
              ? "Choose each input type. Run imports the library again and checks the live signature."
              : "Choose each missing type yourself. Suggestions and stubs are hints only.",
        ),
      );
  }
  return () => {
    if (manual && !rows.size && !none.checked) {
      return error(
        "Add the function inputs or confirm that it takes none.",
        none,
      );
    }
    const selected = Object.create(null);
    for (const { name, input, choice } of rows.values()) {
      const key = name ?? input.value;
      if (
        !/^[A-Za-z][A-Za-z0-9_]{0,127}$/.test(key) ||
        Object.hasOwn(selected, key)
      ) {
        return error(
          "Enter a distinct public Python name for each input.",
          input,
        );
      }
      if (!choice.value) {
        return error("Choose a type for " + key + ".", choice);
      }
      selected[key] = choice.value;
    }
    return selected;
  };
}

function inputs(call) {
  const live = signature(call);
  if (live) return observedInputs(live.fields);
  const section = el("div", "type-list");
  for (const field of call.fields) {
    const type = field.type ?? field.inferred_type;
    if (type)
      section.append(
        row(
          field.name,
          type +
            (field.inferred_type ? " · from default" : " · declared") +
            (field.default != null ? " · " + field.default : ""),
        ),
      );
    else if (field.default != null)
      section.append(row(field.name, "Default · " + field.default));
  }
  return section;
}

function configure(call, selectedSurface = "") {
  const form = el("div", "type-list");
  const surface = picker(form, "Run on", surfaces);
  surface.value = selectedSurface;
  const resolve = chooseTypes(form, call);
  if (call.evidence === "unverified" && !signature(call)) {
    surface.parentElement.after(
      button(
        "Inspect signature",
        () =>
          reviewInspection(call, edit, () => configure(call, surface.value)),
        "secondary",
        "search",
      ),
    );
  }
  function edit() {
    dialog(
      "Run a library function",
      row("Target", call.target),
      row("Defined by", call.origin),
      inputs(call),
      form,
    );
    const review = button(
      "Review run",
      async () => {
        const selected = resolve();
        if (!selected) return;
        if (!surface.value) return error("Choose Web or Desktop.", surface);
        const request = {
          module: catalog.module,
          name: call.name,
          revision: catalog.revision,
          surface: surface.value,
          types: selected,
        };
        await reviewRun(call, request, edit);
      },
      "primary",
    );
    actions.append(button("Cancel", close, "secondary"), review);
    surface.focus();
  }
  edit();
}

async function reviewRun(call, request, edit) {
  const selected = request.types;
  const checking = note("Checking the selected source…");
  dialog("Review library run", checking);
  const back = button("Back to choices", edit, "secondary");
  actions.append(back);
  back.focus();
  try {
    const result = await api("libraryreview", request);
    if (!current(checking)) return;
    if (
      !result.approval ||
      !result.review ||
      result.target !== call.target ||
      result.origin !== call.origin ||
      result.source !== catalog.kind ||
      result.kind !== request.surface ||
      Object.keys(result.types).length !== Object.keys(selected).length ||
      Object.keys(selected).some((k) => selected[k] !== result.types[k])
    )
      throw Error("The reviewed selection changed. Refresh the library.");
    const trust = el("input");
    trust.type = "checkbox";
    const label = el("label", "ack");
    label.append(
      trust,
      "I trust this library and its imports. Start this form once.",
    );
    body.replaceChildren(
      row("Target", result.target),
      row("Defined by", result.origin),
      row("Source", sources[result.source]),
      row("Run on", surfaces[result.kind]),
      inputs(call),
      ...Object.entries(result.types).map(([key, value]) =>
        row(key, value + " · your choice"),
      ),
      ...(call.evidence === "unverified" && !signature(call)
        ? [
            note(
              Object.keys(selected).length
                ? "The compiled signature remains unverified until import."
                : "You chose no inputs for this unverified compiled function.",
            ),
          ]
        : []),
      warning(result.review),
      note(
        result.kind === "web"
          ? "The live form uses a local browser address. Open it separately after starting."
          : "The form opens in a desktop window on this computer.",
      ),
      label,
    );
    const start = button(
      "Trust and run",
      async () => {
        if (busy || !trust.checked || !current(start)) return;
        lock(true);
        dialog(
          "Starting library form",
          note("Importing the reviewed library…"),
        );
        try {
          const state = await api("libraryrun", {
            approval: result.approval,
            trust: true,
          });
          active(state);
        } catch (e) {
          message("Could not start form", e.message);
        } finally {
          lock(false);
        }
      },
      "primary",
      "play",
    );
    start.disabled = true;
    trust.onchange = () => {
      start.disabled = !trust.checked;
    };
    actions.prepend(button("Cancel", close, "secondary"));
    actions.append(start);
  } catch (e) {
    if (current(checking)) {
      checking.remove();
      error(e.message);
    }
  }
}

function message(title, issue) {
  dialog(title);
  const back = button("Back to library", close, "primary");
  actions.append(back);
  if (issue) error(issue);
  else back.focus();
}

function active(state) {
  running = state;
  updateRun();
  const native = state.kind === "native";
  dialog(
    "Running locally",
    row("Target", state.target),
    row("Defined by", state.origin),
    row("Run on", surfaces[state.kind]),
  );
  if (native) {
    body.append(
      note("Desktop process started. Check its window on this computer."),
    );
  } else {
    const link = el("a", "app-link", "Open running app");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.href = state.url;
    body.append(row("Address", state.url), link);
  }
  body.append(note("Stopping may interrupt work. Finish any writes first."));
  const stop = button(
    "Stop app",
    async () => {
      if (busy || running !== state) return;
      lock(true);
      stop.disabled = back.disabled = true;
      try {
        await api("stop", { id: state.id });
        running = null;
        close();
        $("notice").textContent = "Stopped";
      } catch (e) {
        error(e.message);
        stop.disabled = back.disabled = false;
      } finally {
        lock(false);
        if (!modal.open) run.focus();
      }
    },
    "secondary",
    "stop",
  );
  const back = button("Back to library", close, "primary");
  actions.append(stop, back);
  back.focus();
  if (native) watchDesktop(state, stop);
}

function watchDesktop(state, stop) {
  async function check() {
    if (running !== state) return;
    let issue;
    try {
      const latest = await api("runstatus");
      if (latest.running && latest.id === state.id)
        return setTimeout(check, 1000);
    } catch (e) {
      issue = e.message;
    }
    if (running !== state) return;
    if (busy) return setTimeout(check, 1000);
    running = null;
    updateRun();
    if (stop && current(stop))
      message(issue ? "Desktop status" : "Desktop app closed", issue);
    else $("notice").textContent = issue ?? "Desktop app closed";
  }
  setTimeout(check, 1000);
}

run.onclick = async () => {
  const checking = note("Checking for an active form…");
  dialog("Run locally", checking);
  try {
    const state = await api("runstatus");
    if (!current(checking)) return;
    if (state.running) return active(state);
    if (running || !chosen) {
      running = null;
      updateRun();
      return message("App no longer running");
    }
    configure(chosen);
  } catch (e) {
    if (current(checking)) message("Check the current run", e.message);
  }
};

async function restoreRun() {
  try {
    const state = await api("runstatus");
    if (state.running) {
      running = state;
      updateRun();
      if (state.kind === "native") watchDesktop(state);
    }
  } catch (e) {
    $("notice").textContent = e.message;
  }
}

// A drop carries no code, path or import text. Only a drag started from
// this catalog can select a function. The keyboard path uses the same draft.
const addPage = $("page-add"),
  pageTools = $("page-tools"),
  historyButton = $("page-history");
let dragging, inverse;

function updatePageButtons() {
  const unavailable = busy || loading || Boolean(running);
  if ($("inspect")) $("inspect").disabled = unavailable;
  addPage.disabled = unavailable || !(dragging || chosen);
  historyButton.disabled = unavailable;
  $("drop-hint").textContent = running
    ? "Stop the running form before changing pages."
    : "Drop a function here or add the selected function.";
}

function clearDrag() {
  dragging = null;
  pageTools.classList.remove("over");
  updatePageButtons();
}

function dragSource(item, call) {
  item.draggable = true;
  item.ondragstart = (event) => {
    if (busy || loading || running) return event.preventDefault();
    dragging = call;
    event.dataTransfer.setData("text/plain", "Library function");
    event.dataTransfer.effectAllowed = "copy";
    updatePageButtons();
  };
  item.ondragend = clearDrag;
}

pageTools.ondragover = (event) => {
  if (!dragging || addPage.disabled) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
  pageTools.classList.add("over");
};
pageTools.ondragleave = () => pageTools.classList.remove("over");
pageTools.ondrop = (event) => {
  event.preventDefault();
  const call = dragging;
  clearDrag();
  if (!call || loading || running || !catalog?.callables.includes(call)) return;
  describe(call);
  addPage.focus();
  beginPage(call);
};
addPage.onclick = () => beginPage(chosen);
historyButton.onclick = () =>
  reviewPage("libraryundo", { token: inverse.token }, inverse);

async function beginPage(call) {
  const fields = signature(call)?.fields ?? call.fields;
  if (call.evidence === "stub" || !fields.length || fields.length > 32)
    return message(
      "Cannot add this function",
      "Choose a Python source function with 1–32 public scalar inputs. For compiled functions, use Inspect signature first.",
    );
  const checking = note("Finding pages in the current project…");
  dialog("Add to page", checking);
  try {
    const { pages } = await api("librarypages");
    if (!current(checking)) return;
    pageDraft(call, pages);
  } catch (e) {
    if (current(checking)) message("Cannot add this function", e.message);
  }
}

function textField(panel, label, value = "") {
  const group = el("label", "library-option", label);
  const input = el("input");
  input.autocomplete = "off";
  input.value = value;
  group.append(input);
  panel.append(group);
  return input;
}

function pageDraft(call, pages) {
  const panel = el("div", "manage");
  const destination = picker(panel, "Destination", { new: "New page" });
  for (const [i, p] of pages.entries()) {
    const access = p.guarded ? "Guarded" : "Public";
    destination.add(
      new Option([p.path, p.page, p.route, access].join(" · "), String(i)),
    );
  }
  const location = el("div", "type-list"),
    fresh = el("div", "page-names");
  const file = textField(fresh, "Python file", "app.py"),
    name = textField(fresh, "Page name", "home");
  const route = textField(fresh, "Route", "/"),
    title = textField(fresh, "Heading");
  let placement;
  destination.onchange = () => {
    location.replaceChildren();
    if (!destination.value) return;
    if (destination.value === "new") {
      location.append(
        fresh,
        note("The new page is public. Its route has no access guard."),
      );
      return;
    }
    const page = pages[destination.value];
    placement = picker(
      location,
      "Placement",
      page.placements.map((p) => p.label),
    );
    location.append(
      note(
        page.guarded
          ? "The existing access guard stays in place. The library function receives no account."
          : "This page is public. The library function receives no account.",
      ),
    );
  };
  const names = el("div", "page-names");
  const action = textField(names, "Action name", call.name + "_action");
  const binding = textField(names, "Form name", call.name + "_form");
  panel.append(location, names);
  const submit = textField(panel, "Button text (optional)");
  panel.append(inputs(call));
  const resolve = chooseTypes(panel, call, true);

  function plan() {
    if (!destination.value) {
      return error(
        "Choose a new page or an existing destination.",
        destination,
      );
    }
    let target;
    if (destination.value === "new") {
      target = {
        kind: "new",
        path: file.value,
        page: name.value,
        title: title.value,
        route: route.value,
      };
    } else {
      const page = pages[destination.value];
      const gap = page.placements[placement.value];
      if (!gap) {
        return error("Choose a placement on this page.", placement);
      }
      target = {
        kind: "insert",
        path: page.path,
        page: page.page,
        parent: gap.parent,
        index: gap.index,
      };
    }
    const selectedTypes = resolve();
    if (!selectedTypes) return;
    const request = {
      module: catalog.module,
      name: call.name,
      revision: catalog.revision,
      types: selectedTypes,
      inspection: signature(call)?.token,
      action: action.value,
      binding: binding.value,
      button: submit.value || undefined,
      destination: target,
    };
    const selected =
      target.kind === "new"
        ? { route: target.route, guarded: false }
        : pages[destination.value];
    reviewPage(
      "libraryform",
      request,
      {
        file: target.path,
        page: target.page,
        route: selected.route,
        guarded: selected.guarded,
      },
      edit,
    );
  }

  function edit() {
    dialog(
      "Add to page",
      row("Import", call.target),
      row("Defined by", call.origin),
      row("Source", sources[catalog.kind]),
      panel,
    );
    actions.append(
      button("Cancel", close, "secondary"),
      button("Review page", plan, "primary", "diff"),
    );
    destination.focus();
  }
  edit();
}

function pageDiff(diff) {
  const pre = el("pre", "page-diff");
  pre.setAttribute("role", "region");
  pre.tabIndex = 0;
  for (const line of diff.split(/(?<=\n)/))
    pre.append(
      el(
        "span",
        line.startsWith("+") ? "plus" : line.startsWith("-") ? "minus" : "",
        line,
      ),
    );
  return pre;
}

async function reviewPage(op, request, expected, edit) {
  const change = edit ? "page" : expected.redo ? "redo" : "undo";
  const checking = note("Checking the application and library…");
  dialog("Review " + change, checking);
  const back = edit
    ? button("Back to form", edit, "secondary")
    : button("Cancel", close, "secondary");
  actions.append(back);
  back.focus();
  try {
    const result = await api(
      op,
      edit ? { ...request, mode: "review" } : request,
    );
    if (!current(checking)) return;
    if (
      !result.digest ||
      !result.diff ||
      !result.review?.length ||
      result.file !== expected.file ||
      result.page !== expected.page
    )
      throw Error(
        "The reviewed page changed. Reopen the library and try again.",
      );
    if (
      edit &&
      (result.layout?.route !== expected.route ||
        result.guarded !== expected.guarded)
    )
      throw Error(
        "The page route or access changed. Close this dialog and choose the destination again.",
      );
    const review = [
      ...result.review,
      "Saving changes Python on disk. The editor will not run or publish the app.",
    ];
    if (edit)
      review.unshift(
        "Page " +
          result.page +
          " · " +
          result.layout.route +
          " · " +
          (result.guarded ? "Guarded" : "Public"),
      );
    if (edit && inverse)
      review.push(
        "Saving replaces the previous page undo or redo in this tab.",
      );
    const ack = showOperation(
      body,
      { ...result, settings: result.file, review },
      pageDiff,
      actions,
    );
    ack.parentElement.replaceChildren(
      ack,
      change === "undo"
        ? "I reviewed the removal and the changes to this file."
        : "I reviewed the access and effects, and trust this import for the app.",
    );
    const save = button(
      "Save " + change,
      async () => {
        if (busy || !ack.checked || !current(save)) return;
        lock(true);
        ack.disabled = back.disabled = save.disabled = true;
        try {
          const payload = {
            ...request,
            digest: result.digest,
            acknowledged: true,
          };
          if (edit) payload.mode = "save";
          const saved = await api(op, payload);
          if (
            !saved.reverse ||
            saved.file !== result.file ||
            saved.page !== result.page
          )
            throw Error("Could not verify the saved page.");
          const redo = change === "undo";
          inverse = {
            token: saved.reverse,
            file: saved.file,
            page: saved.page,
            redo,
          };
          historyButton.textContent = redo
            ? "Redo page change"
            : "Undo page change";
          historyButton.title = saved.file + " · " + saved.page;
          historyButton.hidden = false;
          $("notice").textContent =
            "Saved " + historyButton.title + ". The editor did not launch it.";
          close();
        } catch (e) {
          error(e.message + " Check the file before reviewing again.");
          back.disabled = false;
        } finally {
          lock(false);
          if (!modal.open) historyButton.focus();
        }
      },
      "primary",
    );
    save.disabled = true;
    ack.onchange = () => {
      save.disabled = !ack.checked;
    };
    actions.append(save);
    // On narrow screens the new review pushes the previous button below the viewport.
    body.querySelector(".page-diff").focus();
  } catch (e) {
    if (current(checking)) {
      checking.remove();
      error(e.message);
    }
  }
}

await browse();
await restoreRun();
