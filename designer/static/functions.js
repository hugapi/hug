import { el, button } from "./controls.js";
import { showOperation } from "./management.js";
import { signatureForm } from "./signature.js";
import { draftExample, displayNumber } from "./examples.js";

// Keep the live inputs mounted in their own panel so going back from a
// review preserves incomplete values as well as the last valid signature.
export function startFunction({
  api,
  example,
  dialog,
  buttons,
  close,
  body,
  showDiff,
  failure,
  save,
}) {
  const inputs = el("div", "function-workspace");
  const preview = el("section", "signature-preview");
  const status = el("p", "note");
  status.setAttribute("role", "status");
  const output = el("pre");
  output.tabIndex = 0;
  const sketch = el("iframe", "function-example");
  sketch.title = "Proposed function preview";
  sketch.setAttribute("sandbox", "");
  const note =
    "The preview uses sample values. Check the Python above for defaults.";
  const sample = el("p", "note", note);
  sample.setAttribute("role", "status");
  const use = button("Use loaded example", toggleExample, "secondary");
  use.hidden = true;
  preview.append(el("h3", "", "Python"), output, status, sample, use, sketch);
  const read = signatureForm(inputs, update);
  inputs.append(preview);
  const review = button("Review function", requestReview, "primary", "diff");
  let sequence = 0,
    timer,
    original,
    applied = false;
  function show() {
    dialog("New function", inputs);
    buttons.append(button("Cancel", close, "secondary"), review);
    inputs.querySelector("input").focus();
    update();
  }
  function active(current) {
    return current === sequence && inputs.closest("dialog")?.open;
  }
  function resetSample() {
    applied = false;
    use.textContent = "Use loaded example";
    use.removeAttribute("aria-disabled");
    sample.className = "note";
    sample.textContent = use.hidden
      ? note
      : "From " +
        example.name +
        " · " +
        example.entry.source +
        " · " +
        example.entry.name +
        ". Replace preview inputs only. Python defaults stay unchanged.";
  }
  async function toggleExample() {
    if (use.hidden || use.getAttribute("aria-disabled") === "true") return;
    if (applied) {
      sketch.srcdoc = original;
      resetSample();
      return;
    }
    const current = sequence;
    use.setAttribute("aria-disabled", "true");
    sample.className = "note";
    sample.textContent = "Checking the example against these inputs…";
    try {
      const { signature, page } = read();
      if (page) return;
      const data = await api(
        "stubexample",
        {
          target: example.target,
          revision: example.revision,
          id: example.entry.id,
          signature,
        },
        displayNumber,
      );
      if (!active(current)) return;
      sketch.srcdoc = draftExample(original, example.entry, data);
      applied = true;
      use.textContent = "Clear draft example";
      sample.textContent =
        "Showing “" +
        example.entry.name +
        "” from " +
        example.name +
        ". The expectation belongs to the original function. No code ran.";
    } catch (e) {
      if (!active(current)) return;
      sample.className = "warning";
      sample.textContent = e.message;
    } finally {
      if (active(current)) use.removeAttribute("aria-disabled");
    }
  }
  function update() {
    const current = ++sequence;
    use.hidden = true;
    resetSample();
    sketch.removeAttribute("srcdoc");
    clearTimeout(timer);
    review.disabled = true;
    status.className = "note";
    status.textContent = "Checking the signature…";
    sketch.hidden = output.hidden = true;
    timer = setTimeout(async () => {
      if (!active(current)) return;
      try {
        const result = await api("stub", {
          ...read(),
          mode: "preview",
        });
        if (!active(current)) return;
        review.textContent = result.page
          ? "Review function and page"
          : "Review function";
        sketch.title = result.page
          ? "Proposed page preview"
          : "Proposed function preview";
        output.textContent = result.source;
        original = result.html;
        sketch.srcdoc = original;
        use.hidden = !example || Boolean(result.page);
        resetSample();
        sketch.hidden = output.hidden = false;
        status.textContent =
          "Replace the placeholder on line " +
          result.body_line +
          " in your editor to implement the function.";
        review.disabled = false;
      } catch (e) {
        if (!active(current)) return;
        status.className = "warning";
        status.textContent = e.message;
      }
    }, 120);
  }
  async function requestReview() {
    const current = ++sequence;
    const plan = read();
    const { signature, page } = plan;
    if (applied) sketch.srcdoc = original;
    use.hidden = true;
    resetSample();
    review.disabled = true;
    try {
      const result = await api("stub", { ...plan, mode: "review" });
      if (!active(current)) return;
      let ack;
      if (page) {
        dialog("Review function and page");
        ack = showOperation(body, result, showDiff, buttons);
      } else {
        ack = el("input");
        ack.type = "checkbox";
        const label = el("label", "ack");
        label.append(
          ack,
          "I reviewed this new module. The placeholder raises NotImplementedError until I replace it.",
        );
        dialog(
          "Review new function",
          el("h3", "", signature.path),
          showDiff(result.diff),
          el(
            "p",
            "note",
            "Saving creates a Python function with no route. Check its inputs and default values before sharing the file.",
          ),
          label,
        );
      }
      const back = button("Back to inputs", show, "secondary");
      const confirm = button(
        page ? "Save function and page" : "Save function",
        async () => {
          if (!ack.checked || confirm.disabled) return;
          ack.disabled = confirm.disabled = back.disabled = true;
          try {
            await save(plan, result.digest);
          } catch (e) {
            failure(e.message + " Check the file before retrying.");
            back.disabled = false;
          }
        },
        "primary",
      );
      confirm.disabled = true;
      ack.onchange = () => {
        confirm.disabled = !ack.checked;
      };
      buttons.append(back, confirm);
      ack.focus();
    } catch (e) {
      if (!active(current)) return;
      use.hidden = !example || Boolean(page);
      resetSample();
      status.className = "warning";
      status.textContent = e.message;
      review.disabled = false;
    }
  }
  show();
  const modal = inputs.closest("dialog");
  function dismiss() {
    // The shared dialog can reopen before its previous close event arrives.
    if (modal.open && inputs.isConnected) return;
    modal.removeEventListener("close", dismiss);
    clearTimeout(timer);
    ++sequence;
    sketch.removeAttribute("srcdoc");
    use.hidden = true;
    resetSample();
  }
  modal.addEventListener("close", dismiss);
}
