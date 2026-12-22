// Messages and office hours in a real browser (Task 52, UI-02, UI-03, UI-05, UI-06; MSA-30, MSA-31), driven by
// tests/integration/test_messaging_page.py:
//   node tests/e2e/messaging.js <base url> '{"teacher_id": <the demo teacher>, "teacher_name": "<a part of the name>", "course": <a course
//     the teacher teaches the demo student's group>, "group": <that group>, "other": "<another student of the group>", "day": "<YYYY-MM-DD>"}'
// UI-02: the student writes from «Yeni mesaj» (a file named like markup, a hostile text and an https link); the teacher,
// with the conversation open, sees the next message within 10 s, «Oxundu» shows under it, the teacher answers and the
// student sees the answer (the receipt then goes: the answer says as much);
// a hidden tab polls nothing and a visible one starts again; the teacher's «Mesajlar» badge rises within 30 s; a draft
// left in the box is nowhere in the page or the browser's storage after signing out, nor for the next account (MSA-30).
// UI-03: from «Siniflərim» the teacher opens the class chat, a student mentions with @ and the list, the teacher hides
// it: its author sees the note, another student «Müəllim gizlətdi». UI-05: the student reports, the academic office's
// «Aç» stays closed without a reason, the copy opens with one, and after the decision the report leaves the list.
// UI-06: the teacher adds a one-off range with three seats, the student books from the conversation's «Qəbula yazıl»
// link, the teacher closes the day, the student sees the reason. At 390 px the list and the conversation do not scroll
// sideways. No script runs from a message or a file name, the CSP logs nothing, no page error. Prints one JSON line.
const { chromium } = require("playwright");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
const VIEWS = { "1280/light": { viewport: { width: 1280, height: 900 } }, "390/light": phone };
const HOSTILE = 'Salam, **müəllim**! <img src=x onerror=window.__x=1> [bura](javascript:window.__x=2) https://aztu.edu.az/kurs?a=1';
const DRAFT = "GIZLI-QARALAMA-7731";
const PDF = Buffer.from("%PDF-1.4\n1 0 obj << >> endobj\n%%EOF\n");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 10000) { const end = Date.now() + ms; for (;;) { let v; try { v = await fn(); } catch { v = false; } if (v || Date.now() > end) return v; await sleep(150); } }

let browser;
const errors = [];
async function signIn(view, role, user) {
  const ctx = await browser.newContext({ ...VIEWS[view] });
  await ctx.addInitScript(() => {
    try { localStorage.setItem("zeka-lang", "az"); localStorage.setItem("zeka-theme", "light"); } catch { /* defaults */ }
    window.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
  });
  for (let i = 0; i < 30; i++) {                             // the demo login allows 30 a minute per client
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role, ...(user ? { user } : {}) } });
    if (r.ok()) break;
    if (r.status() !== 429) throw new Error("login " + r.status());
    await sleep(2500);
  }
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
  if (role === "student") await ctx.request.post(base + "/api/consent", { data: { ai: true } });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${role} pageerror ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/i.test(m.text())) errors.push(`${role} console ${m.text()}`); });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) errors.push(`${role} http ${q.status()} ${q.url().replace(base, "")}`); });
  return { ctx, p };
}
const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))");
const logText = (p) => p.$eval("#dm-log", (l) => l.textContent);
const midOf = (p, text) => p.$$eval("#dm-log .dm", (xs, s) => { const a = xs.reverse().find((x) => x.textContent.includes(s)); return a ? Number(a.dataset.mid) : 0; }, text);
const wide = (p) => p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
async function typeSend(p, text) { await p.fill("#dm-text", text); await p.focus("#dm-text"); await p.keyboard.press("Enter"); }

