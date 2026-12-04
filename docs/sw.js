const CACHE = "fx-shell-v4";
const SHELL = ["/offline.html", "/icons/icon-192.png"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => { if (e.request.mode !== "navigate") return; e.respondWith(fetch(e.request).catch(() => caches.match("/offline.html"))); });

// 앱 알림 (서버가 보내는 웹 푸시): {title, body, url, tag?, action?: {label, data}}
const ICON = "/icons/icon-192.png?v=2";
self.addEventListener("push", (e) => {
  let m = {};
  try { m = e.data ? e.data.json() : {}; } catch (_) { m = { title: "환전 알림", body: e.data ? e.data.text() : "" }; }
  const opt = { body: m.body || "", icon: ICON, badge: ICON, data: { url: m.url || "/plan", action: m.action || null } };
  opt.vibrate = [200, 100, 200];   // 화면이 꺼져 있어도 진동으로 알림 (안드로이드)
  opt.timestamp = Date.now();
  if (m.tag) { opt.tag = m.tag; opt.renotify = true; }  // 같은 종류 알림이 겹쳐도 다시 울림
  if (m.action) opt.requireInteraction = true;          // '환전했어요' 알림은 누를 때까지 남김
  if (m.action) opt.actions = [{ action: "do", title: m.action.label }];  // 안드로이드: 알림에서 바로 기록
  e.waitUntil(self.registration.showNotification(m.title || "환전 알림", opt));
});

function openUrl(url) {
  return clients.matchAll({ type: "window", includeUncontrolled: true }).then((ws) => {
    for (const w of ws) if ("focus" in w && "navigate" in w) return w.navigate(url).then((c) => (c || w).focus());
    return clients.openWindow(url);
  });
}

self.addEventListener("notificationclick", (e) => {
  const n = e.notification, d = n.data || {};
  n.close();
  if (e.action === "do" && d.action) {
    e.waitUntil(fetch("/plan/act", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify({ data: d.action.data }),
    }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((j) => self.registration.showNotification("환전 기록", { body: j.text || "완료", icon: ICON, badge: ICON, data: { url: "/plan" } }))
      .catch(() => openUrl(d.url)));  // 로그인이 풀렸으면 앱에서 확인
    return;
  }
  e.waitUntil(openUrl(d.url || "/plan"));
});
