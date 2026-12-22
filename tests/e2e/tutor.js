// The AI tutor's screens in a real browser (Task 51, batch D: T-31, T-32, T-33; SA-T11, SA-T31), driven by
// tests/integration/test_tutor_page.py:
//   node tests/e2e/tutor.js <base url> '{"course": <id>, "few": <a course with fewer than five askers>, "slides": "<a question the
//            slide deck answers>", "hint": "<an open assignment's text>", "hostile": {"id": <material>, "anchor": "<its section's anchor>"},
//            "names": ["<a student's full name>", ...]}'
// student (1280): a stored answer's code block (language label, «Kopyala» copies the code) and formulas (MathML); an explanation
// with its check question; a cited slide in the source panel («Slayd N» and the section path), «Materialda aç» scrolled and
// focused on that section, Escape giving the focus back; rate, copy, forward to the teacher, «Yeni söhbət»; a question about
// an open assignment answered with hints only and the assignment named; a teacher's lock shown with its reason; a hostile
// section title opened by its anchor without markup. teacher (1280): the insights tab (no student's name, «5-dən az»), a
// course with too few askers, the term lines saved. admin (1280): no key field, the budget bar's percent after a save, the
// change in the audit log. Then the three screens at 390 px, light and dark: no horizontal scroll, the source as a sheet.
// Prints one JSON line: { <check>: {...} | {error} }.
const { chromium } = require("playwright");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
const VIEWS = { "1280/light": { viewport: { width: 1280, height: 900 } }, "390/light": phone, "390/dark": { ...phone, colorScheme: "dark" } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 10000) { const end = Date.now() + ms; for (;;) { const v = await fn(); if (v || Date.now() > end) return v; await sleep(100); } }

let browser;
const errors = [];
async function signIn(view, role) {
  const ctx = await browser.newContext({ ...VIEWS[view], reducedMotion: "reduce" });
  await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: base });
  await ctx.addInitScript((dark) => {
    try { localStorage.setItem("zeka-lang", "az"); localStorage.setItem("zeka-theme", dark ? "dark" : "light"); } catch { /* defaults */ }
  }, view.endsWith("dark"));
  for (let i = 0; i < 30; i++) {                             // the demo login allows 30 a minute per client
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role } });
    if (r.ok()) break;
    if (r.status() !== 429) throw new Error("login " + r.status());
    await sleep(2500);
  }
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
  if (role === "student") await ctx.request.post(base + "/api/consent", { data: { ai: true } });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${view} ${role} pageerror ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/i.test(m.text())) errors.push(`${view} ${role} console ${m.text()}`); });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) errors.push(`${view} http ${q.status()} ${q.url().replace(base, "")}`); });
  return { ctx, p };
}
const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))");
const wide = (p) => p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth > 1);
const active = (p) => p.evaluate(() => { const a = document.activeElement; return a ? (a.id || a.className || a.tagName) : ""; });
const clip = (p) => p.evaluate(() => navigator.clipboard.readText());
const answers = (p) => p.$$eval("#cs .msg.ai[data-id]", (ns) => ns.length);

// Clicks the last answer's first citation chip; answers the dialogs then open, the chunk fetches (the cited section's own
// one, and any by the citation's number, which is not a chunk id), and whether `where` shows the chip's section.
async function chip(p, where) {
  const chunks = [];
  const seen = (q) => { if (q.url().includes("/api/source/chunk/")) chunks.push(q.url().replace(base, "")); };
  p.on("request", seen);
  const sel = "#cs .msg.ai:last-of-type .src-list .src";
  const [n, heading] = await p.$eval(sel, (b) => [b.querySelector("b").textContent, b.querySelector(".ellipsis").textContent.split(" · ").slice(1).join(" · ")]);
  await p.click(sel);
  await p.waitForSelector(`${where} .src-heading`);
  await sleep(1000);                                         // a second handler's dialog and fetch would be here by now
  p.off("request", seen);
  return {
    dialogs: await p.$$eval(".modal-back:not(.closing) .modal", (ns) => ns.map((n) => n.className.trim())),
    fetches: chunks.length, byNumber: chunks.filter((u) => u.endsWith(`/chunk/${n}`)).length, shown: (await p.textContent(`${where} .src-heading`)).includes(heading),
  };
}

async function ask(p, text, mode) {
  if (mode) await p.click(`[data-mode="${mode}"]`);
  await p.waitForSelector("#inp:not([disabled])");
  const n = await answers(p);
  await p.fill("#inp", text);
  await p.press("#inp", "Enter");
  await until(async () => (await answers(p)) > n && !(await p.$("#typing")), 15000);
  await sleep(1600);                                         // the typing effect ends, the full answer is drawn again
}

