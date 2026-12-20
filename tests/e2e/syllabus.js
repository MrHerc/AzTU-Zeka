// The syllabus approval in a real browser (the acceptance walk and the audit of 2026-11-23), driven by
// tests/integration/test_syllabus_pages.py:   node tests/e2e/syllabus.js <base url> <course id>
// The login page offers the demo's department head and academic office; a "Bax" of the coverage report opens its card and
// signs nobody in (D2); the editor's outcome and week fields are readable at 1280 and 390 px (D3) and show the warnings;
// the picker resets its search and lists Bloom by level (D6); the reviewer reads the tags, every section and the print
// view (D4), a resubmission's difference from the returned version (D5) and a toast that names the step (D7).
// The review of 2026-11-23 added: the user menu fits the screen and names one role switcher per kind (F1, F5, SYL-T3),
// the reviewer's window fits 390 px (F2), the editor's fields grow with their text (F4), the academic office's own
// bottom bar (F9), and the editor's untaught and Bloom warnings word for word (SYL-T1, SYL-T4).
// The syllabus program's batch 4 (S12, S16, SA-15): a blocked draft's «Təsdiqə göndər» is disabled, a checklist line
// focuses its field, a refused save marks its field (aria-invalid), «Cədvəlim» counts teaching weeks (no week 16), the
// dean's office opens a course from the overview and writes a note, the teacher resolves it and the counter falls; a
// reviewer's or a teacher's markup ("><img onerror>) in an outcome, a topic, a note, a return note, a source and a
// protocol number runs nowhere (E1-E4, the decision window's differences included).
// Prints one JSON line: { <step>: {...what was seen} } and, for a step that threw, { <step>: {error} }.
const { chromium } = require("playwright");

const [base, course, bare] = process.argv.slice(2);                      // bare: a course of the teacher with no material
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let browser;

async function page(viewport = { width: 1280, height: 900 }) {
  const ctx = await browser.newContext({ viewport });
  await ctx.addInitScript(() => { try { localStorage.setItem("zeka-lang", "az"); } catch { /* default language */ } });
  const p = await ctx.newPage();
  const S = { errors: [], demo: 0 };
  p.on("pageerror", (e) => S.errors.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error" && !/status of 4\d\d/.test(m.text())) S.errors.push(m.text()); });
  p.on("request", (q) => { if (q.url().endsWith("/api/auth/demo")) S.demo++; });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) S.errors.push(`${q.status()} ${q.url()}`); });
  return { ctx, p, S };
}
// signed in through the login page's role card, as a visitor does
async function viaCard(role, viewport) {
  const x = await page(viewport);
  await x.ctx.request.post(base + "/api/auth/demo", { data: { role } });               // the welcome tour would cover the page
  await x.ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
  await x.ctx.request.post(base + "/api/auth/logout");
  await x.p.goto(base + "/");
  await x.p.click(`.role-card[data-role="${role}"]`);
  await x.p.waitForSelector("#page");
  return x;
}
// a fresh load of the page: the list is read again even when the hash is the one already shown
const open = async (p, path) => { await p.goto(`${base}/?r=${Date.now()}#${path}`); await p.waitForSelector("#page:not(:has([aria-busy='true']))"); await sleep(300); };
async function said(p, action) {
  await p.evaluate(() => document.querySelectorAll(".toast").forEach((x) => x.remove()));
  await action();
  return (await p.waitForSelector(".toast", { timeout: 8000 })).innerText();
}
const api = async (x, method, path, data) => {
  const r = await x.ctx.request.fetch(base + path, { method, data });
  if (r.status() >= 300) throw new Error(`${method} ${path}: ${r.status()} ${await r.text()}`);
  return r.json();
};
// a step's own confirmation (S16): the dialog opened over the decision window
const confirmed = async (p) => { await p.waitForSelector(".modal-back:nth-child(2) .modal-f .btn-primary"); await p.click(".modal-back:nth-child(2) .modal-f .btn-primary"); };
const XSS = '"><img src=x onerror=window.__x=1>';
const ran = (p) => p.evaluate(() => window.__x === 1);
// where the keyboard is: the focused element's id, tag, data-resolve and whether it is inside the open dialog (LA-1, LA-2)
const focusAt = (p) => p.evaluate(() => { const a = document.activeElement, m = document.querySelector(".modal-back:last-child .modal");
  return { id: a.id || "", tag: a.tagName, resolve: a.dataset.resolve || "", inModal: !!m && m.contains(a) }; });
// an element of the decision window is on the window's visible screen (SYL-W1)
const inView = (p, sel) => p.evaluate((x) => { const n = document.querySelector(x), b = document.querySelector(".modal .modal-b").getBoundingClientRect();
  const r = n.getBoundingClientRect(); return !n.hidden && r.top >= b.top && r.bottom <= b.bottom; }, sel);
