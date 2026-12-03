// 앱 설치용 서비스 워커: 개인 데이터는 저장하지 않고, 인터넷이 끊겼을 때만 안내 페이지를 보여준다.
const CACHE = "fx-shell-v1";
const SHELL = ["/offline.html", "/icons/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return; // 데이터·이미지는 그대로 네트워크
  e.respondWith(fetch(e.request).catch(() => caches.match("/offline.html")));
});
