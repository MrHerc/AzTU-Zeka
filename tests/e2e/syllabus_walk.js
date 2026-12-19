// The syllabus program's browser walk (S17, docs/review/syllabus-walk-2026-12.md), run by hand against a demo server of its
// own (it changes the database: never the one in data/):
//   ZEKA_DATA=/tmp/walk ZEKA_JOBS=0 python backend/run.py --port 5091 --reset
//   ZEKA_DATA=/tmp/walk node tests/e2e/syllabus_walk.js http://127.0.0.1:5091 az|en|ru <screenshot dir>
// One course per language goes through the nine steps of the plan (docs/plans/syllabus/final-plan.md §3): draft → checklist →
// note → submit → return → a newer draft beside a submitted version → approval with the protocol → the next submission
// withdraws the approved version → publication over a recorded score with the permission → the student → print → QR →
// verification → a newer publication replaces the code; batch drafts; a faculty's academic office. Every screen is opened
// at 1440 and 390 px: a JS error, a 5xx, a page wider than the screen and (en, ru) a line still in Azerbaijani that is not
// the walk's own data are reported. Prints one JSON object: {steps: {<step>: {...}}, problems: [...]}.
const { chromium } = require("playwright");
const { execFileSync } = require("child_process");
const path = require("path");

const [base, lang = "az", shots = ""] = process.argv.slice(2);
const ROOT = path.resolve(__dirname, "..", "..");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const SIZES = [[1440, 900], [390, 844]];
const AZ = /[əƏğĞıİşŞçÇöÖüÜ]/;
const problems = [];
const known = new Set();                  // the walk's data and people's names: written in Azerbaijani on purpose
let browser;

const sql = (q, args = []) => JSON.parse(execFileSync("python", ["-c",
  "import json,os,sqlite3,sys;c=sqlite3.connect(os.path.join(os.environ['ZEKA_DATA'],'campus.db'));c.row_factory=sqlite3.Row;" +
  "print(json.dumps([dict(r) for r in c.execute(sys.argv[1],json.loads(sys.argv[2]))]))", q, JSON.stringify(args)], { encoding: "utf8" }));
// the job syllabus.drafts at once, four chunks of five (the runner would take one every 30 s)
const drafts = () => execFileSync("python", ["-c", "import sys;sys.path.insert(0,sys.argv[1]);from zeka.legacy import store;" +
  "from zeka.modules.syllabus import service;c=store.connect();print([service.drafts_work(c) for _ in range(4)]);c.close()",
  path.join(ROOT, "backend")], { encoding: "utf8" });

