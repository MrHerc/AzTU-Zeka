// "My work" in a real browser (Task 50, CW-13; SA-15, SA-19, SA-42), driven by tests/integration/test_classwork_page.py:
//   node tests/e2e/classwork.js <base url> '{"work": <assignment>, "xss": <assignment>, "file": <a classwork file of the student>, "title": "...",
//                                            "typed": <a returned assignment with a rubric>}'
// (title: an open assignment due this week, never handed in here; work: the one the browser hands in)
// At 1280 and 390 px, in the light and the dark theme: the menu (and the phone's bottom bar) has «İşlərim»; the home page
// shows this week's deadlines; the schedule shows a deadline under its day; the list shows the assignment; on its page
// two files are uploaded with their progress, labelled "not scanned" and handed in, and the version shows them; no
// horizontal scroll at 390 px. Then: a title with markup is shown as text; a classwork file can be neither a service
// worker nor a page in a frame. CR-ACC-1 ("typed": a returned assignment whose title, rubric, feedback and comments are
// spelled like catalogue keys): its page in az, en and ru at 1440x900 and 390x844 shows that text as typed, its labels in
// the reader's language, and the boxes of the page's parts inside the window; CR-ACC-2: so does a gone assignment's
// page, its 404 message in the reader's language. SHOTS=<folder> keeps a screenshot of each
// page. Prints one JSON line: { <check>: {...} | {error} }.
const fs = require("fs");
const path = require("path");
const os = require("os");
const { chromium } = require("playwright");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const SHOTS = process.env.SHOTS || "";
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
const VIEWS = { "1280/light": { viewport: { width: 1280, height: 900 } }, "1280/dark": { viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  "390/light": phone, "390/dark": { ...phone, colorScheme: "dark" } };
const SIZES = { 1440: { viewport: { width: 1440, height: 900 } }, 390: { ...phone, viewport: { width: 390, height: 844 } } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 10000) { const end = Date.now() + ms; for (;;) { const v = await fn(); if (v || Date.now() > end) return v; await sleep(100); } }

let browser;
const errors = [];
async function student(view, lang = "az") {
  const ctx = await browser.newContext({ ...(VIEWS[view] || SIZES[view]) });
  await ctx.addInitScript(([dark, lg]) => {
    try { localStorage.setItem("zeka-lang", lg); localStorage.setItem("zeka-theme", dark ? "dark" : "light"); } catch { /* defaults */ }
  }, [String(view).endsWith("dark"), lang]);
  const r = await ctx.request.post(base + "/api/auth/demo", { data: { role: "student" } });
  if (!r.ok()) throw new Error("login " + r.status());
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: ["student"] } });
  await ctx.request.post(base + "/api/consent", { data: { ai: true } });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${view} pageerror ${e.message}`));
  // the refused service worker of the safety check logs its own error: that refusal is what is checked
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|unsupported MIME type/i.test(m.text())) errors.push(`${view} console ${m.text()}`); });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) errors.push(`${view} http ${q.status()} ${q.url().replace(base, "")}`); });
  return { ctx, p };
}
const shot = async (p, name) => { if (SHOTS) await p.screenshot({ path: path.join(SHOTS, name.replace(/\//g, "-") + ".png"), fullPage: true }); };
const wide = (p) => p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);

async function view(name) {
  const { ctx, p } = await student(name);
  const out = {};
  try {
    await p.goto(base + "/#/student");
    await p.waitForSelector("#today-card .wk-list", { timeout: 15000 });
    out.homeCard = await p.$$eval("#today-card .wk-line b", (xs, t) => xs.some((x) => x.textContent.trim() === t), X.title);
    out.menu = await p.$$eval(name.startsWith("390") ? ".bottom-nav a, #nav .nav-item" : "#nav .nav-item", (xs) => xs.map((x) => x.dataset.path).includes("/student/work"));
    if (name.startsWith("390")) out.bottom = await p.$$eval(".bottom-nav a", (xs) => xs.map((x) => x.dataset.path).includes("/student/work"));
    out.homeWide = await wide(p);
    await shot(p, `home-${name}`);
    await p.goto(base + "/#/student/schedule");
    await p.waitForSelector(".week");
    out.schedule = await until(() => p.$$eval("[data-deadlines] .wdue b", (xs, t) => xs.some((x) => x.textContent.trim() === t), X.title));
    await shot(p, `schedule-${name}`);
    await p.goto(base + "/#/student/work");
    await p.waitForSelector(".work-tabs");
    out.listed = await until(() => p.$$eval(".work-row b", (xs, t) => xs.some((x) => x.textContent.trim() === t), X.title));
    out.listWide = await wide(p);
    await shot(p, `work-${name}`);
    await p.goto(base + `/#/student/work/${X.work}`);
    await p.waitForSelector("#wf-pick");
    out.pageWide = await wide(p);
    await shot(p, `assignment-${name}`);
    if (name === "1280/light" || name === "390/dark") {        // hand two files in, once per width
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "cw-"));
      const pdf = "%PDF-1.4\n" + "1 0 obj << >> endobj\n".repeat(4000) + "%%EOF\n";
      const files = ["hesabat.pdf", "kod.py"].map((n, i) => { const f = path.join(dir, n); fs.writeFileSync(f, i ? "print('salam')\n" : pdf); return f; });
      const answered = [];
      p.on("response", (q) => { if (q.url().includes("/api/classwork/files")) answered.push(q.status()); });
      out.kept = await p.$$eval("#wf-files .up-item.kept", (xs) => xs.length);      // the last version's files, offered again
      while (await p.$("[data-unkeep]")) await p.click("[data-unkeep]");
      await p.setInputFiles("#wf-pick", files);
      out.uploaded = await until(() => p.$$eval("#wf-files .up-item.done", (xs) => xs.length === 2), 20000);
      out.labels = await p.$$eval("#wf-files .up-item.done .badge", (xs) => xs.map((x) => x.textContent.trim()));
      out.warned = await p.$$eval("#wf-files .up-item.done", (xs) => xs.map((x) => x.textContent.includes("antivirus")));
      out.uploadStatuses = [...answered];
      // CW-LA-02: each outcome is said in the live region that stays, a refused file too
      out.liveDone = await p.$eval("#wf-live", (x) => x.textContent);
      const macro = path.join(dir, "kitab.docm");
      fs.writeFileSync(macro, "PK\u0003\u0004");
      await p.setInputFiles("#wf-pick", [macro]);
      await until(() => p.$("#wf-files .up-item.err"), 15000);
      out.liveRefused = await p.$eval("#wf-live", (x) => x.textContent);
      await p.click("#wf-files .up-item.err [data-drop]");
      await p.fill("#wf-text", "Hesabat əlavə olunub.");
      const versions = await p.$$eval(".version", (xs) => xs.length);     // the page drawn again after the hand-in, not the one before
      await p.click("#wf-send");
      out.handedIn = await until(() => p.$$eval(".version", (xs, n) => xs.length === n + 1 && xs[0].querySelectorAll(".file-chip").length === 2, versions), 15000);
      out.version = await p.$$eval(".version b", (xs) => xs.map((x) => x.textContent.trim())[0]);
      // CW-LA-01: a comment sent from the keyboard keeps the focus in its field and the thread's live region in place
      await p.waitForSelector("#th-list");
      await p.$eval("#th-list", (x) => { x.dataset.mark = "kept"; });
      const before = await p.$$eval("#th-list .comment", (xs) => xs.length);
      await p.fill("#th-body", `Sualım: üçüncü məsələ (${name})`);
      await p.focus("#th-form button");
      await p.keyboard.press("Enter");
      out.commentShown = await until(() => p.$$eval("#th-list .comment", (xs, n) => xs.length === n + 1 && xs[n].textContent.includes("üçüncü məsələ"), before));
      out.commentFocus = await p.evaluate(() => document.activeElement && document.activeElement.id);
      out.threadKept = await p.$eval("#th-list", (x) => x.dataset.mark === "kept");
      await shot(p, `handed-in-${name}`);
      fs.rmSync(dir, { recursive: true, force: true });
    }
  } finally { await ctx.close(); }
  return out;
}

