// A native fragment can leave WebKit's caret inactive. Keep the link
// for modified clicks, script-free navigation and failed focus attempts.
document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  const link = event.target.closest('form .errors a[href^="#"]');
  if (!link) return;
  const field = document.getElementById(link.getAttribute("href").slice(1));
  if (field && field.form === link.closest("form")) {
    field.focus();
    if (document.activeElement === field) event.preventDefault();
  }
});
