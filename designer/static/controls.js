const $ = (id) => document.getElementById(id);
const paths = {
  down: "m6 9 6 6 6-6",
  right: "m9 6 6 6-6 6",
  undo: "M3 12h12a5 5 0 0 1 0 10h-3 M8 6l-6 6 6 6",
  redo: "M21 12H9a5 5 0 0 0 0 10h3 M16 6l6 6-6 6",
  diff: "M5 2h10l4 4v16H5z M9 10h6m-3-3v6m-3 4h6",
  close: "M6 6l12 12M6 18 18 6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  code: "m7 6-6 6 6 6m10-12 6 6-6 6M14 4l-4 16",
  book: "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  keyboard:
    "M2 5h20v14H2z M6 9h.1m4 0h.1m4 0h.1m4 0h.1M6 12h.1m4 0h.1m4 0h.1m4 0h.1M9 15h6",
  pointer: "m4 3 16 8-7 2-3 7Z",
  stop: "M5 5h14v14H5z",
  play: "M6 4l13 8-13 8Z",
  desktop: "M2 4h20v13H2z M12 17v4m-5 0h10",
  tablet: "M4 2h16v20H4z M11 18h2",
  phone: "M6 2h12v20H6z M11 18h2",
  shield: "m12 2 8 3v6q0 7-8 11-8-4-8-11V5z M8 12l3 3 5-6",
  reset: "M3 4v6h6 M3 10a9 9 0 1 1 2 8",
  form: "M3 3h18v18H3z M3 9h18 M7 13h4M7 17h8",
  number: "M10 3 6 21M18 3l-4 18M3 9h18M2 15h18",
  checkbox: "M3 3h18v18H3z M7 12l4 4 6-8",
  text: "M4 7V4h16v3M12 4v16M8 20h8",
  select: "M3 5h18v14H3z M9 11l3 3 3-3",
  button: "M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2 M9 12h6",
  result: "M4 4h16v16H4z M8 9h8m-8 5h4",
  grip: "M9 5h.3m6 0h.3M9 12h.3m6 0h.3M9 19h.3m6 0h.3",
  up: "M12 20V4m-7 7 7-7 7 7",
  lower: "M12 4v16m-7-7 7 7 7-7",
  plus: "M12 4v16M4 12h16",
  image:
    "M3 4h18v16H3z M3 17l5-5 4 4 3-3 6 6 M15 8a1 1 0 1 0 2 0a1 1 0 1 0-2 0",
  link: "M10 14l4-4 M8 9l-3 3a5 5 0 0 0 7 7l3-3 M16 15l3-3a5 5 0 0 0-7-7l-3 3",
  heading: "M4 4v16M15 4v16M4 12h11M20 14v6",
  table: "M3 4h18v16H3zM3 9h18M3 14h18M10 9v11",
  row: "M3 5h7v14H3zM14 5h7v14h-7z",
  column: "M4 3h16v7H4zM4 14h16v7H4z",
  section: "M12 2 22 8 12 14 2 8z M2 12l10 6 10-6 M2 16l10 6 10-6",
  opaque: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7.5h.01",
};
function el(tag, cls = "", text = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function icon(name, size = 17) {
  const i = el("i");
  i.setAttribute("aria-hidden", "true");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  const kind =
    name === "form_section"
      ? "form"
      : name === "table_section"
        ? "table"
        : name;
  path.setAttribute("d", paths[kind] || paths.text);
  for (const [key, value] of Object.entries({
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": name === "grip" ? 3 : 1.8,
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
  }))
    svg.setAttribute(key, value);
  svg.append(path);
  i.append(svg);
  return i;
}
document
  .querySelectorAll("[data-icon]")
  .forEach((i) => i.replaceWith(icon(i.dataset.icon)));
function button(text, fn, cls = "", glyph = "") {
  const b = el("button", cls, text);
  if (glyph) b.prepend(icon(glyph));
  b.onclick = fn;
  return b;
}
function row(label, value) {
  const r = el("div", "row");
  r.append(
    el("span", "", label),
    value instanceof Node ? value : el("code", "", value),
  );
  return r;
}
export { $, el, icon, button, row };
