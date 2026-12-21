// Web Push in a real browser (Task 50, CW-06; SA-15, SA-30, SA-34), driven by tests/integration/test_push_page.py:
//   node tests/e2e/push.js <base url>
// Chromium in its new headless mode (channel "chromium": the headless shell reports Notification.permission "denied"
// and shows no notification). A push service cannot be reached from a test, so PushManager.subscribe is replaced in the
// page by one that makes a real P-256 key and an fcm.googleapis.com address; the push itself is delivered to the
// service worker over CDP (ServiceWorker.deliverPushMessage), as a push service would. The notification's click is the
// worker's own openFromNotification(), called in the worker. Prints one JSON line: { <scenario>: {...seen} | {error} }.
const { chromium } = require("playwright");

const [base] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 8000) { const end = Date.now() + ms; for (;;) { const v = await fn(); if (v || Date.now() > end) return v; await sleep(80); } }

// In the page: count the permission prompts and the subscriptions; a subscription a push service would have given.
function fakePush() {
  const S = (window.__push = { asks: 0, subscribes: 0, unsubscribes: 0 });
  const ask = Notification.requestPermission.bind(Notification);
  Notification.requestPermission = (...a) => { S.asks++; return ask(...a); };
  const b64u = (a) => btoa(String.fromCharCode(...a)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  let sub = null;
  PushManager.prototype.subscribe = async function (options) {
    S.subscribes++;
    const kp = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
    const raw = new Uint8Array(await crypto.subtle.exportKey("raw", kp.publicKey));
    const auth = crypto.getRandomValues(new Uint8Array(16));
    const endpoint = "https://fcm.googleapis.com/fcm/send/e2e-" + b64u(crypto.getRandomValues(new Uint8Array(12)));
    const key = options.applicationServerKey;
    sub = { endpoint, expirationTime: null, options: { userVisibleOnly: true, applicationServerKey: key.buffer || key },
      toJSON: () => ({ endpoint, expirationTime: null, keys: { p256dh: b64u(raw), auth: b64u(auth) } }),
      unsubscribe: async () => { S.unsubscribes++; sub = null; return true; } };
    return sub;
  };
  PushManager.prototype.getSubscription = async function () { return sub; };
}

let browser;
async function context(role, { grant = true } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  if (grant) await ctx.grantPermissions(["notifications"], { origin: base });
  await ctx.addInitScript(fakePush);
  await ctx.addInitScript(() => { try { localStorage.setItem("zeka-lang", "az"); } catch { /* default */ } });
  await login(ctx, role);
  return ctx;
}
async function login(ctx, role) {
  const r = await ctx.request.post(base + "/api/auth/demo", { data: { role } });
  if (r.status() !== 200) throw new Error(`login ${role}: ${r.status()}`);
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
  if (role === "student") await ctx.request.post(base + "/api/consent", { data: { ai: true } });
}
const devices = async (ctx) => (await (await ctx.request.get(base + "/api/me/push")).json()).devices.length;
const counts = (p) => p.evaluate(() => ({ ...window.__push }));
const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))");

async function run(out, id, fn) {
  try { out[id] = await fn(); } catch (e) { out[id] = { error: String((e && e.stack) || e) }; }
}

