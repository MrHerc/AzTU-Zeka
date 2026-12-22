// «Mənim həftəm» in a real browser (Task 54, U-01…U-08; STA-14, STA-21, STA-34, STA-44), driven by
// tests/integration/test_week_page.py:
//   node tests/e2e/week.js <base url> '{"work": <an open assignment of the demo student due in two days, suggested>, "late": <a missing one
//     still accepted>, "hostile": <one whose title is markup>, "shots": "<a folder for screenshots, or empty>"}'
// The whole walk in az, en and ru at 1280 px (it leaves the student's rows as it found them): the week → a suggestion
// accepted → the block moved, a refusal told inside the form → deleted → «Lazım deyil» → «Təklifləri qaytar» → the
// deadlines and their filter → a warning, its numbers, its step's button → muted and shown again → the assistant's ready
// question, its [n] and an unknown question → the feed made, its extras on and off, renewed, closed. At 390 px, light and
// dark: no page scrolls sideways, the phone's bar marks «Həftəm». The home page shows each class and deadline once.
// A model's answer is played by a stubbed response: its markup stays text. Prints one JSON line.
const { chromium } = require("playwright");
const path = require("path");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
const HOSTILE = "<img src=x onerror=window.__x=1><script>window.__x=2</script> [1]";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 10000) { const end = Date.now() + ms; for (;;) { let v; try { v = await fn(); } catch { v = false; } if (v || Date.now() > end) return v; await sleep(100); } }

let browser;
const errors = [];
async function signIn(lang, dark, view) {
  const ctx = await browser.newContext({ ...(view || { viewport: { width: 1280, height: 900 } }) });
  await ctx.addInitScript(([lg, d]) => {
    try { localStorage.setItem("zeka-lang", lg); localStorage.setItem("zeka-theme", d ? "dark" : "light"); } catch { /* defaults */ }
    window.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
  }, [lang, dark]);
  for (let i = 0; i < 30; i++) {                             // the demo login allows 30 a minute per client
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role: "student" } });
    if (r.ok()) break;
    if (r.status() !== 429) throw new Error("login " + r.status());
    await sleep(2500);
  }
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: ["student"] } });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${lang} pageerror ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/i.test(m.text())) errors.push(`${lang} console ${m.text()}`); });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) errors.push(`${lang} http ${q.status()} ${q.url().replace(base, "")}`); });
  return { ctx, p };
}
const wide = (p) => p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
const text = (p, sel) => p.$eval(sel, (x) => x.textContent.replace(/\s+/g, " ").trim());
const focused = (p) => p.evaluate(() => { const a = document.activeElement; return a ? a.id || Object.keys(a.dataset).join(" ") : ""; });
const shot = async (p, name) => { if (X.shots) await p.screenshot({ path: path.join(X.shots, name + ".png"), fullPage: true }); };
async function open(p, hash) { await p.goto(`${base}/#/student/week${hash || ""}`); await p.waitForSelector("#wk-body:not(:has([aria-busy='true']))"); }
// the rows of one piece of work, read from the page by its own title
const rows = (p, type, title) => p.$$eval(`.wk-item.${type}`, (xs, t) => xs.filter((x) => x.textContent.includes(t)).length, title);
// LA-11: the words of the week's grid broken inside without a hyphen: two letters of a word on two lines, no soft hyphen between
// (the markup typed as a title is one long string, not words)
const SPLIT = `(() => { const bad = [], r = document.createRange();
  for (const box of document.querySelectorAll(".wk-grid .wk-item")) {
    const w = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) { const n = w.currentNode; if (n.data.includes("<")) continue; let top = null, prev = "";
      for (let i = 0; i < n.data.length; i++) { const ch = n.data[i];
        if (/\\p{L}/u.test(ch)) { r.setStart(n, i); r.setEnd(n, i + 1); const b = [...r.getClientRects()].filter((x) => x.width > 0).pop();
          if (b && /\\p{L}/u.test(prev) && top !== null && b.top > top + b.height / 2) bad.push(n.data.trim()); if (b) top = b.top; }
        prev = ch; } } }
  return [...new Set(bad)]; })()`;
const control = (p, type, act, title) => p.locator(`.wk-item.${type}`, { hasText: title }).locator(`[data-act-${act}]`).first();

