// Only inspect authored display text and public labels. Never read the
// contents of preview inputs or treat a sketch as a live accessibility test.
import { button, el, icon } from "./controls.js";

function collect(doc, tree, fields, sections) {
  const headings = [],
    order = [],
    effects = [],
    issues = [];
  const add = (list, key, name, detail) => list.push({ key, name, detail });
  const property = (node, key) => node.properties[key]?.value;
  if (tree) {
    for (const [key, layer] of tree) {
      let { node, title } = layer;
      if (["table_section", "form_section"].includes(node.kind)) {
        const form = node.kind === "form_section";
        const section = sections?.find(
          (s) =>
            s.name === property(node, "section") &&
            (form ? s.writer : s.reader),
        );
        if (!section) {
          add(
            issues,
            key,
            form ? "Shared form" : "Shared table",
            form
              ? "Open the full module to review this writer and its fields."
              : "Open the full module to review this reader and its columns.",
          );
          continue;
        }
        node = section.root.children[1];
        const control = section.writer || section.reader;
        title = control.target;
        add(
          effects,
          key,
          "Access · " + title,
          form
            ? control.receives_actor
              ? "Receives the current account as _actor. Verify submission permissions."
              : "Receives no account. Review submission permissions."
            : control.receives_actor
              ? "Receives the current account as _actor. Verify row access in Python."
              : "Receives no account. Verify that all visitors to this page may see these rows.",
        );
      }
      if (node.kind === "opaque")
        add(
          issues,
          key,
          "Check this layer in Python",
          "The preview cannot determine its headings, controls or behavior.",
        );
      if (node.kind === "form" || node.kind === "table") {
        const isForm = node.kind === "form";
        const placement = property(node, "key");
        const name =
          placement && title !== placement ? title + " · " + placement : title;
        add(
          order,
          key,
          (isForm ? "Form · " : "Table · ") + name,
          (isForm ? "Inputs" : "Columns") +
            " · " +
            (node.fields.join(", ") || "None shown"),
        );
        const clear = property(node, "clear_on_success");
        const focus = property(node, "focus_on_success");
        const link = property(node, "refresh_on");
        const invalidation = property(node, "invalidate_on");
        const poll = property(node, "refresh_every");
        const filters = property(node, "filters");
        if (isForm)
          add(
            effects,
            key,
            "Submit · " + (node.binding || title),
            "Calls " +
              node.target +
              ". " +
              (clear ? "Clear " + clear + ". " : "No explicit reset. ") +
              (focus ? "Focus " + focus + "." : "No explicit focus target."),
          );
        else
          add(
            effects,
            key,
            "Read · " + name,
            [
              filters ? "Visitor filters · " + filters + "." : "",
              link ? "Refresh after " + link + "." : "",
              invalidation ? "Mark stale after " + invalidation + "." : "",
              "Page size " + (property(node, "page_size") ?? 20) + ".",
              poll
                ? "Poll every " + poll + " seconds."
                : "No scheduled refresh.",
            ]
              .filter(Boolean)
              .join(" "),
          );
      }
    }
  } else {
    const names = new Map();
    for (const layer of doc.querySelectorAll(".preview-fields [data-key]")) {
      const key = layer.dataset.key;
      if (key === "@button") {
        add(order, key, layer.textContent.trim(), "Submit button");
        continue;
      }
      if (!fields.has(key)) continue;
      // hug appends the required marker as a separate hidden element.
      const label = layer.querySelector("label,legend");
      const text = Array.from(label?.childNodes ?? [])
        .filter((n) => n.nodeType === Node.TEXT_NODE)
        .map((n) => n.textContent)
        .join(" ")
        .trim()
        .replace(/\s+/g, " ");
      add(order, key, text || "Missing label", key);
      const normal = text.toLowerCase();
      if (!text)
        add(
          issues,
          key,
          "Missing label",
          "Give " + key + " a descriptive label.",
        );
      else if (names.has(normal))
        add(
          issues,
          key,
          "Repeated label · " + text,
          "Check whether " +
            key +
            " and " +
            names.get(normal) +
            " need different labels.",
        );
      else names.set(normal, key);
    }
  }
  let level = 0,
    first = 0;
  for (const h of doc.querySelectorAll("h1,h2,h3,h4,h5,h6")) {
    if (h.closest(".outline,.example-state,.result")) continue;
    const key = h.closest("[data-key]")?.dataset.key;
    if (!key || (tree && !tree.has(key))) continue;
    const current = Number(h.tagName[1]);
    const title = h.textContent.trim();
    add(
      headings,
      key,
      h.tagName + " · " + title,
      ["section", "table_section", "form_section"].includes(
        tree?.get(key)?.node.kind,
      )
        ? "Shared section"
        : "Heading",
    );
    if (current === 1 && ++first > 1)
      add(
        issues,
        key,
        "Another top-level heading",
        "Check whether this starts a new page or belongs under the existing title.",
      );
    if (current > level + 1)
      add(
        issues,
        key,
        "Check heading level · " + title,
        level
          ? "H" + level + " is followed by H" + current + ". Check the nesting."
          : "The first heading is H" +
              current +
              ". Consider a page title at H1.",
      );
    level = current;
  }
  if (tree && !first)
    add(
      issues,
      "0",
      "No H1 in the authored layout",
      "Check the page title in the running application. A generated title may be supplied.",
    );
  if (doc.documentElement.scrollWidth > doc.documentElement.clientWidth + 1)
    add(
      issues,
      tree ? "0" : "@form",
      "Horizontal overflow",
      "Check long labels and content at the current canvas width.",
    );
  return { issues, headings, order, effects };
}

export function inspectPreview({
  doc,
  tree,
  fields,
  sections,
  dialog,
  buttons,
  close,
  jump,
}) {
  const { issues, headings, order, effects } = collect(
    doc,
    tree,
    fields,
    sections,
  );
  const panel = el("div", "checks");
  panel.append(
    el(
      "p",
      "note",
      "This checks the current sketch at " +
        doc.documentElement.clientWidth +
        " px. Verify keyboard focus, announcements and access in the running app. No data was submitted.",
    ),
  );
  function section(title, items) {
    if (!items.length) return;
    panel.append(el("h3", "", title + " · " + items.length));
    const list = el("div", "check-list");
    panel.append(list);
    let index = 0;
    function more() {
      const end = Math.min(index + 40, items.length);
      const start = index;
      for (; index < end; index++) {
        const { key, name, detail } = items[index];
        const b = button("", () => jump(key), "target");
        const info = el("div", "target-details");
        info.append(el("strong", "", name), el("span", "note", detail));
        b.append(el("code", "", String(index + 1)), info, icon("right"));
        list.append(b);
      }
      if (index < items.length) {
        const next = button(
          "Show more · " + title,
          () => {
            next.remove();
            more();
          },
          "secondary",
        );
        list.append(next);
      }
      if (start) list.children[start]?.focus();
    }
    more();
  }
  if (issues.length) section("Items to review", issues);
  else panel.append(el("p", "", "No issues found by these preview checks."));
  section("Heading order", headings);
  section(tree ? "Forms and tables in reading order" : "Form order", order);
  section("Actions and updates", effects);
  dialog("Accessibility and behavior", panel);
  buttons.append(button("Close review", close, "secondary"));
}
