// Keep blank text, an omitted argument and an explicit None distinct.
// Hug validates the actual Python signature and parses typed defaults.
import { el, button } from "./controls.js";

const types = [
  ["str", "str · Text"],
  ["int", "int · Integer"],
  ["float", "float · Decimal"],
  ["bool", "bool · Yes/no"],
  ["list[str]", "list[str] · Items"],
];

function control(parent, label, value, choices = null) {
  const group = el("label", "sig-control");
  const field = el(choices ? "select" : "input");
  if (choices) {
    for (const [key, text] of choices) field.add(new Option(text, key));
  } else {
    field.autocomplete = "off";
    field.spellcheck = false;
  }
  field.value = value;
  group.append(el("span", "", label), field);
  parent.append(group);
  return field;
}

function action(title, click, glyph) {
  const b = button(glyph ? "" : title, click, "", glyph);
  b.type = "button";
  if (glyph) {
    b.title = title;
    b.setAttribute("aria-label", title);
  }
  return b;
}

export function signatureForm(parent, update) {
  const panel = el("div", "signature");
  const details = el("div", "sig-grid");
  const file = control(details, "Python file", "actions.py");
  const name = control(details, "Function name", "calculate_shipping");
  const result = control(details, "Return type", "float", [
    ["", "No annotation"],
    ...types,
  ]);
  file.oninput = name.oninput = result.onchange = () => update();

  const pair = el("div", "sig-pair");
  const caption = el("label", "sig-allow");
  const enabled = el("input");
  enabled.type = "checkbox";
  caption.append(enabled, "Create a page for this function");
  const registration = el("div", "sig-grid");
  registration.hidden = true;
  const pageFile = control(registration, "Page file", "app.py");
  const pageName = control(registration, "Page function", "home");
  const route = control(registration, "Route", "/");
  const title = control(registration, "Page heading", "");
  const note = el(
    "p",
    "note",
    "The page registers a form without an access check. Anyone who can reach the running page may submit it.",
  );
  note.hidden = true;
  function hint() {
    title.placeholder = name.value
      .replaceAll("_", " ")
      .replace(/^[a-z]/, (s) => s.toUpperCase());
  }
  hint();
  name.addEventListener("input", hint);
  enabled.onchange = () => {
    registration.hidden = note.hidden = !enabled.checked;
    update();
  };
  registration.oninput = () => update();
  pair.append(caption, registration, note);

  const heading = el("div", "sig-actions");
  const inputs = el("div", "sig-inputs");
  const status = el("p", "sig-status");
  status.setAttribute("role", "status");
  const fields = [];
  const add = button(
    "Add input",
    () => {
      const field = append("", "str");
      field.name.focus();
      status.textContent = "Added input " + fields.length;
      update();
    },
    "secondary",
    "plus",
  );
  add.type = "button";
  heading.append(el("h3", "", "Inputs"), add);
  panel.append(
    details,
    pair,
    heading,
    inputs,
    status,
    el(
      "p",
      "note",
      "Defaults and choices appear in the saved file. Keep private values out of the form.",
    ),
  );
  parent.append(panel);

  function number() {
    fields.forEach((field, index) => {
      field.legend.textContent = "Input " + (index + 1);
      field.up.disabled = index === 0;
      field.down.disabled = index === fields.length - 1;
    });
    add.disabled = fields.length >= 512;
  }

  function append(key, type, preset) {
    const group = el("fieldset");
    const legend = el("legend");
    const bar = el("div", "sig-actions");
    const label = el("span", "sig-widget");
    const options = el("div", "sig-grid");
    const initial = el("div", "sig-grid");
    const name = control(options, "Input name", key);
    name.placeholder = "item_name";
    const kind = control(options, "Python type", type, types);
    const nullable = el("input");
    nullable.type = "checkbox";
    const allow = el("label", "sig-allow");
    allow.append(nullable, "Allow None");
    options.append(allow);

    const menu = el("label", "sig-control sig-choices");
    const lines = el("textarea");
    lines.rows = 2;
    lines.spellcheck = false;
    menu.append(
      el("span", "", "Choices"),
      lines,
      el("span", "sig-hint", "One choice per line. Leave blank for free text."),
    );
    const mode = control(
      initial,
      "Default",
      preset === undefined ? "required" : "value",
      [
        ["required", "Required"],
        ["value", "Use a value"],
        ["none", "None"],
      ],
    );
    const value = control(initial, "Default value", "");
    const flag = control(initial, "Default value", preset ?? "false", [
      ["false", "False"],
      ["true", "True"],
    ]);
    const choice = control(initial, "Default value", "", []);
    const hint = el("span", "sig-hint");
    initial.append(hint);

    function choices() {
      if (kind.value !== "str" || !lines.value) return;
      // Allow the final line ending from pasted text. Preserve meaningful spaces.
      return lines.value.replace(/\n$/, "").split("\n");
    }

    function refresh() {
      const items = choices();
      menu.hidden = kind.value !== "str";
      if (items && mode.value === "value") {
        const selected = choice.value || value.value;
        choice.replaceChildren(new Option("Select a choice", ""));
        for (const item of items) choice.add(new Option(item, item));
        choice.value = items.includes(selected) ? selected : "";
      }
      const list = kind.value === "list[str]";
      const boolean = kind.value === "bool";
      mode.options[1].disabled = list;
      mode.options[2].disabled = !nullable.checked;
      if (mode.selectedOptions[0].disabled) mode.value = "required";
      const fixed = mode.value === "value";
      value.parentElement.hidden = !fixed || boolean || !!items;
      choice.parentElement.hidden = !fixed || !items;
      flag.parentElement.hidden = !fixed || !boolean;
      value.inputMode = kind.value === "str" ? "text" : "decimal";
      hint.hidden = fixed;
      hint.textContent =
        mode.value === "none"
          ? "Omit this argument to use None."
          : list
            ? "Lists cannot have a shared default."
            : "The caller must supply this argument.";
      const widget = {
        str: items ? "Choice menu" : "Text box",
        int: "Whole number",
        float: "Number",
        bool: mode.value === "required" ? "Yes or no menu" : "Checkbox",
        "list[str]": "Repeatable text",
      }[kind.value];
      label.textContent = nullable.checked ? widget + " · Allows None" : widget;
    }

    function read() {
      const items = choices();
      const initial = { kind: mode.value };
      if (mode.value === "value") {
        initial.value = items
          ? choice.value
          : kind.value === "bool"
            ? flag.value
            : value.value;
      }
      return {
        name: name.value,
        kind: kind.value,
        nullable: nullable.checked,
        choices: items,
        initial,
      };
    }
    function move(step) {
      const from = fields.indexOf(field);
      const to = from + step;
      if (!fields[to]) return;
      fields.splice(from, 1);
      fields.splice(to, 0, field);
      inputs.insertBefore(group, fields[to + 1]?.group ?? null);
      number();
      name.focus();
      status.textContent =
        "Moved input " + (from + 1) + " to position " + (to + 1);
      update();
    }
    function remove() {
      const index = fields.indexOf(field);
      fields.splice(index, 1);
      group.remove();
      number();
      (fields[index]?.name ?? fields[index - 1]?.name ?? add).focus();
      status.textContent = "Removed input " + (index + 1);
      update();
    }

    const up = action("Move up", () => move(-1), "up");
    const down = action("Move down", () => move(1), "lower");
    const field = { name, group, legend, up, down, read };
    fields.push(field);
    bar.append(label, up, down, action("Remove", remove));
    group.append(legend, bar, options, menu, initial);
    inputs.append(group);
    name.oninput =
      value.oninput =
      flag.onchange =
      choice.onchange =
        () => update();
    lines.oninput =
      kind.onchange =
      nullable.onchange =
      mode.onchange =
        () => {
          refresh();
          update();
        };
    refresh();
    number();
    return field;
  }

  append("weight", "float");
  append("international", "bool", "false");
  return () => ({
    page: enabled.checked
      ? {
          path: pageFile.value,
          name: pageName.value,
          route: route.value,
          heading: title.value || title.placeholder,
        }
      : undefined,
    signature: {
      path: file.value,
      name: name.value,
      fields: fields.map((field) => field.read()),
      result: result.value || null,
    },
  });
}