async function student() {
  const out = {};
  const { ctx, p } = await signIn("1280/light", "student");
  try {
    await p.goto(`${base}/#/student/tutor/${X.course}`);
    await settled(p);
    await p.waitForSelector("#cs .msg.ai .code-block");
    // a stored answer with code and formulas (T-31, SA-T31)
    out.codeLabel = await p.textContent("#cs .code-block .code-lang");
    out.codeRegion = await p.$eval("#cs .code-block pre", (n) => [n.getAttribute("tabindex"), n.getAttribute("role"), !!n.getAttribute("aria-label")]);
    await p.click("#cs .code-block [data-code-copy]");
    await sleep(300);
    out.codeCopied = await clip(p);
    out.math = await p.$$eval("#cs math", (ns) => ns.length);
    out.mfrac = !!(await p.$("#cs math mfrac"));
    // an explanation and its check question
    await ask(p, "Om qanunu nədir?", "explain");
    out.check = !!(await p.$("#cs .msg.ai:last-of-type .check-card [data-skip]"));
    // the slide deck's answer: the source panel names the slide and the section path
    await ask(p, X.slides, "explain");
    await p.waitForSelector("#src .src-heading");
    await until(async () => (await p.$("#src [data-open-mat]")) !== null, 8000);
    out.place = (await p.$("#src .src-place")) ? await p.textContent("#src .src-place") : "";
    out.path = (await p.$("#src .src-path")) ? await p.textContent("#src .src-path") : "";
    await p.click("#src [data-open-mat]");
    await p.waitForSelector(".mat-dialog .mat-hit");
    await sleep(300);
    out.opened = await p.evaluate(() => { const h = document.querySelector(".mat-dialog .mat-hit"); return { focused: document.activeElement === h, heading: h.querySelector("b").textContent }; });
    await p.keyboard.press("Escape");
    await sleep(400);
    out.backTo = await p.evaluate(() => (document.activeElement && document.activeElement.hasAttribute("data-open-mat")) || false);
    // ACC-T1: the answer's citation chip shows its own section in the panel and opens nothing else (no «Mənbə» dialog,
    // no chunk fetched by the citation's number)
    out.chip = await chip(p, "#src");
    // rate, copy, forward
    const last = "#cs .msg.ai:last-of-type";
    await p.click(`${last} [data-rate="1"]`);
    await sleep(400);
    out.rated = await p.getAttribute(`${last} [data-rate="1"]`, "aria-pressed");
    await p.click(`${last} [data-copy]`);
    await sleep(300);
    out.copied = (await clip(p)).length > 20;
    await p.click(`${last} [data-forward]`);
    await p.waitForSelector(".modal #fq");
    await p.click('.modal [data-act="1"]');
    out.forwarded = !!(await p.waitForSelector(".toast.ok span >> text=Sual müəllimə göndərildi"));
    // a question about the open assignment: hints only, the assignment named
    await ask(p, X.hint, "explain");
    out.hint = await p.$eval(`${last}`, (n) => ({ note: !!n.querySelector(".hint-only[role=note]"), task: (n.querySelector(".hint-task") || {}).textContent || "",
      badge: !!n.querySelector(".msg-meta .b-violet") }));
    // «Yeni söhbət»: the confirmation says the day's limit stays; the chat is empty afterwards
    await p.click("#clear");
    await p.waitForSelector(".modal p");
    out.clearText = await p.textContent(".modal p");
    await p.click('.modal [data-act="1"]');
    await p.waitForSelector("#cs .welcome");
    out.cleared = true;
    // a teacher's lock: the reason, the composer closed, the history readable
    const t = await browser.newContext();
    await t.request.post(base + "/api/auth/demo", { data: { role: "teacher" } });
    const co = await (await t.request.get(`${base}/api/courses/${X.course}`)).json();
    const put = await t.request.put(`${base}/api/courses/${X.course}/tutor`, { data: { modes: co.modes, rules: co.tutor_rules, locked: true } });
    if (!put.ok()) throw new Error(`lock: ${put.status()} ${await put.text()}`);
    try {
      await p.reload();
      await settled(p);
      await p.waitForSelector("#blocked .chat-locked[role=status]");
      out.locked = { reason: await p.getAttribute("#blocked .chat-locked", "data-reason"), disabled: await p.$eval("#inp", (n) => n.disabled) };
    } finally {
      await t.request.put(`${base}/api/courses/${X.course}/tutor`, { data: { modes: co.modes, rules: co.tutor_rules, locked: false } });
      await t.close();
    }
    // SA-T11: a section whose title is markup opens by its anchor, the title stays text
    await p.evaluate(async ([mid, anchor]) => { const m = await import("/static/js/chat.js"); await m.openMaterial(mid, { anchor }); }, [X.hostile.id, X.hostile.anchor]);
    await p.waitForSelector(".mat-dialog .mat-hit");
    out.hostile = await p.evaluate(() => ({ pwned: !!window.__pwned, imgs: document.querySelectorAll(".mat-dialog img").length,
      heading: document.querySelector(".mat-dialog .mat-hit b").textContent }));
    return out;
  } finally {
    await ctx.close();
  }
}

