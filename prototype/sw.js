// 브라우저 알림(웹 푸시)을 받는 서비스 워커. 화면(alerts.js)이 /sw.js 로 등록한다.
// 서버(backend/alerts.py)가 보낸 {title, body, url} 을 알림으로 띄우고, 누르면 숨길을 연다.
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(d.title || "숨길 · 악취 알림", {
    body: d.body || "", icon: "/brand/character.png", badge: "/brand/character.png", data: { url: d.url || "/" } }));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "/", self.location.origin).href;
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
    const open = list.find(c => c.url.startsWith(self.location.origin));
    return open ? open.focus().then(c => c.navigate(url)) : clients.openWindow(url);
  }));
});
