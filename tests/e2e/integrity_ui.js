// Browser regression tests for the integrity review's screen findings (Task 49 review: A11Y-1, A11Y-2, WALK-INT-1,
// WALK-INT-5, WALK-INT-6; final acceptance: Q-1), driven by tests/integration/test_integrity_pages.py:
//   node tests/e2e/integrity_ui.js <base url> '{"summer": <term>, "summer_course": <course>, "course": <course>, "exam": <draft exam>}'
// Prints one JSON line: { <finding id>: {...what was seen} } and, for a scenario that threw, { <id>: {error} }; or { fatal }.
const { chromium } = require("playwright");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let browser;

async function page(role, { user, granted, lang = "az", view = { viewport: { width: 1280, height: 900 } } } = {}) {
  const ctx = await browser.newContext(view);
  await ctx.addInitScript((l) => { try { localStorage.setItem("zeka-lang", l); } catch { /* the default */ } }, lang);
  const r = await ctx.request.post(base + "/api/auth/demo", { data: user ? { role, user } : { role } });
  if (r.status() !== 200) throw new Error(`login ${user || role}: ${r.status()}`);
  if (granted && (await ctx.request.post(base + "/api/me/role", { data: { role: granted } })).status() !== 200) throw new Error(`role ${granted}`);
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [granted || role] } });
  return { ctx, p: await ctx.newPage() };
}

const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))");
// the page's width against its own box (under phone emulation innerWidth grows with wide content, clientWidth does not)
// and each named control's box against its card's
const boxes = (p, ids) => p.evaluate((xs) => ({ scroll: document.scrollingElement.scrollWidth, client: document.scrollingElement.clientWidth,
  controls: Object.fromEntries(xs.map((id) => document.getElementById(id)).filter(Boolean).map((e) => { const b = e.getBoundingClientRect();
    return [e.id, { width: b.width, left: b.left, right: b.right, card: e.closest(".card").getBoundingClientRect().right }]; })) }), ids);

async function run(id, fn, out) {
  try { out[id] = await fn(); } catch (e) { out[id] = { error: String((e && e.stack) || e) }; }
}

