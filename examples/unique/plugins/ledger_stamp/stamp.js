customElements.define(
  "ledger-stamp",
  class extends HTMLElement {
    connectedCallback() {
      const root = this.attachShadow({ mode: "open" });
      const label = document.createElement("strong");
      label.style.cssText =
        "display:inline-block;padding:6px 14px;border:2px solid currentColor;border-radius:50%;font:600 14px monospace;transform:rotate(-5deg)";
      label.textContent = "JOURNAL / " + this.props.currency;
      root.append(label);
    }
  },
);
