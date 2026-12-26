import { api } from "./api.js";
import { $, el, button, row } from "./controls.js";

let catalog,
  chosen,
  loading = false;
const content = $("content"),
  search = $("search");
const note = (text) => el("p", "note", text);
const warning = (text) => el("p", "caution", text);

function describe(call) {
  chosen = call;
  updateRun();
  for (const item of $("results").querySelectorAll("[data-target]"))
    item.setAttribute(
      "aria-current",
      String(item.dataset.target === call?.target),
    );
  content.replaceChildren(
    el("h2", "", call?.target ?? catalog.module),
    note("Inspecting source does not run library code."),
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
  content.append(note("Defined by " + call.origin + " · " + call.evidence));
  if (call.signature != null)
    content.append(el("pre", "", call.name + call.signature));
  if (call.stub_signature)
    content.append(el("pre", "", "Stub · " + call.name + call.stub_signature));
  for (const overload of call.overloads)
    content.append(el("pre", "", "Overload · " + overload));
  if (call.doc) content.append(el("p", "", call.doc));
  for (const message of call.warnings) content.append(warning(message));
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
    const item = button(call.name, () => describe(call), "", "code");
    item.dataset.target = call.target;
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
function error(message) {
  const issue = warning(message);
  issue.setAttribute("role", "alert");
  body.querySelector('[role="alert"]')?.remove();
  body.prepend(issue);
  issue.scrollIntoView({ block: "center" });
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

function chooseTypes(panel, call) {
  const rows = new Map();
  let index = 0;
  const manual = call.evidence === "unverified";
  const none = el("input");
  none.type = "checkbox";
  const list = el("div", "type-list");
  panel.append(list);
  function add(name) {
    const group = el("div", "type-row");
    const row = ++index;
    let input;
    if (manual) {
      none.checked = false;
      none.disabled = true;
      const label = el("label", "library-option", "Input name " + row);
      input = el("input");
      input.autocomplete = "off";
      input.spellcheck = false;
      label.append(input);
      group.append(label);
    }
    const choice = picker(group, "Type for " + (name ?? "input " + row), types);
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
    for (const field of call.fields) {
      if (field.type || field.inferred_type) continue;
      add(field.name);
    }
    if (rows.size)
      panel.prepend(
        note(
          "Choose each missing type yourself. Suggestions and stubs are hints only.",
        ),
      );
  }
  return () => {
    if (manual && !rows.size && !none.checked) {
      more.focus();
      throw Error("Add the function inputs or confirm that it takes none.");
    }
    const selected = Object.create(null);
    for (const { name, input, choice } of rows.values()) {
      const key = name ?? input.value;
      if (
        !/^[A-Za-z][A-Za-z0-9_]{0,127}$/.test(key) ||
        Object.hasOwn(selected, key)
      ) {
        input?.focus();
        throw Error("Enter a distinct public Python name for each input.");
      }
      if (!choice.value) {
        choice.focus();
        throw Error("Choose a type for " + key + ".");
      }
      selected[key] = choice.value;
    }
    return selected;
  };
}

function inputs(call) {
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

function configure(call) {
  const form = el("div", "type-list");
  const surface = picker(form, "Run on", surfaces);
  const resolve = chooseTypes(form, call);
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
        let selected;
        try {
          selected = resolve();
        } catch (e) {
          error(e.message);
          return;
        }
        if (!surface.value) {
          surface.focus();
          return error("Choose Web or Desktop.");
        }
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
      ...(call.evidence === "unverified"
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
  if (issue) error(issue);
  const back = button("Back to library", close, "primary");
  actions.append(back);
  back.focus();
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

await browse();
await restoreRun();
