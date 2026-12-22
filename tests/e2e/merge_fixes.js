// Browser checks of the final checks' screen findings on the merged branch (F1/SEC-MRG-B's reason dialog, F2, F3, F6),
// driven by tests/integration/test_merge_fixes_pages.py:
//   node tests/e2e/merge_fixes.js <base url>
// Prints one JSON line: { <finding id>: {...what was seen} } and, for a scenario that threw, { <id>: {error} }; or { fatal }.
const { chromium } = require("playwright");

const [base] = process.argv.slice(2);
const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };
let browser;

async function page(role, view = { viewport: { width: 1280, height: 900 } }) {
  const ctx = await browser.newContext(view);
  const r = await ctx.request.post(base + "/api/auth/demo", { data: { role } });
  if (r.status() !== 200) throw new Error(`login ${role}: ${r.status()}`);
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
  return { ctx, p: await ctx.newPage() };
}

const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))");
const width = (p) => p.evaluate(() => ({ scroll: document.scrollingElement.scrollWidth, client: document.scrollingElement.clientWidth }));

async function run(id, fn, out) {
  try { out[id] = await fn(); } catch (e) { out[id] = { error: String((e && e.stack) || e) }; }
}

(async () => {
  browser = await chromium.launch();
  const out = {};

  // F2: a notification whose text holds a receipt's hash (one 64-letter word) wraps; the phone page never scrolls sideways
  await run("F2", async () => {
    const { ctx, p } = await page("student", PHONE);
    await p.goto(`${base}/#/notifications`);
    await settled(p);
    await p.waitForSelector(".notif-row");
    const got = { ...(await width(p)), hash: await p.evaluate(() => [...document.querySelectorAll(".notif-row")].some((n) => /[0-9a-f]{64}/.test(n.textContent))) };
    await ctx.close();
    return got;
  }, out);

  // F3: the knowledge base's table scrolls inside its own focusable, named region at 390 px
  await run("F3", async () => {
    const { ctx, p } = await page("admin", PHONE);
    await p.goto(`${base}/#/admin/kb`);
    await settled(p);
    await p.waitForSelector("table");
    const got = { ...(await width(p)), region: await p.evaluate(() => { const w = document.querySelector("table").closest(".table-wrap");
      return !!w && w.getAttribute("role") === "region" && w.tabIndex === 0 && !!w.getAttribute("aria-label"); }) };
    await ctx.close();
    return got;
  }, out);

  // F6: Enter in a field of «Yeni parol təyin edin» sends the change, as the button does (the answer is stubbed: nothing changes)
  await run("F6", async () => {
    const { ctx, p } = await page("teacher");
    await p.goto(`${base}/#/`);
    await settled(p);
    let sent = 0;
    await p.route("**/api/auth/password", (r) => { sent += 1; return r.fulfill({ status: 400, contentType: "application/json", body: '{"error":"stub"}' }); });
    await p.evaluate(() => import("/static/js/shell.js").then((m) => m.passwordModal(true)));
    await p.waitForSelector("#pw-rep");
    await p.fill("#pw-cur", "müvəqqəti-parol-1");
    await p.fill("#pw-new", "uzun yeni parol cümləsi");
    await p.fill("#pw-rep", "uzun yeni parol cümləsi");
    await p.focus("#pw-rep");
    await p.keyboard.press("Enter");
    await p.waitForTimeout(500);
    await ctx.close();
    return { sent };
  }, out);

  // F1, SEC-MRG-B: an act refused for want of a reason (code reason_required) asks it in the portal's dialog and is sent
  // once more with it; closing the dialog sends nothing more
  await run("REASON", async () => {
    const { ctx, p } = await page("teacher");
    await p.goto(`${base}/#/`);
    await settled(p);
    const bodies = [];
    await p.route("**/api/submissions/999999/return", (r) => {
      bodies.push(JSON.parse(r.request().postData() || "{}"));
      return bodies.length === 1 ? r.fulfill({ status: 400, contentType: "application/json", body: '{"error":"səbəb lazımdır","code":"reason_required"}' })
        : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' });
    });
    await p.evaluate(() => { window.__sent = import("/static/js/core.js").then((m) => m.api.post("/api/submissions/999999/return")); });
    await p.waitForSelector("#ask-reason");
    const text = await p.textContent(".modal-b");
    await p.fill("#ask-reason", "Jurnaldakı bal tapşırıqla əvəz olunur");
    await p.click(".modal-f .btn-primary");
    const answer = await p.evaluate(() => window.__sent);
    await ctx.close();
    return { bodies, answer, asked: text.includes("səbəb lazımdır") };
  }, out);

  // a session that ended elsewhere (another tab signed out, or it expired) leads to the sign-in page once: the page kept
  // its user, so /login led home and home to /login again, about 50 requests a second
  await run("ENDED", async () => {
    const { ctx, p } = await page("teacher");
    await p.goto(`${base}/#/`);
    await settled(p);
    await ctx.request.post(base + "/api/auth/logout");
    let requests = 0;
    p.on("request", (r) => { if (r.url().includes("/api/")) requests += 1; });
    await p.evaluate(() => { location.hash = "#/notifications"; });
    await p.waitForTimeout(2000);
    const got = { requests, hash: await p.evaluate(() => location.hash), login: await p.locator(".login").count(), shell: await p.locator("#app").count() };
    await ctx.close();
    return got;
  }, out);

  await browser.close();
  console.log(JSON.stringify(out));
})().catch(async (e) => {
  console.log(JSON.stringify({ fatal: String((e && e.stack) || e) }));
  if (browser) await browser.close();
});