async function walk(lang, out) {
  const { ctx, p } = await signIn(lang, false);
  try {
    // the week: accept, move with a refusal first, delete, «Lazım deyil», «Təklifləri qaytar»
    await open(p);
    await shot(p, `week-${lang}`);
    out.nav = await p.$$eval(".nav-item.active", (xs) => xs.map((x) => x.dataset.path));
    out.days = await p.$$eval(".wk-day", (xs) => xs.length);
    out.columns = await p.$eval(".wk-grid", (x) => getComputedStyle(x).gridTemplateColumns.split(" ").length);
    out.word = await text(p, ".wk-item.suggestion .badge");
    out.hours = await p.$$eval(".wk-item.suggestion", (xs) => xs.map((x) => x.textContent));
    out.split = await p.evaluate(SPLIT);
    out.dashed = await p.$eval(".wk-item.suggestion", (x) => getComputedStyle(x).borderTopStyle);
    out.excluded = await p.$$eval(".wk-item.exam .badge", (xs) => xs.length);
    out.blocks0 = await rows(p, "block", X.title);
    const n = await rows(p, "suggestion", X.title);
    out.suggested = n;
    await control(p, "suggestion", "take", X.title).click();
    out.accepted = await until(async () => (await rows(p, "block", X.title)) === 1);
    out.acceptFocus = await until(async () => (await focused(p)).includes("actMove"));
    await control(p, "block", "move", X.title).click();
    await p.waitForSelector("#wk-day");
    out.dayOptions = await p.$$eval("#wk-day option", (xs) => xs.length);
    await p.selectOption("#wk-day", { index: 14 });                       // after the work's due time
    await p.click(".modal-f .btn-primary");
    out.refused = await until(() => text(p, ".wk-err[role=alert]"));
    out.stillOpen = !!(await p.$("#wk-day"));
    await p.selectOption("#wk-day", { index: 1 });
    const slots = await p.$$eval("#wk-start option", (xs) => xs.map((x) => x.value));
    await p.selectOption("#wk-start", slots[slots.length - 1]);
    await p.click(".modal-f .btn-primary");
    out.moved = await until(() => p.$$eval(".wk-item.block .wk-when", (xs, s) => xs.some((x) => x.textContent.startsWith(s)), slots[slots.length - 1]));
    await p.waitForSelector(".modal-back", { state: "detached" });
    await control(p, "block", "drop", X.title).click();
    out.deleted = await until(async () => (await rows(p, "block", X.title)) === 0 && (await rows(p, "suggestion", X.title)) === n);
    await control(p, "suggestion", "skip", X.title).click();
    out.skipped = await until(async () => (await rows(p, "suggestion", X.title)) === 0);
    out.skipFocus = await until(async () => (await focused(p)).startsWith("wk-d-"));
    await p.locator(`.wk-line`, { hasText: X.title }).locator("[data-back]").click();
    out.restored = await until(async () => (await rows(p, "suggestion", X.title)) === n);
    await control(p, "suggestion", "other", X.title).click();             // «Başqa vaxt»: the same form, closed again
    out.other = !!(await p.waitForSelector("#wk-start"));
    await p.keyboard.press("Escape");
    await p.waitForSelector(".modal-back", { state: "detached" });
    out.hostileText = await p.evaluate(() => document.querySelector("#wk-body").textContent.includes("<img src=x onerror"));
    await p.click(`nav a[href="#/student/week?offset=1"]`);
    await p.waitForSelector(`nav a[href="#/student/week?offset=2"]`);
    out.next = await p.$$eval(".wk-day.today", (xs) => xs.length);

    // the deadlines
    await p.click('.tabs a[href="#/student/week?tab=deadlines"]');
    await p.waitForSelector(".wk-dl");
    await shot(p, `deadlines-${lang}`);
    const order = await p.$$eval(".wk-dl", (xs) => xs.map((x) => x.getAttribute("href")));
    out.listed = [order.includes(`#/student/work/${X.work}`), order.includes(`#/student/work/${X.late}`)];
    out.lateState = await text(p, `.wk-dl[href="#/student/work/${X.late}"] .wk-state`);
    out.noScore = !/\d\s*\/\s*\d/.test((await text(p, "#wk-body")).replace(/\d\d\/\d\d\/\d{4}/g, ""));      // a date in English is no score
    await p.click("#wk-open");
    out.all = await until(async () => (await p.$$(".wk-dl")).length > order.length);
    out.filterFocus = await focused(p);
    const course = await p.$eval("#wk-course", (s, id) => { const o = [...s.options].find((x) => x.value === String(id)); return o ? o.value : ""; }, X.other);
    await p.selectOption("#wk-course", course);
    out.filtered = await until(() => p.$$eval(".wk-dl", (xs, id) => !xs.some((x) => x.getAttribute("href") === `#/student/work/${id}`), X.work));
    await p.goto(`${base}/#/student/week?tab=deadlines&n=1`);
    await p.waitForSelector(`.wk-dl[href="#/student/work/${X.work}"]`);
    await p.click(`.wk-dl[href="#/student/work/${X.work}"]`);
    out.rowLeads = await until(() => p.url().endsWith(`/student/work/${X.work}`));

    // the warnings: the level in words, the numbers, the one step, mute and back
    await open(p, "?tab=warnings");
    await p.click(".wk-warn.critical summary");
    await shot(p, `warnings-${lang}`);
    out.warning = await text(p, ".wk-warn.critical");
    out.level = await text(p, ".wk-warn.critical .card-h .badge");
    out.source = await p.$eval(".wk-warn.critical details a", (a) => a.getAttribute("href"));
    out.steps = await p.$$eval(".wk-warn", (xs) => xs.map((x) => x.querySelectorAll("[data-step]").length));
    out.step = await p.$eval(".wk-warn.critical [data-step]", (b) => b.dataset.go);
    await p.click(".wk-warn.critical [data-step]");
    out.stepLeads = await until(() => /#\/messages\/\d+$/.test(p.url()));      // the page opens the conversation, then settles on it
    await sleep(300);
    await p.goBack();                                                     // WALK-STU-7: Back is the warnings, not the page that opens a conversation
    out.stepBack = await until(async () => /#\/student\/week\?tab=warnings$/.test(p.url()) && !!(await p.$(".wk-warn.critical")));
    out.heading = await text(p, '.tabs a[aria-current="page"]');
    await open(p, "?tab=warnings");
    const badge = () => p.$eval('#nav [data-badge="week"]', (x) => (x.classList.contains("hidden") ? "" : x.textContent));
    out.badge = await until(badge);
    await p.click('.wk-warn.critical [data-mute="attendance"]');
    out.muted = await until(async () => !(await p.$(".wk-warn.critical")) && !!(await p.$('[data-unmute="attendance"]')));
    out.mutedLine = await text(p, "#wk-muted");
    out.muteFocus = await until(async () => (await focused(p)) === "wk-muted");
    out.badgeGone = await until(async () => (await badge()) === "");
    await p.click('[data-unmute="attendance"]');
    out.unmuted = await until(() => p.$(".wk-warn.critical").then((x) => !!x));

    // the assistant
    out.live = await p.$eval("#wk-answer", (x) => x.getAttribute("aria-live"));
    await p.locator("[data-ask]").nth(2).click();                         // «Nəyi gecikdirmişəm?»
    await p.waitForSelector("#wk-answer .wk-lines");
    out.answer = await text(p, "#wk-answer");
    out.refNames = await p.$$eval("#wk-answer .wk-ref", (xs) => xs.map((x) => [x.textContent.trim(), x.getAttribute("aria-label")]));
    await shot(p, `chat-${lang}`);
    await p.locator("#wk-answer li", { hasText: X.late_title }).locator(".wk-ref").click();
    out.refLeads = await until(() => p.url().endsWith(`/student/work/${X.late}`));
    await open(p);
    out.kept = await text(p, "#wk-answer");                               // the history is not kept
    await p.fill("#wk-q", "Om qanununu izah et");
    await p.keyboard.press("Enter");
    out.unknown = await until(() => p.$$eval("#wk-answer a.btn", (xs) => xs.length && xs.map((x) => x.getAttribute("href"))));
    await p.locator("[data-ask]").first().click();
    out.today = await until(() => p.$("#wk-answer .wk-lines").then((x) => !!x));

    // the feed: the address once, its extras with the warning beside «Yenilə», off again
    await p.click("#wk-exp");
    await p.waitForSelector("#wk-new");
    await p.click("#wk-new");
    await p.waitForSelector("#wk-url");
    const url = await p.$eval("#wk-url", (x) => x.value);
    const feed = async (u) => { const r = await ctx.request.get(u.startsWith("http") ? u : base + u); return r.ok() ? await r.text() : r.status(); };
    const plain = await feed(url);
    const region = await p.$("#wk-cal-note");                             // LA-10: a live region announces only while it stays in the page
    out.region = await region.evaluate((x) => [x.getAttribute("aria-live"), x.textContent.trim(), !!x.closest("#wk-cal")]);
    await p.click("#wk-extra");
    await p.waitForSelector("#wk-renew");
    out.regionStays = await region.evaluate((x) => x.isConnected && !!x.querySelector(".notice"));
    out.shared = await text(p, "#wk-cal-note .notice");
    await shot(p, `export-${lang}`);
    const full = await feed(url);
    out.fullHolds = full.includes("work-") || full.length > plain.length;
    await p.click("#wk-extra");
    await p.waitForSelector("#wk-renew", { state: "detached" });
    out.stopped = await text(p, "#wk-cal-note .notice");
    const rest = (x) => x.replace(/^DTSTAMP:.*$/gm, "");                 // the moment it was read, nothing else, differs
    out.same = rest(await feed(url)) === rest(plain);
    await p.click("#wk-extra");
    await p.click("#wk-renew");
    const second = await until(() => p.$eval("#wk-url", (x, old) => (x.value !== old ? x.value : ""), url));
    out.renewed = [await feed(url), typeof (await feed(second))];
    await p.click("#wk-extra");
    await p.waitForSelector("#wk-renew", { state: "detached" });
    await p.reload();
    await p.waitForSelector("#wk-body .wk-grid");
    out.kept2 = await p.evaluate((u) => ({ page: document.documentElement.innerHTML.includes(u), local: JSON.stringify({ ...localStorage }).includes(u),
      session: JSON.stringify({ ...sessionStorage }).includes(u) }), second.split("/").pop());
    await p.click("#wk-exp");
    await p.waitForSelector("#wk-off");
    out.hiddenAfter = !(await p.$("#wk-url"));
    await p.click("#wk-off");
    out.off = await until(async () => !(await p.$("#wk-off")));
    await p.click("#wk-extra");                                           // WALK-STU-6: no address, so nobody who knows it and nothing to renew
    await until(() => p.$eval("#wk-extra", (x) => x.checked));
    await sleep(300);
    out.offNote = [!!(await p.$("#wk-renew")), await text(p, "#wk-cal-note")];
    await p.click("#wk-extra");
    await until(() => p.$eval("#wk-extra", (x) => !x.checked));
    await p.keyboard.press("Escape");
    await p.waitForSelector(".modal-back", { state: "detached" });

    // the settings: a refusal inside the form, then saved
    await p.click("#wk-set");
    await p.waitForSelector("#wk-max");
    out.maxLabel = await p.$eval("#wk-max", (x) => x.labels[0].textContent.trim());
    const days = await p.$$eval("input[name=day]:checked", (xs) => xs.map((x) => x.value));
    for (const v of days) await p.click(`input[name=day][value="${v}"]`);
    await p.click(".modal-f .btn-primary");
    out.noDay = await until(() => text(p, ".wk-err[role=alert]"));
    for (const v of days) await p.click(`input[name=day][value="${v}"]`);
    await p.selectOption("#wk-max", "0");
    await p.click(".modal-f .btn-primary");
    out.none = await until(async () => (await p.$$(".wk-item.suggestion")).length === 0);
    await p.waitForSelector(".modal-back", { state: "detached" });
    await p.click("#wk-set");
    await p.waitForSelector("#wk-max");
    await p.selectOption("#wk-max", "3");
    await p.click(".modal-f .btn-primary");
    out.back = await until(async () => (await rows(p, "suggestion", X.title)) === n);
    out.safe = await p.evaluate(() => ({ ran: window.__x !== undefined, csp: window.__csp }));
  } finally { await ctx.close(); }
}

async function home(out) {
  const { ctx, p } = await signIn("az", false);
  try {
    await p.goto(base + "/#/student");
    await p.waitForSelector("#today-card .wk-list");
    await shot(p, "home-1280");
    out.once = await p.$$eval('#content a[href^="#/student/work/"], main a[href^="#/student/work/"]', (xs) => { const h = xs.map((x) => x.getAttribute("href")); return h.length > 0 && new Set(h).size === h.length; });
    out.lessons = await p.$$eval("#today-card .wk-list:first-of-type .wk-line", (xs) => { const s = xs.map((x) => x.textContent); return s.length === new Set(s).size && s.length; });
    out.now = await text(p, "#today-card");
    out.absences = !!(await p.$("[data-tour=unexcused]"));                // the attendance warning says it already
    out.warnButtons = await p.$$eval("#today-card li button", (xs) => xs.length);
    await p.click(".tour-hint [data-h=go]");
    const steps = [];
    for (let i = 0; i < 6 && (await p.$(".tour-card")); i++) {
      await p.waitForSelector(".tour-card h4");
      steps.push(await text(p, ".tour-card h4"));
      await p.click(".tour-card [data-t=next]");
      await sleep(400);
    }
    out.tour = steps;
    await p.click('#today-card .card-h a[href="#/student/week"]');
    await p.waitForSelector(".wk-grid");
  } finally { await ctx.close(); }
}

async function onPhone(dark, out) {
  const { ctx, p } = await signIn("az", dark, phone);
  try {
    await p.goto(base + "/#/student");
    await p.waitForSelector("#today-card .wk-list");
    out.home = await wide(p);
    await shot(p, `home-390-${dark}`);
    await open(p);
    out.week = await wide(p);
    out.columns = await p.$eval(".wk-grid", (x) => getComputedStyle(x).gridTemplateColumns.split(" ").length);
    out.bar = await p.$$eval(".bottom-nav a.active", (xs) => xs.map((x) => [x.dataset.path, x.textContent.trim().replace(/\d+$/, "")]));
    await shot(p, `week-390-${dark}`);
    // the page tour's hint never covers the assistant's form: the page scrolls clear of it, a tap on the button is not lost to it
    await p.waitForSelector(".tour-hint");
    await p.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    out.clear = await until(() => p.evaluate(() => document.querySelector("#wk-ask-f").getBoundingClientRect().bottom <= document.querySelector(".tour-hint").getBoundingClientRect().top), 3000);
    await p.tap("#wk-q");
    await p.fill("#wk-q", "bu gün nə etməliyəm");
    await p.tap("#wk-ask-f button");
    out.asked = !!(await p.waitForSelector("#wk-answer .wk-lines", { timeout: 5000 }).catch(() => null));
    for (const t of ["deadlines", "warnings"]) { await open(p, `?tab=${t}`); await p.waitForSelector(t === "warnings" ? ".wk-warn" : ".wk-dl"); out[t] = await wide(p); await shot(p, `${t}-390-${dark}`); }
    await p.click("#wk-exp");
    await p.waitForSelector("#wk-new");
    out.exportWide = await wide(p);
  } finally { await ctx.close(); }
}

// STA-34: a model's text is text; the rows it cites are listed under it in the server's words
async function model(out) {
  const { ctx, p } = await signIn("az", false);
  try {
    await p.route("**/api/planner/ask", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ intent: "today", head: "Bu gün",
      lines: [{ text: HOSTILE, refs: [1] }], rows: [{ n: 1, type: "deadline", text: "Serverin sətri", link: `/student/work/${X.work}` }],
      links: [], engine: { mode: "llm", label: "Yerli model" }, note: null }) }));
    await open(p);
    await p.locator("[data-ask]").first().click();
    await p.waitForSelector("#wk-answer .wk-lines");
    out.text = (await text(p, "#wk-answer")).includes(HOSTILE);
    out.nodes = await p.$$eval("#wk-answer img, #wk-answer script", (xs) => xs.length);
    out.rows = await p.$$eval("#wk-answer .wk-lines:last-of-type a", (xs) => xs.map((x) => x.textContent));
    out.engine = (await text(p, "#wk-answer")).includes("Yerli model");
    out.refName = await p.$eval("#wk-answer .wk-ref", (x) => x.getAttribute("aria-label"));
    await p.unroute("**/api/planner/ask");
    await p.route("**/api/planner/ask", (r) => r.fulfill({ status: 429, contentType: "application/json", body: JSON.stringify({ error: "Çox sayda sorğu <b>x</b>" }) }));
    await p.locator("[data-ask]").first().click();
    out.refusal = await until(() => p.$eval("#wk-answer .notice", (x) => x.textContent));
    out.ran = await p.evaluate(() => window.__x !== undefined);
  } finally { await ctx.close(); }
}

(async () => {
  const out = {};
  browser = await chromium.launch();
  const each = async (key, fn) => { const o = (out[key] = {}); try { await fn(o); } catch (e) { o.error = String((e && e.stack) || e); } };
  try {
    await each("home", home);
    for (const lang of ["az", "en", "ru"]) await each(lang, (o) => walk(lang, o));
    await each("390/light", (o) => onPhone(false, o));
    await each("390/dark", (o) => onPhone(true, o));
    await each("model", model);
  } finally {
    await browser.close();
  }
  out.errors = errors;
  console.log(JSON.stringify(out));
})().catch((e) => console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })));
