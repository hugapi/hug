// Both scripts are local files. No fetch, storage or server is required.
(() => {
  const menu = document.querySelector(".contents");
  if (matchMedia("(max-width: 48rem)").matches) menu.open = false;
  // Native keyboard scrolling works without scripts. Where we can measure
  // the layout, skip snippets that already fit when tabbing through a page.
  if ("ResizeObserver" in window) {
    const observer = new ResizeObserver(entries => {
      for (const { target } of entries) {
        target.tabIndex = target.scrollWidth > target.clientWidth ? 0 : -1;
      }
    });
    for (const snippet of document.querySelectorAll("main pre")) observer.observe(snippet);
  }
  const search = document.getElementById("hug-search");
  const input = document.getElementById("hug-query");
  const panel = search.querySelector(".matches");
  const status = panel.querySelector('[role="status"]');
  const results = document.getElementById("hug-matches");
  if (!Array.isArray(window.hugIndex)) return;
  const pages = window.hugIndex.map(page => ({
    ...page,
    name: page.title.toLowerCase(),
    words: (page.title + " " + page.text).toLowerCase(),
  }));

  function update() {
    const query = input.value.trim().toLowerCase();
    results.replaceChildren();
    panel.hidden = !query;
    if (!query) return;

    const terms = query.split(/\s+/);
    const matches = pages.filter(page => terms.every(term => page.words.includes(term)));
    // Enter opens the first result. Put named pages before passing mentions,
    // preserving the generated navigation order for equally relevant pages.
    const rank = page => {
      if (page.name === query) return 0;
      if (page.name.startsWith(query)) return 1;
      if (terms.every(term => page.name.includes(term))) return 2;
      return 3;
    };
    matches.sort((a, b) => rank(a) - rank(b));
    status.textContent = matches.length
      ? matches.length + (matches.length === 1 ? " result" : " results")
      : "No matches. Try a function or a shorter phrase.";
    for (const page of matches) {
      // Page data is untrusted text. Only link to generated relative files.
      if (/^[/.\\]|[:\\\x00-\x1f]/.test(page.url)) continue;
      const link = document.createElement("a");
      link.href = search.dataset.prefix + page.url;
      link.textContent = page.title;
      if (page.group) {
        const group = document.createElement("span");
        group.textContent = page.group;
        link.prepend(group);
      }
      const excerpt = document.createElement("small");
      const start = Math.max(0, page.excerpt.toLowerCase().indexOf(terms[0]) - 32);
      const end = start + 110;
      excerpt.textContent = (start ? "…" : "") + page.excerpt.slice(start, end)
        + (end < page.excerpt.length ? "…" : "");
      link.append(excerpt);
      const row = document.createElement("li");
      row.append(link);
      results.append(row);
    }
  }

  input.addEventListener("input", update);
  input.addEventListener("focus", update);
  search.addEventListener("focusout", event => {
    if (!search.contains(event.relatedTarget)) panel.hidden = true;
  });
  search.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      input.focus();
      panel.hidden = true;
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (panel.hidden) update();
      const links = Array.from(results.querySelectorAll("a"));
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = links.indexOf(event.target) + step;
      (links[next] || input).focus();
    } else if (event.key === "Enter" && event.target === input) {
      if (panel.hidden) update();
      results.querySelector("a")?.click();
    }
  });
  document.addEventListener("keydown", event => {
    if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey
        && event.target !== input && !event.target.isContentEditable) {
      event.preventDefault();
      input.focus();
      input.select();
    }
  });
  search.hidden = false;
})();
