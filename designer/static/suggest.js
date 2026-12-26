import { el, button, row } from "./controls.js";

// A proposal is an explanation and a starting point. The normal creation
// path validates a fresh preview and still requires a separate save review.
export function suggestPage({
  catalog,
  dialog,
  buttons,
  api,
  close,
  openDraft,
}) {
  const panel = el("section", "choose-functions");
  const settings = el("div", "proposal-settings");
  function input(title, value) {
    const label = el("label", "prop-heading", title);
    const control = el("input");
    control.value = value;
    control.autocomplete = "off";
    label.append(control);
    settings.append(label);
    return control;
  }
  const path = input("New Python file", "app.py"),
    name = input("Page function", "tools"),
    route = input("Route", "/");
  const search = el("input");
  search.type = "search";
  search.setAttribute("aria-label", "Find functions");
  search.placeholder = "Search functions";
  const candidates = catalog.filter(
    (t) => !t.standalone_only && !/[\\/]/.test(t.file),
  );
  const list = el("div", "proposal-list");
  const selected = new Map();
  const status = el("p", "note");
  status.setAttribute("role", "status");
  const warning = el("p", "warning");
  warning.setAttribute("role", "alert");
  warning.hidden = true;
  const propose = button("Suggest layout", request, "primary", "column");
  let busy = false;
  function count() {
    status.textContent = selected.size
      ? "Form order · " + [...selected.values()].join(" → ")
      : "Select functions in reading order.";
    propose.disabled = !selected.size || busy;
  }
  function draw() {
    list.replaceChildren();
    const query = search.value.trim().toLowerCase();
    const found = candidates.filter((t) =>
      (t.name + " " + t.file).toLowerCase().includes(query),
    );
    for (const item of found.slice(0, 100)) {
      const label = el("label", "proposal-item");
      const check = el("input");
      check.type = "checkbox";
      check.checked = selected.has(item.id);
      check.onchange = () => {
        if (check.checked) selected.set(item.id, item.name);
        else selected.delete(item.id);
        count();
      };
      label.append(check, el("span", "", item.name), el("code", "", item.file));
      list.append(label);
    }
    if (found.length > 100)
      list.append(el("p", "note", "Narrow your search to see more functions."));
    if (!found.length)
      list.append(el("p", "note", "No matches in this folder."));
    count();
  }
  search.oninput = draw;
  panel.append(
    el(
      "p",
      "note",
      "Get a draft with independent forms. This starting layout has no access provider. Use New page to choose a provider or connect tables manually.",
    ),
    settings,
    search,
    list,
    status,
    warning,
  );
  function show() {
    dialog("Start from functions", panel);
    buttons.append(button("Cancel", close, "secondary"), propose);
    search.focus();
    draw();
  }
  async function request() {
    if (busy) return;
    busy = true;
    count();
    warning.hidden = true;
    panel.inert = true;
    try {
      const batch = await api("suggest", {
        targets: [...selected.keys()],
        path: path.value.trim(),
        name: name.value.trim(),
        route: route.value.trim(),
      });
      if (!panel.isConnected || !panel.closest("dialog")?.open) return;
      const review = el("div", "suggested-layout");
      const details = el("div", "change-summary");
      const deferred = new Set(batch.deferred.map((t) => t.name));
      review.append(el("h3", "", "Controls and placement"));
      for (const fn of selected.values()) {
        const candidate = batch.suggestions.candidates.find(
          (c) => c.name === fn,
        );
        const section = el("section", "proposal-card");
        section.append(row(fn, deferred.has(fn) ? "Needs a decision" : "Form"));
        for (const entry of candidate?.controls ?? [])
          section.append(row(entry.name, entry.reason));
        for (const why of [
          ...(candidate?.reasons ?? []),
          ...(candidate?.unknowns ?? []),
        ])
          section.append(el("p", "note", why));
        review.append(section);
      }
      if (batch.suggestions.relationships.length) {
        review.append(el("h3", "", "Possible relationships"));
        for (const link of batch.suggestions.relationships)
          review.append(row(link.members.join(" · "), link.reason));
        review.append(
          el("p", "note", "No events or shared values were added."),
        );
      }
      const choices = el("ul", "review-block");
      choices.tabIndex = 0;
      for (const line of [...batch.suggestions.unknowns, ...batch.review])
        choices.append(el("li", "", line));
      details.append(el("h3", "", "Review the proposal"), choices);
      dialog("Suggested layout", review, details);
      buttons.append(button("Back to selection", show, "secondary"));
      if (batch.intent) {
        const edit = button(
          "Use draft",
          async () => {
            edit.disabled = true;
            try {
              await openDraft(batch.intent, edit);
            } catch (e) {
              if (!edit.isConnected) return;
              const issue = el("p", "warning", e.message);
              issue.setAttribute("role", "alert");
              details.append(issue);
            }
          },
          "primary",
        );
        buttons.append(edit);
      } else
        details.append(
          el(
            "p",
            "warning",
            "No form could be proposed. Review each selected function in Python.",
          ),
        );
      buttons.firstElementChild.focus();
    } catch (e) {
      warning.hidden = false;
      warning.textContent = e.message;
    } finally {
      busy = false;
      panel.inert = false;
      count();
    }
  }
  show();
}
