(() => {
  "use strict";

  const install = location.pathname === "/install/";
  const fragment = install ? "" : location.hash.slice(1);
  if (location.search || location.hash) {
    history.replaceState(history.state, "", location.pathname);
  }

  function start(key) {
    window.takeLaunchKey = () => {
      delete window.takeLaunchKey;
      return key;
    };
    const status = document.createElement("div");
    status.setAttribute("role", "status");
    status.textContent = "Opening application…";
    status.style.cssText =
      "display:grid;place-items:center;min-height:80vh;font:1rem system-ui,sans-serif";
    document.body.append(status);
    window.addEventListener("flutter-first-frame", () => status.remove(), {
      once: true,
    });

    const script = document.createElement("script");
    script.src = "/flutter_bootstrap.js";
    script.onerror = () => {
      delete window.takeLaunchKey;
      document.body.textContent = "Could not load the app. Check your connection and reopen.";
    };
    document.body.append(script);
  }

  if (!install) {
    start(fragment);
    return;
  }
  // Do not advertise installation from the ephemeral local worker. Trust
  // the browser's origin here, never a forwarded request header.
  if (location.protocol !== "https:" || !window.isSecureContext) return;
  const manifest = document.createElement("link");
  manifest.rel = "manifest";
  manifest.href = "/install/app.webmanifest";
  document.head.append(manifest);

  const input = document.querySelector("#link");
  const status = document.querySelector("#status");
  document.querySelector("#site").textContent = location.origin;
  document.querySelector("section").hidden = false;
  status.textContent = "";
  window.addEventListener("pagehide", () => { input.value = ""; });

  function connect() {
    const link = input.value.trim();
    input.value = "";
    const prefix = location.origin + "/#";
    const key = link.slice(prefix.length);
    if (!link.startsWith(prefix) || !/^[0-9a-f]{64}$/.test(key)) {
      status.textContent = "Use the full private link for this address.";
      input.focus();
      return;
    }
    document.querySelector("main").remove();
    start(key);
  }
  document.querySelector("button").addEventListener("click", connect);
  input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.isComposing) connect();
  });
})();
