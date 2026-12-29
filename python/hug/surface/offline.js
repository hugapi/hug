const prefix = self.registration.scope + "surface/";
const cache = prefix + "REVISION";
const requests = Object.entries(ASSETS).map(
  ([path, integrity]) =>
    new Request(new URL(path, self.registration.scope), {
      cache: "reload",
      integrity,
      redirect: "error",
    }),
);
const urls = requests.map((request) => request.url);
self.oninstall = (e) =>
  e.waitUntil(
    (async () => {
      const next = await caches.open(cache);
      try {
        // addAll commits the public assets as one batch. Each response
        // must match this build, even while a publisher replaces files.
        await next.addAll(requests);
      } catch (error) {
        await caches.delete(cache);
        throw error;
      }
    })(),
  );
self.onactivate = (e) =>
  e.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (
          key.startsWith(prefix) &&
          key !== cache &&
          /^[0-9a-f]{64}$/.test(key.slice(prefix.length))
        )
          await caches.delete(key);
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
