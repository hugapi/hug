// Large projects open as a read-only directory. Only explicit search and
// editing requests can read across the project. Names never imply authority.
import { api } from "./api.js";
import { button, el, icon } from "./controls.js";

const step = 100;
const kinds = {
  package: "Package",
  namespace: "Folder",
  source: "Module",
  stub: "Type stub",
  compiled: "Compiled",
  ambiguous: "Ambiguous",
};

export function setRegistrationChoices(registration, surfaces) {
  const previous = registration.value;
  registration.setAttribute("aria-label", "Registration");
  registration.replaceChildren();
  if (surfaces.size) {
    registration.add(new Option("All entries", ""));
    registration.add(new Option("Direct registrations", "*"));
    for (const surface of Array.from(surfaces).sort())
      registration.add(new Option(surface.toUpperCase(), surface));
  }
  if (
    (previous && surfaces.has(previous)) ||
    (previous === "*" && surfaces.size)
  )
    registration.value = previous;
  registration.hidden = !surfaces.size;
}

export function matchesRegistration(group, surfaces) {
  return (
    !group || (group === "*" ? surfaces.length > 0 : surfaces.includes(group))
  );
}

function registrations(call) {
  return call.evidence === "source" ? (call.authored_surfaces ?? []) : [];
}

function direct(view, call) {
  return (
    ["source", "package"].includes(view.module_kind) &&
    call.evidence === "source" &&
    !registrations(call).length &&
    call.origin === view.module + "." + call.name &&
    !view.modules.some((item) => item.name === call.origin)
  );
}

// Full discovery may report a different inventory. Never substitute a
// similarly named function from a sibling, alias or unsupported registration.
export function resolveChoice(data, choice) {
  const matches = data.targets.flatMap((t, id) =>
    !t.removed &&
    t.name === choice.name &&
    t.file.replaceAll("\\", "/") === choice.file
      ? [id]
      : [],
  );
  if (matches.length !== 1) return;
  const id = matches[0];
  if (data.targets[id].surfaces?.length) return;
  const entry = data.adaptive?.entries.find((entry) => entry.target === id);
  if (
    entry?.eligible &&
    entry.name === choice.name &&
    entry.file.replaceAll("\\", "/") === choice.file
  )
    return id;
}