async function safety() {
  const { ctx, p } = await student("1280/light");
  const out = {};
  try {
    await p.goto(base + "/#/student/work");
    await p.waitForSelector(".work-tabs");
    out.xssText = await until(() => p.$$eval(".work-row b", (xs) => xs.some((x) => x.textContent.includes("<img src=x onerror="))));
    await p.goto(base + `/#/student/work/${X.xss}`);
    await p.waitForSelector("#wf-pick");
    await p.waitForSelector("#thread .comment");
    out.xssPage = await p.evaluate(() => ({ title: document.querySelector(".page-head h1").textContent, imgs: document.querySelectorAll("#page img[src='x']").length,
      ran: !!window.__pwned, comment: document.querySelector("#thread .comment p").textContent }));
    out.worker = await p.evaluate(async (id) => {
      try { await navigator.serviceWorker.register(`/api/classwork/files/${id}`); return "registered"; } catch (e) { return "refused"; }
    }, X.file);
    out.frame = await p.evaluate(async (id) => {
      const f = document.createElement("iframe");
      f.src = `/api/classwork/files/${id}`;
      document.body.appendChild(f);
      await new Promise((r) => setTimeout(r, 1500));
      let doc = null;
      try { doc = f.contentDocument && f.contentDocument.body ? f.contentDocument.body.innerHTML : null; } catch { doc = "blocked"; }
      return { ran: !!window.__pwned, doc };
    }, X.file);
  } finally { await ctx.close(); }
  return out;
}

