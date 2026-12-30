const es = document.documentElement.lang === "es";
const t = (en, spanish) => es ? spanish : en;
function copyButton(button, read) {
  const label = button.textContent;
  let timer;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(read());
      button.textContent = t("Copied!", "¡Copiado!");
      clearTimeout(timer);
      timer = setTimeout(() => button.textContent = label, 1600);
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
