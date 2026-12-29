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
  let items = JSON.parse(localStorage.getItem(key) ?? "null") ?? spec.items;
  const past = [],
    future = [];
  function save(next) {
    try {
      localStorage.setItem(key, JSON.stringify(next));
      statusLine.textContent = "Saved on this device";
    } catch {
      statusLine.textContent = "Storage full or unavailable. Changes unsaved.";
      return false;
    }
    items = next;
    return true;
  }
  function move(from, to) {
    const before = items;
    if (from.length && save(from.at(-1))) {
      from.pop();
      to.push(before);
      refresh();
      render(items);
    }
  }
  const undo = button(tools, "Undo", () => move(past, future)),
    redo = button(tools, "Redo", () => move(future, past));
  function refresh() {
    undo.disabled = !past.length;
    redo.disabled = !future.length;
  }
  refresh();
  return {
    get items() {
      return items;
    },
    change(fn) {
      const next = structuredClone(items),
        before = items;
      fn(next);
      if (!save(next)) return false;
      past.push(before);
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
  input.placeholder = "New card";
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
  el(
    "small",
    parent,
    "Drag a card or focus it and use the arrow keys. Hold Shift for larger steps.",
  );
  function draw(rows) {
    const focus = [...area.children].indexOf(document.activeElement);
    area.replaceChildren();
    rows.forEach((card, i) => {
      const b = button(area, "", null);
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
  let index = 0;
  const data = store(spec, tools, draw);
  button(side, "+ New note", () => {
    if (data.change((rows) => rows.unshift({ title: "", body: "" }))) {
      index = 0;
      search.value = "";
      draw();
      title.focus();
    }
  });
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
        body.focus();
      });
      b.setAttribute("aria-current", String(i === index));
    });
    if (!list.children.length) el("p", list, "No matches");
  }
  function rich() {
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
  function edit() {
    data.change(
      (rows) => (rows[index] = { title: title.value, body: body.value }),
    );
    results();
    rich();
  }
  for (const [label, mark] of [
    ["Bold", "**"],
    ["Italic", "_"],
  ]) {
    button(tools, label, () => {
      const a = body.selectionStart,
        b = body.selectionEnd;
      body.setRangeText(mark + body.value.slice(a, b) + mark, a, b, "end");
      body.focus();
      edit();
    });
  }
  search.oninput = results;
  title.oninput = body.oninput = edit;
  draw();
}
function mount(spec, parent) {
  switch (spec.kind) {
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
