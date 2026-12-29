const main = document.querySelector("main"),
  statusLine = document.querySelector("output");
const model = await (await fetch("./surface.json")).json();
if (model.version !== "hug.surface/1") throw Error("Unsupported document");
if ("serviceWorker" in navigator)
  navigator.serviceWorker
    .register("./offline.js")
    .catch(() => (statusLine.textContent = "Offline cache unavailable"));
for (const [name, value] of Object.entries(model.tokens))
  document.documentElement.style.setProperty("--" + name, value);
function accentText() {
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  document.body.classList.toggle(
    "dark-paper",
    dark && !!model.tokens.darkPaper,
  );
  const hex =
    (dark && model.tokens.darkAccent) || model.tokens.accent || "#4140c9";
  const foreground = (color) => {
    const [r, g, b] = color
      .slice(1)
      .match(/../g)
      .map((v) => parseInt(v, 16) / 255)
      .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.179 ? "#000" : "#fff";
  };
  document.documentElement.style.setProperty("--onAccent", foreground(hex));
  document.documentElement.style.setProperty(
    "--onHover",
    foreground(model.tokens.hover || "#e8e6da"),
  );
  document.documentElement.style.setProperty("--activeAccent", hex);
}
accentText();
matchMedia("(prefers-color-scheme: dark)").addEventListener(
  "change",
  accentText,
);
if (model.tokens.breakpoint) {
  const query = matchMedia("(max-width:" + model.tokens.breakpoint + ")");
  const resize = () => main.classList.toggle("compact", query.matches);
  resize();
  query.addEventListener("change", resize);
}
function el(tag, parent, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  parent.append(n);
  return n;
}
function button(parent, text, action) {
  const b = el("button", parent, text);
  b.type = "button";
  b.onclick = action;
  return b;
}
function store(spec, tools, render) {
  const key = "hug.surface/1/" + model.name + "/" + spec.key;
  const persistent = spec.kind !== "register" || spec.persist === true;
  let revision = null,
    items = spec.items,
    stale = false;
  const past = [],
    future = [];
  function conflict() {
    stale = true;
    statusLine.textContent =
      "Changed in another tab. Copy unsaved edits, then reload.";
    return false;
  }
  if (persistent) {
    try {
      revision = localStorage.getItem(key);
      const saved = JSON.parse(revision);
      if (revision !== null) {
        const rows = Array.isArray(saved) ? saved : saved.items;
        if (!Array.isArray(rows)) throw Error();
        if (
          spec.kind === "notebook" &&
          (!rows.length ||
            rows.some(
              (n) =>
                !n ||
                typeof n.title !== "string" ||
                typeof n.body !== "string" ||
                Object.keys(n).length !== 2,
            ))
        )
          throw Error();
        items = rows;
      }
    } catch {
      stale = true;
      statusLine.textContent =
        "Cannot read device storage. No edits will be saved.";
    }
    addEventListener("storage", (e) => {
      if (
        (e.key === null || e.key === key) &&
        localStorage.getItem(key) !== revision
      )
        conflict();
    });
  }
  let pending = Promise.resolve(true);
  function save(next) {
    if (!persistent) {
      items = next;
      return true;
    }
    if (stale) return false;
    const write = () => {
      if (stale || localStorage.getItem(key) !== revision) return conflict();
      const encoded = JSON.stringify({
        revision: Array.from(crypto.getRandomValues(new Uint32Array(4))),
        items: next,
      });
      localStorage.setItem(key, encoded);
      revision = encoded;
      if (items === next) statusLine.textContent = "Saved on this device";
      return true;
    };
    items = next;
    statusLine.textContent = "Saving…";
    pending = pending
      .then(() =>
        navigator.locks ? navigator.locks.request(key, write) : write(),
      )
      .catch(() => {
        statusLine.textContent = "Storage unavailable. Changes unsaved.";
        return false;
      });
    return true;
  }
  let lastGroup, lastTime;
  function move(from, to) {
    const before = items,
      entry = from.at(-1);
    if (!entry || !save(entry.rows)) return;
    from.pop();
    to.push({
      rows: before,
      selection: entry.reverse,
      reverse: entry.selection,
      range: entry.after,
      after: entry.range,
    });
    lastGroup = null;
    refresh();
    render(items, entry.selection, entry.range);
  }
  const undo = button(tools, "Undo", () => move(past, future)),
    redo = button(tools, "Redo", () => move(future, past));
  function refresh() {
    undo.disabled = !past.length;
    redo.disabled = !future.length;
  }
  refresh();
  return {
    canSubmit() {
      if (!persistent) return true;
      try {
        return !stale && localStorage.getItem(key) === revision;
      } catch {
        return false;
      }
    },
    flushed: () => pending,
    get items() {
      return items;
    },
    undo,
    redo,
    change(
      fn,
      { selection, reverse = selection, group, range, after, composing } = {},
    ) {
      const next = structuredClone(items),
        before = items;
      fn(next);
      if (!save(next)) return false;
      const now = performance.now();
      if (group && group === lastGroup && (composing || now - lastTime < 800)) {
        past.at(-1).after = after;
        const original = past.at(-1).rows[selection];
        if (JSON.stringify(original) === JSON.stringify(next[selection])) {
          past.pop();
          group = null;
        }
      } else {
        past.push({ rows: before, selection, reverse, range, after });
      }
      lastGroup = group;
      lastTime = now;
      if (past.length > 60) past.shift();
      future.length = 0;
      refresh();
      return true;
    },
  };
}
function board(spec, parent) {
  const tools = el("div", parent, null, "tools");
  const area = el("section", parent, null, "board");
  area.setAttribute("aria-label", "Planning board");
  const data = store(spec, tools, draw);
  const entry = el("form", tools),
    input = el("input", entry);
  input.placeholder = "Card title…";
  input.setAttribute("aria-label", "New card");
  input.required = true;
  el("button", entry, "Add");
  entry.onsubmit = (e) => {
    e.preventDefault();
    if (
      input.value.trim() &&
      data.change((rows) =>
        rows.push({ title: input.value.trim(), detail: "", x: 32, y: 28 }),
      )
    ) {
      input.value = "";
      draw(data.items);
      area.lastChild.focus();
    }
  };
  const hint = el(
    "small",
    parent,
    "Drag a card or focus it and use the arrow keys. Hold Shift for larger steps.",
  );
  if (matchMedia("(pointer: coarse)").matches)
    hint.textContent = "Drag a card to move it. Tap to bring it forward.";
  parent.insertBefore(hint, area);
  const choose = el("select", tools);
  choose.setAttribute("aria-label", "Find card");
  choose.onchange = () => {
    area.children[Number(choose.value)]?.focus();
    choose.selectedIndex = 0;
  };
  let top = 1;
  function draw(rows) {
    const focus = [...area.children].indexOf(document.activeElement);
    area.replaceChildren();
    choose.replaceChildren();
    el("option", choose, "Find card…").value = "";
    rows.forEach((card, i) => {
      el("option", choose, card.title).value = String(i);
      const b = button(area, "", null);
      b.onfocus = () => (b.style.zIndex = String(++top));
      el("small", b, String(i + 1).padStart(2, "0"));
      el("strong", b, card.title);
      el("span", b, card.detail);
      const limit = (n) => Math.max(0, Math.min(100, n));
      const position = (x, y) => {
        b.style.left = x + "%";
        b.style.top = y + "%";
        b.style.transform = "translate(-" + x + "%,-" + y + "%)";
      };
      position(card.x, card.y);
      let start;
      function commit(x, y) {
        if (data.change((rows) => Object.assign(rows[i], { x, y })))
          position(x, y);
        else position(data.items[i].x, data.items[i].y);
      }
      b.onpointerdown = (e) => {
        if (!e.isPrimary || e.button !== 0) return;
        b.focus();
        b.setPointerCapture(e.pointerId);
        start = {
          x: e.clientX,
          y: e.clientY,
          card: data.items[i],
          id: e.pointerId,
        };
      };
      function drag(e, end) {
        if (start?.id !== e.pointerId) return;
        const x = limit(
          start.card.x +
            (100 * (e.clientX - start.x)) /
              Math.max(1, area.clientWidth - b.offsetWidth),
        );
        const y = limit(
          start.card.y +
            (100 * (e.clientY - start.y)) /
              Math.max(1, area.clientHeight - b.offsetHeight),
        );
        if (end) {
          start = null;
          commit(x, y);
        } else position(x, y);
      }
      b.onpointermove = (e) => drag(e, false);
      b.onpointerup = (e) => drag(e, true);
      b.onlostpointercapture = () => {
        if (start) {
          position(start.card.x, start.card.y);
          start = null;
        }
      };
      b.onkeydown = (e) => {
        const d = {
          ArrowLeft: [-1, 0],
          ArrowRight: [1, 0],
          ArrowUp: [0, -1],
          ArrowDown: [0, 1],
        }[e.key];
        if (!d) return;
        e.preventDefault();
        const c = data.items[i],
          step = e.shiftKey ? 10 : 1;
        commit(limit(c.x + d[0] * step), limit(c.y + d[1] * step));
      };
    });
    area.children[focus]?.focus();
  }
  draw(data.items);
}
function notebook(spec, parent) {
  const wrap = el("section", parent, null, "notebook"),
    side = el("aside", wrap),
    page = el("article", wrap);
  const search = el("input", side);
  search.type = "search";
  search.placeholder = "Search notes";
  search.setAttribute("aria-label", "Search notes");
  const list = el("nav", side),
    tools = el("div", page, null, "tools");
  const title = el("input", page),
    body = el("textarea", page),
    preview = el("div", page, null, "preview");
  title.setAttribute("aria-label", "Title");
  body.setAttribute("aria-label", "Note");
  const count = el("small", page);
  let index = 0;
  const selection = (field) => ({
    field,
    start: field.selectionStart,
    end: field.selectionEnd,
    direction: field.selectionDirection,
  });
  const data = store(spec, tools, (_, selected, range) => {
    index = selected;
    search.value = "";
    draw();
    if (range) {
      if (document.activeElement === title || document.activeElement === body)
        range.field.focus();
      range.field.setSelectionRange(range.start, range.end, range.direction);
    }
  });
  let reading = false,
    unsaved = false;
  function view(read) {
    reading = read;
    title.readOnly = read;
    body.hidden = read;
    preview.hidden = !read;
    toggle.textContent = read ? "Write" : "Read";
    for (const b of tools.querySelectorAll(".format")) b.hidden = read;
  }
  const toggle = button(tools, "Read", () => view(!reading));
  preview.hidden = true;
  const add = button(side, "+ New note", () => {
    view(false);
    if (
      data.change((rows) => rows.unshift({ title: "", body: "" }), {
        selection: index,
        reverse: 0,
      })
    ) {
      index = 0;
      search.value = "";
      draw();
      title.focus();
    }
  });
  side.insertBefore(add, list);
  function results() {
    list.replaceChildren();
    data.items.forEach((n, i) => {
      if (
        !(n.title + " " + n.body)
          .toLowerCase()
          .includes(search.value.toLowerCase())
      )
        return;
      const b = button(list, n.title || "Untitled", () => {
        index = i;
        draw();
        if (!reading) body.focus();
      });
      b.setAttribute("aria-current", String(i === index));
      b.disabled = unsaved;
    });
    if (!list.children.length) el("p", list, "No matches");
  }
  function rich() {
    const words = body.value.match(/\S+/g)?.length ?? 0;
    count.textContent = words + (words === 1 ? " word" : " words");
    preview.replaceChildren();
    for (const s of body.value.split(/(\*\*[^*]+\*\*|_[^_]+_)/g)) {
      if (s.startsWith("**") && s.endsWith("**") && s.length > 4)
        el("strong", preview, s.slice(2, -2));
      else if (s.startsWith("_") && s.endsWith("_") && s.length > 2)
        el("em", preview, s.slice(1, -1));
      else preview.append(s);
    }
  }
  function draw() {
    index = Math.min(index, data.items.length - 1);
    title.value = data.items[index].title;
    body.value = data.items[index].body;
    results();
    rich();
  }
  let before, composition;
  for (const control of [title, body]) {
    control.onbeforeinput = () => {
      before = selection(control);
    };
    control.addEventListener("compositionstart", () => {
      composition = Symbol();
    });
    control.addEventListener("compositionend", () => {
      composition = null;
    });
  }
  function edit(event) {
    const control = event?.target ?? body;
    const field = control === body ? "body" : "title";
    const old = data.items[index][field];
    const range = before;
    before = null;
    if (old === control.value && !unsaved) return;
    const simple = event && Math.abs(control.value.length - old.length) === 1;
    unsaved = !data.change(
      (rows) => (rows[index] = { title: title.value, body: body.value }),
      {
        selection: index,
        group: composition ?? (simple ? index + field : null),
        composing: !!composition,
        range,
        after: selection(control),
      },
    );
    results();
    rich();
  }
  for (const [label, mark] of [
    ["Bold", "**"],
    ["Italic", "_"],
  ]) {
    const format = button(tools, label, () => {
      const a = body.selectionStart,
        b = body.selectionEnd;
      before = selection(body);
      const text = body.value.slice(a, b);
      const unwrap =
        body.value.slice(0, a).endsWith(mark) &&
        body.value.slice(b).startsWith(mark);
      const offset = unwrap ? -mark.length : mark.length;
      if (unwrap) body.setRangeText(text, a - mark.length, b + mark.length);
      else body.setRangeText(mark + text + mark, a, b);
      body.focus();
      body.setSelectionRange(a + offset, b + offset);
      edit();
    });
    format.className = "format";
    format.title = label + " (Ctrl / ⌘ + " + label[0] + ")";
  }
  body.onkeydown = (e) => {
    if (e.isComposing || e.altKey || !(e.ctrlKey || e.metaKey)) return;
    const index = ["b", "i"].indexOf(e.key.toLowerCase());
    if (index >= 0) {
      e.preventDefault();
      tools.querySelectorAll(".format")[index].click();
    }
  };
  const dialog = el("dialog", wrap);
  dialog.setAttribute("aria-label", "Delete note");
  const question = el("p", dialog);
  button(dialog, "Cancel", () => dialog.close()).autofocus = true;
  button(dialog, "Delete", () => {
    dialog.close();
    const reverse = Math.max(0, Math.min(index, data.items.length - 2));
    if (
      !data.change(
        (rows) => {
          rows.splice(index, 1);
          if (!rows.length) rows.push({ title: "", body: "" });
        },
        { selection: index, reverse },
      )
    )
      return;
    index = reverse;
    search.value = "";
    view(false);
    draw();
    title.focus();
  });
  button(tools, "Delete note", () => {
    question.textContent = "Delete “" + (title.value || "Untitled") + "”?";
    dialog.showModal();
  });
  for (const field of [title, body]) {
    field.addEventListener("keydown", (e) => {
      if (e.isComposing || !(e.ctrlKey || e.metaKey) || e.altKey) return;
      const key = e.key.toLowerCase();
      if (key !== "z" && key !== "y") return;
      e.preventDefault();
      (e.shiftKey || key === "y" ? data.redo : data.undo).click();
    });
  }
  search.onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing)
      list.querySelector("button")?.click();
  };
  search.oninput = results;
  title.oninput = body.oninput = edit;
  draw();
}
const localFormats = new Map([
  ["date", "YYYY-MM-DD"],
  ["time", "HH:MM or HH:MM:SS.sss"],
  ["datetime", "YYYY-MM-DDTHH:MM or YYYY-MM-DDTHH:MM:SS.sss"],
]);

