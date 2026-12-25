// Only rearrange the explicit columns hug found in this saved table.
// The reader, policy, key and event connections stay in Python.
import { button, el, row } from "./controls.js";

export function tableOptions({
  model,
  tree,
  selection,
  dialog,
  buttons,
  close,
  reviewOperation,
}) {
  const { node, path } = tree.get(selection);
  const props = node.properties;
  const columns = [...node.fields];
  const pageSize = Number(props.page_size?.value ?? 20);
  const interval = props.refresh_every
    ? Number(props.refresh_every.value)
    : null;
  const panel = el("div", "insert-panel");
  panel.append(row("Reader", node.target));
  if (model.actor) panel.append(row("Identity provider", model.actor.name));
  if (props.refresh_on) panel.append(row("Refresh on", props.refresh_on.value));
  if (props.invalidate_on)
    panel.append(row("Invalidate on", props.invalidate_on.value));

  const list = el("div", "insert-details");
  list.setAttribute("role", "list");
  list.setAttribute("aria-label", "Column order");
  const notice = el("p", "note");
  notice.setAttribute("role", "status");
  notice.id = "table-feedback";
  panel.append(
    el("h3", "", "Column order"),
    list,
    el(
      "p",
      "note",
      "To add or remove a public column, review the reader and change the list in Python.",
    ),
  );

  function number(label, value, max) {
    const caption = el("label", "prop-heading", label);
    const input = el("input");
    input.type = "number";
    input.min = "1";
    input.max = String(max);
    input.required = true;
    input.setAttribute("aria-describedby", notice.id);
    input.value = value ?? "";
    input.oninput = update;
    caption.append(input);
    panel.append(caption);
    return input;
  }
  const size = number("Rows per page", pageSize, 100);
  const polling = el("input");
  polling.type = "checkbox";
  polling.checked = interval !== null;
  const enable = el("label", "repeat-choice");
  enable.append(polling, "Automatic refresh");
  panel.append(enable);
  const seconds = number("Refresh interval in seconds", interval, 4294967295);
  polling.onchange = () => {
    update();
    if (polling.checked) seconds.focus();
  };
  panel.append(
    el(
      "p",
      "note",
      "Automatic refresh requests data while the page is visible. Manual refresh and form events stay in place.",
    ),
    notice,
  );

  const review = button(
    "Review table",
    () =>
      reviewOperation(
        {
          kind: "set_table_options",
          path,
          columns: [...columns],
          page_size: size.valueAsNumber,
          refresh_every: polling.checked ? seconds.valueAsNumber : null,
        },
        undefined,
        restore,
        "Back to table options",
      ),
    "primary",
    "diff",
  );

  function update() {
    seconds.disabled = !polling.checked;
    for (const input of [size, seconds])
      input.setAttribute("aria-invalid", String(!input.validity.valid));
    const invalid = !size.validity.valid
      ? "Choose a whole number from 1 to 100 rows."
      : polling.checked && !seconds.validity.valid
        ? "Enter a positive whole number of seconds."
        : "";
    const unchanged =
      size.valueAsNumber === pageSize &&
      (polling.checked ? seconds.valueAsNumber : null) === interval &&
      columns.every((name, i) => name === node.fields[i]);
    review.disabled = Boolean(invalid) || unchanged;
    notice.className = invalid ? "warning" : "note";
    notice.textContent = invalid;
  }

  function draw() {
    list.replaceChildren();
    for (const [index, name] of columns.entries()) {
      const line = el("div", "sig-actions");
      line.setAttribute("role", "listitem");
      line.append(el("code", "", String(index + 1) + ". " + name));
      for (const delta of [-1, 1]) {
        const direction = delta < 0 ? "up" : "down";
        const dest = index + delta;
        const move = button(
          "",
          () => {
            [columns[index], columns[dest]] = [columns[dest], columns[index]];
            draw();
            update();
            if (!notice.textContent)
              notice.textContent =
                name +
                " moved to position " +
                (dest + 1) +
                " of " +
                columns.length +
                ".";
            const pair = list.children[dest].querySelectorAll("button");
            const next = pair[delta < 0 ? 0 : 1];
            (next.disabled ? pair[delta < 0 ? 1 : 0] : next).focus();
          },
          "secondary",
          delta < 0 ? "up" : "lower",
        );
        move.title = "Move " + name + " " + direction;
        move.setAttribute("aria-label", move.title);
        move.disabled = dest < 0 || dest >= columns.length;
        line.append(move);
      }
      list.append(line);
    }
  }
  function restore() {
    dialog("Table options", row("Page", model.name), panel);
    buttons.append(button("Cancel", close, "secondary"), review);
    size.focus();
  }
  draw();
  update();
  restore();
}
