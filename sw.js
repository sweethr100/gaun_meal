/* 가운고 1-3 급식·시간표 서비스 워커
   - 앱 껍데기(shell)는 설치 시 미리 캐시해 오프라인에서도 열린다.
   - data/school_data.json 은 네트워크 우선(실패하면 캐시) → 항상 최신에 가깝게.
   - 급식 사진은 캐시 우선(날짜별 고정 파일) + 백그라운드 갱신.
*/
const VERSION = "v2";
const SHELL_CACHE = `gaun-shell-${VERSION}`;
const DATA_CACHE = `gaun-data-${VERSION}`;
const PHOTO_CACHE = `gaun-photo-${VERSION}`;

const SHELL = [
  "./",
  "index.html",
  "manifest.json",
  "icons/icon-192.png",
  "icons/icon-512.png",
  "icons/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL))
      .catch(() => {})
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  const keep = [SHELL_CACHE, DATA_CACHE, PHOTO_CACHE];
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !keep.includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function isData(url) {
  return url.pathname.endsWith("/data/school_data.json") || url.pathname === "/data/school_data.json";
}
function isPhoto(url) {
  return url.pathname.includes("/data/photos/");
}

async function networkFirst(request, cacheName, timeoutMs) {
  const cache = await caches.open(cacheName);
  const url = new URL(request.url);
  // 쿼리스트링(?t=...)이 매번 달라도 캐시가 무한히 쌓이지 않게 정규화한 키를 쓴다.
  const key = isData(url) ? new Request(url.origin + url.pathname) : request;
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const response = await fetch(request, { signal: controller.signal, cache: "no-store" });
    clearTimeout(timer);
    if (response && response.ok) cache.put(key, response.clone());
    return response;
  } catch (err) {
    const hit = (await cache.match(key, { ignoreSearch: true })) || (await cache.match(key));
    if (hit) return hit;
    throw err;
  }
}

async function cacheFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(request, { ignoreSearch: true });
  if (hit) {
    fetch(request).then((res) => {
      if (res && res.ok) cache.put(request, res.clone());
    }).catch(() => {});
    return hit;
  }
  const response = await fetch(request);
  if (response && response.ok) cache.put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (isData(url)) {
    event.respondWith(networkFirst(request, DATA_CACHE, 4000).catch(() => caches.match(request)));
    return;
  }
  if (isPhoto(url)) {
    event.respondWith(cacheFirst(request, PHOTO_CACHE));
    return;
  }
  if (request.mode === "navigate") {
    event.respondWith(
      networkFirst(request, SHELL_CACHE, 3500).catch(async () => {
        const cache = await caches.open(SHELL_CACHE);
        return (await cache.match("index.html")) || (await cache.match("./")) || Response.error();
      })
    );
    return;
  }
  event.respondWith(
    caches.match(request).then((hit) => hit || fetch(request).then((res) => {
      if (res && res.ok && url.pathname.match(/\.(?:css|js|png|jpg|jpeg|svg|webp|woff2?|json)$/)) {
        caches.open(SHELL_CACHE).then((cache) => cache.put(request, res.clone())).catch(() => {});
      }
      return res;
    }))
  );
});
