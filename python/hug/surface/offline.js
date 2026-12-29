const prefix = self.registration.scope + "surface/";
const cache = prefix + "REVISION";
const urls = ASSETS.map((path) => new URL(path, self.registration.scope).href);
self.oninstall = (e) =>
  e.waitUntil(caches.open(cache).then((c) => c.addAll(urls)));
self.onactivate = (e) =>
  e.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (key.startsWith(prefix) && key !== cache) await caches.delete(key);
      await clients.claim();
    })(),
  );
self.onfetch = (e) => {
  const url =
    e.request.url === self.registration.scope
      ? urls.find((x) => x.endsWith("/index.html"))
      : e.request.url;
  if (e.request.method === "GET" && urls.includes(url))
    e.respondWith(caches.open(cache).then((c) => c.match(url)));
};