async function teacher() {
  const out = {};
  const { ctx, p } = await signIn("1280/light", "teacher");
  try {
    await p.goto(`${base}/#/teacher/course/${X.course}?tab=insights`);
    await settled(p);
    await p.waitForSelector("#tab [data-tour=ins-stats]");
    const text = await p.textContent("#tab");
    out.fewBadge = text.includes("5-dən az");
    out.names = X.names.filter((n) => text.includes(n));
    out.sections = await p.$$eval("#tab .card-h h3", (ns) => ns.map((n) => n.textContent.trim()));
    out.notProof = text.includes("Bu say pozuntu sübutu deyil");
    await p.goto(`${base}/#/teacher/course/${X.few}?tab=insights`);
    await settled(p);
    await p.waitForSelector("#tab .card");
    out.fewPage = (await p.textContent("#tab")).includes("5-dən az tələbə istifadə edib");
    await p.goto(`${base}/#/teacher/course/${X.course}?tab=tutor`);
    await settled(p);
    await p.fill("#terms", "tutum = kondensatorun tutumu, C");
    await p.click("#save");
    await p.waitForSelector(".toast.ok");
    await p.reload();
    await settled(p);
    out.terms = await p.inputValue("#terms");
    return out;
  } finally {
    await ctx.close();
  }
}

async function admin() {
  const out = {};
  const { ctx, p } = await signIn("1280/light", "admin");
  try {
    await p.goto(`${base}/#/admin/ai`);
    await settled(p);
    await p.waitForSelector("#ai-save");
    out.keyField = await p.$$eval("input", (ns) => ns.filter((n) => n.type === "password" || /key|açar/i.test(n.id + n.name)).length);
    out.pctBefore = await p.textContent("#ai-pct");
    await p.fill("#ai-monthly_budget", "10");
    await p.fill("#ai-course_daily", "40");
    await p.click("#ai-save");
    await p.waitForSelector(".toast.ok");
    await until(async () => /%/.test(await p.textContent("#ai-pct")), 5000);
    out.pctAfter = await p.textContent("#ai-pct");
    out.bar = !!(await p.$("[data-ai=usage] .progress, [data-ai=usage] [role=progressbar]"));
    await p.goto(`${base}/#/admin/audit`);
    await settled(p);
    await sleep(500);
    out.audited = (await p.textContent("#page")).includes("AI ayarları dəyişdi");
    return out;
  } finally {
    await ctx.close();
  }
}

async function phoneView(view) {
  const out = {};
  for (const [role, path] of [["student", `/#/student/tutor/${X.course}`], ["teacher", `/#/teacher/course/${X.course}?tab=insights`], ["admin", "/#/admin/ai"]]) {
    const { ctx, p } = await signIn(view, role);
    try {
      await p.goto(base + path);
      await settled(p);
      await sleep(800);
      if (role === "student") {
        await ask(p, X.slides, "explain");
        out.chip = await chip(p, ".src-sheet");
        out.sheet = true;
        out.sheetOpen = !!(await p.$(".src-sheet [data-open-mat]"));
        out.wideSheet = await wide(p);
        await p.keyboard.press("Escape");
        await sleep(300);
        // WALK-T1: on a phone the page scrolls, not the chat: a second answer must start above the fixed composer
        await ask(p, X.slides);                                     // still the explain mode
        out.answerSeen = await p.evaluate(() => {
          const a = [...document.querySelectorAll("#cs .msg.ai")].at(-1).getBoundingClientRect();
          const c = document.querySelector(".composer").getBoundingClientRect();
          return a.top >= 0 && a.top < c.top;
        });
      }
      out[role] = { wide: await wide(p), focus: await active(p) };
    } finally {
      await ctx.close();
    }
  }
  return out;
}

(async () => {
  const out = {};
  browser = await chromium.launch();
  const each = async (key, fn) => { try { out[key] = await fn(); } catch (e) { out[key] = { error: String((e && e.stack) || e) }; } };
  try {
    await each("student", student);
    await each("teacher", teacher);
    await each("admin", admin);
    for (const v of ["390/light", "390/dark"]) await each(v, () => phoneView(v));
  } finally {
    await browser.close();
  }
  out.errors = errors;
  console.log(JSON.stringify(out));
})().catch((e) => console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })));