// Some browsers fall back to a text control. Check the calendar without
// constructing an instant or normalizing a daylight-saving gap.
function localValue(type, value) {
  if (type === "datetime") {
    const parts = value.split("T");
    return (
      parts.length === 2 &&
      localValue("date", parts[0]) &&
      localValue("time", parts[1])
    );
  }
  if (type === "time")
    return /^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d{1,3})?)?$/.test(value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split("-").map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [0, 31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return year > 0 && day > 0 && day <= days[month];
}

function guidance(field) {
  if (localFormats.has(field.type)) {
    const blank =
      !field.required && !field.nullable
        ? " Leave blank for the Python default."
        : "";
    return (
      (field.type === "date"
        ? "Calendar date."
        : "Local time, without a time zone.") + blank
    );
  }
  if (!field.bounds) return "";
  const { ge, le } = field.bounds.limits;
  if (field.control === "currency" && ge !== undefined && le !== undefined) {
    // Format exact hundredths without converting large cents through a float.
    const amount = (n) => {
      const digits = Math.abs(n).toString().padStart(3, "0");
      const whole = Number(digits.slice(0, -2)).toLocaleString("en-US");
      return (n < 0 ? "-" : "") + whole + "." + digits.slice(-2);
    };
    return "Enter " + amount(ge) + " to " + amount(le) + ".";
  }
  const unit =
    field.control === "currency" ? "In cents, the amount must be " : "Must be ";
  return unit + field.bounds.requirement + ".";
}

function withinBounds(field, value) {
  if (!field.bounds) return true;
  // Python's len(str) counts Unicode code points, not UTF-16 code units.
  const n = typeof value === "string" ? Array.from(value).length : value;
  const { ge, gt, le, lt, min, max } = field.bounds.limits;
  return !(n < ge || n <= gt || n > le || n >= lt || n < min || n > max);
}

function fields(spec, parent, submit) {
  const form = el("form", parent);
  if (!submit) form.classList.add("entry-form");
  const entries = spec.fields.map((f) => {
    // Keep transport choices separate from application values. Even a
    // literal "null" or "default" remains a valid string choice.
    let mode;
    if (f.nullable) {
      mode = el("select", el("label", form, f.label + " mode"));
      mode.required = f.required;
      if (f.required) el("option", mode, "Choose how to send").value = "";
      else {
        const caption =
          f.numericHint === undefined
            ? "Use Python default"
            : "Default: " + f.numericHint;
        el("option", mode, caption).value = "default";
      }
      el("option", mode, "Enter value").value = "value";
      el("option", mode, "Send None").value = "none";
    }
    const label = el("label", form, f.label);
    const choice = f.control === "select";
    const input = el(
      choice ? "select" : f.control === "textarea" ? "textarea" : "input",
      label,
    );
    const help = [f.hint, guidance(f)].filter(Boolean).join(" ");
    if (help) {
      const hint = el("small", label, help);
      hint.id = "guide-" + document.querySelectorAll("form small").length;
      input.setAttribute("aria-describedby", hint.id);
      input.setAttribute("aria-label", f.label);
    }
    if (f.rows) input.rows = f.rows;
    input.name = f.name;
    input.required = f.nullable ? f.type !== "str" : f.required;
    if (mode) {
      const sync = () => {
        input.disabled = mode.value !== "value";
        label.style.display = input.disabled ? "none" : "";
      };
      mode.addEventListener("change", sync);
      sync();
    }
    if (choice) {
      const prompt =
        f.type === "bool" ? "Choose yes or no" : "Choose an option";
      el(
        "option",
        input,
        f.required || mode ? prompt : "Use Python default",
      ).value = "";
      const options =
        f.type === "bool"
          ? [
              ["Yes", "true"],
              ["No", "false"],
            ]
          : f.choices.map((option) => [option, option]);
      for (const [name, value] of options)
        el("option", input, name).value = value;
    } else if (localFormats.has(f.type)) {
      input.type = f.control;
      if (f.type !== "date") input.step = "0.001";
      if (f.type !== "time")
        input.max =
          f.type === "date" ? "9999-12-31" : "9999-12-31T23:59:59.999";
      input.placeholder = localFormats.get(f.type);
    } else if (f.type === "int" || f.type === "float") {
      input.type = "number";
      input.step = f.type === "int" ? "1" : "any";
    }
    if (f.control === "currency") {
      input.step = "0.01";
      input.placeholder = "0.00";
    }
    if (!f.required && !mode && !choice && !localFormats.has(f.type))
      input.placeholder =
        f.numericHint === undefined
          ? "Use Python default"
          : "Default: " + f.numericHint;
    return [f, input, mode];
  });
  const send = el("button", form, spec.button);
  send.disabled = !spec.action;
  if (!spec.action) el("small", form, "Preview only. No action connected.");
  const result = el("div", parent);
  result.setAttribute("role", "status");
  // An edit supersedes a local validation message. Never dismiss pending,
  // uncertain or accepted-but-unsaved outcomes as a side effect of typing.
  let invalid = false;
  form.addEventListener("input", () => {
    if (!send.disabled && (invalid || submit)) {
      invalid = false;
      result.textContent = "";
    }
  });
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (!spec.action || send.disabled) return;
    const values = Object.create(null);
    for (const [field, input, mode] of entries) {
      if (mode?.value === "default") continue;
      if (mode?.value === "none") {
        values[field.name] = null;
        continue;
      }
      const raw = input.value;
      if (!mode && !field.required && raw === "") continue;
      if (localFormats.has(field.type) && !localValue(field.type, raw)) {
        result.textContent =
          field.label + " — use " + localFormats.get(field.type) + ".";
        invalid = true;
        input.focus();
        return;
      }
      let value = raw;
      if (field.control === "currency") {
        const amount = /^(-?)([0-9]+)(?:\.([0-9]{1,2}))?$/.exec(raw);
        value = amount
          ? Number(amount[1] + amount[2] + (amount[3] || "").padEnd(2, "0"))
          : NaN;
      } else if (field.type === "bool") value = raw === "true";
      else if (field.type === "int" || field.type === "float")
        value = Number(raw);
      if (
        (field.type === "int" && !Number.isSafeInteger(value)) ||
        (field.type === "float" && !Number.isFinite(value))
      ) {
        result.textContent =
          field.control === "currency"
            ? "Use up to two decimal places within the supported range."
            : "Enter a number within the supported range.";
        invalid = true;
        input.focus();
        return;
      }
      if (!withinBounds(field, value)) {
        result.textContent = field.label + " — " + guidance(field);
        invalid = true;
        input.focus();
        return;
      }
      values[field.name] = value;
    }
    invalid = false;
    send.disabled = true;
    result.textContent = "Checking…";
    const finish = submit?.(values);
    if (finish === false) {
      result.textContent =
        "Local copy unavailable or stale. Reload before submitting.";
      return;
    }
    let blocked = false;
    function uncertain() {
      blocked = true;
      result.textContent = "Outcome unknown. Verify before retrying.";
      const confirm = el("button", parent, "I checked the outcome");
      confirm.type = "button";
      confirm.onclick = () => {
        confirm.remove();
        result.textContent = "";
        send.disabled = false;
        send.focus();
      };
    }
    try {
      const r = await fetch(spec.action, {
        method: "POST",
        redirect: "error",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(values),
      });
      if (!r.ok) {
        finish?.(null);
        const rejection = {
          400: "Entry rejected. Check the submitted values.",
          422: "Entry rejected. Check the submitted values.",
          401: "Sign in to continue.",
          403: "Access denied.",
          409: "Conflict. Refresh before editing again.",
        }[r.status];
        if (rejection) result.textContent = rejection;
        else uncertain();
        return;
      }
      if (!finish && r.status === 204) {
        result.textContent = "Submitted.";
        return;
      }
      const row = await r.json();
      if (finish) {
        if (
          !row ||
          typeof row.label !== "string" ||
          !Number.isSafeInteger(row.cents)
        )
          throw Error("Unexpected response");
        if (!(await finish({ label: row.label, cents: row.cents }))) {
          blocked = true;
          result.textContent =
            "Server accepted this entry. Local copy unsaved. Do not resubmit. Reconcile before reloading.";
          return;
        }
        result.textContent = "Recorded";
        form.reset();
        entries[0][1].focus();
      } else result.textContent = JSON.stringify(row);
    } catch {
      finish?.(null);
      uncertain();
    } finally {
      send.disabled = blocked;
    }
  };
}
function register(spec, parent) {
  const panel = el("section", parent, null, "register");
  const total = el("strong", panel);
  const filter = el("input", panel);
  filter.type = "search";
  filter.placeholder = "Filter transactions";
  filter.setAttribute("aria-label", filter.placeholder);
  const chart = el("div", panel, null, "chart");
  const tools = el("div", panel, null, "tools");
  const data = store(spec, tools, draw);
  let pending = null;
  const money = (n) =>
    new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: spec.currency || "USD",
    }).format(n / 100);
  function draw() {
    const rows = (pending ? [pending, ...data.items] : data.items).filter((r) =>
      r.label.toLowerCase().includes(filter.value.toLowerCase()),
    );
    total.textContent = money(rows.reduce((a, r) => a + r.cents, 0));
    chart.replaceChildren();
    const max = Math.max(1, ...rows.map((r) => Math.abs(r.cents)));
    for (const r of rows) {
      const line = el("div", chart);
      el("span", line, r.label);
      el("b", line, money(r.cents));
      const bar = el("i", line);
      bar.style.width = (100 * Math.abs(r.cents)) / max + "%";
      if (r.cents < 0) bar.style.background = "#ea996c";
    }
  }
  filter.oninput = draw;
  fields(spec, panel, (values) => {
    if (!data.canSubmit()) return false;
    pending = values;
    draw();
    return (row) => {
      pending = null;
      const ok = row && data.change((items) => items.unshift(row));
      draw();
      return ok && data.flushed();
    };
  });
  draw();
}
function album(spec, parent) {
  const tools = el("div", parent, null, "tools"),
    gallery = el("div", parent, null, "album");
  const data = store(spec, tools, draw);
  function draw() {
    gallery.replaceChildren();
    const ordered = data.items
      .map((row, i) => ({ row, i }))
      .sort((a, b) =>
        (a.row.date || "9999").localeCompare(b.row.date || "9999"),
      );
    ordered.forEach(({ row, i }) => {
      const tile = el("article", gallery),
        img = el("img", tile);
      img.alt = row.title;
      img.src = row.photo;
      el("h2", tile, row.title);
      const date = el("input", el("label", tile, "Next care date "));
      date.type = "date";
      date.value = row.date;
      const summary = el("strong", tile);
      const update = () =>
        (summary.textContent = !date.value
          ? "Unscheduled"
          : new Date(date.value + "T23:59:59") < new Date()
            ? "Care overdue"
            : "Scheduled");
      button(tile, "Mark cared for", () => {
        const now = new Date().toLocaleDateString();
        if (
          data.change((rows) => Object.assign(rows[i], { last: now, date: "" }))
        )
          draw();
      });
      if (row.last) el("small", tile, "Last visit · " + row.last);
      update();
      date.onchange = () => {
        if (!data.change((rows) => (rows[i].date = date.value)))
          date.value = row.date;
        update();
      };
    });
  }
  const form = el("form", parent),
    name = el("input", form),
    photo = el("input", form);
  parent.insertBefore(form, gallery);
  name.required = photo.required = true;
  name.placeholder = "Plant name";
  name.setAttribute("aria-label", name.placeholder);
  photo.type = "file";
  photo.accept = "image/png,image/jpeg";
  photo.setAttribute("aria-label", "Plant photograph");
  el("button", form, "Add plant");
  form.onsubmit = (e) => {
    e.preventDefault();
    const file = photo.files[0];
    if (
      !["image/jpeg", "image/png"].includes(file.type) ||
      file.size > 1024 * 1024
    ) {
      statusLine.textContent = "Choose a JPEG or PNG up to 1 MiB";
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (
        data.change((rows) =>
          rows.push({ title: name.value, photo: reader.result, date: "" }),
        )
      ) {
        draw();
        form.reset();
      }
    };
    reader.readAsDataURL(file);
  };
  draw();
}
async function readSample(response) {
  if (response.status >= 500) throw Error("Service unavailable");
  if (response.status === 401 || response.status === 403)
    return "Access denied";
  if (response.status === 429) return "Rate limited";
  if (response.status !== 200) return "Check endpoint";
  if (
    response.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !==
      "application/json" ||
    !response.body
  )
    return "Invalid sample";
  const reader = response.body.getReader(),
    buffer = new Uint8Array(16384);
  let used = 0;
  while (true) {
    const part = await reader.read();
    if (part.done) break;
    if (part.value.length > buffer.length - used) return "Invalid sample";
    buffer.set(part.value, used);
    used += part.value.length;
  }
  try {
    const { value, cpus } = JSON.parse(
      new TextDecoder("utf-8", { fatal: true }).decode(
        buffer.subarray(0, used),
      ),
    );
    if (
      Number.isFinite(value) &&
      (cpus == null || (Number.isSafeInteger(cpus) && cpus > 0))
    )
      return { value, cpus };
  } catch {}
  return "Invalid sample";
}
function feed(spec, parent) {
  const stream = el("section", parent, null, "feed"),
    controls = el("header", stream),
    state = el("span", controls),
    value = el("strong", stream),
    history = el("div", stream),
    axis = el("small", stream);
  state.setAttribute("role", "status");
  history.setAttribute("role", "img");
  history.setAttribute("aria-label", "No samples yet");
  const samples = [];
  let timer,
    active,
    delay = 1000,
    paused = false,
    stopped = "";
  const control = button(controls, "Pause", () => {
    if (stopped) stopped = "";
    else paused = !paused;
    restart();
  });
  function show(status, text = "—") {
    if (state.textContent !== status) state.textContent = status;
    value.textContent = text;
    control.textContent = stopped ? "Try again" : paused ? "Resume" : "Pause";
  }
  function restart() {
    clearTimeout(timer);
    active?.abort();
    active = null;
    delay = 1000;
    if (stopped || paused || document.hidden) return show(stopped || "Paused");
    show("Connecting…");
    sample();
  }
  async function sample() {
    const request = new AbortController();
    active = request;
    const timeout = setTimeout(() => request.abort(), 4000);
    try {
      const response = await fetch(spec.action, {
        cache: "no-store",
        redirect: "manual",
        signal: request.signal,
      });
      const reading = await readSample(response);
      if (active !== request) return;
      if (typeof reading === "string") {
        stopped = reading;
        show(stopped);
        return;
      }
      const { value: n, cpus } = reading;
      const now = new Date().toLocaleTimeString();
      samples.push(n);
      if (samples.length > 60) samples.shift();
      const range =
        "Low " + Math.min(...samples) + " · High " + Math.max(...samples);
      let ceiling = 100;
      if (spec.scale === "adaptive") {
        ceiling = 5;
        const maximum = Math.max(...samples);
        while (ceiling < maximum)
          ceiling = ceiling > Number.MAX_VALUE / 2 ? maximum : ceiling * 2;
      }
      const scale = "Scale 0–" + ceiling;
      history.setAttribute("aria-label", range + " · " + scale);
      axis.textContent = [
        scale,
        range,
        cpus ? cpus + " logical CPUs" : null,
        samples.length + " / 60 samples",
        "updated " + now,
      ]
        .filter(Boolean)
        .join(" · ");
      show("● Live", n + " " + spec.unit);
      const bar = el("i", history);
      bar.title = now + " · " + n;
      if (history.children.length > 60) history.firstChild.remove();
      for (const [i, mark] of [...history.children].entries())
        mark.style.height =
          Math.min(100, Math.max(1, (samples[i] / ceiling) * 100)) + "%";
      delay = 1000;
    } catch {
      if (active !== request) return;
      show("Reconnecting…");
      delay = Math.min(delay * 2, 8000);
    } finally {
      clearTimeout(timeout);
      request.abort();
      if (active === request) active = null;
    }
    timer = setTimeout(sample, delay);
  }
  document.addEventListener("visibilitychange", restart);
  restart();
}
function story(spec, parent) {
  const page = el("article", parent, null, "story");
  const nav = el("nav", page);
  for (const [i, entry] of spec.items.entries())
    button(nav, entry.title, () => show(i));
  function show(i) {
    while (page.lastChild !== nav) page.lastChild.remove();
    const item = spec.items[i];
    el("h2", page, item.title);
    const art = el("div", page, null, "print");
    art.setAttribute("role", "img");
    art.setAttribute("aria-label", item.alt);
    art.style.setProperty("--angle", i * 55 + "deg");
    for (const p of item.paragraphs) el("p", page, p);
    for (const [j, b] of [...nav.children].entries())
      b.setAttribute("aria-current", String(i === j));
  }
  show(0);
}