(async () => {
  const out = {};
  try {
    browser = await chromium.launch({ channel: "chromium" });
  } catch (e) {
    console.log(JSON.stringify({ fatal: `the full Chromium (channel "chromium") does not start: ${e.message.split("\n")[0]}` }));
    return;
  }
  const ctx = await context("student");
  const p = await ctx.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e)));

  // The worker is registered with the portal as its scope, and nothing asks for permission before the button.
  await run(out, "worker", async () => {
    await p.goto(base + "/#/student", { waitUntil: "networkidle" });
    await settled(p);
    const scope = await p.evaluate(() => Promise.race([navigator.serviceWorker.ready.then((r) => r.scope), new Promise((r) => setTimeout(() => r(null), 8000))]));
    await p.goto(base + "/#/profile/notifications");
    await p.waitForSelector("#push-on");
    const before = await counts(p);
    return { scope, before, devices: await devices(ctx) };
  });

  // The button asks once, subscribes and tells the server; the page then shows this device as on.
  await run(out, "enable", async () => {
    await p.click("#push-on");
    await p.waitForSelector("#push-off", { timeout: 10000 });
    const listed = await p.$$eval("[data-del-device]", (xs) => xs.length);
    return { after: await counts(p), devices: await devices(ctx), listed, current: await p.$$eval("#push-devices .badge", (xs) => xs.map((x) => x.textContent)) };
  });

  // A push delivered to the worker shows its title, text and page; a broken one still shows a notice.
  await run(out, "deliver", async () => {
    const cdp = await ctx.newCDPSession(p);
    const regs = [];
    cdp.on("ServiceWorker.workerRegistrationUpdated", (e) => regs.push(...e.registrations));
    await cdp.send("ServiceWorker.enable");
    const reg = await until(() => regs.find((r) => r.scopeURL === base + "/" && !r.isDeleted));
    if (!reg) throw new Error("no registration for the portal's scope");
    const shown = () => p.evaluate(async () => (await (await navigator.serviceWorker.ready).getNotifications())
      .map((n) => ({ title: n.title, body: n.body, link: n.data && n.data.link, tag: n.tag, icon: n.icon })));
    await cdp.send("ServiceWorker.deliverPushMessage", { origin: base, registrationId: reg.registrationId,
      data: JSON.stringify({ title: "Son tarix sabah 09:00: Laboratoriya işi 3", body: "Fizika", link: "/student/schedule", tag: "t-e2e", kind: "deadline" }) });
    const first = await until(async () => { const n = await shown(); return n.length ? n : null; });
    await cdp.send("ServiceWorker.deliverPushMessage", { origin: base, registrationId: reg.registrationId, data: "not json" });
    const both = await until(async () => { const n = await shown(); return n.length >= 2 ? n : null; });
    return { first, both };
  });

  // A click opens the portal's page in the open window; another site's address opens the portal's home instead.
  await run(out, "click", async () => {
    await p.reload();
    await settled(p);
    await until(() => p.evaluate(() => !!navigator.serviceWorker.controller));
    const sw = await until(() => ctx.serviceWorkers().find((w) => w.url() === base + "/sw.js"));
    if (!sw) throw new Error("no service worker");
    await sw.evaluate((link) => openFromNotification({ link }), "/student/schedule");     // eslint-disable-line no-undef
    const own = await until(() => p.url().endsWith("#/student/schedule") && p.url());
    const seen = [];
    for (const link of ["https://evil.example/x", "//evil.example/x", "/\\evil.example", "javascript:alert(1)"]) {
      await p.goto(base + "/#/profile/notifications");
      await settled(p);
      await sw.evaluate((l) => openFromNotification({ link: l }), link);                  // eslint-disable-line no-undef
      await sleep(400);
      seen.push(p.url());
    }
    return { own, seen, pages: ctx.pages().map((x) => x.url()) };
  });

  // The settings save: a kind's push and the quiet hours.
  await run(out, "settings", async () => {
    await p.goto(base + "/#/profile/notifications");
    await p.waitForSelector('[data-kind="news"][data-channel="push"]');
    await p.check('[data-kind="news"][data-channel="push"]');
    await sleep(400);
    await p.fill("#quiet-from", "23:30");
    await p.fill("#quiet-to", "07:15");
    await p.focus('#quiet-form button[type="submit"]');
    await p.keyboard.press("Enter");
    await sleep(500);
    const m = await (await ctx.request.get(base + "/api/me/notifications")).json();
    // CW-LA-01: the quiet hours are drawn again after the save; the focus goes back to its button
    const focus = await p.evaluate(() => !!document.activeElement && document.activeElement.matches('#quiet-form button[type="submit"]'));
    return { news: m.kinds.find((k) => k.kind === "news").push, quiet: m.quiet, focus };
  });

  // Signing out unsubscribes this browser and the server forgets the session's subscription; the same person signing in
  // again is subscribed without a prompt; another person on this browser is not.
  await run(out, "logout", async () => {
    await p.click("#user-btn");
    await p.click("#logout");
    await p.waitForSelector(".login-card");
    const after = await counts(p);
    await login(ctx, "student");
    const left = await devices(ctx);
    await p.goto(base + "/#/student");
    await settled(p);
    await until(async () => (await counts(p)).subscribes > 0);
    await until(async () => (await devices(ctx)) > 0);
    const again = { counts: await counts(p), devices: await devices(ctx) };
    await login(ctx, "teacher");
    await p.goto(base + "/#/teacher");
    await settled(p);
    await sleep(1500);
    return { after, left, again, teacher: { counts: await counts(p), devices: await devices(ctx) } };
  });

  // The portal can be installed: Chrome finds the manifest and its icons acceptable.
  await run(out, "installable", async () => {
    const q = await ctx.newPage();
    await q.goto(base + "/#/teacher", { waitUntil: "networkidle" });
    const cdp = await ctx.newCDPSession(q);
    const manifest = await cdp.send("Page.getAppManifest");
    const inst = await cdp.send("Page.getInstallabilityErrors");
    await q.close();
    return { url: manifest.url, errors: manifest.errors, installability: inst.installabilityErrors.map((e) => e.errorId) };
  });

  // Without the permission granted, the button asks the browser (once per click), and a refusal is said on the page.
  await run(out, "prompt", async () => {
    const c2 = await context("student", { grant: false });
    const q = await c2.newPage();
    await q.goto(base + "/#/profile/notifications");
    await q.waitForSelector("#push-device button, #push-device p");
    const before = await counts(q);
    const state = await q.evaluate(() => Notification.permission);
    await c2.close();
    return { before, state };
  });

  out.errors = errors;
  await ctx.close();
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })); process.exit(0); });
