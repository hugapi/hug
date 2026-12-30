window.addEventListener("DOMContentLoaded", () => {
  const $ = (s) => document.querySelector(s);
  const views = [...document.querySelectorAll("[data-view]")];
  const request = $("#request"),
    mass = $("#mass"),
    guess = $("#guess");
  let view, stage, checked, enabled;
  function read() {
    const q = new URLSearchParams(location.search);
    request.value = q.get("request");
    if (!request.value) request.selectedIndex = 0;
    mass.value = q.get("kg");
    if (!mass.value) mass.value = "4";
    view = views.some((b) => b.dataset.view === q.get("view"))
      ? q.get("view")
      : "cli";
    stage =
      ["approved", "declined"].includes(q.get("stage")) &&
      request.value !== "buy"
        ? q.get("stage")
        : "open";
    guess.value = q.get("guess") || "";
    checked = !!guess.value && q.has("check");
    enabled = q.get("extra") !== "off";
    draw(false);
  }
  function draw(push = false) {
    const key = request.value,
      kg = mass.value;
    const refused = key === "buy",
      fee = ["express", "international"].includes(key);
    const approved = stage === "approved",
      open = stage === "open";
    const patch = refused ? captures[""] : captures[key];
    const phone = view === "phone";
    const applied = approved && !phone;
    const data = applied ? patch : captures[""];
    const on = applied && fee && enabled;
    const args = { weight: +kg };
    if (on) args[key] = true;
    const [cli, http, mcp] = data.rows[kg + (on ? "+" : "")];
    const ordinary = patch.rows[kg][0];
    const original = captures[""].rows[kg][0];
    const stop = ordinary !== original;
    $("#diff").replaceChildren();
    for (const line of refused
      ? patch.source.trimEnd().split("\n")
      : patch.diff) {
      const el = document.createElement("span");
      el.className = line.startsWith("+")
        ? "added"
        : line.startsWith("-")
          ? "removed"
          : "";
      el.textContent = line + "\n";
      $("#diff").append(el);
    }
    $("#why").hidden = open && !refused && !checked;
    $("#why").textContent = refused
      ? t(
          "Refused. A quote can be repeated. Buying a label needs a separate action, a confirmed price and an authorized payer. No code changed.",
          "Rechazado. Una consulta puede repetirse. Comprar exige una acción separada, precio confirmado y autorización de pago. Sin cambios.",
        )
      : fee
        ? t(
            "The new option defaults to False. The fee is per parcel.",
            "La opción comienza en False. El suplemento se cobra por paquete.",
          )
        : t(
            "Above 15 kg the return type changes to text. Check clients that expect a number.",
            "Por encima de 15 kg se devuelve texto. Revisa los clientes que esperan números.",
          );
    $("#question").textContent =
      t(
        "After this edit, what does the old call return? ",
        "Tras el cambio, ¿qué devuelve la llamada anterior? ",
      ) + `shipping(${kg})`;
    $("#predict").hidden = refused || !open;
    $("#feedback").textContent = checked
      ? (guess.value === (stop ? "stop" : "same")
          ? t("Correct. ", "Correcto. ")
          : t("Look again. ", "Revisa el cambio. ")) +
        `shipping(${kg}) → ${ordinary}`
      : "";
    $(".actions").hidden = refused;
    $("#approve").hidden = $("#decline").hidden = !open;
    $("#undo").hidden = open;
    const price = (value) =>
      isNaN(value) ? value : "$" + Number(value).toFixed(2);
    const option =
      key === "express"
        ? t("Express", "Exprés")
        : t("International", "Internacional");
    $("#decision").textContent = refused
      ? t(
          "No purchase. Original quote retained.",
          "Sin compra. Se mantiene la cotización.",
        )
      : approved
        ? t("Preview approved. ", "Vista aprobada. ") +
          (phone
            ? t("Android is unchanged. ", "Android sigue igual. ") +
              kg * 125 +
              " ¢"
            : t("Ordinary call ", "Llamada normal ") +
              price(ordinary) +
              (on ? " · " + option + " " + price(cli) : ""))
        : stage === "declined"
          ? t(
              "Declined. Original code retained.",
              "Rechazado. Se mantiene el código original.",
            )
          : t(
              "Original quote. Inspect the diff before approving.",
              "Cotización original. Revisa los cambios antes de aprobar.",
            );
    if (!approved)
      $("#decision").textContent +=
        " " + (phone ? kg * 125 + " ¢" : price(original));
    for (const b of views)
      b.setAttribute("aria-pressed", b.dataset.view === view);
    $("#amount").textContent = phone
      ? `${125 * kg} ¢`
      : isNaN(cli)
        ? cli
        : "$" + Number(cli).toFixed(2);
    $("#extra").hidden = !applied || !fee;
    $("#toggle").checked = on;
    $("#extra span").textContent =
      key === "express"
        ? t("Express +$10", "Exprés +$10")
        : t("International +$18", "Internacional +$18");
    const json = JSON.stringify(args);
    $("#schema").hidden = view !== "mcp";
    $("#schema pre").textContent = JSON.stringify(data.schema, null, 2);
    const model = t(
      "Modeled control · recorded CLI result",
      "Control simulado · resultado de CLI grabado",
    );
    const notes = {
      cli: [
        t("Recorded terminal", "Terminal grabada"),
        `hug run app.py shipping ${kg}${on ? " --" + key : ""}\n${cli}`,
      ],
      http: [
        t("Recorded HTTP", "HTTP grabado"),
        `POST /shipping\n${json}\n→ ${http}`,
      ],
      mcp: [
        t("Recorded agent call", "Llamada de agente grabada"),
        `tools/call shipping\n${json}\n→ ${mcp}`,
      ],
      phone: [
        t(
          "Separate Android slider, unchanged. It needs its own surface update.",
          "Control de Android independiente, sin cambios. Requiere actualizar su propia interfaz.",
        ),
        `${kg} × 125 ¢`,
      ],
      desktop: [
        model +
          t(
            ". Requires Flutter. No native window runs here.",
            ". Requiere Flutter. Aquí no se abre una ventana nativa.",
          ),
        "hug ui app.py",
      ],
      web: [model + " · Flutter", "hug web app.py"],
      tui: [model + t(" · keyboard form", " · teclado"), "hug tui app.py"],
    };
    [$("#note").textContent, $("#line").textContent] = notes[view];
    const q = new URLSearchParams({ view, kg, request: key, stage });
    if (guess.value) q.set("guess", guess.value);
    if (checked) q.set("check", "1");
    if (!enabled) q.set("extra", "off");
    $("#language").href = (es ? "/change/" : "/es/change/") + "?" + q;
    $("#back").search = new URLSearchParams({ view, kg });
    if (push) history.pushState(null, "", "?" + q);
    else history.replaceState(null, "", "?" + q);
  }
  function reset() {
    enabled = true;
    stage = "open";
    checked = false;
    guess.value = "";
    draw(true);
  }
  request.onchange = reset;
  $("#reset").onclick = () => {
    request.selectedIndex = 0;
    reset();
    request.focus();
  };
  mass.onchange = () => {
    checked = false;
    guess.value = "";
    draw();
  };
  guess.onchange = () => {
    checked = false;
    draw();
  };
  $("#inspect").onclick = () => {
    if (!guess.value) return guess.focus();
    checked = true;
    draw();
  };
  $("#toggle").onchange = () => {
    enabled = !enabled;
    draw(true);
  };
  for (const b of views)
    b.onclick = () => {
      view = b.dataset.view;
      draw();
    };
  for (const [id, next] of [
    ["approve", "approved"],
    ["decline", "declined"],
    ["undo", "open"],
  ]) {
    $("#" + id).onclick = () => {
      stage = next;
      draw(true);
      $(next === "open" ? "#approve" : "#undo").focus();
      if (
        next === "approved" &&
        !matchMedia("(prefers-reduced-motion: reduce)").matches
      ) {
        const line = [...document.querySelectorAll(".added")].at(-1);
        line.animate(
          [{ background: "#50824b" }, { background: "#b2ec5018" }],
          550,
        );
        const from = line.getBoundingClientRect();
        for (const b of views) {
          if (b.dataset.view === "phone") continue;
          const to = b.getBoundingClientRect();
          const spark = document.createElement("i");
          spark.className = "spark";
          const x = from.right - 12,
            y = from.top + from.height / 2;
          const endX = to.x + to.width / 2,
            endY = to.y + to.height / 2;
          const bend = innerWidth > 1000 ? endX : x;
          spark.style.offsetPath = `path("M ${x} ${y} C ${bend} ${y} ${bend} ${endY} ${endX} ${endY}")`;
          document.body.append(spark);
          const flash = spark.animate(
            [{ offsetDistance: "0%" }, { offsetDistance: "100%" }],
            800,
          );
          flash.onfinish = () => spark.remove();
          b.animate(
            [
              { backgroundPosition: "120% 0" },
              { backgroundPosition: "-20% 0" },
            ],
            { duration: 620, delay: 590 },
          );
        }
      }
    };
  }
  copyButton($("#share"), () => location.href);
  window.addEventListener("popstate", read);
  read();
  $("#work").hidden = false;
});
