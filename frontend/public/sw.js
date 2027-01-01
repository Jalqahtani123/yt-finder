/* Opens the app shell when the server is out of reach. Creator data under /api is never stored. */
const CACHE = "scoutos-shell-v1";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(["/", "/theme.js", "/icons/icon.svg"])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

const store = async (key, response) => {
  if (response.ok) await (await caches.open(CACHE)).put(key, response.clone());
  return response;
};

/** Built files have a content hash in their name, so files the current page does not load are old. */
async function prune(html) {
  const cache = await caches.open(CACHE);
  if (html === (await (await cache.match("/"))?.text())) return;
  for (const request of await cache.keys()) if (new URL(request.url).pathname.startsWith("/assets/")) await cache.delete(request);
}

async function page(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      await prune(await response.clone().text());
      await store("/", response);
    }
    return response;
  } catch (error) {
    return (await caches.match("/")) ?? Promise.reject(error);
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  if (["/docs", "/redoc", "/openapi.json"].includes(url.pathname)) return;
  if (request.mode === "navigate") event.respondWith(page(request));
  else if (url.pathname === "/theme.js") event.respondWith(fetch(request).then((response) => store("/theme.js", response)).catch(() => caches.match("/theme.js")));
  else if (url.pathname.startsWith("/assets/")) event.respondWith(caches.match(request).then((hit) => hit ?? fetch(request).then((response) => store(request, response))));
});