export function browseProject(initial, edit) {
  const root = el("section", "project-browser");
  root.id = "project-browser";
  root.setAttribute("aria-labelledby", "browser-heading");
  const title = el("h2", "", "Browse project");
  title.id = "browser-heading";
  const intro = el("div");
  intro.append(
    title,
    el(
      "p",
      "",
      "Explore public Python definitions without running code. Editing checks the whole project.",
    ),
  );
  const header = el("div", "overview-heading");
  const start = button("Edit project", () => enter(), "primary", "form");
  header.append(intro, start);
  const path = el("div", "overview-path");
  path.setAttribute("role", "navigation");
  path.setAttribute("aria-label", "Module path");
  const status = el("p", "note");
  status.setAttribute("role", "status");
  const problem = el("div", "warning");
  problem.setAttribute("role", "alert");
  problem.tabIndex = -1;
  const split = el("div", "browser-split");
  const pane = el("section", "browser-card");
  pane.setAttribute("aria-label", "Python definitions");
  const bar = el("div", "browser-query");
  const filter = el("input");
  filter.type = "search";
  filter.placeholder = "Filter this module";
  filter.setAttribute("aria-label", "Filter or search definitions");
  filter.setAttribute("aria-describedby", "browser-help");
  const search = button("Search project", () => find(), "secondary", "search");
  const help = el(
    "p",
    "note",
    "Type to filter this list. Press Enter to search names, paths, signatures and documentation across the project.",
  );
  help.id = "browser-help";
  const registration = el("select");
  bar.append(filter, search, registration);
  const results = el("div", "browser-results");
  const paging = el("div", "browser-paging");
  const detail = el("section", "browser-card browser-detail");
  detail.tabIndex = -1;
  detail.setAttribute("aria-label", "Definition details");
  pane.append(bar, help, status, results, paging);
  split.append(pane, detail);
  root.append(header, path, problem, split);
  document.title = "Browse project — hug studio";
  document.body.classList.add("exploring");
  document.querySelector("main").prepend(root);

  let view = initial,
    found,
    offset = 0,
    active,
    busy = false;
  function message(text) {
    problem.hidden = !text;
    problem.textContent = text || "";
  }
  async function check(label, operation) {
    if (busy) return;
    busy = true;
    message();
    status.textContent = label;
    root.setAttribute("aria-busy", "true");
    try {
      await operation();
    } catch (error) {
      status.textContent = "";
      message(error.message);
      problem.focus();
    } finally {
      busy = false;
      root.removeAttribute("aria-busy");
    }
  }
  function enter(choice) {
    return check("Checking the whole project for editing…", () =>
      edit(choice, () => {
        root.remove();
        document.body.classList.remove("exploring");
        document.title = "hug studio";
      }),
    );
  }
  function information() {
    detail.replaceChildren(
      el(
        "h3",
        "",
        found ? "Project search" : view.module || "Project folders and modules",
      ),
      el(
        "p",
        "",
        found
          ? "Select a match to check its current definition in the module."
          : "Choose a folder to browse its contents or a function to see its signature and documentation.",
      ),
      el(
        "p",
        "note",
        "Edit project opens the full design workspace, including files that cannot be browsed as Python modules.",
      ),
    );
  }
  function describe(call, focus) {
    active?.removeAttribute("aria-current");
    active = focus;
    active?.setAttribute("aria-current", "true");
    const label = view.module + "." + call.name;
    detail.replaceChildren(
      el("h3", "", label),
      el("p", "note", "Defined by " + call.origin + " · " + call.evidence),
    );
    if (call.signature != null)
      detail.append(el("pre", "", call.name + call.signature));
    if (call.doc) detail.append(el("p", "", call.doc));
    const surfaces = registrations(call);
    if (surfaces.length) {
      detail.append(
        el(
          "p",
          "",
          "Direct registrations · " + surfaces.join(", ").toUpperCase(),
        ),
        el(
          "p",
          "note",
          "Use Edit project to inspect the authored application. Registration alone does not establish access.",
        ),
      );
      detail.focus();
    } else if (direct(view, call)) {
      const file =
        view.module.replaceAll(".", "/") +
        (view.module_kind === "package" ? "/__init__.py" : ".py");
      const choose = button(
        "Edit function",
        () => enter({ file, name: call.name }),
        "primary",
        "form",
      );
      detail.append(
        el(
          "p",
          "note",
          "Check the full project and open this form if eligible.",
        ),
        choose,
      );
      choose.focus();
    } else {
      detail.append(
        el(
          "p",
          "note",
          call.evidence === "alias"
            ? "This name is a read-only alias. Choose the original function to edit it."
            : call.evidence === "reexport"
              ? "This name is re-exported. Choose the defining module to edit the function."
              : "This declaration cannot be selected directly. Use Edit project to check supported forms.",
        ),
      );
      detail.focus();
    }
  }
  function crumbs() {
    path.replaceChildren(button("Project", () => browse("")));
    let prefix = "";
    if (view.module)
      for (const part of view.module.split(".")) {
        prefix = prefix ? prefix + "." + part : part;
        const module = prefix;
        path.append(
          icon("right", 14),
          button(part, () => browse(module)),
        );
      }
    path.lastElementChild.setAttribute("aria-current", "page");
    if (found) path.append(button("Back to module", backToModule, "secondary"));
  }
  function backToModule() {
    if (busy || !found) return;
    // The local list still uses the same snapshot, filter and registration.
    const { start, selected } = found.previous;
    found = undefined;
    offset = start;
    crumbs();
    render();
    message(view.warnings.join(" "));
    (results.children[selected] ?? filter).focus();
  }
  function render(child) {
    registration.hidden = !!found || !registration.options.length;
    search.disabled = !filter.value.trim();
    const query = filter.value.trim().toLowerCase();
    const rows = found
      ? found.matches
      : [...view.modules, ...view.callables].filter((item) => {
          if (!matchesRegistration(registration.value, registrations(item)))
            return false;
          return (
            !query ||
            [item.name, item.origin, item.signature, item.doc]
              .join(" ")
              .toLowerCase()
              .includes(query)
          );
        });
    const index = child
      ? rows.findIndex((item) => item.kind && item.name === child)
      : -1;
    if (index >= 0) offset = Math.floor(index / step) * step;
    active = undefined;
    results.replaceChildren();
    paging.replaceChildren();
    for (const item of rows.slice(offset, offset + step)) {
      const isModule = item.kind != null;
      const action = button(
        "",
        () => {
          if (busy) return;
          if (found) return browse(item.module, item.name);
          if (isModule) return browse(item.name);
          describe(item, action);
        },
        "target",
        isModule ? "column" : "code",
      );
      const box = el("span", "target-details");
      const title = el("span", "target-name");
      title.append(
        el("span", "", isModule ? item.name.split(".").at(-1) : item.name),
      );
      box.append(title);
      if (found) box.append(el("code", "", item.module));
      else
        title.append(
          el(
            "span",
            "tag",
            kinds[item.kind] ??
              (registrations(item).join(", ").toUpperCase() ||
                (direct(view, item) ? "Function" : "Reference")),
          ),
        );
      action.append(box, icon("right", 14));
      results.append(action);
    }
    const end = Math.min(offset + step, rows.length);
    const flip = (delta) => {
      offset += delta * step;
      render();
      results.firstElementChild?.focus();
    };
    if (rows.length > step) {
      const previous = button("Previous", () => flip(-1), "secondary");
      const next = button("Next", () => flip(1), "secondary");
      previous.disabled = !offset;
      next.disabled = end === rows.length;
      paging.append(previous, next);
    }
    const count =
      rows.length > step
        ? offset + 1 + "–" + end + " of " + rows.length
        : rows.length;
    status.textContent =
      (rows.length
        ? count + (rows.length === 1 ? " result" : " results")
        : query
          ? "No matches."
          : "No public definitions here.") +
      (found?.truncated ? " More matches exist. Narrow the search." : "") +
      (found?.skipped
        ? " Skipped " +
          found.skipped +
          " unreadable or unsupported " +
          (found.skipped === 1 ? "source." : "sources.")
        : "");
    results.scrollTop = 0;
    information();
    if (index >= 0) return results.children[index - offset];
  }
  function show(next, wanted) {
    const prefix = next.module ? next.module + "." : "";
    const child =
      !wanted && view.module !== next.module && view.module.startsWith(prefix)
        ? prefix + view.module.slice(prefix.length).split(".")[0]
        : undefined;
    const surfaces = new Set(next.callables.flatMap(registrations));
    registration.value = "";
    setRegistrationChoices(registration, surfaces);
    view = next;
    found = undefined;
    offset = 0;
    filter.value = "";
    filter.placeholder = view.module
      ? "Filter this module"
      : "Filter this folder";
    crumbs();
    const returning = render(child);
    message(view.warnings.join(" "));
    if (wanted) {
      const call = view.callables.find((item) => item.name === wanted);
      // Display the current declaration even for an alias. Only a direct
      // definition can offer Edit function, regardless of search evidence.
      if (call) {
        const index = view.modules.length + view.callables.indexOf(call);
        offset = Math.floor(index / step) * step;
        render();
        return describe(call, results.children[index - offset]);
      }
      message(
        "This search result changed or is no longer defined here. Choose another definition.",
      );
    }
    (returning ?? filter).focus();
  }
  function browse(module, wanted) {
    return check("Reading the selected module…", async () => {
      const next = await api("project_tree", { module });
      if (!next.deferred || next.module !== module)
        throw Error(
          "The project changed. Choose Edit project to check the current files.",
        );
      show(next, wanted);
    });
  }
  function find() {
    const query = filter.value.trim();
    if (!query) return;
    return check("Searching project sources…", async () => {
      const next = await api("project_search", { query });
      if (filter.value.trim() !== query) return;
      found = {
        ...next,
        previous: found?.previous ?? {
          start: offset,
          selected: Array.from(results.children).indexOf(active),
        },
      };
      offset = 0;
      crumbs();
      render();
      (results.firstElementChild ?? filter).focus();
    });
  }
  registration.onchange = filter.oninput = () => {
    found = undefined;
    offset = 0;
    crumbs();
    render();
    message(view.warnings.join(" "));
  };
  filter.onkeydown = (e) => {
    if (e.isComposing) return;
    if (e.key === "Enter") find();
    else if (e.key === "ArrowDown") results.firstElementChild?.focus();
    else return;
    e.preventDefault();
  };
  results.onkeydown = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.key === "ArrowDown") e.target.nextElementSibling?.focus();
    else if (e.key === "ArrowUp")
      (e.target.previousElementSibling ?? filter).focus();
    else if (e.key === "Home") results.firstElementChild?.focus();
    else if (e.key === "End") results.lastElementChild?.focus();
    else if (e.key === "Escape") filter.focus();
    else return;
    e.preventDefault();
  };
  detail.onkeydown = (e) => {
    if (e.key === "Escape") (active?.isConnected ? active : filter).focus();
  };
  show(initial);
}
