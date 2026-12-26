const token = /^#[a-f0-9]{64}$/.test(location.hash)
  ? location.hash.slice(1)
  : sessionStorage.getItem("session");
if (token) sessionStorage.setItem("session", token);
history.replaceState(null, "", "/");
export async function api(op, data = {}) {
  const response = await fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-GuiBuilder": token },
    body: JSON.stringify({ op, ...data }),
  });
  if (response.status === 403)
    throw Error(
      "Use the private link printed by hug design to open this session.",
    );
  const result = await response.json().catch(() => {
    throw Error(
      "Could not complete the request. Check the local server and draft size.",
    );
  });
  if (!response.ok) throw Error(result.error);
  return result;
}
