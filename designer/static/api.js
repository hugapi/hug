const token = /^#[a-f0-9]{64}$/.test(location.hash)
  ? location.hash.slice(1)
  : sessionStorage.getItem("session");
if (token) sessionStorage.setItem("session", token);
history.replaceState(null, "", "/");
export async function api(op, data = {}, reviver) {
  const response = await fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-GuiBuilder": token },
    body: JSON.stringify({ op, ...data }),
  });
  if (response.status === 403)
    throw Error(
      "Use the private link printed by hug design to open this session.",
    );
  const parsed =
    reviver && response.ok
      ? response.text().then((text) => JSON.parse(text, reviver))
      : response.json();
  const result = await parsed.catch(() => {
    throw Error(
      "Could not complete the request. Check the local server and draft size.",
    );
  });
  if (!response.ok) throw Error(result.error);
  return result;
}
