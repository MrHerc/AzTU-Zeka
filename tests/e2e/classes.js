// «Siniflərim» in a real browser (Task 50, CW-23; SA-19, SA-42), driven by tests/integration/test_classes_page.py:
//   node tests/e2e/classes.js <base url> '{"course": <id>, "group": <id>, "students": [<username>, <username>], "big": <assignment of the whole course>,
//                                          "component": "<a component of the course>", "typed": {"id": <a returned assignment with a rubric>, "student": <id>}}'
// The flow, at 1280 px: the teacher opens the class from its card and sets an assignment in the form (a title with markup,
// a file, the class as its target); the dialog closed with Escape gives the focus back to its button; two students hand in
// (through the API); on the grading page the teacher scores both with J/K and Ctrl+Enter only; «Hamısını qaytar» returns
// them; a student sees the score; «Xatırlat» reminds the one student ticked on the whole stream's status page and the
// next dialog starts with that student unticked. Then each screen at 1280 and 390 px in the light and the dark theme: no horizontal scroll
// (the 120-student status page too), every scrolling table a named, focusable region, no page error. CR-ACC-1
// ("typed"): the grading page of a returned work whose title, rubric, text, feedback and comments are spelled like
// catalogue keys, in az, en and ru at 1440x900 and 390x844: the text as typed, the labels in the reader's language, the
// boxes inside the window; CR-ACC-2: a gone class's page too, its 404 message in the reader's language. SHOTS=<folder>
// keeps a screenshot of each. Prints one JSON line: { <check>: {...} | {error} }.
const path = require("path");
const { chromium } = require("playwright");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const SHOTS = process.env.SHOTS || "";
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
const VIEWS = { "1280/light": { viewport: { width: 1280, height: 900 } }, "1280/dark": { viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  "390/light": phone, "390/dark": { ...phone, colorScheme: "dark" } };
const SIZES = { 1440: { viewport: { width: 1440, height: 900 } }, 390: { ...phone, viewport: { width: 390, height: 844 } } };
const TITLE = "<b>Om</b> qanunu & <img src=x onerror=window.__pwned=1>";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 10000) { const end = Date.now() + ms; for (;;) { const v = await fn(); if (v || Date.now() > end) return v; await sleep(100); } }