async function direct(out) {
  const s = await signIn("1280/light", "student");
  const t = await signIn("1280/light", "teacher");
  try {
    await s.p.goto(base + "/#/messages");
    await settled(s.p);
    await s.p.click("#dm-new");
    await s.p.fill("#dm-who", X.teacher_name);
    await s.p.waitForSelector(`[data-start="${X.teacher_id}"]`);
    await s.p.click(`[data-start="${X.teacher_id}"]`);
    await s.p.waitForSelector("#dm-text");
    const cid = Number(s.p.url().match(/messages\/(\d+)/)[1]);
    out.cid = cid;
    await s.p.setInputFiles("#dm-file", { name: "<svg onload=window.__x=3>.pdf", mimeType: "application/pdf", buffer: PDF });
    out.fileUp = await until(() => s.p.$$eval("#dm-up .up-item.done", (xs) => xs.length === 1), 15000);
    await typeSend(s.p, HOSTILE);
    await s.p.waitForSelector("#dm-log .dm.mine");
    // the teacher opens the conversation; the student's next message reaches it by the poll
    await t.p.goto(`${base}/#/messages/${cid}`);
    await t.p.waitForSelector("#dm-log .dm");
    const t0 = Date.now();
    await typeSend(s.p, "İkinci sual: kollokvium nə vaxtdır?");
    out.teacherSaw = await until(async () => (await logText(t.p)).includes("İkinci sual"), 10000);
    out.teacherMs = Date.now() - t0;
    out.seen = await until(() => s.p.$("#dm-seen"), 12000).then((x) => !!x);       // the teacher's page read it
    out.seenInView = await s.p.$eval("#dm-log", (log) => {                          // WALK-MSG-1: not cut off under the fold
      const r = log.querySelector("#dm-seen").getBoundingClientRect(), b = log.getBoundingClientRect();
      return r.top >= b.top - 1 && r.bottom <= b.bottom + 1;
    });
    out.listNames = await s.p.$$eval("#dm-lists a.dm-item", (xs) => xs.map((a) => a.hasAttribute("aria-label")));   // A11Y-2
    await typeSend(t.p, "Cümə günü, saat 10:00-da.");
    out.studentSaw = await until(async () => (await logText(s.p)).includes("Cümə günü"), 10000);
    out.seenAfterAnswer = !!(await s.p.$("#dm-seen"));
    // MSA-31: text, link and file name stay text
    out.scripts = await Promise.all([s.p, t.p].map((p) => p.evaluate(() => window.__x === undefined)));
    out.imgAsText = (await logText(t.p)).includes("<img src=x onerror");
    out.link = await t.p.$eval('#dm-log a[href^="https://aztu.edu.az"]', (a) => ({ rel: a.rel, target: a.target, text: a.textContent, href: a.getAttribute("href") }));
    out.javascriptLinks = await t.p.$$eval("#dm-log a", (xs) => xs.filter((a) => /^javascript:/i.test(a.getAttribute("href") || "")).length);
    out.file = await t.p.$eval("#dm-log .file-chip", (a) => ({ text: a.textContent, href: a.getAttribute("href"), download: a.hasAttribute("download"),
      svg: !!a.querySelector("svg[onload]"), unchecked: a.parentElement.textContent.includes("yoxlanılmayıb") }));
    out.csp = (await Promise.all([s.p, t.p].map((p) => p.evaluate(() => window.__csp)))).flat();
    // a hidden tab asks nothing; shown again, it asks at once
    const polls = [];
    s.p.on("request", (r) => { if (r.url().includes(`/api/messaging/conversations/${cid}?after=`)) polls.push(Date.now()); });
    await sleep(6000);
    out.visiblePolls = polls.length;
    await s.p.evaluate(() => { Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" }); document.dispatchEvent(new Event("visibilitychange")); });
    await sleep(500);
    const n0 = polls.length;
    await sleep(12000);
    out.hiddenPolls = polls.length - n0;
    await s.p.evaluate(() => { Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" }); document.dispatchEvent(new Event("visibilitychange")); });
    out.resumed = await until(() => polls.length > n0 + out.hiddenPolls, 4000);
    // the teacher's badge on another page rises within 30 s
    await t.p.goto(base + "/#/teacher");
    await settled(t.p);
    await sleep(1500);
    await typeSend(s.p, "Nişan üçün mesaj");
    const b0 = Date.now();
    out.badge = await until(() => t.p.$eval('.nav-item [data-badge="messages"]', (b) => !b.classList.contains("hidden") && Number(b.textContent) > 0), 33000);
    out.badgeMs = Date.now() - b0;
    // 390 px: the list, then the conversation full screen, neither scrolls sideways
    const m = await signIn("390/light", "student");
    await m.p.goto(base + "/#/messages");
    await settled(m.p);
    await sleep(900);
    out.phoneList = { wide: await wide(m.p), main: await m.p.$eval("#dm-main", (x) => getComputedStyle(x).display) };
    await m.p.goto(`${base}/#/messages/${cid}`);
    await m.p.waitForSelector("#dm-log .dm");
    await sleep(900);
    out.phoneConv = { wide: await wide(m.p), side: await m.p.$eval("#dm-side", (x) => getComputedStyle(x).display), back: await m.p.isVisible(".dm-back") };
    await m.ctx.close();
    // MSA-30: a draft, then sign out; the page and the browser keep nothing of it, nor for the next account
    await s.p.fill("#dm-text", DRAFT);
    await s.p.click("#user-btn");
    await s.p.click("#logout");
    await s.p.waitForSelector(".login-card");
    const trace = () => s.p.evaluate(async (d) => ({ dom: document.documentElement.outerHTML.includes(d),
      local: JSON.stringify({ ...localStorage }).includes(d), session: JSON.stringify({ ...sessionStorage }).includes(d),
      caches: "caches" in window ? (await caches.keys()).length : 0, idb: indexedDB.databases ? (await indexedDB.databases()).length : 0 }), DRAFT);
    out.afterLogout = await trace();
    await s.ctx.request.post(base + "/api/auth/demo", { data: { role: "teacher" } });
    await s.p.goto(base + "/#/messages");
    await settled(s.p);
    out.nextAccount = await trace();
  } finally {
    await s.ctx.close();
    await t.ctx.close();
  }
}

async function channel(out) {
  const t = await signIn("1280/light", "teacher");
  const s = await signIn("1280/light", "student");
  try {
    await t.p.goto(`${base}/#/teacher/class/${X.course}/${X.group}`);
    await t.p.waitForSelector('a[href^="#/messages/class"]');
    await t.p.click('a[href^="#/messages/class"]');
    await until(async () => /#\/messages\/\d+/.test(t.p.url()) || !!(await t.p.$(".modal [data-o]")), 10000);
    if (!/#\/messages\/\d+/.test(t.p.url())) {                 // not open yet: the dialog with the class already ticked
      out.ticked = await t.p.$$eval(".modal [data-o]:checked", (xs) => xs.length);
      await t.p.click(".modal [data-act='1']");
      await t.p.waitForURL(/#\/messages\/\d+/);
    }
    const ch = Number(t.p.url().match(/messages\/(\d+)/)[1]);
    await t.p.waitForSelector("#dm-log");
    out.tools = { state: !!(await t.p.$("#dm-state")), members: !!(await t.p.$("#dm-members")) };
    await s.p.goto(`${base}/#/messages/${ch}`);
    await s.p.waitForSelector("#dm-text");
    await s.p.click("#dm-text");
    await s.p.keyboard.type(`Sualım var @${X.teacher_name.slice(0, 3)}`);
    out.mentionList = await until(() => s.p.$eval("#dm-mention", (u) => !u.hidden && u.children.length > 0), 5000);
    out.mentionA11y = await s.p.$eval("#dm-text", (x) => x.getAttribute("aria-activedescendant"));
    await s.p.keyboard.press("Enter");
    out.mentionText = await s.p.$eval("#dm-text", (x) => x.value);
    await s.p.keyboard.type("bu tapşırıqda nə nəzərdə tutulur?");
    const req = s.p.waitForRequest((r) => r.url().endsWith(`/conversations/${ch}/messages`) && r.method() === "POST");
    await s.p.keyboard.press("Enter");
    out.mentions = ((await req).postDataJSON() || {}).mentions || [];
    out.teacherSaw = await until(async () => (await logText(t.p)).includes("nəzərdə tutulur"), 10000);
    const mid = await midOf(t.p, "nəzərdə tutulur");
    await t.p.click(`[data-hide="${mid}"]`);
    await t.p.click(".modal [data-act='1']");
    out.teacherSees = await until(() => t.p.$eval(`[data-mid="${mid}"]`, (a) => a.textContent.includes("Müəllim gizlətdi")), 8000);
    out.authorNote = await until(() => s.p.$eval(`[data-mid="${mid}"]`, (a) => a.textContent.includes("Müəllim bu mesajı gizlətdi") && a.textContent.includes("nəzərdə tutulur")), 20000);
    const o = await signIn("1280/light", "student", X.other);
    try {
      await o.p.goto(`${base}/#/messages/${ch}`);
      await o.p.waitForSelector(`[data-mid="${mid}"]`);
      out.otherSees = await o.p.$eval(`[data-mid="${mid}"]`, (a) => ({ hidden: a.textContent.includes("Müəllim gizlətdi"), text: a.textContent.includes("nəzərdə tutulur") }));
    } finally { await o.ctx.close(); }
  } finally {
    await t.ctx.close();
    await s.ctx.close();
  }
}

async function moderation(out) {
  const s = await signIn("1280/light", "student");
  const m = await signIn("1280/light", "academic_office");
  try {
    await s.p.goto(`${base}/#/messages/${out.cid}`);
    await s.p.waitForSelector("#dm-log .dm");
    const mid = await midOf(s.p, "Cümə günü");
    await s.p.click(`[data-report="${mid}"]`);
    await s.p.check('.modal input[name="reason"][value="spam"]');
    const res = s.p.waitForResponse((r) => r.url().endsWith(`/messages/${mid}/report`));
    await s.p.click(".modal [data-act='1']");
    const r = await res;
    out.reported = r.status();
    const rid = (await r.json()).id;
    await m.p.goto(base + "/#/staff/messages/reports");
    await m.p.waitForSelector("#rep-table");
    out.listText = (await m.p.$eval("#rep-table", (x) => x.textContent)).includes("Cümə günü");
    await m.p.click(`a[href="#/staff/messages/reports/${rid}"]`);
    await m.p.waitForSelector("#rep-open");
    out.closedWithout = await m.p.$eval("#rep-open", (b) => b.disabled);
    await m.p.fill("#rep-reason", "qısa");
    out.closedShort = await m.p.$eval("#rep-open", (b) => b.disabled);
    await m.p.fill("#rep-reason", "Tələbənin spam şikayətinin yoxlanması");
    out.openWith = !(await m.p.$eval("#rep-open", (b) => b.disabled));
    await m.p.click("#rep-open");
    await m.p.waitForSelector("#rep-copy-h");
    out.copy = (await m.p.$eval(".dm-copy", (x) => x.textContent)).includes("Cümə günü");
    await m.p.click("#rep-decide");
    await m.p.waitForURL(/#\/staff\/messages\/reports$/);
    await settled(m.p);
    out.left = !(await m.p.$(`a[href="#/staff/messages/reports/${rid}"]`));
  } finally {
    await s.ctx.close();
    await m.ctx.close();
  }
}

async function officeHours(out) {
  const t = await signIn("1280/light", "teacher");
  const s = await signIn("1280/light", "student");
  try {
    await t.p.goto(base + "/#/office-hours");
    await t.p.waitForSelector("[data-add]");
    await t.p.selectOption("[name=kind]", "once");
    await t.p.fill("[name=day]", X.day);
    await t.p.fill("[name=start]", "15:00");
    await t.p.fill("[name=end]", "16:00");
    await t.p.selectOption("[name=slot_min]", "30");
    await t.p.fill("[name=capacity]", "3");
    await t.p.fill("[name=place]", "EK-305");
    const added = t.p.waitForResponse((r) => r.url().endsWith("/api/office-hours") && r.request().method() === "POST");
    await t.p.click("[data-add]");
    out.added = (await added).status();
    // the student comes from the conversation's «Qəbula yazıl»
    await s.p.goto(`${base}/#/messages/${out.cid}`);
    await s.p.waitForSelector(`a[href="#/office-hours?teacher=${X.teacher_id}"]`);
    await s.p.click(`a[href="#/office-hours?teacher=${X.teacher_id}"]`);
    const slot = `[data-slot*="|${X.day}|15:00"]`;
    await s.p.waitForSelector(slot);
    out.seats = await s.p.$eval(slot, (b) => b.textContent.replace(/\s+/g, " ").trim());
    await s.p.click(slot);
    await s.p.fill(".modal [name=topic]", "Kurs işi");
    await s.p.click(".modal [data-act='1']");
    out.booked = await until(async () => (await s.p.textContent("#page")).includes("Gözlənilir"), 8000);
    // the student's cancel dialog: its two buttons say different things; dismissed, the booking stays
    await s.p.click("[data-cancel]");
    await s.p.waitForSelector(".modal [data-act='1']");
    out.cancelButtons = await s.p.$$eval(".modal [data-act]", (xs) => xs.map((b) => b.textContent.trim()));
    await s.p.click(".modal [data-act='0']");
    await s.p.waitForSelector(".modal", { state: "detached" });
    // the teacher closes the day with a reason; the student sees it
    await t.p.reload();
    await t.p.waitForSelector("[data-close]");
    await t.p.fill("[name=close_day]", X.day);
    await t.p.fill("[name=close_reason]", "Kafedra iclası");
    await t.p.click("[data-close]");
    await t.p.click(".modal [data-act='1']");
    out.closed = await until(async () => (await t.p.textContent("#page")).includes("Kafedra iclası"), 8000);
    await s.p.reload();
    await settled(s.p);
    const page = await s.p.textContent("#page");
    out.reason = { teacher: page.includes("Müəllim ləğv edib"), reason: page.includes("Kafedra iclası") };
  } finally {
    await t.ctx.close();
    await s.ctx.close();
  }
}

(async () => {
  const out = {};
  browser = await chromium.launch();
  const each = async (key, fn) => { const o = (out[key] = {}); try { await fn(o); } catch (e) { o.error = String((e && e.stack) || e); } };
  try {
    await each("direct", async (o) => { await direct(o); out.cid = o.cid; });
    await each("channel", channel);
    await each("moderation", async (o) => { o.cid = out.cid; await moderation(o); });
    await each("office", async (o) => { o.cid = out.cid; await officeHours(o); });
  } finally {
    await browser.close();
  }
  out.errors = errors;
  console.log(JSON.stringify(out));
})().catch((e) => console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })));
