const form = document.querySelector("form"),
  result = document.querySelector("output");
form.onsubmit = async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(form));
  values.cents = Number(values.cents);
  try {
    const response = await fetch("/api/record", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    const item = await response.json();
    result.textContent = response.ok
      ? item.label + " · " + (item.cents / 100).toFixed(2)
      : [400, 422].includes(response.status)
        ? "Entry rejected"
        : "Outcome unknown. Verify before retrying.";
  } catch {
    result.textContent = "No response";
  }
};