// the checklist's lines as the author reads them (the level's badge aside)
const checkLines = (p) => p.$$eval("#syl-checks li", (xs) => xs.map((li) => li.querySelector("button, span:not(.badge)").innerText.trim()));
// Q-6: a list row's text column (a version, a note) wider than none of its words, its text under none of the row's badge and
// buttons («.grow» alone has a basis of 0: the row squeezed the column to 5-28 px instead of wrapping the badge under it)
const squeezed = (p) => p.evaluate(() => [...document.querySelectorAll("#page .list-item > .grow")].flatMap((g) => {
  if (!g.clientWidth) return [];
  const text = document.createRange();
  text.selectNodeContents(g);
  const under = [...g.parentElement.children].some((x) => { const b = x.getBoundingClientRect();
    return x !== g && [...text.getClientRects()].some((r) => Math.min(r.right, b.right) - Math.max(r.left, b.left) > 1 && Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top) > 1); });
  return g.scrollWidth > g.clientWidth || under ? [`${g.innerText.replace(/\s+/g, " ").slice(0, 24)} ${g.clientWidth}<${g.scrollWidth}${under ? " under" : ""}`] : [];
}));
async function run(id, fn, out) {
  try { out[id] = await fn(); } catch (e) { out[id] = { error: String((e && e.stack) || e) }; }
}

