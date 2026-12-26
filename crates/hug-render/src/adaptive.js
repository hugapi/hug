// The no-script page exposes every tool. Switch panes without cloning drafts.
(() => {
  const group = document.querySelector('.hug-adaptive[data-layout="sidebar"]');
  if (!group) return;
  const nav = document.createElement("nav");
  nav.setAttribute("aria-label", "Functions");
  const label = document.createElement("label");
  label.textContent = "Find a function";
  const search = document.createElement("input");
  search.type = "search";
  label.append(search);
  const list = document.createElement("div");
  const empty = document.createElement("p");
  empty.setAttribute("role", "status");
  nav.append(label, list, empty);
  const items = [];
  let heading;
  const column = group.querySelector(":scope > .column");
  for (const child of column.querySelectorAll(":scope > :is(h2, form[data-hug-form])")) {
    if (child.matches("h2")) {
      heading = child;
      list.append(heading);
      continue;
    }
    const form = child;
    // A response replaces its form, so keep selection on a stable parent.
    const pane = document.createElement("div");
    form.replaceWith(pane);
    pane.append(form);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = form.querySelector(":scope > h2").textContent;
    const fields = "input:not([type=hidden]):enabled, textarea:enabled, select:enabled";
    let previous;
    pane.addEventListener("focusin", event => {
      if (event.target.matches(fields)) previous = event.target.id;
    });
    button.addEventListener("click", () => {
      show(pane);
      const field = previous && document.getElementById(previous);
      const focus = field && pane.contains(field) && field.matches(fields)
        ? field : pane.querySelector(fields + ", button:enabled");
      focus?.focus();
    });
    list.append(button);
    const summary = form.querySelector(":scope > h2 + p")?.textContent || "";
    const labels = Array.from(form.querySelectorAll("label"), label => label.textContent);
    const name = [heading?.textContent, button.textContent, form.dataset.hugForm, summary, ...labels].join(" ").toLowerCase();
    items.push({ button, pane, name, heading });
  }
  function show(selected) {
    for (const { button, pane } of items) {
      pane.hidden = pane !== selected;
      button.setAttribute("aria-pressed", String(!pane.hidden));
    }
  }
  search.addEventListener("input", () => {
    const query = search.value.trim().toLowerCase();
    for (const heading of list.querySelectorAll("h2")) heading.hidden = true;
    for (const { button, name, heading } of items) {
      button.hidden = !name.includes(query);
      if (heading && !button.hidden) heading.hidden = false;
    }
    empty.textContent = list.querySelector("button:not([hidden])") ? "" : "No matching functions.";
  });
  search.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      list.querySelector("button:not([hidden])")?.click();
    }
  });
  show(items.find(item => item.pane.querySelector(".errors, [data-success]"))?.pane || items[0].pane);
  column.before(nav);
})();
