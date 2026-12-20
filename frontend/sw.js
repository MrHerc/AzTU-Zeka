// Zəka's service worker (Task 50, CW-06; security amendment SA-34), served from /sw.js so that its scope is the portal.
// It shows a push notification and opens its page; when the browser renews the subscription, it hands the new one over.
// Nothing else: no fetch or message listener, no imported script and no cache, so every page and script still comes
// from the server as before. A push names a page of the portal only: any other address opens the portal's home.
"use strict";

const ICON = "/static/img/brand/icon-192.png";
const BADGE = "/static/img/brand/badge-96.png";

function readPush(event) {
  try {
    const m = event.data ? event.data.json() : null;
    if (m && typeof m === "object") return m;
  } catch (e) { /* not JSON: shown as a plain notice */ }
  return {};
}

function short(value, max) {
  return typeof value === "string" ? value.slice(0, max) : "";
}

// The portal's address of a notification's page: «/student/work/7» → «https://portal/#/student/work/7».
function portalUrl(link) {
  const path = typeof link === "string" && link.charAt(0) === "/" && link.charAt(1) !== "/" && link.charAt(1) !== "\\" ? link : "/";
  try {
    const url = new URL("/#" + path, self.location.origin);
    if (url.origin === self.location.origin) return url.href;
  } catch (e) { /* the home page below */ }
  return self.location.origin + "/";
}

// A click: an open window of the portal goes to the page (and comes to the front); else a new one opens.
async function openFromNotification(data) {
  const url = portalUrl(data && data.link);
  const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const c of open) {
    if (new URL(c.url).origin !== self.location.origin || !("navigate" in c)) continue;
    let w = null;
    try { w = await c.navigate(url); } catch (e) { continue; }     // a window this worker does not control yet
    if (w) { await w.focus().catch(() => {}); return w; }
  }
  return self.clients.openWindow(url);
}

self.addEventListener("push", (event) => {
  const m = readPush(event);
  event.waitUntil(self.registration.showNotification(short(m.title, 120) || "Zəka", {
    body: short(m.body, 300), tag: short(m.tag, 64) || undefined, icon: ICON, badge: BADGE,
    data: { link: typeof m.link === "string" ? m.link : "/" }, timestamp: Date.now(),
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(openFromNotification(event.notification.data));
});

// The browser renewed the subscription: the new one goes to the portal with this browser's session, if it still has
// one; otherwise the page subscribes again at its next start (push.js).
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil((async () => {
    const old = event.oldSubscription;
    const key = old && old.options && old.options.applicationServerKey;
    const sub = event.newSubscription || (key ? await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }) : null);
    if (!sub) return;
    await fetch("/api/push/subscribe", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()) });
  })().catch(() => { /* push.js subscribes again at the next start */ }));
});