(async () => {
  browser = await chromium.launch();
  const out = {};
  await run("login", async () => {
    const x = await page();
    await x.p.goto(base + "/");
    const cards = await x.p.$$eval(".role-card", (xs) => xs.map((b) => b.dataset.role));
    await x.p.click('.role-card[data-role="dept_head"]');
    await x.p.waitForSelector("#page");
    const me = await api(x, "GET", "/api/bootstrap");
    return { cards, role: me.user.role, name: me.user.full_name, errors: x.S.errors };
  }, out);

  await run("coverage", async () => {
    const x = await viaCard("leader");
    // in the same document as the login page (no reload): its handlers would still be there
    await x.p.evaluate(() => { location.hash = "/frameworks/coverage"; });
    await x.p.waitForSelector("#page [data-role]");
    const before = x.S.demo;
    await x.p.click('#page [data-role]');
    await x.p.waitForSelector("#cv-close");
    await sleep(400);
    const toasts = await x.p.$$eval(".toast", (xs) => xs.map((t) => t.innerText));
    const counts = await x.p.$eval("#page .page-head + p", (n) => n.innerText).catch(() => "");
    return { demoPosts: x.S.demo - before, toasts, counts, card: await x.p.$eval("#cv-close", (b) => b.closest(".card").querySelector("h3").innerText), errors: x.S.errors };
  }, out);

  // the walk of 2026-12 (S17): a course with no syllabus yet shows the head teacher's lessons to a reviewer, with no
  // «add the weeks» warning (there is no plan to compare, and a reviewer adds nothing)
  await run("unwritten", async () => {
    const x = await page();
    await api(x, "POST", "/api/auth/demo", { role: "dept_head" });
    await api(x, "PUT", "/api/me/prefs", { tours: ["dept_head"] });
    await open(x.p, `/syllabi/course/${course}`);
    return { mine: await x.p.$eval("#syl-mine", (n) => n.innerText), warn: await x.p.$$eval("#syl-mine .notice", (xs) => xs.length), errors: x.S.errors };
  }, out);

  const teacher = await page();
  await api(teacher, "POST", "/api/auth/demo", { role: "teacher" });
  await api(teacher, "PUT", "/api/me/prefs", { tours: ["teacher"] });

  // S12: a course with no material says so; the assistant's draft invents no outcome and the teacher writes N1, focused;
  // the second draft button is «Layihəni yenidən hazırla»
  await run("empty", async () => {
    await open(teacher.p, `/teacher/syllabus?course=${bare}`);
    const text = await teacher.p.$eval("#page .empty", (n) => n.innerText);
    const made = await said(teacher.p, () => teacher.p.click("#gen-empty"));
    await sleep(500);
    return { text, made, focused: await teacher.p.evaluate(() => document.activeElement.dataset.where || ""),
      n1: await teacher.p.$eval('[data-where="outcomes.0.text"]', (n) => n.value), again: await teacher.p.$eval("#gen", (b) => b.innerText.trim()),
      errors: teacher.S.errors };
  }, out);

  await run("editor", async () => {
    const d = (await api(teacher, "POST", `/api/syllabi/${course}/draft`)).data;
    d.outcomes = [{ id: "N1", text: "Sabit cərəyan dövrələrində Kirxhof qanunlarını tətbiq edərək cərəyan və gərginlikləri hesablayır", bloom: "apply" },
      { id: "N2", text: `Keçid proseslərini zaman sabiti ilə izah edir və RC dövrəsinin cavabını qiymətləndirir ${XSS}`, bloom: "understand" }];
    d.plan = [{ week: 1, topic: "Əsas anlayışlar, Om qanunu və sabit cərəyan dövrələrinin hesablanması üsulları", outcomes: ["N1"], activity: "Mühazirə, sonra kiçik qruplarda məsələ həlli" }];
    d.literature = [{ title: "Elektrik dövrələrinin nəzəriyyəsi, dərslik", kind: "main" }];
    d.assessment.forEach((a) => { a.outcomes = []; });
    await api(teacher, "PUT", `/api/syllabi/${course}`, { data: d });
    const fws = await api(teacher, "GET", "/api/frameworks");
    const bloom = fws.find((f) => f.key === "bloom");
    const items = (await api(teacher, "GET", `/api/frameworks/${bloom.id}/items?size=10`)).items;
    const nice = fws.find((f) => f.key === "nice");
    const niceItem = (await api(teacher, "GET", `/api/frameworks/${nice.id}/items?kind=task&size=1`)).items[0];
    await api(teacher, "PUT", `/api/syllabi/${course}/outcomes/N1/items`,
      { items: [items.find((i) => i.code === "evaluate").id, items.find((i) => i.code === "apply").id, niceItem.id] });
    const seen = {};
    for (const [w, h] of [[1280, 900], [390, 844]]) {
      await teacher.p.setViewportSize({ width: w, height: h });
      await open(teacher.p, `/teacher/syllabus?course=${course}`);
      const box = (sel) => teacher.p.$eval(sel, (n) => ({ tag: n.tagName, width: Math.round(n.getBoundingClientRect().width), fits: n.scrollHeight <= n.clientHeight + 2 }));
      // F4: every outcome, topic and activity field shows its whole text (rows=2 cut 5 of 6 at 390 px)
      const cut = await teacher.p.$$eval(".syl-text", (xs) => xs.filter((n) => n.scrollHeight > n.clientHeight + 2).map((n) => `${n.scrollHeight}/${n.clientHeight}`));
      // S12: on a phone the page tour's hint (shown 1.2 s after the page) steps aside while a field is typed into
      await teacher.p.waitForSelector(".tour-hint", { timeout: 4000 }).catch(() => null);
      const hint = await teacher.p.evaluate(() => {
        const h = document.querySelector(".tour-hint");
        if (!h) return "absent";
        const before = getComputedStyle(h).display;
        document.querySelector("[data-o-text]").focus();
        const during = getComputedStyle(h).display;
        document.activeElement.blur();
        return `${before}/${during}`;
      });
      seen[w] = { cut, outcome: await box("[data-o-text]"), topic: await box("[data-p-topic]"), activity: await box("[data-p-act]"), hint,
        pageScroll: await teacher.p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth) };
    }
    await teacher.p.setViewportSize({ width: 1280, height: 900 });
    const first = await checkLines(teacher.p);
    await teacher.p.check('[data-a-out="0"][value="N2"]');                // a component now assesses N2
    const after = await checkLines(teacher.p);
    const mine = await teacher.p.$eval("#syl-mine", (n) => n.innerText), weekDates = await teacher.p.$$eval(".syl-week-dates", (xs) => xs.length);
    const dated = await teacher.p.$$eval(".syl-week-dates", (xs) => xs.reduce((n, x) => n + Number(x.dataset.n || 0), 0));   // lessons shown with a date
    return { seen, first, after, mine, weekDates, dated, assessBoxes: await teacher.p.$$eval("[data-a-out]", (xs) => xs.length), ran: await ran(teacher.p), errors: teacher.S.errors };
  }, out);

  // S12: the saved draft has blocks (N2 untaught, N1 and N2 unassessed): «Təsdiqə göndər» is disabled and says why; a line
  // of the checklist focuses its field; a component's weight the server refuses is marked and focused, its reason beside it
  await run("checklist", async () => {
    await open(teacher.p, `/teacher/syllabus?course=${course}`);
    const submit = await teacher.p.$eval("#submit", (b) => ({ disabled: b.disabled, why: document.getElementById(b.getAttribute("aria-describedby") || "-")?.innerText || "" }));
    const line = await teacher.p.$eval("#syl-checks [data-jump]", (b) => ({ where: b.dataset.jump, text: b.innerText }));
    await teacher.p.click("#syl-checks [data-jump]");
    await sleep(500);
    const focused = await teacher.p.evaluate(() => document.activeElement.dataset.where || document.activeElement.tagName);
    await teacher.p.fill('[data-a-weight="0"]', "0.2");
    const refused = await said(teacher.p, () => teacher.p.click("#save"));
    await sleep(300);
    const marked = await teacher.p.evaluate(() => ({ invalid: [...document.querySelectorAll("[aria-invalid='true']")].map((n) => n.dataset.where),
      active: document.activeElement.dataset.where || "", said: document.querySelector(".syl-err")?.innerText || "" }));
    // «Bundan davam et» names the framework items an older version would drop: N3 (tagged) is not in the first version
    const d3 = (await api(teacher, "GET", `/api/syllabi/${course}`)).latest.data;
    d3.outcomes.push({ id: "N3", text: "Dövrənin parametrlərini ölçür və nəticələri cədvəldə qeyd edir", bloom: "apply" });
    const vs = (await api(teacher, "PUT", `/api/syllabi/${course}`, { data: d3 })).versions;
    const bloom = (await api(teacher, "GET", "/api/frameworks")).find((f) => f.key === "bloom");
    const apply = (await api(teacher, "GET", `/api/frameworks/${bloom.id}/items?size=10`)).items.find((i) => i.code === "apply");
    await api(teacher, "PUT", `/api/syllabi/${course}/outcomes/N3/items`, { items: [apply.id] });
    await open(teacher.p, `/teacher/syllabus?course=${course}`);
    await teacher.p.click(`[data-from="${vs[vs.length - 1].id}"]`);
    await teacher.p.waitForSelector(".modal .modal-f .btn-danger");
    const lose = await teacher.p.$eval(".modal", (n) => n.innerText);
    await teacher.p.click(".modal .modal-f .btn-ghost");
    await sleep(300);
    return { submit, line, focused, refused, marked, lose, ran: await ran(teacher.p), errors: teacher.S.errors };
  }, out);

  await run("picker", async () => {
    await open(teacher.p, `/teacher/syllabus?course=${course}`);
    await teacher.p.click('[data-o-tags="N1"]');
    await teacher.p.waitForSelector("#fw-q");
    await teacher.p.fill("#fw-q", "network");
    await sleep(700);
    const bloomId = await teacher.p.$eval("#fw-f", (s) => [...s.options].find((o) => o.textContent.startsWith("Bloom")).value);
    await teacher.p.selectOption("#fw-f", bloomId);
    await sleep(900);
    const r = { q: await teacher.p.inputValue("#fw-q"), codes: await teacher.p.$$eval("#fw-list .list-item b.small", (xs) => xs.map((b) => b.innerText)) };
    await teacher.p.keyboard.press("Escape");
    await sleep(300);
    return r;
  }, out);

  // the submission's blocks (C2): every outcome taught in a week and assessed by a component; the Bloom warning stays
  const d1 = (await api(teacher, "GET", `/api/syllabi/${course}`)).latest.data, ids = d1.outcomes.map((o) => o.id);
  d1.plan[0].outcomes = ids;
  d1.plan[0].topic += ` ${XSS}`;
  d1.assessment.forEach((a) => { if (a.kind === "exam") a.outcomes = ids; });
  const v1 = (await api(teacher, "PUT", `/api/syllabi/${course}`, { data: d1 })).latest.id;
  await api(teacher, "POST", `/api/syllabi/${course}/versions/${v1}/submit`, {});
  const head = await viaCard("dept_head");

  await run("review", async () => {
    await open(head.p, "/syllabi");
    await head.p.click(`[data-open="${v1}"]`);
    await head.p.waitForSelector(".modal #sv-note");
    const m = await head.p.$eval(".modal", (n) => ({ text: n.innerText, print: n.querySelector("a[href^='/syllabus/']")?.getAttribute("href") || "" }));
    await head.p.fill("#sv-note", `Ədəbiyyatı tamamlayın ${XSS}`);
    const returned = await said(head.p, () => head.p.click(".modal .modal-f button:has-text('Geri qaytar')"));
    return { ...m, returned, ran: await ran(head.p), errors: head.S.errors };
  }, out);

  // S12: the returned version's note is the editor's banner, as written
  await run("banner", async () => {
    await open(teacher.p, `/teacher/syllabus?course=${course}`);
    return { text: await teacher.p.$eval("#syl-returned", (n) => n.innerText), ran: await ran(teacher.p), errors: teacher.S.errors };
  }, out);

  const d2 = (await api(teacher, "GET", `/api/syllabi/${course}`)).latest.data;
  d2.literature.push({ title: `Elektrotexnikanın nəzəri əsasları, məsələlər toplusu ${XSS}`, kind: "extra" });
  const v2 = (await api(teacher, "PUT", `/api/syllabi/${course}`, { data: d2 })).latest.id;
  await api(teacher, "POST", `/api/syllabi/${course}/versions/${v2}/submit`, {});

  await run("narrow", async () => {
    const x = await viaCard("dept_head", { width: 390, height: 844 });
    await open(x.p, "/syllabi");
    await x.p.click(`[data-open="${v2}"]`);
    await x.p.waitForSelector(".modal #sv-note");
    await sleep(400);                                                      // the sheet's opening animation
    const r = await x.p.evaluate(() => {
      const right = (sel) => Math.max(0, ...[...document.querySelectorAll(sel)].map((n) => Math.round(n.getBoundingClientRect().right)));
      return { modal: Math.round(document.querySelector(".modal").getBoundingClientRect().width), close: right(".modal .modal-h button"),
        note: right("#sv-note"), buttons: right(".modal .modal-f button"), view: window.innerWidth };
    });
    // S16: a step the gate refuses (409 with items, e.g. a university rule changed since the submission) lists what to fix
    // in the window; the answer is the server's shape, played here so that the version itself stays as it is
    await x.p.route("**/approve", (q) => q.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ error: "Sillabusda düzəldilməli problemlər var",
      items: [{ id: "rule", level: "block", where: "assessment.2.weight", text: "İmtahanın çəkisi universitetin qaydasına görə 40 olmalıdır" }] }) }));
    const gated = await said(x.p, async () => { await x.p.click(".modal .modal-f button:has-text('Təsdiqlə')"); await confirmed(x.p); });
    await sleep(400);
    const gate = await x.p.$eval("#sv-gate", (n) => ({ hidden: n.hidden, text: n.innerText }));
    const gateFocus = await focusAt(x.p);                                // LA-2: the list of what to fix, inside the dialog
    // a 400 of an approval (its protocol) after a slow answer: the focus is on the protocol's number, never on the page behind
    await x.p.unroute("**/approve");
    await x.p.route("**/approve", async (q) => { await sleep(600); await q.fulfill({ status: 400, contentType: "application/json",
      body: JSON.stringify({ error: "Protokolun tarixi düzgün deyil" }) }); });
    await said(x.p, async () => { await x.p.click(".modal .modal-f button:has-text('Təsdiqlə')"); await confirmed(x.p); });
    await sleep(400);
    const badFocus = await focusAt(x.p);
    await x.ctx.close();
    return { ...r, gated, gate, gateFocus, badFocus, errors: x.S.errors };
  }, out);

  await run("resubmit", async () => {
    await open(head.p, "/syllabi");
    const row = await head.p.$eval(`[data-open="${v2}"]`, (b) => b.closest("tr").innerText);
    await head.p.click(`[data-open="${v2}"]`);
    await head.p.waitForSelector(".modal #sv-note");
    const text = await head.p.$eval(".modal", (n) => n.innerText);
    const diff = await head.p.$$eval(".modal .syl-diff", (xs) => xs.map((x) => x.innerText));
    await head.p.fill("#sv-pno", XSS);
    await head.p.fill("#sv-pdate", "2026-11-18");
    const approved = await said(head.p, async () => { await head.p.click(".modal .modal-f button:has-text('Təsdiqlə')"); await confirmed(head.p); });
    // the read screen of the approved version: its steps name the protocol, as written
    await open(head.p, `/syllabi/course/${course}`);
    const steps = await head.p.$eval("#page", (n) => n.innerText);
    return { v2, row, text, diff, approved, protocol: steps.includes(`Protokol № ${XSS}`), ran: await ran(head.p), errors: head.S.errors };
  }, out);

  await run("publish", async () => {
    const office = await viaCard("academic_office");
    await open(office.p, "/syllabi");
    await office.p.click(`[data-open="${out.resubmit.v2}"]`);
    await office.p.waitForSelector(".modal #sv-note");
    await sleep(300);
    const first = await inView(office.p, "#sv-override");               // scores exist: the permission on the first screen (SYL-W1)
    const tells = await office.p.$eval("#sv-tells", (n) => n.innerText).catch(() => "");   // SYL-W7: none on a first publication
    const publish = async () => { await office.p.click(".modal .modal-f button:has-text('Dərc et')"); await confirmed(office.p); };
    await office.p.$eval(".modal .modal-b", (n) => { n.scrollTop = n.scrollHeight; });   // the office read to the end
    const blocked = await said(office.p, publish);
    await sleep(400);
    const okFocus = { ...(await focusAt(office.p)), inView: await inView(office.p, "#sv-ok") };
    await office.p.check("#sv-ok");
    const noReason = await said(office.p, publish);
    await office.p.fill("#sv-note", "Qiymət sxemi dəyişmir");
    const done = await said(office.p, publish);
    return { first, tells, okFocus, blocked, noReason, done, ran: await ran(office.p), errors: office.S.errors };
  }, out);

  // E8: after the publication the tutor's settings show the modes the syllabus's AI policy (limited) does not allow as disabled
  await run("tutor", async () => {
    await open(teacher.p, `/teacher/course/${course}?tab=tutor`);
    await teacher.p.waitForSelector("[data-mode]", { state: "attached" });                // the switch hides its checkbox
    const modes = await teacher.p.$$eval("[data-mode]", (xs) => Object.fromEntries(xs.map((x) => [x.dataset.mode, x.disabled])));
    const why = await teacher.p.$$eval("[data-mode-off]", (xs) => xs.map((x) => x.innerText.trim()));
    return { modes, why, errors: teacher.S.errors };
  }, out);

  // S16: the dean's office opens the course from the overview (E4 -> E2) and writes a note on a section; the teacher reads it
  // in the editor, resolves it and the counter falls; the department head's navigation has the overview
  await run("notes", async () => {
    const office = await viaCard("office");
    await open(office.p, "/syllabi/overview");
    await office.p.click(`tr[data-course="${course}"] a`);
    await office.p.waitForSelector("#note-form");
    await sleep(300);
    const hash = await office.p.evaluate(() => location.hash);
    await office.p.selectOption("#nt-sec", "outcomes");
    await office.p.fill("#nt-item", "N2");
    await office.p.fill("#nt-text", `N2 ölçülə bilən deyil ${XSS}`);
    const wrote = await said(office.p, () => office.p.click("#note-form button[type=submit]"));
    const officeCount = await office.p.$eval("[data-open-notes]", (n) => n.dataset.openNotes);
    await open(teacher.p, `/teacher/syllabus?course=${course}&notes=1`);
    const landed = await focusAt(teacher.p);                             // LA-1: the notes' heading, not a «Həll olundu» button
    const seen = await teacher.p.$eval("#syl-notes", (n) => n.innerText);
    const before = await teacher.p.$eval("[data-open-notes]", (n) => n.dataset.openNotes);
    const resolved = await said(teacher.p, () => teacher.p.click("[data-resolve]"));
    const after = await teacher.p.$eval("[data-open-notes]", (n) => n.dataset.openNotes);
    const head = await viaCard("dept_head");
    const nav = await head.p.$$eval('.sidebar [data-path="/syllabi/overview"]', (xs) => xs.length);
    await open(head.p, "/syllabi/overview");
    const ranHead = await ran(head.p);
    await head.ctx.close();
    const r = { hash, wrote, officeCount, landed, seen, before, resolved, after, nav, ran: (await ran(office.p)) || (await ran(teacher.p)) || ranHead,
      errors: [...office.S.errors, ...teacher.S.errors, ...head.S.errors] };
    await office.ctx.close();
    return r;
  }, out);

  // Q-2: the note form's «Bənd» example was a placeholder cut at 1440 px (ru: «Например:»); it is a hint under the field,
  // read with it (aria-describedby), whole in every language at 1440 and 390 px. Q-4: the «Bölmə» and «Bənd» fields line
  // up while they share a line (the hint made the item's column taller), else the item takes its own line. Q-5: no line of
  // the read screen starts with «·» (the version line's «· Doğrulama kodu» wrapped as a flex item at 390 px; a ru
  // prerequisite broke before its «·»)
  await run("readLayout", async () => {
    const seen = {};
    for (const lang of ["az", "en", "ru"]) {
      for (const [w, h] of [[1440, 900], [390, 844]]) {
        const ctx = await browser.newContext({ viewport: { width: w, height: h } });
        await ctx.addInitScript((lg) => { try { localStorage.setItem("zeka-lang", lg); } catch { /* default language */ } }, lang);
        const p = await ctx.newPage();
        const errors = [];
        p.on("pageerror", (e) => errors.push(String(e)));
        await ctx.request.post(base + "/api/auth/demo", { data: { role: "office" } });
        await ctx.request.put(base + "/api/me/prefs", { data: { tours: ["office"] } });
        await open(p, `/syllabi/course/${course}`);
        await p.waitForSelector("#nt-item");
        seen[`${lang}@${w}`] = { ...await p.evaluate(() => {
          const i = document.querySelector("#nt-item"), n = document.getElementById(i.getAttribute("aria-describedby") || "-");
          if (!n) return { hint: null };
          const b = n.getBoundingClientRect();
          const box = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return { left: r.left, top: r.top, bottom: r.bottom }; };
          // each «·» that is the first thing on its line: nothing of its line's block lies before it on the same line (a flex or
          // grid item's line is its container's, so a wrapped item that starts with «·» counts)
          const starts = [];
          const walk = document.createTreeWalker(document.querySelector("#page"), NodeFilter.SHOW_TEXT);
          for (let t = walk.nextNode(); t; t = walk.nextNode()) {
            for (let k = t.data.indexOf("·"); k >= 0; k = t.data.indexOf("·", k + 1)) {
              const sep = document.createRange();
              sep.setStart(t, k);
              sep.setEnd(t, k + 1);
              const s = sep.getBoundingClientRect();
              if (!s.width) continue;
              let line = t.parentElement;
              while (line.parentElement && (getComputedStyle(line).display.startsWith("inline") || /flex|grid/.test(getComputedStyle(line.parentElement).display))) line = line.parentElement;
              const before = document.createRange();
              before.setStart(line, 0);
              before.setEnd(t, k);
              if (![...before.getClientRects()].some((x) => x.width > 0 && x.bottom > s.top + 2 && x.top < s.bottom - 2 && x.right <= s.left + 1)) starts.push(t.data.slice(k, k + 40));
            }
          }
          return { hint: n.innerText.trim(), whole: n.scrollWidth <= n.clientWidth && b.left >= 0 && b.right <= innerWidth && b.height > 0,
            placeholder: i.placeholder, lang: document.documentElement.lang, pageScroll: document.documentElement.scrollWidth - innerWidth,
            sec: box("#nt-sec"), item: box("#nt-item"), hintBox: box("#nt-item-hint"), meta: document.querySelector("#rd-meta").innerText, starts };
        }), squeezed: await squeezed(p), rows: await p.$$eval("#page .list-item > .grow", (xs) => xs.length), errors };
        // the Q-4 grid could not wrap: from 984 to 1112 px (ru) the «Bənd» input was 26 px and stuck out of its card. Every 8 px
        // from 320 to 1440: the input is never squeezed, nothing of the pair, the button or the badge passes the card's padding, the page
        // does not scroll sideways, while the two fields share a line their tops are equal, and no version or note row is squeezed (Q-6)
        if (w === 1440) {
          const bad = [];
          let beside = 0;
          for (let sw = 320; sw <= 1440; sw += 8) {
            await p.setViewportSize({ width: sw, height: h });
            await sleep(30);
            const m = await p.evaluate(() => {
              const r = (s) => document.querySelector(s).getBoundingClientRect();
              const sec = r("#nt-sec"), item = r("#nt-item"), head = document.querySelector("#syl-notes .card-h");
              // past the card's padding: the form's own width, the header's content edge
              const out = Math.max(...["#nt-sec", "#nt-item", "label[for=nt-item]", "#nt-item-hint", "#note-form [type=submit]"].map((s) => r(s).right - r("#note-form").right),
                r("#syl-notes [data-open-notes]").right - (head.getBoundingClientRect().right - parseFloat(getComputedStyle(head).paddingRight)));
              return { itemW: Math.round(item.width), out: Math.round(out), scroll: document.documentElement.scrollWidth - innerWidth,
                beside: item.top < sec.bottom, dTop: Math.round(item.top - sec.top) };
            });
            m.squeezed = await squeezed(p);
            if (m.beside) beside += 1;
            if (m.itemW < 150 || m.out > 0 || m.scroll > 0 || (m.beside && m.dTop !== 0) || m.squeezed.length) bad.push({ w: sw, ...m });
          }
          seen[`${lang}@${w}`].sweep = { bad, beside };
        }
        await ctx.close();
      }
    }
    return seen;
  }, out);

  // the editor's side column is 176-215 px wide from 984 to 1100 px: the «Ədəbiyyat» header's «Əlavə et» passed its card by up
  // to 72 px (ru, with a note's badge), the workload's hours by 40, a source's title was 26 px and a prerequisite's remove
  // button 16 (hidden). Every 8 px from 320 to 1440 in az/en/ru, with an open note on the literature: the page does not
  // scroll sideways, nothing passes its card, no field or icon button is narrower than it is drawn, no version, note or
  // prerequisite search row is squeezed (Q-6, at 390 px too, with a draft over the published version and a search typed)
  await run("editorLayout", async () => {
    const office = await viaCard("office");
    // Q-6's walk: a draft over the published version, so a row holds its badge, «Fərq» and «Bundan davam et»
    const d = (await api(teacher, "GET", `/api/syllabi/${course}`)).latest.data;
    const version = (await api(teacher, "PUT", `/api/syllabi/${course}`, { data: { ...d, aim: "Yeni qaralamanın məqsədi" } })).latest.id;
    await api(office, "POST", `/api/syllabi/${course}/notes`, { version, section: "literature", item: "", text: "Ədəbiyyat siyahısına 2020-dən sonrakı bir dərslik əlavə edin." });
    await office.ctx.close();
    const seen = {};
    for (const lang of ["az", "en", "ru"]) {
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      await ctx.addInitScript((lg) => { try { localStorage.setItem("zeka-lang", lg); } catch { /* default language */ } }, lang);
      const p = await ctx.newPage();
      const errors = [];
      p.on("pageerror", (e) => errors.push(String(e)));
      await ctx.request.post(base + "/api/auth/demo", { data: { role: "teacher" } });
      await ctx.request.put(base + "/api/me/prefs", { data: { tours: ["teacher"] } });
      await open(p, `/teacher/syllabus?course=${course}`);
      const badge = await p.$$eval('[data-where="literature"] .card-h [data-to-notes]', (xs) => xs.length);
      // a version's «date · author»: the separator keeps to the date (no line starts with «·»)
      const dated = await p.$$eval("#page .list-item:has([data-from]) > .grow > .tiny", (xs) => xs.map((x) => x.textContent));
      // a prerequisite search's results are rows of the side column too (Q-6's recheck): «Ko» finds three courses, and from 984
      // to 1160 px «KOMP-1102 · Proqramlaşdırmanın əsasları (Python)» was 58-94 px wide for 118 px of text beside «Əlavə et»
      await p.fill("#pre-q", "Ko");
      await p.waitForSelector("#pre-list .list-item");
      const found = await p.$$eval("#pre-list .list-item > .grow", (xs) => xs.map((x) => x.textContent));
      const bad = [];
      for (const w of [390, ...Array.from({ length: 141 }, (_, k) => 320 + 8 * k)]) {
        await p.setViewportSize({ width: w, height: 800 });
        await sleep(30);
        const m = await p.evaluate(() => {
          const name = (e) => e.id ? `#${e.id}` : `${e.tagName.toLowerCase()}[${Object.keys(e.dataset).join(",")}]`, out = [];
          for (const card of document.querySelectorAll("#page .card")) {
            const edge = card.getBoundingClientRect().right;
            for (const e of card.querySelectorAll("*")) {
              const b = e.getBoundingClientRect();
              if (!b.width || b.right <= edge + 0.5) continue;
              let clip = false;
              for (let a = e.parentElement; a && a !== card; a = a.parentElement) if (/auto|scroll|hidden/.test(getComputedStyle(a).overflowX)) { clip = true; break; }
              if (!clip) out.push(`${name(e)}+${Math.round(b.right - edge)}`);
            }
          }
          for (const e of document.querySelectorAll("#page input:not([type=checkbox]), #page textarea, #page .btn-icon")) {
            const b = e.getBoundingClientRect();
            if (!b.width || e.closest(".table-wrap")) continue;              // the assessment table scrolls in its own region
            const least = e.classList.contains("btn-icon") ? 30 : parseFloat(e.style.width) || 100;
            if (b.width < least - 1) out.push(`${name(e)}=${Math.round(b.width)}`);
          }
          return { scroll: document.documentElement.scrollWidth - innerWidth, out: [...new Set(out)].slice(0, 5) };
        });
        m.squeezed = await squeezed(p);
        if (m.scroll > 0 || m.out.length || m.squeezed.length) bad.push({ w, ...m });
      }
      seen[lang] = { badge, dated, found, rows: await p.$$eval("#page .list-item > .grow", (xs) => xs.length), bad, errors };
      await ctx.close();
    }
    return seen;
  }, out);

  // F1: «Çıxış» below the 720 px screen; F5: a one-item «Rolu dəyiş» for the head; SYL-T3: the demo's own-role switcher
  await run("menu", async () => {
    const seen = {};
    for (const [role, w, h] of [["office", 1280, 720], ["office", 390, 844], ["dept_head", 1280, 720]]) {
      const x = await viaCard(role, { width: w, height: h });
      await x.p.click("#user-btn");
      await x.p.waitForSelector(".dropdown.menu #logout");
      await sleep(500);                                                    // the roles arrive after the menu opens
      const menu = await x.p.evaluate(() => {
        const dd = document.querySelector(".dropdown.menu");
        // what a click at an item's centre reaches, once the item is scrolled into the menu's view (a cover, e.g. the tour hint, wins)
        const reach = (n) => { n.scrollIntoView({ block: "nearest" }); const b = n.getBoundingClientRect();
          const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!hit && n.contains(hit) && b.bottom <= innerHeight; };
        return { labels: [...dd.querySelectorAll(".menu-label")].map((n) => n.textContent.trim()),
          roleTo: [...dd.querySelectorAll("[data-role-to]")].map((n) => n.dataset.roleTo),
          reachable: [...dd.querySelectorAll("[data-role-to], #logout")].every(reach), bottom: Math.round(dd.getBoundingClientRect().bottom) };
      });
      let out1 = "";
      try { await x.p.click("#logout", { timeout: 5000 }); await x.p.waitForFunction(() => location.hash === "#/login", null, { timeout: 5000 }); out1 = "login"; }
      catch (e) { out1 = String(e).split("\n")[0]; }
      seen[`${role}@${w}`] = { ...menu, logout: out1, view: h, errors: x.S.errors };
      await x.ctx.close();
    }
    return seen;
  }, out);

  // F9: the academic office's bottom bar was the dean's office's (Reyestr, Dəstək) with no Sillabus
  await run("bottom", async () => {
    const x = await viaCard("academic_office", { width: 390, height: 844 });
    const paths = await x.p.$$eval(".bottom-nav a", (xs) => xs.map((a) => a.dataset.path));
    await x.ctx.close();
    return { paths, errors: x.S.errors };
  }, out);

  // SYL-R2, SYL-W2: the head teacher submits a version, then saves a newer draft; the department head's read screen opens
  // the waiting version, offers «Qərar ver» on it and the window decides it
  await run("pending", async () => {
    const d = (await api(teacher, "GET", `/api/syllabi/${course}`)).latest.data;
    const waiting = (await api(teacher, "PUT", `/api/syllabi/${course}`, { data: { ...d, aim: "Gözləyən versiyanın məqsədi" } })).latest.id;
    await api(teacher, "POST", `/api/syllabi/${course}/versions/${waiting}/submit`, {});
    const draft = (await api(teacher, "PUT", `/api/syllabi/${course}`, { data: { ...d, aim: "Sonrakı qaralama" } })).latest.id;
    const x = await viaCard("dept_head");
    await open(x.p, `/syllabi/course/${course}`);
    const shown = await x.p.$eval("#rd-v", (n) => +n.value);
    const offered = !!(await x.p.$("#rd-decide"));
    await x.p.click("#rd-decide");
    await x.p.waitForSelector(".modal #sv-note");
    const title = await x.p.$eval(".modal .modal-h h3", (n) => n.textContent);
    const approved = await said(x.p, async () => { await x.p.click(".modal .modal-f button:has-text('Təsdiqlə')"); await confirmed(x.p); });
    await x.ctx.close();
    // SYL-W7: the academic office's window over a published version says what a comment does; the version goes back
    const office = await viaCard("academic_office");
    await open(office.p, "/syllabi");
    await office.p.click(`[data-open="${waiting}"]`);
    await office.p.waitForSelector(".modal #sv-note");
    const tells = await office.p.$eval("#sv-tells", (n) => n.innerText).catch(() => "");
    const described = await office.p.$eval("#sv-note", (n) => n.getAttribute("aria-describedby"));
    const returned = await said(office.p, async () => { await office.p.fill("#sv-note", "Gözləyən versiya qaytarılır"); await office.p.click(".modal .modal-f button:has-text('Geri qaytar')"); });
    await office.ctx.close();
    return { waiting, draft, shown, offered, title, approved, tells, described, returned, errors: [...x.S.errors, ...office.S.errors] };
  }, out);

  await browser.close();
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch(async (e) => {
  process.stdout.write(JSON.stringify({ fatal: String((e && e.stack) || e) }) + "\n");
  if (browser) await browser.close();
});