// CR-ACC-1: the returned assignment's page in one language at one size: what is shown and where (boxes in CSS px)
async function typed(size, lang) {
  const { ctx, p } = await student(size, lang);
  try {
    await p.goto(base + `/#/student/work/${X.typed}`);
    await p.waitForSelector(".rub-table");
    await p.waitForSelector("#thread .comment");
    await sleep(300);
    await shot(p, `typed-${lang}-${size}`);
    const out = await p.evaluate(() => {
      const box = (x) => { const r = x.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
      const text = (x) => x.textContent.trim();
      const shown = (x) => x.innerText.trim();             // as rendered: a text-transform shows here (round 2, problem 2)
      const wrap = document.querySelector(".rub-table").closest(".table-wrap");
      const result = document.querySelector("#res-h").closest("section");
      return {
        title: text(document.querySelector(".page-head h1")),
        criteria: [...document.querySelectorAll(".rub-table tbody th[scope=row] > span.small")].map(shown),
        criterionText: [...document.querySelectorAll(".rub-table tbody th[scope=row] > .tiny")].map(shown),
        levels: [...document.querySelectorAll(".rub-levels")].map((ul) => [...ul.children].map((li) => shown(li.querySelector(":scope > span.small")))),
        feedback: text(result.querySelector("p.small.pre-wrap")),
        body: text(document.querySelector("#as-h").closest("section").querySelector("p.pre-wrap")),
        comments: [...document.querySelectorAll("#thread .comment p")].map(text),
        chosen: [...document.querySelectorAll(".rub-chosen .badge")].map(text),
        state: text(document.querySelector(".page-head .badge")),
        rubricHead: text(document.querySelector("#rub-h")),
        vw: document.documentElement.clientWidth,
        scrolls: document.documentElement.scrollWidth > window.innerWidth + 1,
        boxes: { title: box(document.querySelector(".page-head h1")), rubric: box(document.querySelector("#rub-h").closest("section")), wrap: box(wrap),
          result: box(result), thread: box(document.querySelector("#th-h").closest("section")) },
        wrapScrolls: wrap.scrollWidth > wrap.clientWidth + 1,
        region: { tab: wrap.getAttribute("tabindex"), role: wrap.getAttribute("role"), name: wrap.getAttribute("aria-label") || "" },
        levelBoxes: [...document.querySelectorAll(".rub-levels")].map((ul) => [...ul.children].map(box)),
      };
    });
    out.gone = await gone(p, "/#/student/work/99999999", `gone-work-${lang}-${size}`);
    return out;
  } finally { await ctx.close(); }
}

// CR-ACC-2: a page whose object is gone, in the reader's language: its title, the server's 404 message and the way back
async function gone(p, hash, name) {
  await p.goto(base + hash);
  await p.waitForSelector(".empty #back-page");
  await sleep(300);                                   // past the page's view transition (0.18 s)
  await shot(p, name);
  return p.evaluate(() => {
    const box = (x) => { const r = x.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
    const back = document.querySelector("#back-page"), e = back.closest(".empty"), title = e.querySelector("b"), message = e.querySelector(".small");
    return { title: title.textContent.trim(), message: message.textContent.trim(), back: back.textContent.trim(), vw: document.documentElement.clientWidth,
      scrolls: document.documentElement.scrollWidth > window.innerWidth + 1, boxes: { title: box(title), message: box(message), back: box(back) } };
  });
}

(async () => {
  browser = await chromium.launch();
  const out = {};
  for (const name of Object.keys(VIEWS)) {
    try { out[name] = await view(name); } catch (e) { out[name] = { error: String((e && e.stack) || e) }; }
  }
  try { out.safety = await safety(); } catch (e) { out.safety = { error: String((e && e.stack) || e) }; }
  if (X.typed) {
    for (const lang of ["az", "en", "ru"]) {
      for (const size of Object.keys(SIZES)) {
        try { out[`typed/${lang}/${size}`] = await typed(size, lang); } catch (e) { out[`typed/${lang}/${size}`] = { error: String((e && e.stack) || e) }; }
      }
    }
  }
  out.errors = errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch(async (e) => {
  process.stdout.write(JSON.stringify({ fatal: String((e && e.stack) || e) }) + "\n");
  if (browser) await browser.close();
});
