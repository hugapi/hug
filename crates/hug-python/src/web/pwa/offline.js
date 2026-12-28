// Only handle a clean launch. Never intercept forms, API calls or private links.
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.mode !== "navigate" || request.method !== "GET" ||
      request.url !== self.location.origin + "/") return;
  event.respondWith(fetch(request).catch(() => new Response(
    '<!doctype html><html lang="en"><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Connection needed</title><main><h1>Connection needed</h1>' +
    '<p>Reconnect to open this app. Nothing was saved or queued here.</p>' +
    '<a href="/">Try again</a></main></html>',
    {status: 503, headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'none'",
      "Cache-Control": "no-store"
    }}
  )));
});