let browser;
const errors = [];
async function signIn(view, role, user, lang = "az") {
  const ctx = await browser.newContext({ ...(VIEWS[view] || SIZES[view]) });
  await ctx.addInitScript(([dark, lg]) => {
    try { localStorage.setItem("zeka-lang", lg); localStorage.setItem("zeka-theme", dark ? "dark" : "light"); } catch { /* defaults */ }
  }, [String(view).endsWith("dark"), lang]);
  for (let i = 0; i < 30; i++) {                             // the demo login allows 30 a minute per client
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role, ...(user ? { user } : {}) } });
    if (r.ok()) break;
    if (r.status() !== 429) throw new Error("login " + r.status());
    await sleep(2500);
  }
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
  if (role === "student") await ctx.request.post(base + "/api/consent", { data: { ai: true } });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${view} pageerror ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/i.test(m.text())) errors.push(`${view} console ${m.text()}`); });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) errors.push(`${view} http ${q.status()} ${q.url().replace(base, "")}`); });
  return { ctx, p };
}
const shot = async (p, name) => { if (SHOTS) await p.screenshot({ path: path.join(SHOTS, name.replace(/\//g, "-") + ".png"), fullPage: true }); };
const wide = (p) => p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
const settled = (p) => p.waitForSelector("#page:not(:has([aria-busy='true']))");
const regions = (p) => p.$$eval(".table-wrap", (ws) => ws.filter((w) => w.scrollWidth > w.clientWidth + 1)
  .map((w) => ({ tab: w.getAttribute("tabindex"), role: w.getAttribute("role"), name: w.getAttribute("aria-label") || "" })));

async function flow() {
  const out = {};
  const { ctx, p } = await signIn("1280/light", "teacher");
  try {
    await p.goto(base + "/#/teacher/classes");
    await settled(p);
    out.card = await until(async () => !!(await p.$(`a.cls-card[href^="#/teacher/class/${X.course}/${X.group}"]`)));
    await p.click(`a.cls-card[href^="#/teacher/class/${X.course}/${X.group}"]`);
    await p.waitForSelector("#cl-new");
    await p.focus("#cl-new");
    await p.keyboard.press("Enter");
    await p.waitForSelector(".modal #af-title");
    await p.keyboard.press("Escape");
    await until(async () => !(await p.$(".modal-back")));
    await sleep(300);
    out.focusBack = await p.evaluate(() => document.activeElement && document.activeElement.id);
    await p.click("#cl-new");
    await p.waitForSelector(".modal #af-title");
    // CW-WALK-1: a field with the hidden attribute is not shown, whatever its own display («Dərc vaxtı» while «İndi» is chosen)
    out.publishAtHidden = await p.$eval("#af-pub-at-f", (x) => x.hidden && getComputedStyle(x).display === "none" && x.offsetHeight === 0);
    await p.fill("#af-title", TITLE);
    await p.fill("#af-body", "Üç məsələni həll edin.\n<script>window.__pwned=1</script>");
    const due = new Date(Date.now() + 3 * 86400000);
    const iso = `${due.getFullYear()}-${String(due.getMonth() + 1).padStart(2, "0")}-${String(due.getDate()).padStart(2, "0")}T18:00`;
    await p.fill("#af-due", iso);
    await p.selectOption("#af-comp", X.component);
    await p.fill("#af-max", "3");
    out.targetChecked = await p.$$eval('input[name="af-tg"]:checked', (xs) => xs.length);
    const f = { name: "şərt.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n1 0 obj << >> endobj\n%%EOF\n") };
    const answered = [];
    p.on("response", async (q) => { if (q.url().includes("/api/classwork/files?")) answered.push(`${q.status()} ${(await q.text()).slice(0, 120)}`); });
    await p.setInputFiles("#af-pick", f);
    out.uploaded = await until(() => p.$$eval("#af-files .up-item.done", (xs) => xs.length === 1), 15000);
    out.uploads = answered;
    await p.click(".modal [data-act='1']");
    await p.waitForURL(/#\/teacher\/assignment\/\d+/);
    const aid = Number(p.url().match(/assignment\/(\d+)/)[1]);
    out.aid = aid;
    await p.waitForSelector(".cls-columns");                   // the status page itself, not the class page it came from
    out.titleText = await p.$eval(".page-head h1", (h) => h.textContent);
    out.pwned = await p.evaluate(() => !!window.__pwned);
    out.fileOnPage = await p.$$eval(".file-chip", (xs) => xs.length);
    // two students hand in through the API
    out.handed = [];
    for (const [i, u] of X.students.entries()) {
      const s = await signIn("1280/light", "student", u);
      let files = [];
      if (i === 0) {                                           // the first one hands a code file in too: SA-19's warning
        const up = await s.ctx.request.post(`${base}/api/classwork/files?name=kod.py`, { headers: { "Content-Type": "application/octet-stream" },
          data: Buffer.from("print('salam')\n") });
        files = [(await up.json()).id];
      }
      const r = await s.ctx.request.post(`${base}/api/assignments/${aid}/submit`, { data: { text: `${u}: cavab`, file_ids: files } });
      out.handed.push(r.status());
      await s.ctx.close();
    }
    // the grading page: J/K to move, Ctrl+Enter to save and move on, nothing else
    await p.goto(`${base}/#/teacher/grade/${aid}?group=${X.group}`);
    await p.waitForSelector("#gr-score");
    const names = await p.$$eval(".cls-who", (xs) => xs.map((x) => ({ name: x.querySelector("b").textContent, state: x.querySelector(".badge").textContent })));
    const submitted = names.map((x, i) => [x, i]).filter(([x]) => x.state === "Göndərilib").map(([, i]) => i);
    out.submittedRows = submitted.length;
    let at = await p.$$eval(".cls-who", (xs) => xs.findIndex((x) => x.classList.contains("active")));
    out.startsAtFirstSubmitted = at === submitted[0];
    // CW-LA-07: the page opens with the focus on the student's button, and J/K are the grading area's keys only
    out.startFocus = await until(() => p.evaluate(() => !!document.activeElement && document.activeElement.matches(".cls-who.active")));
    await p.evaluate(() => document.activeElement.blur());
    await p.keyboard.press("j");
    await sleep(300);
    out.pageWideKey = (await p.$$eval(".cls-who", (xs) => xs.findIndex((x) => x.classList.contains("active")))) !== at;
    const graded = [];
    for (const target of submitted) {
      await p.focus(".cls-who.active");                      // in the grading area, out of the inputs: J and K move
      while (at !== target) {
        await p.keyboard.press(at < target ? "j" : "k");
        at += at < target ? 1 : -1;
        await until(() => p.$$eval(".cls-who", (xs, i) => xs[i] && xs[i].classList.contains("active"), at));
      }
      await until(() => p.$("#gr-score"));
      await sleep(300);
      const panel = await p.$eval("#gr-work", (w) => w.textContent);
      if (panel.includes("kod.py")) out.warning = { label: panel.includes("yoxlanılmayıb"), antivirus: panel.includes("antivirus") };
      await p.fill("#gr-score", "2.5");
      await p.fill("#gr-fb", "Yaxşı iş");
      await p.keyboard.press("Control+Enter");
      graded.push(await until(() => p.$$eval(".cls-who", (xs, i) => !!xs[i] && /2[,.]5/.test(xs[i].textContent), target)));
      at = Math.min(target + 1, names.length - 1);
    }
    out.graded = graded;
    // CW-LA-01: a private comment sent from the keyboard leaves the focus in its field (the panel is drawn again)
    await p.fill("#gr-th-body", "Yaxşı iş, təşəkkürlər");
    await p.focus("#gr-th button");
    await p.keyboard.press("Enter");
    out.commentFocus = await until(() => p.evaluate(() => !!document.activeElement && document.activeElement.id === "gr-th-body"
      && document.querySelector(".thread").textContent.includes("təşəkkürlər")));
    await shot(p, "grading-flow");
    // «Hamısını qaytar» on the status page
    await p.goto(`${base}/#/teacher/assignment/${aid}?group=${X.group}`);
    await p.waitForSelector("#as-return");
    await p.click("#as-return");
    await p.waitForSelector(".modal [data-act='1']");
    await p.click(".modal [data-act='1']");
    out.returned = await until(async () => (await p.$$eval(".cls-col b", (xs) => xs.map((x) => x.textContent)))[3] === "2", 10000);
    // «Xatırlat» (CW-32) on the whole stream's status page: one student ticked, the dialog's focus back to its button
    await p.goto(`${base}/#/teacher/assignment/${X.big}`);
    await until(() => p.$$eval(".cls-table tbody tr", (xs) => xs.length >= 100));   // the new page, not the one it came from
    await p.waitForSelector("#as-remind");
    await p.focus("#as-remind");
    await p.keyboard.press("Enter");
    await p.waitForSelector('.modal input[name="rm-who"]');
    out.remindTicked = await p.$$eval('.modal input[name="rm-who"]:checked', (xs) => xs.length);
    out.remindListed = await p.$$eval('.modal input[name="rm-who"]', (xs) => xs.length);
    // CW-WALK-7: the actions come before the list of who has not handed in, not after all of it
    out.actionsFirst = await p.evaluate(() => {
      const b = document.querySelector("#as-remind"), first = document.querySelector("#as-miss-h").closest("section").querySelector(".list .list-item");
      return !!b && !!first && !!(b.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING);
    });
    await p.$$eval('.modal input[name="rm-who"]', (xs) => xs.forEach((x, i) => { x.checked = i === 0; }));
    await p.focus(".modal [data-act='1']");
    await p.keyboard.press("Enter");
    out.remindToast = await until(() => p.$$eval(".toast", (xs) => xs.map((x) => x.textContent).find((x) => x.includes("xatırlatma")) || ""));
    await p.waitForSelector(".list-item .tiny.muted >> text=Xatırladılıb");
    // CW-LA-01: the page is drawn again after the send; the focus goes back to «Xatırlat», not to the page's body
    out.remindSentFocus = await until(() => p.evaluate(() => document.activeElement && document.activeElement.id));
    await p.focus("#as-remind");
    await p.keyboard.press("Enter");
    await p.waitForSelector('.modal input[name="rm-who"]');
    out.remindAgainTicked = await p.$$eval('.modal input[name="rm-who"]:checked', (xs) => xs.length);
    await p.keyboard.press("Escape");
    await until(async () => !(await p.$(".modal-back")));
    await sleep(300);
    out.remindFocusBack = await p.evaluate(() => document.activeElement && document.activeElement.id);
    // CW-WALK-6: a class none of whose students the assignment is for: neither «Hamı təhvil verib» nor an extension that fails
    await p.goto(`${base}/#/teacher/assignment/${X.narrow}?group=${X.otherGroup}`);
    await p.waitForSelector(`#as-grade[href^="#/teacher/grade/${X.narrow}?"]`);   // the new page, not the one it came from
    await p.waitForSelector("#as-miss-h");
    out.noStudents = await p.evaluate(() => {
      const card = document.querySelector("#as-miss-h").closest("section").textContent;
      return { none: card.includes("Bu tapşırığın tələbəsi yoxdur"), all: card.includes("Hamı təhvil verib"), extend: !!document.querySelector("#as-ext-group") };
    });
    const s = await signIn("390/light", "student", X.students[0]);
    await s.p.goto(`${base}/#/student/work/${aid}`);
    await s.p.waitForSelector(".page-head h1");
    out.studentSees = await until(() => s.p.$$eval(".work-score b", (xs) => xs.map((x) => x.textContent)[0]));
    out.studentTitle = await s.p.$eval(".page-head h1", (h) => h.textContent);
    await s.ctx.close();
  } finally { await ctx.close(); }
  return out;
}

async function screens(view) {
  const { ctx, p } = await signIn(view, "teacher");
  const out = {};
  try {
    for (const [name, url] of [["classes", "/#/teacher/classes"], ["class", `/#/teacher/class/${X.course}/${X.group}`],
      ["students", `/#/teacher/class/${X.course}/${X.group}?tab=students`], ["stream", `/#/teacher/class/${X.course}/${X.group}?tab=stream`],
      ["status", `/#/teacher/assignment/${X.big}`], ["grading", `/#/teacher/grade/${X.big}`], ["review", "/#/teacher/review"]]) {
      await p.goto(base + url);
      await settled(p);
      await sleep(400);
      out[name] = { wide: await wide(p), regions: await regions(p) };
      if (name === "status") out[name].rows = await p.$$eval(".cls-table tbody tr", (xs) => xs.length);
      await shot(p, `${name}-${view}`);
    }
  } finally { await ctx.close(); }
  return out;
}

// CR-ACC-1: the returned work's grading page and the assignment's status page in one language at one size
async function typed(size, lang) {
  const { ctx, p } = await signIn(size, "teacher", null, lang);
  const out = {};
  try {
    await p.goto(`${base}/#/teacher/assignment/${X.typed.id}`);
    await p.waitForSelector(".cls-columns");
    out.statusTitle = await p.$eval(".page-head h1", (h) => h.textContent.trim());
    await p.$eval("details:has(.rub-table)", (d) => { d.open = true; });
    // as rendered (innerText): typed text is never upper-cased by a table header's style (round 2, problem 2)
    out.statusCriteria = await p.$$eval(".rub-table tbody th[scope=row] > span.small", (xs) => xs.map((x) => x.innerText.trim()));
    await p.goto(`${base}/#/teacher/class/${X.course}/${X.group}?tab=students`);
    await p.waitForSelector(".cls-matrix");
    out.matrixTitle = await p.$eval(`.cls-matrix thead a[href="#/teacher/assignment/${X.typed.id}"]`, (a) => a.innerText.trim());
    await p.goto(`${base}/#/teacher/grade/${X.typed.id}?student=${X.typed.student}`);
    await p.waitForSelector("#gr-rub");
    await p.waitForSelector("#gr-work .thread .comment");
    await sleep(300);
    await shot(p, `typed-grade-${lang}-${size}`);
    Object.assign(out, await p.evaluate(() => {
      const box = (x) => { const r = x.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
      const text = (x) => x.textContent.trim();
      const own = (label) => [...label.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent).join("").trim();
      const work = document.querySelector("#gr-work");
      return {
        subtitle: text(document.querySelector(".page-head")),
        criteria: [...work.querySelectorAll("#gr-rub legend")].map(text),
        levels: [...work.querySelectorAll("#gr-rub fieldset")].map((f) => [...f.querySelectorAll("label.check")].map(own)),
        checked: [...work.querySelectorAll("#gr-rub fieldset")].map((f) => [...f.querySelectorAll("input")].findIndex((x) => x.checked)),
        text: text(work.querySelector(".cls-text")),
        feedback: work.querySelector("#gr-fb").value,
        comments: [...work.querySelectorAll(".thread .comment p")].map(text),
        state: text(work.querySelector(".card-h .badge")),
        feedbackLabel: text(work.querySelector("label[for=gr-fb]")),
        vw: document.documentElement.clientWidth,
        scrolls: document.documentElement.scrollWidth > window.innerWidth + 1,
        boxes: { work: box(work), rubric: box(work.querySelector("#gr-rub")), feedback: box(work.querySelector("#gr-fb")), thread: box(work.querySelector(".thread")) },
        levelBoxes: [...work.querySelectorAll("#gr-rub label.check")].map(box),
      };
    }));
    out.gone = await gone(p, `/#/teacher/class/${X.course}/99999`, `gone-class-${lang}-${size}`);
  } finally { await ctx.close(); }
  return out;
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
  try { out.flow = await flow(); } catch (e) { out.flow = { error: String((e && e.stack) || e) }; }
  for (const name of Object.keys(VIEWS)) {
    try { out[name] = await screens(name); } catch (e) { out[name] = { error: String((e && e.stack) || e) }; }
  }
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