(async () => {
  browser = await chromium.launch();
  const out = {};

  // A11Y-1: a dialog opened by another dialog's action keeps the focus; closing it gives the focus back to the button
  // that opened the first one (the first one's own close timer must not take it away)
  await run("A11Y-1", async () => {
    const { ctx, p } = await page("office");
    await p.goto(`${base}/#/office/statements?term=${X.summer}`);
    await settled(p);
    await p.focus("[data-st]");
    await p.keyboard.press("Enter");
    await p.waitForSelector(".modal table");
    const action = await p.$(".modal-f button:has-text('Təkrar imtahan vərəqi')");
    if (!action) throw new Error("no retake action");
    await action.focus();
    await p.keyboard.press("Enter");
    await sleep(600);
    const held = await p.evaluate(() => { const top = document.getElementById("modal-root").lastElementChild; return !!top && top.contains(document.activeElement); });
    const dialogs = await p.$$eval("#modal-root > .modal-back", (xs) => xs.length);
    await p.keyboard.press("Escape");
    await sleep(500);
    const back = await p.evaluate(() => { const a = document.activeElement; return { st: a && a.dataset ? a.dataset.st || null : null, connected: !!a && a.isConnected } });
    await ctx.close();
    return { held, dialogs, back };
  }, out);

  // A11Y-2: a passed check and a sent or written root say so in words, beside the decorative icon
  await run("A11Y-2", async () => {
    const { ctx, p } = await page("office", { granted: "academic_office" });
    await p.goto(`${base}/#/academic/integrity`);
    await settled(p);
    const cells = {};
    for (const tab of ["runs", "roots"]) {
      await p.click(`[data-tab="${tab}"]`);
      await p.waitForSelector("#int-box table");
      cells[tab] = await p.$$eval("#int-box td", (tds) => tds.filter((td) => td.querySelector("svg") && !td.querySelector("button, a, code"))
        .map((td) => (td.querySelector(".sr-only") || {}).textContent || ""));
    }
    await ctx.close();
    return cells;
  }, out);

  // WALK-INT-1: at 390 px a grade table with locked cells scrolls inside its box; the page itself does not
  await run("WALK-INT-1", async () => {
    const { ctx, p } = await page("admin", { view: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } });   // reads every course
    await p.goto(`${base}/#/journal?view=grades&course=${X.summer_course}`);
    await settled(p);
    await p.waitForSelector(".table-wrap table .sr-only");
    await sleep(400);
    const got = await p.evaluate(() => ({ scroll: document.scrollingElement.scrollWidth, client: document.scrollingElement.clientWidth,
      hidden: document.querySelectorAll(".table-wrap .sr-only").length }));
    await ctx.close();
    return got;
  }, out);

  // Q-1 (WCAG 1.4.10 Reflow): no journal view widens the phone page in any language for a role that reads every course
  // (the summer school's course name is longer than the course picker in en and ru), nor the statements' term and status
  // pickers; on a wide screen each keeps its cap (360, 280, 220 px)
  await run("Q-1", async () => {
    const seen = [];
    for (const lang of ["az", "en", "ru"]) for (const [width, height] of [[1440, 900], [390, 844]]) {
      const view = { viewport: { width, height }, ...(width < 600 ? { isMobile: true, hasTouch: true } : {}) };
      let { ctx, p } = await page("admin", { lang, view });
      await p.goto(`${base}/#/journal?view=grades&course=${X.summer_course}`);
      for (const v of ["grades", "standing", "debts"]) {
        if (v !== "grades") await p.click(`[data-view="${v}"]`);
        await p.waitForSelector(`[data-view="${v}"][aria-selected="true"]`);
        await settled(p);
        await sleep(300);
        seen.push({ lang, width, page: `journal/${v}`, ...(await boxes(p, ["j-course"])) });
      }
      await ctx.close();
      ({ ctx, p } = await page("teacher", { lang, view }));          // only who teaches has lessons of their own (STAFF-14)
      await p.goto(`${base}/#/journal`);
      await p.waitForSelector('[data-view="lessons"][aria-selected="true"]');
      await settled(p);
      await sleep(300);
      seen.push({ lang, width, page: "journal/lessons", ...(await boxes(p, ["j-course"])) });
      await ctx.close();
      ({ ctx, p } = await page("office", { lang, view }));
      await p.goto(`${base}/#/office/statements?term=${X.summer}`);
      await settled(p);
      await p.waitForSelector("#st-term");
      await sleep(300);
      seen.push({ lang, width, page: "office/statements", ...(await boxes(p, ["st-term", "st-status"])) });
      await ctx.close();
    }
    return seen;
  }, out);

  // WALK-INT-6: the exams tab re-renders after each act; a click after a re-render sends one request, not one per render
  await run("WALK-INT-6", async () => {
    const { ctx, p } = await page("teacher");
    const posts = [];
    p.on("request", (q) => { if (q.method() === "POST" && /\/api\/exams\/\d+\/(open|close)$/.test(q.url())) posts.push(q.url().split("/").pop()); });
    await p.goto(`${base}/#/teacher/course/${X.course}?tab=exams`);
    await settled(p);
    const yes = async (sel) => { await p.click(sel); await p.click(".modal .btn-primary, .modal .btn-danger"); };      // each act asks first
    await yes(`[data-open="${X.exam}"]`);
    await p.waitForSelector(`[data-close="${X.exam}"]`);
    await yes(`[data-close="${X.exam}"]`);
    await p.waitForSelector(`[data-results="${X.exam}"]`);
    await sleep(500);
    await p.click(`[data-results="${X.exam}"]`);
    await sleep(700);
    const modals = await p.$$eval("#modal-root > .modal-back", (xs) => xs.length);
    await ctx.close();
    return { posts, modals };
  }, out);

  // WALK-INT-5: a staff account's second factor reset asks the reason once; prod's 409 second_admin_required (answered
  // here, the demo has one administrator) opens the request with the reason already typed
  await run("WALK-INT-5", async () => {
    const { ctx, p } = await page("admin");
    await p.route("**/api/admin/users/*/mfa-reset", (r) => r.fulfill({ status: 409, contentType: "application/json",
      body: JSON.stringify({ error: "Bu əməliyyatı ikinci administrator təsdiqləyir: sorğu açın", code: "second_admin_required",
                             requests: [{ kind: "mfa_reset", user_id: 1, payload: {} }] }) }));
    await p.goto(`${base}/#/admin/directory?tab=users`);
    await settled(p);
    await p.click("[data-account]");
    await p.click('[data-acc="mfa"]');
    await p.fill("#ask-text", "Müəllim telefonunu itirib, ərizə yazıb");
    await p.click(".modal-f button.btn-primary");
    await p.waitForSelector("#req-reason");
    const reason = await p.$eval("#req-reason", (x) => x.value);
    await ctx.close();
    return { reason };
  }, out);

  await browser.close();
  console.log(JSON.stringify(out));
})().catch(async (e) => {
  console.log(JSON.stringify({ fatal: String((e && e.stack) || e) }));
  if (browser) await browser.close();
});
