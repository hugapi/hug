const es = document.documentElement.lang === "es";
const t = (en, spanish) => (es ? spanish : en);
function copyButton(button, read) {
  const label = button.textContent;
  let timer;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(read());
      button.textContent = t("Copied!", "¡Copiado!");
      clearTimeout(timer);
      timer = setTimeout(() => (button.textContent = label), 1600);
    } catch {
      window.prompt(t("Copy this text", "Copia este texto"), read());
    }
  };
}
function copies(root) {
  for (const code of root.querySelectorAll("pre > code")) {
    const button = document.createElement("button");
    button.textContent = t("Copy", "Copiar");
    copyButton(button, () => code.textContent);
    code.after(button);
  }
}
copies(document);
const filter = document.querySelector(".filter");
if (filter) {
  filter.hidden = false;
  const entries = [...document.querySelectorAll(".index li")];
  filter.querySelector("input").oninput = (event) => {
    const query = event.target.value.trim().toLowerCase();
    let count = 0;
    for (const entry of entries) {
      entry.hidden = !entry.textContent.toLowerCase().includes(query);
      if (!entry.hidden) count++;
    }
    document.querySelector('[role="status"]').textContent = count
      ? count + " matches"
      : "No matches. Try a shorter search.";
  };
}
for (const select of document.querySelectorAll(".trial select")) {
  select.hidden = false;
  select.onchange = () =>
    (select.closest(".trial").querySelector("output").textContent =
      "→ " + select.value);
  select.onchange();
}
