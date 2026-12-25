// Site options are local to this dialog until the exact module change is saved.
// The only HTML shown here comes from Hug's inert renderer.
import { el, button } from "./controls.js";

const defaults = { navigation: [], accent: null, font: null, spacing: null };
const fonts = [
  ["", "Default"],
  ["system", "System"],
  ["serif-headings", "Serif headings"],
  ["serif", "Serif"],
  ["mono", "Monospace"],
];
const rhythm = [
  ["", "Default"],
  ["compact", "Compact"],
  ["comfortable", "Comfortable"],
  ["spacious", "Spacious"],
];

export function appearance({
  model,
  dialog,
  buttons,
  back,
  preview,
  reviewOperation,
}) {
  const routes = model.site_routes;
  const draft = structuredClone({ ...defaults, ...model.site });
  const panel = el("div", "manage site-controls");
  const sample = el("div", "site-sample");
  const frame = el("iframe", "example");
  frame.setAttribute("sandbox", "");
  frame.title = "Site preview";
  frame.srcdoc = model.html;
  const feedback = el("p", "note");
  feedback.setAttribute("role", "status");
  const review = button(
    "Review site changes",
    () => reviewOperation(operation(), undefined, restore),
    "primary",
    "diff",
  );
  review.disabled = true;
  sample.append(el("h3", "", "Preview · " + model.name), frame, feedback);
  function restore() {
    dialog("Site appearance", panel, sample);
    buttons.append(button("Back", back, "secondary"), review);
    review.focus();
  }
  restore();
  function operation() {
    const active =
      draft.navigation.length || draft.accent || draft.font || draft.spacing;
    return { kind: "site", site: active ? structuredClone(draft) : null };
  }
  function unchanged() {
    const original = { ...defaults, ...model.site };
    return (
      ["accent", "font", "spacing"].every((k) => draft[k] === original[k]) &&
      JSON.stringify(draft.navigation) === JSON.stringify(original.navigation)
    );
  }
  let generation = 0,
    timer;
  function update() {
    const turn = ++generation;
    clearTimeout(timer);
    review.disabled = true;
    feedback.className = "note";
    if (unchanged()) {
      frame.srcdoc = model.html;
      frame.hidden = false;
      feedback.textContent = model.site_repair
        ? "Missing links are listed below. Repair or remove them to preview the menu."
        : "Showing saved settings. The preview uses no live data.";
      return;
    }
    feedback.textContent = "Checking this site…";
    frame.hidden = true;
    timer = setTimeout(async () => {
      if (!panel.isConnected) return;
      try {
        const result = await preview(operation());
        if (turn !== generation || !panel.isConnected) return;
        if (!result.html) throw Error("Choose a composed page with a preview.");
        frame.srcdoc = result.html;
        frame.hidden = false;
        feedback.textContent = "Preview only. Links and forms are inactive.";
        review.disabled = false;
      } catch (error) {
        if (turn !== generation || !panel.isConnected) return;
        feedback.className = "warning";
        feedback.textContent = error.message;
      }
    }, 160);
  }
  function field(label, input, key) {
    const caption = el("label", "prop-heading", label);
    caption.htmlFor = input.id = "site-" + key;
    panel.append(caption, input);
  }
  function choice(label, key, values) {
    const input = el("select");
    for (const [value, name] of values) input.add(new Option(name, value));
    input.onchange = () => {
      draft[key] = input.value || null;
      update();
    };
    field(label, input, key);
    return input;
  }
  const actions = el("div", "site-presets");
  actions.append(
    button(
      "Classic blue",
      () => style("#245c90", "serif-headings", "comfortable"),
      "secondary classic",
    ),
    button(
      "Default style",
      () => style(null, null, null),
      "secondary",
      "reset",
    ),
  );
  panel.append(
    el(
      "p",
      "note",
      "Applies to composed pages in " +
        model.settings +
        ". Style changes keep your links.",
    ),
    actions,
  );
  const accent = el("input");
  accent.autocomplete = "off";
  accent.placeholder = "Default blue";
  const picker = el("input");
  picker.type = "color";
  picker.setAttribute("aria-label", "Pick a color");
  picker.oninput = () => {
    accent.value = picker.value;
    accent.oninput();
  };
  accent.spellcheck = false;
  accent.oninput = () => {
    draft.accent = accent.value.trim() || null;
    if (/^#[0-9a-f]{6}$/i.test(draft.accent)) picker.value = draft.accent;
    else if (!draft.accent) picker.value = "#225e98";
    update();
  };
  field("Accent color (#RRGGBB)", accent, "accent");
  const colors = el("div", "site-color");
  colors.append(picker, accent);
  panel.append(colors);
  const font = choice("Typography", "font", fonts);
  const spacing = choice("Spacing", "spacing", rhythm);
  function style(a, f, s) {
    draft.accent = a;
    draft.font = f;
    draft.spacing = s;
    accent.value = a || "";
    picker.value = a || "#225e98";
    font.value = f || "";
    spacing.value = s || "";
    update();
  }

  const links = el("div", "site-links");
  const destinations = el("select");
  const add = button(
    "Add link",
    () => {
      const route = routes.find((r) => r.route === destinations.value);
      if (!route) return;
      draft.navigation.push([route.name.replaceAll("_", " "), route.route]);
      list(draft.navigation.length - 1);
      update();
    },
    "secondary",
    "plus",
  );
  panel.append(
    el("h3", "", "Navigation"),
    ...(model.site_repair
      ? [
          el(
            "p",
            "warning",
            "One or more destinations are missing. Choose a replacement for each or remove its link. The label and order stay the same when you replace a destination.",
          ),
        ]
      : []),
    el(
      "p",
      "note",
      "Only links you add appear. Everyone who sees this navigation can read the labels and routes, including links to guarded pages.",
    ),
    links,
  );
  field("Page to link", destinations, "destination");
  panel.append(add);

  function list(focus) {
    links.replaceChildren();
    const nav = draft.navigation;
    if (!nav.length) links.append(el("p", "note", "No navigation links"));
    nav.forEach(([label, path], i) => {
      const entry = el("div", "site-link");
      const title = el("input");
      title.value = label;
      title.autocomplete = "off";
      title.setAttribute("aria-label", "Label for " + path);
      title.oninput = () => {
        nav[i][0] = title.value;
        update();
      };
      const route = routes.find((r) => r.route === path);
      const details = el(
        "code",
        "",
        path + (!route ? " · Unavailable" : route.guarded ? " · Guarded" : ""),
      );
      const controls = el("div", "site-link-tools");
      function move(to) {
        nav.splice(to, 0, ...nav.splice(i, 1));
        list(to);
        update();
      }
      const up = button("Up", () => move(i - 1), "secondary", "up");
      const down = button("Down", () => move(i + 1), "secondary", "lower");
      const remove = button(
        "Remove",
        () => {
          nav.splice(i, 1);
          list(Math.min(i, nav.length - 1));
          update();
        },
        "secondary",
        "close",
      );
      up.disabled = i === 0;
      down.disabled = i === nav.length - 1;
      up.setAttribute("aria-label", "Move " + path + " up");
      down.setAttribute("aria-label", "Move " + path + " down");
      remove.setAttribute("aria-label", "Remove link to " + path);
      controls.append(up, down, remove);
      entry.append(details, title, controls);
      if (model.site_repair?.includes(path)) {
        const replace = el("select");
        replace.setAttribute("aria-label", "Replacement for " + path);
        replace.add(new Option("Choose a replacement", ""));
        for (const item of routes)
          if (!nav.some(([, p]) => p === item.route))
            replace.add(
              new Option(
                item.name +
                  " · " +
                  item.route +
                  (item.guarded ? " · Guarded" : ""),
                item.route,
              ),
            );
        replace.onchange = () => {
          if (!replace.value) return;
          nav[i][1] = replace.value;
          list(i);
          update();
        };
        entry.append(replace);
      }
      links.append(entry);
    });
    destinations.replaceChildren();
    for (const item of routes)
      if (!nav.some(([, path]) => path === item.route))
        destinations.add(
          new Option(
            item.name + " · " + item.route + (item.guarded ? " · Guarded" : ""),
            item.route,
          ),
        );
    add.disabled = destinations.disabled = !destinations.options.length;
    if (focus === -1) destinations.focus();
    else if (focus !== undefined)
      links.children[focus].querySelector("input").select();
  }
  list();
  style(draft.accent, draft.font, draft.spacing);
  actions.firstChild.focus();
}
