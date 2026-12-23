// Browser checks of the joint acceptance's screen findings on the demo (2026-12-22), driven by
// tests/integration/test_acceptance_pages.py:
//   node tests/e2e/acceptance_pages.js <base url> '{"work": <assignment with a rubric scaled to 4>, "news": <a published important item>, "docs": <a course with lab documents>, "formless": <a certificate request of a student whose group states no form of study>}'
// Prints one JSON line: { <finding id>: {...what was seen} } and, for a scenario that threw, { <id>: {error} }; or { fatal }.
const { chromium } = require("playwright");

const [base, given] = process.argv.slice(2);
const X = JSON.parse(given);
const DESK = { viewport: { width: 1440, height: 900 } }, PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };
let browser;

async function page(role, { view = DESK, lang = "az", act = "", hints = false } = {}) {
  const ctx = await browser.newContext({ ...view, reducedMotion: "reduce" });
  await ctx.addInitScript((l) => { try { localStorage.setItem("zeka-lang", l); } catch { /* the default language */ } }, lang);
  const as = act || role;
  if (role) {
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role } });
    if (r.status() !== 200) throw new Error(`login ${role}: ${r.status()}`);
    if (act && (await ctx.request.post(base + "/api/me/role", { data: { role: act } })).status() !== 200) throw new Error(`role ${act}`);
    await ctx.request.put(base + "/api/me/prefs", { data: { tours: [as] } });
    if (role === "student") await ctx.request.post(base + "/api/consent", { data: { ai: true } });
  }
  const p = await ctx.newPage();
  if (role && !hints) await p.addInitScript(() => { const s = document.createElement("style"); s.textContent = ".tour-hint{display:none!important}"; document.addEventListener("DOMContentLoaded", () => document.head.append(s)); });
  return { ctx, p };
}
const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))", { timeout: 15000 });
async function open(p, path) {
  if (p.url().startsWith(base)) await p.evaluate((h) => { location.hash = "#" + h; }, path);
  else await p.goto(`${base}/#${path}`, { waitUntil: "networkidle" });
  await p.waitForFunction((h) => location.hash.startsWith("#" + h.split("?")[0]), path);
  await p.waitForLoadState("networkidle");
  await settled(p);
}
const focused = (p) => p.evaluate(() => { const a = document.activeElement; return a ? a.id || a.className || a.tagName : ""; });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const CHECKS = {
  // the sign-in page fits a phone in every language
  "LANG-3": async () => {
    const out = {};
    for (const lang of ["az", "en", "ru"]) for (const width of [390, 360]) {
      const { ctx, p } = await page("", { view: { ...PHONE, viewport: { width, height: 844 } }, lang });
      await p.goto(base + "/#/login", { waitUntil: "networkidle" });
      await p.waitForSelector(".login-card");
      out[`${lang}/${width}`] = await p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
      await ctx.close();
    }
    return out;
  },
  // the phone menu is a layer: focus goes in, Escape and Back close it
  "LANG-10": async () => {
    const { ctx, p } = await page("student", { view: PHONE });
    await open(p, "/student/courses");
    await open(p, "/student/grades");
    const state = () => p.evaluate(() => ({ open: document.querySelector("#app").classList.contains("nav-open"), inert: document.querySelector(".main").inert }));
    await p.focus("#bn-menu"); await p.keyboard.press("Enter");
    const opened = { ...(await state()), focus: await focused(p) };
    await p.keyboard.press("Escape");
    const escaped = { ...(await state()), focus: await focused(p) };
    await p.focus("#bn-menu"); await p.keyboard.press("Enter");
    await p.goBack(); await settled(p);
    const back = { ...(await state()), hash: await p.evaluate(() => location.hash) };
    await ctx.close();
    const tablet = await page("student", { view: { viewport: { width: 820, height: 1180 } } });        // RF-2: turned while the menu is open
    await open(tablet.p, "/student/courses");
    await tablet.p.click("#burger");
    await tablet.p.setViewportSize({ width: 1180, height: 820 }); await sleep(200);
    const turned = await tablet.p.evaluate(() => ({ open: document.querySelector("#app").classList.contains("nav-open"), inert: document.querySelector(".main").inert }));
    await tablet.ctx.close();
    return { opened, escaped, back, turned };
  },
  // the role's scope picker tells two terms' offerings of a course apart
  "RF-5": async () => {
    const { ctx, p } = await page("admin");
    await open(p, "/admin/directory");
    await p.click("[data-tab='users']"); await p.waitForSelector("[data-account]"); await p.click("[data-account]");
    await p.selectOption("#acc-scope-type", "course");
    await p.waitForFunction(() => document.querySelectorAll("#acc-scope-id option").length > 2);
    const got = await p.evaluate(() => [...document.querySelectorAll("#acc-scope-id option")].map((o) => o.textContent).filter((x) => x.startsWith("ELM-2105 ")));
    await ctx.close();
    return got;
  },
  // the page hint never lies over the tutor's question box, and is away while it is used
  "DAY-6": async () => {
    const { ctx, p } = await page("student", { view: PHONE, hints: true });
    await open(p, "/student/tutor");
    await p.waitForSelector(".composer textarea"); await p.waitForSelector(".tour-hint");
    const covered = () => p.evaluate(() => ["textarea", "button.btn-primary, .send, button"].map((s) => { const r = document.querySelector(`.composer ${s}`).getBoundingClientRect();
      const x = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!(x && x.closest(".tour-hint")); }));
    const before = await covered();
    await p.focus(".composer textarea");
    const hidden = await p.evaluate(() => getComputedStyle(document.querySelector(".tour-hint")).display);
    await ctx.close();
    return { before, hidden };
  },
  // a guide ends with its page
  "LANG-12": async () => {
    const { ctx, p } = await page("student", { hints: true });
    await open(p, "/student/grades");
    await p.click(".tour-hint [data-h='go']"); await p.waitForSelector(".tour-card h4");
    await open(p, "/notifications");
    const got = await p.evaluate(() => ({ card: !!document.querySelector(".tour-card"), mask: !!document.querySelector(".tour-mask") }));
    await ctx.close();
    return got;
  },
  // every step of every staff, student and teacher page guide points at something the page has
  "STAFF-11": async () => {
    const out = {};
    for (const role of ["student", "teacher", "office", "leader", "admin"]) {
      const { ctx, p } = await page(role);
      await open(p, "/notifications");
      const tours = await p.evaluate(async (r) => { const { TOURS } = await import("/static/js/core.js");
        return [...TOURS.values()].filter((x) => (!x.roles || x.roles.includes(r)) && typeof x.route === "string" && (x.go || !x.route.replace(/\/:\w+\?/g, "").includes(":")))
          .map((x) => ({ key: x.key, go: x.go || x.route.replace(/\/:\w+\?/g, ""), sels: (typeof x.steps === "function" ? x.steps() : x.steps).map((s) => s.sel).filter(Boolean) })); }, role);
      out[role] = { tours: tours.length, missing: [] };
      for (const x of tours) {
        await open(p, x.go); await sleep(150);
        const seen = await p.evaluate((l) => l.map((s) => !!document.querySelector(s)), x.sels);
        if (!seen.some(Boolean) && x.key !== "teacher.syllabus") out[role].missing.push(x.key);     // its first course has no syllabus yet: no hint there
      }
      await ctx.close();
    }
    return out;
  },
  // the search window and the Radar plan dialog give the focus back
  "LANG-13": async () => {
    const { ctx, p } = await page("teacher");
    await open(p, "/radar");
    await p.focus("#search-btn"); await p.keyboard.press("Enter"); await sleep(200); await p.keyboard.press("Escape"); await sleep(300);
    const search = await focused(p);
    await p.focus("#rd-rows [data-plan]"); await p.keyboard.press("Enter");
    await p.waitForSelector(".modal"); await sleep(300); await p.keyboard.press("Escape"); await sleep(400);
    const plan = await focused(p);
    await ctx.close();
    return { search, plan };
  },
  // the preview of a document the registry cannot state says what is missing, not only that it failed
  "FORM": async () => {
    const got = {};
    for (const lang of ["az", "en", "ru"]) {
      const { ctx, p } = await page("office", { act: "academic_office", view: PHONE, lang });
      await open(p, `/office/request/${X.formless}`);
      await p.click("#a-issue"); await p.waitForSelector(".modal .viewer-stage:not(:has(iframe))");
      got[lang] = await p.innerText(".modal .viewer-stage");
      await ctx.close();
    }
    return got;
  },
  // Escape inside the shown document closes the dialog and the focus returns
  "LANG-11": async () => {
    const { ctx, p } = await page("office", { act: "academic_office" });
    await open(p, "/office/request/1");
    const opener = await p.evaluate(() => { const b = [...document.querySelectorAll("#page button")].find((x) => x.textContent.trim() === "Sənədə bax"); b.focus(); b.click(); return b.textContent.trim(); });
    await p.waitForSelector(".modal iframe:not([hidden])", { timeout: 8000 });
    await sleep(300);
    await p.evaluate(() => { const f = document.querySelector(".modal iframe"); f.focus(); f.contentDocument.body.tabIndex = -1; f.contentDocument.body.focus(); });
    await p.keyboard.press("Escape"); await sleep(400);
    const got = { opener, modal: !!(await p.$(".modal")), focus: await p.evaluate(() => document.activeElement.textContent.trim()) };
    await ctx.close();
    return got;
  },
  // a page of the person's other role says so and opens in it
  "STAFF-7": async () => {
    const { ctx, p } = await page("office");
    await open(p, "/syllabi");
    const button = await p.waitForSelector("[data-act-as='academic_office']", { timeout: 5000 });
    await button.click();
    await p.waitForFunction(() => !document.querySelector("[data-act-as]")); await settled(p);
    const got = { role: (await (await ctx.request.get(base + "/api/bootstrap")).json()).user.role, hash: await p.evaluate(() => location.hash),
      failed: await p.evaluate(() => /yüklənmədi|icazəniz yoxdur/.test(document.querySelector("#page").textContent)) };
    await ctx.close();
    return got;
  },
  // a rubric scaled to the assignment's maximum gives a score that is saved
  "DAY-1": async () => {
    const { ctx, p } = await page("teacher", { lang: "az" });
    await open(p, `/teacher/grade/${X.work}`);
    await p.waitForSelector("#gr-rub input");
    for (const i of [0, 1, 2]) await p.click(`input[name="gr-rub-${i}"][value="${i === 1 ? 1 : 0}"]`);
    const score = await p.inputValue("#gr-score");
    const answer = p.waitForResponse((r) => /\/grade$/.test(r.url()), { timeout: 4000 }).then((r) => r.status()).catch(() => 0);
    await p.click("#gr-save");
    const got = { score, status: await answer };
    await ctx.close();
    return got;
  },
  // the way to one's own ledger, and the legend of an unpublished score
  "DAY-12": async () => {
    const { ctx, p } = await page("student");
    await open(p, "/student/grades");
    const got = await p.evaluate(() => ({ ledger: !!document.querySelector("#page [data-go^='/ledger']"), legend: /hələ dərc olunmayıb/.test(document.querySelector("#page").textContent) }));
    await open(p, "/ledger");
    got.raw = await p.evaluate(() => (document.querySelector("#page").textContent.match(/"(score|status)"|\b(draft|published)\b/g) || []).slice(0, 5));
    await ctx.close();
    return got;
  },
  // the dean's office reads a teacher's grid: in view, in the third person, with nothing to send
  "STAFF-13": async () => {
    const { ctx, p } = await page("office");
    await open(p, "/office/timetable");
    await p.click("[data-grid]"); await p.waitForSelector("#of-grid h2"); await sleep(400);
    const got = await p.evaluate(() => { const h = document.querySelector("#of-grid h2"), r = h.getBoundingClientRect();
      return { inView: r.top >= 0 && r.top < innerHeight, focus: document.activeElement === h, send: !!document.querySelector("#av-confirm"), own: /cüt dərsiniz var/.test(document.querySelector("#of-grid").textContent) }; });
    await ctx.close();
    return got;
  },
  // saving a published item promises no notice
  "LANG-2": async () => {
    const { ctx, p } = await page("leader");
    await open(p, "/staff/news");
    await p.click(`[data-edit="${X.news}"]`); await p.waitForSelector(".modal");
    await p.evaluate(() => [...document.querySelectorAll(".modal button")].find((b) => b.textContent.trim() === "Dərc et").click());
    await sleep(400);
    const got = await p.evaluate(() => [...document.querySelectorAll(".modal")].pop().textContent.replace(/\s+/g, " "));
    await ctx.close();
    return { asked: got };
  },
  // the department head's first crumb is a page the role may open
  "LANG-4": async () => {
    const { ctx, p } = await page("dept_head");
    await open(p, "/teacher/classes");
    await p.click(".crumbs a, .crumbs button"); await p.waitForLoadState("networkidle"); await settled(p);
    const got = await p.evaluate(() => ({ hash: location.hash, failed: /yüklənmədi|icazəniz yoxdur/.test(document.querySelector("#page").textContent) }));
    await ctx.close();
    return got;
  },
  // dates in the reader's form on the pages that printed the stored ones
  "LANG-7": async () => {
    const out = {};
    for (const [role, act, paths] of [["teacher", "", ["/journal", "/qa/1"]], ["office", "academic_office", ["/academic/integrity", "/admin/directory"]], ["student", "", ["/student/attendance", "/qa/1"]]]) {
      const { ctx, p } = await page(role, { act });
      for (const path of paths) {
        await open(p, path);
        for (const tab of path === "/admin/directory" ? ["Semestrlər"] : path === "/academic/integrity" ? ["Köklər"] : [])
          await p.evaluate((w) => [...document.querySelectorAll("#page button")].find((b) => b.textContent.trim().startsWith(w))?.click(), tab);
        await p.waitForLoadState("networkidle"); await sleep(200);
        out[`${role} ${path}`] = await p.evaluate(() => { const s = document.querySelector("#page").innerText;
          return { raw: (s.match(/20\d\d-\d\d-\d\d/g) || []).slice(0, 3), shown: (s.match(/\d\d\.\d\d\.20\d\d/g) || []).length, code: (s.match(/correction#\d+|Mühazirə ·\s*$/gm) || []).slice(0, 3) }; });
      }
      await ctx.close();
    }
    return out;
  },
  // cards have padding, tiles are tiles, a name in a table is not in capitals
  "STAFF-12": async () => {
    const { ctx, p } = await page("admin");
    await open(p, "/apps");
    const pads = await p.evaluate(() => [...document.querySelectorAll("#page .card")].map((c) => (c.querySelector(":scope > .card-b, :scope > .card-h, :scope > .table-wrap, :scope > .list") ? 1 : parseFloat(getComputedStyle(c).paddingLeft))));
    await open(p, "/staff/support");
    const tiles = await p.evaluate(() => ({ v: document.querySelectorAll("#page .stat-v").length, l: document.querySelectorAll("#page .stat-l").length }));
    await ctx.close();
    const o = await page("office");
    await open(o.p, "/staff/office-hours");
    const names = await o.p.evaluate(() => [...document.querySelectorAll("#page .table th[scope='row']")].map((h) => getComputedStyle(h).textTransform));
    await o.ctx.close();
    return { pads, tiles, names: [...new Set(names)] };
  },
  // the Russian Radar table keeps its button inside the card, and a phone's long button is not cut
  "LANG-20": async () => {
    const { ctx, p } = await page("teacher", { lang: "ru" });
    await open(p, "/radar");
    const out = await p.evaluate(() => { const c = document.querySelector("#rd-list").getBoundingClientRect(); return [...document.querySelectorAll("#rd-rows button, #rd-rows .btn")].filter((b) => b.getBoundingClientRect().right > c.right).length; });
    const menu = await p.evaluate(() => [...document.querySelectorAll("#nav .nav-item")].filter((n) => [...n.querySelectorAll("*")].some((x) => getComputedStyle(x).textOverflow === "ellipsis" && x.scrollWidth > x.clientWidth)).map((n) => n.textContent.trim()));
    await ctx.close();
    const m = await page("teacher", { view: PHONE, lang: "ru" });
    await open(m.p, "/teacher/availability");
    const cut = await m.p.evaluate(() => [...document.querySelectorAll("#page .btn")].filter((b) => { const r = b.getBoundingClientRect(); return r.width && (r.left < 0 || r.right > innerWidth) && !b.closest(".table-wrap, [role=region]"); }).map((b) => b.textContent.trim()));
    await m.ctx.close();
    const names = {};                             // every role's menu names are read whole in the language with the longest ones
    for (const role of ["student", "teacher", "dept_head", "office", "academic_office", "leader", "admin"]) {
      const n = await page(role === "academic_office" ? "office" : role, { lang: "ru", act: role === "academic_office" ? role : "" });
      await open(n.p, "/notifications");
      const short = await n.p.evaluate(() => [...document.querySelectorAll("#nav .nav-l")].filter((x) => x.scrollWidth > x.clientWidth + 1).map((x) => x.textContent));
      if (short.length) names[role] = short;
      await n.ctx.close();
    }
    return { out, menu, cut, names };
  },
  // the audit row of undelivered roots says what was not delivered where, in words
  "LANG-15": async () => {
    const got = {};
    for (const lang of ["az", "en", "ru"]) {
      const { ctx, p } = await page("admin", { lang });
      await open(p, "/admin/audit?action=integrity_root_undelivered"); await p.waitForSelector("#audit-rows tbody tr");
      got[lang] = await p.evaluate(() => document.querySelector("#audit-rows tbody tr").cells[4].innerText);
      await ctx.close();
    }
    return got;
  },
  // a new lab document proposes the next free number
  "DAY-10": async () => {
    const { ctx, p } = await page("teacher");
    const docs = (await (await ctx.request.get(`${base}/api/teaching-docs/courses/${X.docs}`)).json()).docs.filter((d) => d.kind === "lab_work");
    await open(p, `/teacher/docs/${X.docs}`);
    await p.click("#td-new"); await p.waitForSelector("#tdn-no", { state: "attached" });
    const got = { used: docs.map((d) => d.lab_no), no: Number(await p.inputValue("#tdn-no")) };
    await ctx.close();
    return got;
  },
  // the administrator teaches nothing: the journal opens on the courses' state
  "STAFF-14": async () => {
    const { ctx, p } = await page("admin");
    await open(p, "/journal");
    const got = await p.evaluate(() => ({ lessons: !!document.querySelector("[data-view='lessons']"), text: /dərsiniz olmayıb/.test(document.querySelector("#page").textContent) }));
    await open(p, "/admin"); await sleep(400);
    got.integrity = await p.evaluate(() => (document.querySelector("#page").innerText.match(/Qiymət dəftərinin qorunması[^]{0,60}/) || [""])[0].replace(/\s+/g, " "));
    await ctx.close();
    return got;
  },
  // the small notes of 2026-12-23: an exam's act asks first, its time is the university's in any browser, an exception has a screen
  "NOTES": async () => {
    const got = { asked: [], status: [] };
    const t = await page("teacher", { view: { ...DESK, timezoneId: "America/New_York" } });
    await open(t.p, `/teacher/course/${X.exams}?tab=exams`);
    await t.p.waitForSelector(`[data-manage="${X.draft}"]`);
    got.time = await t.p.evaluate((id) => document.querySelector(`[data-manage="${id}"]`).closest("tr").cells[1].innerText, X.draft);
    for (const sel of [`[data-open="${X.draft}"]`, `button[data-close="${X.open}"]`]) {
      await t.p.click(sel); await t.p.waitForSelector(".modal");
      got.asked.push(await t.p.evaluate(() => document.querySelector(".modal h1, .modal h2, .modal h3").innerText.trim()));
      await t.p.click(".modal .btn-ghost"); await t.p.waitForSelector(".modal", { state: "detached" });
    }
    const list = await (await t.ctx.request.get(`${base}/api/courses/${X.exams}/exams`)).json();
    got.status = [X.draft, X.open].map((id) => list.find((e) => e.id === id).status);
    await t.ctx.close();
    const a = await page("office", { act: "academic_office" });
    await open(a.p, "/office/exams"); got.academic = await a.p.innerText("#page");
    await open(a.p, "/office"); got.crumb = await a.p.innerText(".crumbs a");
    await a.ctx.close();
    const o = await page("office");
    await open(o.p, "/office/exams"); await o.p.waitForSelector("[data-admit]");
    got.office = await o.p.innerText("#page"); got.admitted = { before: await o.p.locator("[data-admit]").count() };
    await o.p.click("[data-admit]"); await o.p.fill("#ad-reason", "Tibbi arayış təqdim edilib"); await o.p.click(".modal .btn-primary");
    await o.p.waitForSelector("[data-admit]", { state: "detached" });
    got.admitted.after = await o.p.locator("[data-admit]").count();
    got.admitted.roster = (await (await o.ctx.request.get(`${base}/api/exams/${X.open}/manage`)).json()).roster[0].status;
    await o.ctx.close();
    const s = await page("student");
    await open(s.p, "/student/grades");
    got.grades = await s.p.evaluate(() => [...document.querySelectorAll("[data-tour=grades-table] th")].map((x) => x.childNodes[0].textContent.trim()));
    await s.ctx.close();
    got.hidden = {};                                  // how much of the table, the total last, lies off a laptop's screen
    for (const lang of ["az", "en", "ru"]) {
      const l = await page("student", { view: { viewport: { width: 1280, height: 800 } }, lang });
      await open(l.p, "/student/grades");
      got.hidden[lang] = await l.p.evaluate(() => { const w = document.querySelector("[data-tour=grades-table] .table-wrap"); return w.scrollWidth - w.clientWidth; });
      await l.ctx.close();
    }
    return got;
  },
};

(async () => {
  browser = await chromium.launch();
  const out = {}, only = process.argv.slice(4);
  for (const [id, fn] of Object.entries(CHECKS)) if (!only.length || only.includes(id)) try { out[id] = await fn(); } catch (e) { out[id] = { error: String((e && e.stack) || e).slice(0, 900) }; }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })); process.exit(0); });
