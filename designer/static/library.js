import { api } from "./api.js";
import { $, el, button } from "./controls.js";

let catalog,
  chosen,
  loading = false;
const content = $("content"),
  search = $("search");
const note = (text) => el("p", "note", text);
const warning = (text) => el("p", "caution", text);

function describe(call) {
  chosen = call;
  for (const item of $("results").querySelectorAll("[data-target]"))
    item.setAttribute(
      "aria-current",
      String(item.dataset.target === call?.target),
    );
  content.replaceChildren(
    el("h2", "", call?.target ?? catalog.module),
    note("Static inspection · No library code has run."),
  );
  for (const message of catalog.warnings) content.append(warning(message));
  if (!call) {
    content.append(
      el(
        "p",
        "",
        catalog.modules.length || catalog.callables.length
          ? "Choose a submodule or function to inspect its definition."
          : "No public functions found in source. Compiled libraries may need a matching type stub.",
      ),
    );
    return;
  }
  content.append(note("Defined by " + call.origin + " · " + call.evidence));
  if (call.signature != null)
    content.append(el("pre", "", call.name + call.signature));
  if (call.stub_signature)
    content.append(el("pre", "", "Stub · " + call.name + call.stub_signature));
  for (const overload of call.overloads)
    content.append(el("pre", "", "Overload · " + overload));
  if (call.doc) content.append(el("p", "", call.doc));
  for (const message of call.warnings) content.append(warning(message));
  if (!call.fields.length) return;
  content.append(el("h3", "", "Inputs"));
  for (const field of call.fields) {
    const box = el("article");
    box.append(
      el("h4", "", field.name),
      note(
        [
          field.binding.replaceAll("_", " "),
          field.required ? "Required" : "Optional",
        ].join(" · "),
      ),
    );
    if (field.type) box.append(el("p", "", "Declared type · " + field.type));
    if (field.stub_type)
      box.append(el("p", "", "Stub type · " + field.stub_type));
    if (field.default != null)
      box.append(el("p", "", "Default · " + field.default));
    box.append(
      el(
        "p",
        "",
        field.control
          ? "Control · " + field.control
          : field.reason || "Unknown control",
      ),
    );
    if (field.control && field.inferred_type) box.append(note(field.reason));
    for (const hint of call.suggestions.filter((h) => h.name === field.name))
      box.append(
        el(
          "p",
          hint.conflict ? "caution" : "note",
          (hint.conflict ? "Conflicting suggestion" : "Suggestion") +
            " · " +
            hint.annotation +
            " — " +
            hint.reason,
        ),
      );
    content.append(box);
  }
}

function filter() {
  const term = search.value.trim().toLowerCase();
  const results = $("results");
  results.replaceChildren();
  for (const child of catalog.modules) {
    if (child.name.toLowerCase().includes(term))
      results.append(button(child.name, () => browse(child.name), "", "right"));
  }
  for (const call of catalog.callables) {
    if (
      ![
        call.name,
        call.origin,
        call.doc,
        call.signature,
        call.stub_signature,
      ].some((s) => s?.toLowerCase().includes(term))
    )
      continue;
    const item = button(call.name, () => describe(call), "", "code");
    item.dataset.target = call.target;
    item.setAttribute("aria-current", String(chosen === call));
    results.append(item);
  }
  const n = results.childElementCount;
  $("notice").textContent =
    n === 0 ? "No matches" : n === 1 ? "1 result" : n + " results";
}

async function browse(module, keep = false) {
  if (loading) return;
  loading = true;
  $("notice").textContent = "Reading source…";
  try {
    const next = await api("library", { module });
    const name = keep ? chosen?.name : next.selected;
    catalog = next;
    document.title = catalog.module + " — hug studio";
    $("origin").textContent = {
      project: "Project",
      stdlib: "Standard library",
      installed: "Installed package",
    }[catalog.kind];
    const trail = $("trail");
    trail.replaceChildren();
    const parts = catalog.module.split(".");
    parts.forEach((part, i) => {
      const target = parts.slice(0, i + 1).join(".");
      if (i) trail.append(" / ");
      trail.append(
        target === catalog.module
          ? el("strong", "", part)
          : button(part, () => browse(target)),
      );
    });
    if (!keep) search.value = "";
    chosen = catalog.callables.find((c) => c.name === name);
    filter();
    describe(chosen);
    $("results")
      .querySelector('[aria-current="true"]')
      ?.scrollIntoView({ block: "nearest" });
    if (!keep) search.focus();
  } catch (error) {
    catalog = chosen = undefined;
    $("results").replaceChildren();
    $("trail").replaceChildren();
    $("notice").textContent = error.message;
    content.replaceChildren(warning("Refresh to inspect the current source."));
  } finally {
    loading = false;
  }
}
search.oninput = () => {
  if (catalog) filter();
};
search.onkeydown = (e) => {
  if (e.key === "ArrowDown" || e.key === "Enter") {
    const first = $("results").querySelector("button");
    first?.focus();
    if (e.key === "Enter") first?.click();
  }
};
$("refresh").onclick = () => browse(catalog?.module, true);
await browse();
