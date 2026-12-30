// The site's own pages join the manual's chapters in one search.
const PAGES = [
  ["/change", "Ask for a change", "shipping express review predict agent"],
  ["/film", "Launch film", "technical walkthrough transcript captions"],
  ["/evidence", "Working changes", "study models costs trials"],
  [
    "/start",
    "Your first page",
    "tutorial learn install wheel app.py static page",
  ],
  [
    "/mcp",
    "A local MCP tool",
    "agent client model context protocol tools list call",
  ],
  [
    "/phone",
    "A native Android calculator",
    "phone mobile flutter apk offline slider",
  ],
  [
    "/extend",
    "Make your own interface",
    "extension plugin protocol wheel scale",
  ],
  [
    "/showcase",
    "Working apps and their source",
    "showcase examples blog timer markdown",
  ],
  [
    "/stdlib",
    "Explore the standard library",
    "stdlib math statistics calendar sqrt",
  ],
  ["/migration", "Moving from Hug 2", "migrate upgrade legacy routes"],
  ["/roadmap", "Roadmap and HOPEs", "proposals plans drafts status"],
  ["/built", "Built with Hug", "how this site works static recordings"],
].map(([url, title, text]) => ({ url, title, text, page: true }));
const lookup = document.querySelector("#lookup");
const matches = document.querySelector("#matches");
const manual = document.querySelector("#contents").href;
const search = lookup.querySelector("input");
if (window.hugIndex) {
  lookup.hidden = false;
  // The ribbon winds around the field, so it has to see it first.
  document.querySelector(".silk").redraw?.();
  search.oninput = () => {
    const query = search.value.trim().toLowerCase();
    const words = query.split(/\s+/);
    const hits = query
      ? [...window.hugIndex, ...PAGES]
          .filter((entry) =>
            words.every(
              (word) =>
                entry.text.toLowerCase().includes(word) ||
                entry.title.toLowerCase().includes(word),
            ),
          )
          .sort(
            (a, b) =>
              Number(b.title.toLowerCase().includes(query)) -
              Number(a.title.toLowerCase().includes(query)),
          )
      : [];
    document.querySelector("#count").textContent = !query
      ? ""
      : hits.length
        ? hits.length + (hits.length === 1 ? " result" : " results")
        : "No results found. Try a shorter phrase.";
    matches.replaceChildren();
    for (const entry of hits) {
      const row = document.createElement("li");
      const link = document.createElement("a");
      link.href = new URL(entry.url, manual);
      link.textContent = entry.title;
      const context = document.createElement("p");
      if (entry.page) {
        context.textContent = "On this site";
        row.append(link, context);
        matches.append(row);
        continue;
      }
      const start = Math.max(
        0,
        entry.text.toLowerCase().indexOf(words[0]) - 48,
      );
      context.textContent =
        (start ? "…" : "") + entry.text.slice(start, start + 150).trim() + "…";
      row.append(link, context);
      matches.append(row);
    }
  };
  search.oninput();
  // The browser clears focus when it jumps to the anchor, so wait for that.
  if (location.hash === "#lookup")
    addEventListener("load", () => setTimeout(() => search.focus()));
}
for (const form of document.querySelectorAll(".handbook form")) {
  const section = form.closest("section");
  const command = form.nextElementSibling.querySelector("code");
  const result = section.querySelector("output");
  const fields = form.elements;
  form.hidden = false;
  function refresh(run) {
    const valid = form.matches(":valid");
    command.parentElement.hidden = !valid;
    result.classList.toggle("ready", !run || !valid);
    result.textContent = valid
      ? "Ready to run"
      : "Use whole numbers from 1 to 100.";
    if (!valid) return;
    if (section.id === "shipping") {
      const weight = fields.weight.valueAsNumber;
      const international = fields.international.checked;
      command.textContent =
        "hug run app.py calculate_shipping " +
        weight +
        (international ? " --international" : "");
      const cost = weight * (international ? 4.5 : 1.25);
      if (run)
        result.textContent = cost.toFixed(Number.isInteger(cost * 2) ? 1 : 2);
    } else {
      const a = fields.a.valueAsNumber,
        b = fields.b.valueAsNumber;
      const op = fields.op.value;
      command.textContent = "hug run app.py " + op + " " + a + " " + b;
      if (run) result.textContent = op === "add" ? a + b : a - b;
    }
  }
  form.oninput = () => refresh(false);
  form.onsubmit = (event) => {
    event.preventDefault();
    refresh(true);
  };
  refresh(false);
}