function calculation(spec, parent) {
  const box = el("section", parent, null, "calculation");
  el("h2", box, spec.title);
  const controls = new Map();
  function read(expr) {
    if (typeof expr === "number") return expr;
    if (typeof expr === "string")
      return controls.get(expr).slider.valueAsNumber;
    const [op, left, right] = expr,
      a = read(left),
      b = read(right);
    switch (op) {
      case "+":
        return a + b;
      case "-":
        return a - b;
      case "*":
        return a * b;
      default:
        throw Error("Unsupported operation");
    }
  }
  for (const [name, field] of Object.entries(spec.inputs)) {
    const label = el("label", box, field.label);
    const value = el("b", label);
    value.setAttribute("aria-hidden", "true");
    const slider = el("input", label);
    Object.assign(slider, {
      type: "range",
      min: field.min,
      max: field.max,
      value: field.initial,
    });
    controls.set(name, { value, slider });
    slider.oninput = draw;
  }
  const results = el("dl", box);
  results.setAttribute("aria-live", "polite");
  const outputs = Object.entries(spec.outputs).map(([label, expr]) => {
    el("dt", results, label);
    return [el("dd", results), expr];
  });
  function draw() {
    for (const { value, slider } of controls.values())
      value.textContent = slider.value;
    for (const [value, expr] of outputs) value.textContent = String(read(expr));
  }
  button(box, "Reset inputs", () => {
    for (const [name, control] of controls)
      control.slider.value = spec.inputs[name].initial;
    draw();
  });
  draw();
}

function mount(spec, parent) {
  switch (spec.kind) {
    case "calculation":
      return calculation(spec, parent);
    case "form":
      return fields(spec, parent);
    case "register":
      return register(spec, parent);
    case "album":
      return album(spec, parent);
    case "feed":
      return feed(spec, parent);
    case "story":
      return story(spec, parent);
    case "extension": {
      const ctor = customElements.get(spec.tag);
      if (!spec.targets.includes("web") || !ctor)
        return el("p", parent, spec.fallback);
      const widget = new ctor();
      widget.props = structuredClone(spec.props);
      parent.append(widget);
      return widget;
    }
    case "board":
      return board(spec, parent);
    case "notebook":
      return notebook(spec, parent);
    case "heading":
      return el("h" + spec.level, parent, spec.value);
    case "text":
      return el("p", parent, spec.value);
    case "column":
    case "row": {
      const box = el("div", parent, null, spec.kind);
      for (const c of spec.children) mount(c, box);
      return box;
    }
    default:
      throw Error("Unsupported component");
  }
}
mount(model.root, main);