async function actor(role, name = role) {
  const ctx = await browser.newContext({ viewport: { width: SIZES[0][0], height: SIZES[0][1] } });
  await ctx.addInitScript((l) => { try { localStorage.setItem("zeka-lang", l); } catch { /* default language */ } }, lang);
  const p = await ctx.newPage();
  const x = { ctx, p, name, errors: [], refused: [] };
  p.on("pageerror", (e) => x.errors.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error" && !/status of 4\d\d/.test(m.text())) x.errors.push(m.text()); });
  p.on("response", (r) => {
    if (!r.url().startsWith(base)) return;
    if (r.status() >= 500) x.errors.push(`${r.status()} ${r.request().method()} ${r.url()}`);
    else if (r.status() >= 400) x.refused.push(`${r.status()} ${r.request().method()} ${r.url().slice(base.length)}`);
  });
  if (role) {
    await api(x, "POST", "/api/auth/demo", { role });
    await api(x, "PUT", "/api/me/prefs", { tours: [role, "teacher", "office", "dept_head", "academic_office", "student", "admin", "leader"] });
    x.user = (await api(x, "GET", "/api/bootstrap")).user;
    known.add(x.user.full_name);
  }
  return x;
}
async function api(x, method, p, data, ok = 300) {
  const r = await x.ctx.request.fetch(base + p, { method, data, headers: { "X-Lang": lang } });
  if (r.status() >= ok) throw new Error(`${method} ${p}: ${r.status()} ${await r.text()}`);
  return r.headers()["content-type"]?.startsWith("application/json") ? r.json() : r.text();
}
// the visible text's lines in Azerbaijani that are none of the walk's data (en, ru only)
async function untranslated(p) {
  if (lang === "az") return [];
  const lines = await p.evaluate(() => {
    const root = [document.querySelector("#page"), ...document.querySelectorAll(".modal, .toast, nav, header")].filter(Boolean);
    return root.flatMap((n) => n.innerText.split("\n")).map((s) => s.trim()).filter(Boolean);
  });
  return [...new Set(lines.filter((s) => AZ.test(s) && ![...known].some((k) => k && (s.includes(k) || k.includes(s)))))];
}
// a screen at both sizes: errors, horizontal overflow, untranslated lines, a screenshot each
async function screen(x, step, what, hash, ready = "#page:not(:has([aria-busy='true']))") {
  const seen = {};
  for (const [w, h] of SIZES) {
    await x.p.setViewportSize({ width: w, height: h });
    if (hash.startsWith("/syllabus/") || hash.startsWith("/verify/")) await x.p.goto(base + hash + (hash.includes("?") ? "&" : "?") + `lang=${lang}`);
    else await x.p.goto(`${base}/?r=${Date.now()}#${hash}`);
    await x.p.waitForSelector(ready, { timeout: 10000 }).catch(() => null);
    await sleep(400);
    const over = await x.p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    const az = hash.startsWith("/syllabus/") ? [] : await untranslated(x.p);    // the printed syllabus is official: Azerbaijani (C8)
    if (over > 0) problems.push({ step, what, width: w, problem: `page ${over}px wider than the screen` });
    az.forEach((s) => problems.push({ step, what, width: w, problem: "untranslated", text: s }));
    if (shots) await x.p.screenshot({ path: path.join(shots, `${lang}-${step}-${what}-${w}.png`) });
    seen[w] = { over, untranslated: az.length };
  }
  await x.p.setViewportSize({ width: SIZES[0][0], height: SIZES[0][1] });
  return seen;
}
async function said(p, action) {
  await p.evaluate(() => document.querySelectorAll(".toast").forEach((n) => n.remove()));
  await action();
  return (await p.waitForSelector(".toast", { timeout: 8000 })).innerText();
}
const open = async (x, hash) => { await x.p.goto(`${base}/?r=${Date.now()}#${hash}`); await x.p.waitForSelector("#page:not(:has([aria-busy='true']))"); await sleep(300); };
const confirmed = async (p) => { await sleep(200); await p.locator(".modal-back .modal-f .btn-primary").last().click(); };   // the step's own confirmation
const lines = (p, sel = "#syl-checks li") => p.$$eval(sel, (xs) => xs.map((li) => li.innerText.trim().replace(/\s+/g, " ")));
// a decision window's action by its place: the modal's footer buttons (return, approve | publish)
const action = (p, cls) => p.click(`.modal .modal-f button${cls}`);
const steps = {};
async function step(id, fn) {
  try { steps[id] = await fn(); } catch (e) { steps[id] = { error: String((e && e.stack) || e) }; problems.push({ step: id, problem: "threw", text: String(e).slice(0, 400) }); }
}
const data = (d) => { JSON.stringify(d, (k, v) => { if (typeof v === "string" && v.length > 2) known.add(v); return v; }); return d; };

(async () => {
  browser = await chromium.launch();
  const admin = await actor("admin"), teacher = await actor("teacher"), head = await actor("dept_head"), office = await actor("office");
  const registrar = await actor("academic_office"), student = await actor("student"), leader = await actor("leader");
  const term = sql("SELECT id FROM academic_terms WHERE active=1 AND teaching_start <= date('now') ORDER BY teaching_start DESC LIMIT 1")[0].id;
  const dep = sql("SELECT department_id d FROM users WHERE username='kafedra'")[0].d;
  const code = `WK-${lang.toUpperCase()}`;
  const name = `Gəzinti fənni ${lang}`;
  const old = sql("SELECT id FROM courses WHERE code=?", [code])[0];
  if (old) throw new Error(`${code} exists: start from a fresh database (--reset)`);
  const cid = (await api(admin, "POST", "/api/directory/courses", { code, name, credits: 5, term_id: term, teacher_id: teacher.user.id, department_id: dep })).id;
  await api(admin, "POST", `/api/directory/courses/${cid}/enrollments`, { user_id: student.user.id });
  [code, name, "Rektorluq", "Rauf Əliyev"].forEach((k) => known.add(k));
  sql("SELECT name FROM faculties UNION SELECT name FROM departments UNION SELECT name FROM academic_terms UNION SELECT full_name FROM users WHERE role<>'student'")
    .forEach((r) => known.add(r.name));

  // 1. the assistant's draft of a course with no material, the checklist, a block fixed from its line, saved
  await step("1-draft", async () => {
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const empty = await teacher.p.$eval("#page .empty", (n) => n.innerText.replace(/\s+/g, " "));
    const made = await said(teacher.p, () => teacher.p.click("#gen-empty"));
    await sleep(400);
    const focused = await teacher.p.evaluate(() => document.activeElement.dataset.where || "");
    await teacher.p.fill('[data-where="outcomes.0.text"]', "Sabit cərəyan dövrələrində Kirxhof qanunlarını tətbiq edərək cərəyanları hesablayır");
    const saved = await said(teacher.p, () => teacher.p.click("#save"));
    await sleep(400);
    const blocked = await lines(teacher.p);
    const submit = await teacher.p.$eval("#submit", (b) => b.disabled).catch(() => "absent");
    // the rest of the text through the API (the walk's content), one block left: N2 assessed by no component
    const d = data((await api(teacher, "GET", `/api/syllabi/${cid}`)).latest.data);
    d.aim = "Elektrik dövrələrinin təhlili üzrə bacarıq formalaşdırmaq";
    d.outcomes = [{ id: "N1", text: d.outcomes[0].text, bloom: "apply" },
      { id: "N2", text: "Keçid proseslərini zaman sabiti ilə izah edir", bloom: "understand" }];
    d.plan.forEach((w, i) => { w.topic = `Mövzu ${w.week}: dövrə təhlili, hissə ${i + 1}`; w.outcomes = i === 0 ? ["N1", "N2"] : []; });
    d.literature = [{ title: "Elektrik dövrələrinin nəzəriyyəsi, dərslik", kind: "main" }];
    d.assessment.forEach((a) => { a.outcomes = a.kind === "exam" ? ["N1"] : []; });
    data(d);
    await api(teacher, "PUT", `/api/syllabi/${cid}`, { data: d });
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const before = await lines(teacher.p);
    const jump = await teacher.p.$$eval("#syl-checks [data-jump]", (xs) => xs.map((b) => b.dataset.jump));
    const unassessed = jump.find((w) => w.startsWith("outcomes.1")) || jump[0];
    await teacher.p.click(`#syl-checks [data-jump="${unassessed}"]`);
    await sleep(400);
    const atField = await teacher.p.evaluate(() => document.activeElement.dataset.where || document.activeElement.tagName);
    const exam = d.assessment.findIndex((a) => a.kind === "exam");
    await teacher.p.check(`[data-a-out="${exam}"][value="N2"]`);
    const fixed = await said(teacher.p, () => teacher.p.click("#save"));
    await sleep(400);
    const after = await lines(teacher.p);
    const enabled = await teacher.p.$eval("#submit", (b) => !b.disabled).catch(() => "absent");
    return { empty, made, focused, saved, blocked, submitDisabled: submit, before, unassessed, atField, fixed, after, submitEnabled: enabled,
      screens: await screen(teacher, "1-draft", "editor", `/teacher/syllabus?course=${cid}`) };
  });

  // 2. the dean's office writes a note on the draft, the teacher resolves it
  await step("2-note", async () => {
    await open(office, `/syllabi/course/${cid}`);
    await office.p.selectOption("#nt-sec", "plan");
    await office.p.fill("#nt-item", lang === "az" ? "Həftə 3" : "N2");
    await office.p.fill("#nt-text", "3-cü həftənin fəaliyyətini dəqiqləşdirin");
    known.add("3-cü həftənin fəaliyyətini dəqiqləşdirin");
    known.add("Həftə 3");
    const wrote = await said(office.p, () => office.p.click("#note-form button[type=submit]"));
    const read = await screen(office, "2-note", "read-office", `/syllabi/course/${cid}`);
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const open1 = await teacher.p.$$eval("[data-resolve]", (xs) => xs.length);
    const resolved = await said(teacher.p, () => teacher.p.click("[data-resolve]"));
    await sleep(300);
    const open2 = await teacher.p.$$eval("[data-resolve]", (xs) => xs.length);
    const notice = (await api(teacher, "GET", "/api/notifications")).items?.[0]?.title || "";
    return { wrote, open: [open1, open2], resolved, notice, read, editor: await screen(teacher, "2-note", "editor-notes", `/teacher/syllabus?course=${cid}`) };
  });

  // 3. submitted, returned by the department head with a note, fixed and submitted again
  await step("3-return", async () => {
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const sent = await said(teacher.p, async () => { await teacher.p.click("#submit"); await confirmed(teacher.p); });
    const queue = await screen(head, "3-return", "queue-head", "/syllabi");
    await open(head, "/syllabi");
    await head.p.click(`tr:has-text("${code}") [data-open]`);
    await head.p.waitForSelector("#sv-note");
    if (shots) for (const [w, h] of SIZES) { await head.p.setViewportSize({ width: w, height: h }); await sleep(300); await head.p.screenshot({ path: path.join(shots, `${lang}-3-return-window-${w}.png`) }); }
    await head.p.setViewportSize({ width: 1440, height: 900 });
    const az = await untranslated(head.p);
    az.forEach((s) => problems.push({ step: "3-return", what: "decision window", problem: "untranslated", text: s }));
    await head.p.fill("#sv-note", "Ədəbiyyat siyahısına ikinci mənbə əlavə edin");
    known.add("Ədəbiyyat siyahısına ikinci mənbə əlavə edin");
    const returned = await said(head.p, () => action(head.p, ":not(.btn-primary)"));
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const banner = await teacher.p.$eval("#page .notice", (n) => n.innerText.replace(/\s+/g, " ")).catch(() => "");
    const d = data((await api(teacher, "GET", `/api/syllabi/${cid}`)).latest.data);
    d.literature.push({ title: "Elektrotexnikanın əsasları, dərs vəsaiti", kind: "extra" });
    data(d);
    await api(teacher, "PUT", `/api/syllabi/${cid}`, { data: d });
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const again = await said(teacher.p, async () => { await teacher.p.click("#submit"); await confirmed(teacher.p); });
    return { sent, returned, banner, again, queue, returnedScreen: await screen(teacher, "3-return", "editor-after", `/teacher/syllabus?course=${cid}`) };
  });

  // 4. a newer draft beside the submitted version; the submitted one is approved with the meeting's protocol
  await step("4-approve", async () => {
    const d = data((await api(teacher, "GET", `/api/syllabi/${cid}`)).latest.data);
    d.aim += " və ölçmə";
    data(d);
    const draft = (await api(teacher, "PUT", `/api/syllabi/${cid}`, { data: d })).latest;
    await open(head, "/syllabi");
    await head.p.click(`tr:has-text("${code}") [data-open]`);
    await head.p.waitForSelector("#sv-pno");
    await head.p.fill("#sv-pno", "12");
    await head.p.fill("#sv-pdate", sql("SELECT date('now','-1 day') d")[0].d);
    const approved = await said(head.p, async () => { await action(head.p, ".btn-primary"); await confirmed(head.p); });
    const st = await api(head, "GET", `/api/syllabi/${cid}`);
    return { draft: draft.version, approved, statuses: st.versions.map((v) => `${v.version}:${v.status}`),
      read: await screen(head, "4-approve", "read-head", `/syllabi/course/${cid}`) };
  });

  // 5. the newer draft is submitted: the approved, unpublished version is withdrawn; the new one is approved
  await step("5-withdraw", async () => {
    await open(teacher, `/teacher/syllabus?course=${cid}`);
    const sent = await said(teacher.p, async () => { await teacher.p.click("#submit"); await confirmed(teacher.p); });
    const st = await api(head, "GET", `/api/syllabi/${cid}`);
    const read = await screen(head, "5-withdraw", "read-withdrawn", `/syllabi/course/${cid}?v=${st.versions.find((v) => v.status === "withdrawn")?.id || ""}`);
    const badge = await head.p.$eval("#page .row.wrap.mb .badge", (n) => n.innerText).catch(() => "");
    await open(head, "/syllabi");
    await head.p.click(`tr:has-text("${code}") [data-open]`);
    await head.p.waitForSelector("#sv-note");
    const approved = await said(head.p, async () => { await action(head.p, ".btn-primary"); await confirmed(head.p); });
    return { sent, statuses: st.versions.map((v) => `${v.version}:${v.status}`), badge, approved, read };
  });

  // 6. a score is recorded; the academic office publishes with the permission; the student reads, prints, checks the QR
  let first = null;
  await step("6-publish", async () => {
    const table = await api(teacher, "GET", `/api/journal/courses/${cid}/grades`);
    const comp = table.columns.find((c) => c.kind === "component");
    await api(teacher, "PUT", `/api/journal/courses/${cid}/grades`, { cells: [{ student_id: student.user.id, component: comp.key, score: 5 }] });
    await open(registrar, "/syllabi");
    await registrar.p.click(`tr:has-text("${code}") [data-open]`);
    await registrar.p.waitForSelector("#sv-note");
    const override = await registrar.p.$eval("#sv-override", (n) => !n.hidden);
    const az = await untranslated(registrar.p);
    az.forEach((s) => problems.push({ step: "6-publish", what: "publish window", problem: "untranslated", text: s }));
    if (shots) await registrar.p.screenshot({ path: path.join(shots, `${lang}-6-publish-window-1440.png`) });
    await registrar.p.check("#sv-ok");
    await registrar.p.fill("#sv-note", "Kafedranın qərarı ilə sxem dəyişir");
    const published = await said(registrar.p, async () => { await action(registrar.p, ".btn-primary"); await confirmed(registrar.p); });
    first = sql("SELECT id, version, verify_code FROM syllabus_versions WHERE course_id=? AND status='published'", [cid])[0];
    const course = await screen(student, "6-publish", "student-course", `/student/course/${cid}`);
    const button = await student.p.$("[data-syl]");
    const print = await screen(student, "6-publish", "print", `/syllabus/${cid}`, "body");
    const page = await student.p.content();
    const verify = await screen(leader, "6-publish", "verify", `/verify/syllabus/${first.verify_code}`, "body");
    const verdict = await leader.p.$eval("h1, h2", (n) => n.innerText).catch(() => "");
    return { override, published, first, studentButton: !!button, qr: page.includes("<svg") && page.includes(first.verify_code),
      watermark: /DEMO/.test(page), course, print, verify, verdict };
  });

  // 7. a newer version is published with a note: the first code now says «replaced»; the enrolled student is told (C6)
  await step("7-replace", async () => {
    const d = data((await api(teacher, "GET", `/api/syllabi/${cid}`)).latest.data);
    d.literature.push({ title: "Dövrələr nəzəriyyəsindən məsələlər toplusu", kind: "extra" });
    data(d);
    const v = (await api(teacher, "PUT", `/api/syllabi/${cid}`, { data: d })).latest;
    await api(teacher, "POST", `/api/syllabi/${cid}/versions/${v.id}/submit`);
    await api(head, "POST", `/api/syllabi/${cid}/versions/${v.id}/approve`, {});
    await open(registrar, "/syllabi");
    await registrar.p.click(`tr:has-text("${code}") [data-open]`);
    await registrar.p.waitForSelector("#sv-note");
    const override = await registrar.p.$eval("#sv-override", (n) => !n.hidden);
    await registrar.p.fill("#sv-note", "Əlavə ədəbiyyat");
    const published = await said(registrar.p, async () => { await action(registrar.p, ".btn-primary"); await confirmed(registrar.p); });
    const verify = await screen(leader, "7-replace", "verify-replaced", `/verify/syllabus/${first.verify_code}`, "body");
    const verdict = await leader.p.$eval("h1, h2", (n) => n.innerText).catch(() => "");
    const told = ((await api(student, "GET", "/api/notifications")).items || []).map((n) => n.title).slice(0, 3);
    const notes = await screen(student, "7-replace", "student-notifications", "/notifications");
    return { override, published, verdict, told, verify, notes };
  });

  // 8. batch drafts of the next term, as the academic office: the walk's course offered again copies its published
  // syllabus (C5); a course with no material and no earlier syllabus gets no invented draft, its head is told (ELM-2206)
  await step("8-batch", async () => {
    const next = sql("SELECT id FROM academic_terms WHERE teaching_start > (SELECT teaching_start FROM academic_terms WHERE id=?) ORDER BY teaching_start LIMIT 1", [term])[0];
    const again = (await api(admin, "POST", "/api/directory/courses", { code, name, credits: 5, term_id: next.id, teacher_id: teacher.user.id, department_id: dep })).id;
    const ov = await screen(registrar, "8-batch", "overview-next", `/syllabi/overview?term=${next.id}`);
    let toast = "";
    if (await registrar.p.$("#ov-drafts")) toast = await said(registrar.p, () => registrar.p.click("#ov-drafts"));
    await sleep(500);
    const pending = await registrar.p.$eval("#ov-pending", (n) => n.innerText).catch(() => "");
    const ran = drafts().trim();
    const copied = sql("SELECT version, status, source FROM syllabus_versions WHERE course_id=?", [again]);
    const editor = await screen(teacher, "8-batch", "editor-copied", `/teacher/syllabus?course=${again}`);
    const banner = await teacher.p.$eval("#page", (n) => n.innerText.split("\n").filter((l) => /WK-|2026\/2027/.test(l)).slice(0, 3)).catch(() => []);
    const told = ((await api(teacher, "GET", "/api/notifications")).items || []).map((n) => n.title).filter((s) => /ELM|sillab|syllab|силлаб/i.test(s)).slice(0, 8);
    const elm = sql("SELECT co.code, v.version, v.status, v.source FROM courses co LEFT JOIN syllabus_versions v ON v.course_id=co.id WHERE co.term_id=? ORDER BY co.code", [next.id]);
    const after = await screen(registrar, "8-batch", "overview-after", `/syllabi/overview?term=${next.id}`);
    const headView = await screen(head, "8-batch", "overview-head", `/syllabi/overview?term=${next.id}`);
    return { toast, pending, ran, copied, banner, told, courses: elm, ov, after, headView, editor };
  });

  // 9. an academic office granted one faculty: another faculty's course is in neither its queue nor its overview, and 404
  await step("9-faculty", async () => {
    let other = sql("SELECT co.id FROM courses co WHERE co.code='WK-OTHER'")[0];
    if (!other) {
      const fac = (await api(admin, "POST", "/api/directory/faculties", { code: "WKF", name: "Gəzinti fakültəsi" })).id;
      const d2 = (await api(admin, "POST", "/api/directory/departments", { faculty_id: fac, code: "WKD", name: "Gəzinti kafedrası" })).id;
      const t2 = sql("SELECT id FROM users WHERE username='leyla'")[0].id;
      other = { id: (await api(admin, "POST", "/api/directory/courses", { code: "WK-OTHER", name: "Başqa fakültənin fənni", credits: 5, term_id: term, teacher_id: t2, department_id: d2 })).id };
    }
    known.add("Gəzinti fakültəsi"); known.add("Gəzinti kafedrası"); known.add("Başqa fakültənin fənni");
    const fid = sql("SELECT d.faculty_id f FROM departments d WHERE d.id=?", [dep])[0].f;
    const rauf = teacher.user.id;
    const has = sql("SELECT 1 FROM role_grants WHERE user_id=? AND role='academic_office'", [rauf]).length;
    if (!has) await api(admin, "POST", `/api/admin/users/${rauf}/roles`, { role: "academic_office", scope_type: "faculty", scope_id: fid });
    const fo = await actor("teacher", "faculty academic office");
    await api(fo, "POST", "/api/me/role", { role: "academic_office" });
    const queue = (await api(fo, "GET", "/api/syllabi/queue")).items.map((i) => i.code);
    const ov = (await api(fo, "GET", `/api/syllabi/overview?term=${term}&q=WK`)).items.map((i) => i.code);
    const r = await fo.ctx.request.get(`${base}/api/syllabi/${other.id}`);
    const screens = { queue: await screen(fo, "9-faculty", "queue", "/syllabi"), overview: await screen(fo, "9-faculty", "overview", `/syllabi/overview?term=${term}`) };
    fo.errors.forEach((e) => problems.push({ step: "9-faculty", problem: "js", text: e }));
    return { queue, overview: ov, otherSeen: ov.includes("WK-OTHER") || queue.includes("WK-OTHER"), otherStatus: r.status(), screens, refused: fo.refused };
  });

  for (const x of [admin, teacher, head, office, registrar, student, leader]) {
    x.errors.forEach((e) => problems.push({ actor: x.name, problem: "js", text: e }));
  }
  const refused = Object.fromEntries([teacher, head, office, registrar, student, leader].map((x) => [x.name, x.refused]));
  console.log(JSON.stringify({ lang, course: cid, steps, refused, problems }, null, 1));
  await browser.close();
})().catch(async (e) => { console.log(JSON.stringify({ lang, fatal: String((e && e.stack) || e), steps, problems }, null, 1)); if (browser) await browser.close(); process.exit(1); });
