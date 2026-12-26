// Progressive enhancement. Native forms and links are the complete fallback.
(() => {
  const tables = () => document.querySelectorAll("[data-hug-table]");
  const match = (doc, kind, key) =>
    Array.from(doc.querySelectorAll("[data-hug-" + kind + "]"))
      .find(node => node.getAttribute("data-hug-" + kind) === key);
  const html = async response =>
    new DOMParser().parseFromString(await response.text(), "text/html");
  const report = (node, message) => {
    node.querySelector(".feedback").textContent = message;
  };
  const announce = message => {
    document.querySelector(".announce").textContent = message;
  };

  const filters = table => Array.from(table.querySelectorAll(".filters select"));
  // A response can predate a sibling change. Merge only this placement's
  // cursor and exact filter names, never a prefix shared by another table.
  function tableUrl(table, target) {
    const url = new URL(location.href);
    const params = new URL(target, location.href).searchParams;
    const names = ["cursor." + table.dataset.hugTable, ...filters(table).map(field => field.name)];
    for (const name of names) {
      if (params.has(name)) url.searchParams.set(name, params.get(name));
      else url.searchParams.delete(name);
    }
    return url;
  }
  function syncLinks() {
    for (const form of document.querySelectorAll("form[data-hug-form]")) {
      form.setAttribute("action", location.pathname + location.search);
    }
    for (const table of tables()) {
      for (const link of table.querySelectorAll("a[data-page]")) {
        link.href = tableUrl(table, link.href);
      }
    }
  }

  // Pending reads belong to this exact DOM node. A newer request or a
  // replacement invalidates its predecessor, even for the same table key.
  const reads = new WeakMap();
  const timers = new WeakMap();
  function retire(table) {
    const focused = table.contains(document.activeElement);
    clearTimeout(timers.get(table));
    reads.get(table)?.request.abort();
    reads.delete(table);
    table.removeAttribute("aria-busy");
    table.removeAttribute("data-hug-table");
    const message = document.createElement("p");
    message.textContent = "This table is no longer available.";
    table.replaceChildren(message);
    // A refresh can remove the active link. Keep the keyboard position
    // there, or announce the loss without interrupting a different task.
    if (focused) {
      message.tabIndex = -1;
      message.focus();
    }
    return focused;
  }
  function retireTables(affected, notify = false) {
    let moved = false;
    for (const table of affected) {
      if (retire(table)) moved = true;
    }
    if (notify && !moved) {
      announce(affected.length === 1
        ? "Cannot display " + affected[0].getAttribute("aria-label") + "."
        : "Tables are no longer available.");
    }
  }
  function schedule(table, failures = 0) {
    clearTimeout(timers.get(table));
    const seconds = Number(table.dataset.seconds);
    const link = table.querySelector('[data-page="refresh"]');
    if (!seconds || !link || !table.isConnected) return;
    // A browser timer accepts at most a signed 32-bit number of milliseconds.
    // Keep the remaining interval, including backoff, on the same table.
    function wait(remaining) {
      const delay = Math.min(remaining, 2147483647);
      timers.set(table, setTimeout(() => {
        if (!table.isConnected) return;
        if (remaining > delay) wait(remaining - delay);
        else if (document.hidden) schedule(table, failures);
        else read(table, link.href, { poll: true, failures });
      }, delay));
    }
    wait(seconds * 1000 * 2 ** Math.min(5, failures));
  }
  // Preserve native headers and the unscripted scrolling table. At phone
  // widths the stylesheet stacks wide rows with a label next to each value.
  function labelRows(section) {
    const headers = section.querySelectorAll("th");
    if (headers.length < 3) return;
    for (const row of section.querySelectorAll("tbody tr")) {
      for (const cell of row.cells) {
        cell.dataset.label = headers[cell.cellIndex].textContent;
      }
    }
  }
  function install(table, next, failures) {
    clearTimeout(timers.get(table));
    const focused = table.contains(document.activeElement) && document.activeElement;
    const scroll = table.querySelector(".scroll")?.scrollLeft;
    // Paging, polling and linked writes read the applied URL. Keep a
    // selection the user has not applied yet, including edits during a read.
    const previous = filters(table);
    const controls = filters(next);
    for (const field of controls) {
      const old = previous.find(item => item.name === field.name);
      if (old && Array.from(field.options).some(option => option.value === old.value)) {
        field.value = old.value;
      }
    }
    labelRows(next);
    table.replaceWith(next);
    syncLinks();
    if (scroll && next.querySelector(".scroll")) next.querySelector(".scroll").scrollLeft = scroll;
    if (focused) {
      let control = next.querySelector(".scroll");
      if (focused.dataset.page) {
        control = next.querySelector('[data-page="' + focused.dataset.page + '"]');
      } else if (focused.matches(".filters select")) {
        control = controls.find(field => field.name === focused.name);
      } else if (focused.matches(".filters button")) {
        control = next.querySelector(".filters button");
      }
      (control || next.querySelector("a"))?.focus({ preventScroll: true });
    }
    schedule(next, next.querySelector("[data-failed]") ? failures + 1 : 0);
  }
  async function read(table, target, { poll = false, failures = 0, apply = false } = {}) {
    clearTimeout(timers.get(table));
    const key = table.dataset.hugTable;
    const request = new AbortController();
    reads.get(table)?.request.abort();
    reads.set(table, { request, target, apply });
    const current = () => table.isConnected && reads.get(table)?.request === request;
    if (!poll) {
      report(table, "Refreshing…");
      table.setAttribute("aria-busy", "true");
    }
    try {
      const headers = { "X-Hug-Table": key };
      const scope = document.querySelector('form[data-hug-form] input[name="_hug_csrf"]');
      if (scope) headers["X-Hug-Scope"] = scope.value;
      const response = await fetch(target, {
        headers, signal: request.signal, mode: "same-origin",
      });
      if (!current()) return;
      if ([401, 403, 404, 409].includes(response.status)) {
        // A missing placement is local. A denial can revoke the page
        // itself, including any sibling read already in flight.
        retireTables(response.status === 404 ? [table] : tables(), true);
        return;
      }
      const next = match(await html(response), "table", key);
      if (!current()) return;
      if (!next) throw new Error();
      if (!poll) {
        history.replaceState(null, "", tableUrl(table, target));
        const success = apply ? "Filters applied." : "Table refreshed.";
        announce(next.querySelector("[data-failed]") ? "Refresh failed." : success);
      }
      install(table, next, failures);
    } catch {
      if (!current()) return;
      table.removeAttribute("aria-busy");
      report(table, apply ? "Could not apply filters. Use Apply to try again."
        : "Could not refresh. Use Refresh to try again.");
      schedule(table, failures + 1);
    } finally {
      if (reads.get(table)?.request === request) reads.delete(table);
    }
  }
  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    const link = event.target.closest("a[data-page]");
    if (!link) return;
    event.preventDefault();
    read(link.closest("[data-hug-table]"), link.href);
  });
  for (const table of tables()) {
    labelRows(table);
    schedule(table);
  }

  function afterSave(doc, key, submittedTables) {
    for (const table of tables()) {
      if (table.dataset.invalidateOn === key) {
        clearTimeout(timers.get(table));
        reads.get(table)?.request.abort();
        reads.delete(table);
        table.removeAttribute("aria-busy");
        report(table, "New data available. Refresh to update.");
      } else if (table.dataset.refreshOn?.split(" ").includes(key)) {
        const name = table.dataset.hugTable;
        // A refresh or poll may have replaced the original table, even
        // at the same URL. Re-read instead of rolling back newer rows.
        const next = submittedTables.has(table) ? match(doc, "table", name) : null;
        const url = next?.querySelector('[data-page="refresh"]')?.getAttribute("href");
        const pending = reads.get(table);
        if (pending?.apply) {
          // The linked response predates Apply. Re-read the requested
          // selection after the write, without replaying that write.
          read(table, tableUrl(table, pending.target), { apply: true });
        } else if (url && tableUrl(table, url).href === tableUrl(table, location.href).href) {
          install(table, next, 0);
        } else {
          read(table, table.querySelector('[data-page="refresh"]').href);
        }
      }
    }
  }

  document.addEventListener("submit", async event => {
    const form = event.target;
    // Page query names in hidden GET inputs can shadow form methods.
    // Resolve the table without calling properties on the form.
    const table = Element.prototype.closest.call(form, "[data-hug-table]");
    if (table) {
      event.preventDefault();
      const url = new URL(location.href);
      url.searchParams.delete("cursor." + table.dataset.hugTable);
      for (const field of filters(table)) url.searchParams.set(field.name, field.value);
      read(table, url, { apply: true });
      return;
    }
    if (!form.matches("[data-hug-form]")) return;
    const edit = event.submitter?.name === "_hug_edit";
    // A browser without submitter support must preserve the pressed button.
    if (!("submitter" in event) && form.querySelector("[name=_hug_edit]")) return;
    event.preventDefault();
    if (form.hasAttribute("aria-busy")) return;
    const key = form.dataset.hugForm;
    // A late result must not remove tables replaced by a newer refresh.
    const submittedTables = new Set(tables());
    // Match native form submission. URLSearchParams alone leaves textarea
    // line endings as LF, changing the strings received by Python.
    const fields = new FormData(form);
    if (edit) fields.append("_hug_edit", event.submitter.value);
    const body = new URLSearchParams();
    for (const [name, value] of fields) {
      body.append(name, value.replace(/\r\n|[\r\n]/g, "\r\n"));
    }
    const controls = form.querySelectorAll("input:enabled, textarea:enabled, select:enabled, button:enabled");
    form.querySelector("[data-success]")?.remove();
    announce("");
    form.setAttribute("aria-busy", "true");
    for (const control of controls) control.disabled = true;
    report(form, edit ? "Updating items…" : "Submitting…");
    // Disabling the submitter can send focus to the document. A person
    // may also have started another task while this request was pending.
    const mayFocus = () => document.activeElement === document.body || form.contains(document.activeElement);
    function failure(message) {
      report(form, message);
      if (mayFocus()) {
        const feedback = form.querySelector(".feedback");
        feedback.tabIndex = -1;
        feedback.focus();
      }
    }
    function unavailable() {
      // A denial or a missing redirect receipt can mean an account
      // switch after commit, including for readers unrelated to this form.
      retireTables(Array.from(tables()).filter(table => submittedTables.has(table)));
      failure(edit ? "Form unavailable. Reload the page to start again."
        : "Form unavailable. Check the outcome before submitting again.");
    }
    try {
      // The browser follows the server's 303. Never retry this write.
      const response = await fetch(form.getAttribute("action"), {
        method: "POST", body, mode: "same-origin", headers: { "X-Hug-Form": key },
      });
      if (response.status === 413 && !response.redirected) {
        failure("Form too large. Try again with less text, a smaller image, or a smaller file.");
        return;
      }
      if ([401, 403, 409].includes(response.status) || (response.redirected && response.status === 404)) {
        unavailable();
        return;
      }
      const doc = await html(response);
      const next = match(doc, "form", key);
      if (response.redirected && !next) return unavailable();
      if (!next) throw new Error();
      const success = response.ok && next.querySelector("[data-success]");
      if (!success && !(edit && response.ok) && !next.querySelector(".errors")) throw new Error();
      const focus = next.querySelector("[autofocus]");
      focus?.removeAttribute("autofocus");
      const move = mayFocus();
      // A native navigation needs the server's status. For a partial
      // update use only the page's persistent, polite live region.
      if (success) {
        success.removeAttribute("role");
        // All readers retired while this receipt was in flight. Confirm
        // the write without showing a previous account's result.
        if (submittedTables.size && !tables().length) success.textContent = "Saved.";
      }
      form.replaceWith(next);
      if (success) {
        afterSave(doc, key, submittedTables);
        // Keep arbitrary output (including long tables) out of the status.
        announce(success.querySelector("pre")
          ? "Result ready for " + next.getAttribute("aria-label") + "."
          : success.textContent);
      } else if (!move && next.querySelector(".errors")) {
        announce("Check your submission in " + next.getAttribute("aria-label") + ".");
      }
      syncLinks();
      if (move) focus?.focus();
    } catch {
      failure(edit ? "Could not update items. Try again." : "Could not confirm submission. Refresh the list before trying again.");
    } finally {
      for (const control of controls) control.disabled = false;
      form.removeAttribute("aria-busy");
    }
  });

  // Pure local hints only. The server validates every submission.
  function validEmail(field) {
    // The email control checks the character set and domain labels. Match
    // hug-core's additional limits and dot rules without sending a draft.
    const { value } = field;
    if (!value || value.length > 254 || field.validity.typeMismatch) return false;
    const [user, host = ""] = value.split("@");
    return user.length <= 64 && !user.startsWith(".") && !user.endsWith(".")
      && !user.includes("..") && host.includes(".");
  }
  function check(field) {
    const value = field.value;
    const invalid = field.dataset.check === "email"
      ? !validEmail(field)
      : !value.trim();
    // Own only this control's error reference. Keep instructions and units.
    const errorId = field.id + "-error";
    const other = (field.getAttribute("aria-describedby") || "").split(/\s+/)
      .filter(id => id && id !== errorId);
    const descriptions = invalid ? [errorId, ...other] : other;
    if (descriptions.length) field.setAttribute("aria-describedby", descriptions.join(" "));
    else field.removeAttribute("aria-describedby");
    let issue = document.getElementById(errorId);
    if (!invalid) {
      issue?.remove();
      field.removeAttribute("data-code");
      field.removeAttribute("aria-invalid");
      return;
    }
    if (!issue) {
      issue = document.createElement("p");
      issue.className = "issue";
      issue.id = errorId;
      field.insertAdjacentElement("afterend", issue);
    }
    issue.textContent = field.dataset.check === "email"
      ? "Enter an email address such as name@example.org."
      : "Enter more than whitespace.";
    field.setAttribute("aria-invalid", "true");
  }
  document.addEventListener("input", event => {
    if (event.target.matches("[data-check]")) check(event.target);
  });
})();
