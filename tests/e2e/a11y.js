// axe-core on the ten main pages (tasks/todo.md, Task 42: WCAG 2.2 AA) and on the screens added since Checkpoint F,
// driven by tests/integration/test_a11y.py:
//   node tests/e2e/a11y.js <base url> <teacher course id> '{"editor": <course>, "course": <course>, "version": <syllabus version>, "draft": <timetable version>,
//     "published": <course with a published syllabus>, "code": <its verification code>, "summer": <term>,
//     "work": <an assignment the demo student handed a version in for>, "cw_course": <the demo teacher's ELM-2105>,
//     "cw_group": <the demo student's group>, "rubric": <the demo's published assignment with a rubric>,
//     "lesson": <a held lesson of the course>, "dm": <the demo student's conversation with the demo teacher>, "channel": <a class chat of hers>,
//     "report": <her report of the teacher's answer>, "teacher_name": "<the demo teacher's first name>",
//     "doc": <a submitted lab work of the demo teacher>, "doc_course": <its course>, "doc_section": "<its theory section>"}'
// axe-core comes from AXE_CORE (the path of axe.min.js) or require.resolve("axe-core"). Each page is checked in
// Azerbaijani after it has settled, with the tour and the consent modal already done: a main page on a desktop and on a
// phone, a screen added since Checkpoint F at 1280 and 390 px, each in the light and the dark theme, the screen in the
// state named (the picker or the reviewer's window open). Then the keyboard: the user menu and the picker open with Enter, show
// where the focus is, close with Escape and give the focus back to the button that opened them.
// Prints one JSON line: { "<page>/<view>": { url, wide, violations: [{ id, impact, help, count, targets }] }, "keys/<view>": {...} }
// (wide: the pixels the page scrolls sideways)
// or { fatal }.
const fs = require("fs");
const { chromium, devices } = require("playwright");

const [base, course, more] = process.argv.slice(2);
const X = JSON.parse(more || "null");
const AXE = fs.readFileSync(process.env.AXE_CORE || require.resolve("axe-core/axe.min.js"), "utf8");
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const PAGES = [
  ["sign-in", null, "/#/login"],
  ["student-home", "student", "/#/student"],
  ["student-schedule", "student", "/#/student/schedule"],
  ["tutor", "student", "/#/student/tutor"],
  ["e-services", "student", "/#/student/services"],
  ["teacher-home", "teacher", "/#/teacher"],
  ["teacher-course", "teacher", `/#/teacher/course/${course}`],
  ["office-requests", "office", "/#/office"],
  ["leader-dashboard", "leader", "/#/leader"],
  ["admin-settings", "admin", "/#/admin/settings"],
];
// since Checkpoint F: a demo login, then the granted role where the page belongs to one, and what opens the state checked
const picker = async (p) => { await p.click('[data-o-tags="N1"]'); await p.waitForSelector("#fw-list .list-item"); };
const review = async (p) => { await p.click(`[data-open="${X.version}"]`); await p.waitForSelector(".modal #sv-note"); };
const tab = (k, sel) => async (p) => { await p.click(`[data-tab="${k}"]`); await p.waitForSelector(sel); };
// Task 49 (I-29): a statement's window; the second factor's dialog as prod opens it on a 403 step_up_required (the demo asks
// none, so the answer is made here); the sign-in page as prod draws it, with the password reset's dialog open
const sheet = async (p) => { await p.click("[data-st]"); await p.waitForSelector(".modal table"); };
const stepUp = async (p) => {
  await p.route("**/api/journal/step-up-probe", (r) => r.fulfill({ status: 403, contentType: "application/json",
    body: JSON.stringify({ error: "Bu əməliyyat ikinci addımın kodu ilə təsdiqlənir", code: "step_up_required" }) }));
  await p.evaluate(() => import("/static/js/core.js").then((m) => { m.api.post("/api/journal/step-up-probe", {}).catch(() => {}); }));
  await p.waitForSelector(".modal #step-up-code");
};
const asProd = (p) => p.route("**/api/bootstrap", async (r) => {
  const res = await r.fetch();
  const b = await res.json();
  b.app.mode = "prod";
  await r.fulfill({ response: res, json: b });
});
const forgot = async (p) => { await p.click("#forgot-open"); await p.waitForSelector(".modal #forgot-login"); };
const readOnly = async (p) => {
  await p.waitForSelector("#g-table tbody tr");
  if (await p.$("#g-table input")) throw new Error("the grade table has inputs: not a read-only view");
};
const SCREENS = X ? [
  ["login", null, "/#/login"],
  ["syllabus-picker", "teacher", `/#/teacher/syllabus?course=${X.editor}`, null, picker],
  ["syllabus-review", "dept_head", "/#/syllabi", null, review],
  ["syllabus-print", "dept_head", `/syllabus/${X.course}?v=${X.version}&lang=az`],
  ["framework-coverage", "leader", "/#/frameworks/coverage"],
  ["hours-report", "office", `/#/timetable/hours/${X.draft}`, "academic_office"],
  ["timetable-builder", "office", "/#/admin/timetable/build", "academic_office"],
  ["timetable-version", "office", `/#/admin/timetable/build/version/${X.draft}`, "academic_office"],
  ["dept-timetable", "teacher", "/#/dept/timetable?tab=teachers", "dept_head"],
  ["teacher-availability", "teacher", "/#/teacher/availability"],
  ["faculty-timetable", "office", "/#/office/timetable"],
  ["syllabus-overview", "dept_head", "/#/syllabi/overview"],
  ["syllabus-read", "office", `/#/syllabi/course/${X.published}`, null, (p) => p.waitForSelector("#syl-notes [data-note]")],
  ["syllabus-verify", null, `/verify/syllabus/${X.code}`],
  ["admin-requests", "admin", "/#/admin/requests"],                                  // Task 49 (I-17)
  ["password-reset", null, "/#/reset/0123456789abcdefghijklmnopqrstuvwxyzABCDEFG"],    // Task 49 (I-18): the link's page
  ["integrity-alerts", "office", "/#/academic/integrity", "academic_office"],          // Task 49 (I-23): the alerts
  ["integrity-runs", "office", "/#/academic/integrity", "academic_office", tab("runs", "#int-box table")],
  ["integrity-ledger", "office", "/#/academic/integrity", "academic_office", tab("ledger", "#int-box table")],
  ["course-ledger", "teacher", `/#/ledger?course=${course}`],                          // a teacher's course ledger
  ["admin-audit", "admin", "/#/admin/audit"],                                          // Task 49 (I-26): the filters
  ["office-statements", "office", `/#/office/statements?term=${X.summer}`],            // Task 49 (I-29): E3, the summer school's closed statement
  ["office-statement", "office", `/#/office/statements?term=${X.summer}`, null, sheet],
  ["office-corrections", "office", "/#/office/corrections"],                           // E4, the dean's office's queue
  ["journal-corrections", "teacher", "/#/journal/corrections"],                        // E4, the teacher's requests
  ["academic-records", "academic_office", "/#/academic/records"],                      // E5: a correction to apply
  ["academic-orders", "academic_office", "/#/academic/records?tab=orders"],            // E5: the registry of orders
  ["academic-term", "academic_office", `/#/academic/records?tab=term&term=${X.summer}`],   // E5: the term's close (all closed)
  ["step-up", "teacher", "/#/journal", null, stepUp],                                  // E8: the second factor again
  ["password-forgot", null, "/#/login", null, forgot, asProd],                         // E8: «Parolu unutmuşam»
  ["notification-settings", "student", "/#/profile/notifications"],
  ["student-work", "student", "/#/student/work?tab=submitted"],
  ["student-assignment", "student", `/#/student/work/${X.work}`],
  ["teacher-classes", "teacher", "/#/teacher/classes"],
  ["teacher-class", "teacher", `/#/teacher/class/${X.cw_course}/${X.cw_group}?tab=students`],
  ["assignment-status", "teacher", `/#/teacher/assignment/${X.work}`],
  ["teacher-grading", "teacher", `/#/teacher/grade/${X.work}`, null, async (p) => { await p.waitForSelector("#gr-score"); }],
  ["class-stream", "teacher", `/#/teacher/class/${X.cw_course}/${X.cw_group}?tab=stream`],
  ["student-stream", "student", `/#/student/course/${X.cw_course}`],
  ["dept-classes", "dept_head", "/#/dept/classes"],
  ["dept-class", "dept_head", `/#/dept/classes/${X.cw_course}`],
  // the demo's rubric assignment (CW-53): the teacher picks levels, the student reads the rubric
  ["rubric-grading", "teacher", `/#/teacher/grade/${X.rubric}`, null, async (p) => { await p.waitForSelector("#gr-score"); }],
  ["rubric-assignment", "student", `/#/student/work/${X.rubric}`],
  // the journal's tables where these roles find nothing to focus inside (the admin only reads grades): each scroll box takes the focus itself
  ["journal-grades", "admin", `/#/journal?view=grades&course=${course}`, null, readOnly],
  ["journal-standing", "dept_head", `/#/journal?view=standing&course=${course}`, null, async (p) => { await p.waitForSelector(".card.mt .table-wrap"); }],
  ["journal-debts", "office", "/#/journal?view=debts"],
  // a held lesson the department head may still mark: each unselected mark is a radio with aria-checked="false", never ""
  ["journal-lesson", "dept_head", `/#/journal/lesson/${X.lesson}`, null, async (p) => { await p.waitForSelector('[role="radio"]'); }],
  // Task 52 (B3): office hours, the teacher's ranges and closed days, the student's free seats, the dean's office's numbers
  ["office-hours-teacher", "teacher", "/#/office-hours", null, async (p) => { await p.waitForSelector("[data-add]"); }],
  ["office-hours-student", "student", "/#/office-hours"],
  ["staff-office-hours", "office", "/#/staff/office-hours", null, async (p) => { await p.waitForSelector("table"); }],
  // Task 52 (UI-07): the inbox, a conversation (full screen at 390 px), «Yeni mesaj» with the people found, a class chat as
  // its teacher, the academic office's queue and a report with its frozen copy opened by a reason
  ["inbox", "student", "/#/messages", null, async (p) => { await p.waitForSelector("#dm-direct"); }],
  ["inbox-conversation", "student", `/#/messages/${X.dm}`, null, async (p) => { await p.waitForSelector("#dm-log .dm"); }],
  ["inbox-new", "student", "/#/messages", null, async (p) => { await p.click("#dm-new"); await p.fill("#dm-who", X.teacher_name); await p.waitForSelector("[data-start]"); }],
  ["class-channel", "teacher", `/#/messages/${X.channel}`, null, async (p) => { await p.waitForSelector("#dm-log .dm"); }],
  ["message-reports", "academic_office", "/#/staff/messages/reports", null, async (p) => { await p.waitForSelector("#rep-table"); }],
  ["message-report", "academic_office", `/#/staff/messages/reports/${X.report}`, null, async (p) => {
    await p.fill("#rep-reason", "Şikayətin baxışı üçün açılır"); await p.click("#rep-open"); await p.waitForSelector("#rep-copy-h"); }],
  // Task 51 (T-34): the tutor's chat (code block, formulas, a check question, hints only), the course's insights, the AI page
  ["tutor-chat", "student", `/#/student/tutor/${course}`, null, async (p) => { await p.waitForSelector("#cs .msg.ai .code-block"); await p.waitForSelector("#cs .hint-only"); }],
  ["teacher-tutor-insights", "teacher", `/#/teacher/course/${course}?tab=insights`, null, async (p) => { await p.waitForSelector("#tab [data-tour=ins-stats]"); }],
  ["admin-ai", "admin", "/#/admin/ai", null, async (p) => { await p.waitForSelector("#ai-save"); }],
  // the races audit (2026-12-22): a test before its start, and one under way (its attempt goes on in the next view)
  ["quiz-start", "student", `/#/student/quiz/${X.quizzes[0]}`, null, async (p) => { await p.waitForSelector("#quiz-start"); }],
  ["quiz-answers", "student", `/#/student/quiz/${X.quizzes[1]}`, null, async (p) => {
    await p.waitForSelector("#quiz-start, .q-card"); if (await p.$("#quiz-start")) await p.click("#quiz-start"); await p.waitForSelector(".q-card"); }],
  // Task 54 (U-08): the home page's «Bu gün» card, the week with a block, suggestions and an answer, the deadlines, the
  // warnings with their numbers open, and the three windows (a block's time, the settings, the calendar)
  ["student-home", "student", "/#/student", null, async (p) => { await p.waitForSelector("#today-card li button"); }],
  ["student-week", "student", "/#/student/week", null, async (p) => { await p.waitForSelector(".wk-item.block"); await p.waitForSelector(".wk-item.suggestion");
    await p.click("[data-ask]"); await p.waitForSelector("#wk-answer .wk-ref"); }],
  ["student-week-deadlines", "student", "/#/student/week?tab=deadlines", null, async (p) => { await p.click("#wk-open"); await p.waitForSelector(".wk-dl"); }],
  ["student-week-warnings", "student", "/#/student/week?tab=warnings", null, async (p) => { await p.click(".wk-warn.critical summary"); await p.waitForSelector("#wk-muted"); }],
  ["student-week-move", "student", "/#/student/week", null, async (p) => { await p.locator(".wk-item.block", { hasText: "Həftənin hesabatı" }).locator("[data-act-move]").click(); await p.waitForSelector("#wk-day");   // the demo's own block is overdue work's: any day fits it
    await p.selectOption("#wk-day", { index: 14 }); await p.click(".modal-f .btn-primary"); await p.waitForSelector(".wk-err:not(:empty)"); }],
  ["student-week-settings", "student", "/#/student/week", null, async (p) => { await p.click("#wk-set"); await p.waitForSelector("#wk-max"); }],
  ["student-week-export", "student", "/#/student/week", null, async (p) => { await p.click("#wk-exp"); await p.waitForSelector("#wk-renew"); }],
  // Task 53 (C-35): the teacher's courses and documents, the editor on a drafted section with the checklist, the department
  // head's queue and reading page with a note, the print view
  ["teaching-docs", "teacher", "/#/teacher/docs", null, async (p) => { await p.waitForSelector("[data-course]"); }],
  ["teaching-docs-course", "teacher", `/#/teacher/docs/${X.doc_course}`, null, async (p) => { await p.waitForSelector("[data-doc]"); }],
  ["teaching-doc-editor", "teacher", `/#/teacher/doc/${X.doc}`, null, async (p) => {
    await p.click("[data-panel=checks]"); await p.waitForSelector("#td-panel [data-jump]");
    if (await p.$eval("#td-pick", (n) => !!n.offsetParent)) { await p.keyboard.press("Escape"); await p.selectOption("#td-pick", X.doc_section); }
    else await p.click(`.td-secs [data-sec="${X.doc_section}"]`);
    await p.waitForSelector("#td-mid .td-marked"); }],
  ["teaching-docs-queue", "dept_head", "/#/dept/docs", null, async (p) => { await p.waitForSelector("#tr-queue [data-doc]"); }],
  ["teaching-doc-review", "dept_head", `/#/dept/doc/${X.doc}`, null, async (p) => { await p.waitForSelector("[data-note]"); }],
  ["teaching-doc-print", "teacher", `/teaching-doc/${X.doc}`],
  // the joint acceptance (LANG-19): five older pages outside this list had violations
  ["radar", "teacher", "/#/radar"], ["support-queue", "office", "/#/staff/support"], ["feedback", "leader", "/#/staff/feedback"],
  ["contact", "student", "/#/contact"], ["profile", "student", "/#/profile"],
] : [];
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 3 };
const VIEWS = { desktop: { viewport: { width: 1366, height: 820 } }, mobile: devices["Pixel 7"],
  "desktop/dark": { viewport: { width: 1366, height: 820 }, colorScheme: "dark" }, "mobile/dark": { ...devices["Pixel 7"], colorScheme: "dark" },
  "1280/light": { viewport: { width: 1280, height: 900 } }, "1280/dark": { viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  "390/light": phone, "390/dark": { ...phone, colorScheme: "dark" } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function signedIn(browser, role, granted, view) {
  // reduced motion: no card waits below the fold for the scroll that reveals it (opacity 0 is only "incomplete" to axe)
  const ctx = await browser.newContext({ ...VIEWS[view], reducedMotion: "reduce" });
  await ctx.addInitScript((dark) => {
    try { localStorage.setItem("zeka-lang", "az"); localStorage.setItem("zeka-theme", dark ? "dark" : "light"); } catch { /* defaults */ }
  }, view.endsWith("dark"));
  try {
    if (role) {
      const r = await ctx.request.post(base + "/api/auth/demo", { data: { role } });
      if (r.status() !== 200) throw new Error(`login ${role}: ${r.status()}`);
      if (granted && (await ctx.request.post(base + "/api/me/role", { data: { role: granted } })).status() !== 200) throw new Error(`role ${granted}`);
      await ctx.request.put(base + "/api/me/prefs", { data: { tours: [granted || role] } });
      if (role === "student") await ctx.request.post(base + "/api/consent", { data: { ai: true } });
    }
  } catch (e) { await ctx.close(); throw e; }
  return ctx;
}

async function check(browser, [name, role, path, granted, state, prep], view) {
  const ctx = await signedIn(browser, role, granted, view);
  try {
    const p = await ctx.newPage();
    if (prep) await prep(p);
    await p.goto(base + path, { waitUntil: "networkidle" });
    await p.waitForSelector(!path.startsWith("/#") ? "body" : role ? "#page:not(:has([aria-busy='true']))" : ".login-card");
    if (state) await state(p);
    await sleep(1000);                                     // entrance animations end (they change the measured colours)
    await p.evaluate(AXE);
    const res = await p.evaluate(async (tags) => {
      const r = await window.axe.run(document, { runOnly: { type: "tag", values: tags }, rules: { "heading-order": { enabled: true } }, resultTypes: ["violations"] });
      // a control under an open dialog cannot be pressed, and the dialog's edge may cut it to any size: only the dialog's own count
      const open = document.querySelector(".modal-back");
      if (open) for (const v of r.violations) if (v.id === "target-size") v.nodes = v.nodes.filter((n) => open.contains(document.querySelector(n.target[0])));
      r.violations = r.violations.filter((v) => v.nodes.length);
      return r;
    }, TAGS);
    // WCAG 1.4.10 (axe has no rule for it): how far the page scrolls sideways; clientWidth, since a phone's innerWidth grows with the content
    const wide = await p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
    return { url: path, wide, violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, count: v.nodes.length,
      targets: v.nodes.slice(0, 4).map((n) => n.target.join(" ") + (n.any[0] && n.any[0].message ? ` :: ${n.any[0].message.slice(0, 160)}` : "")) })) };
  } finally {
    await ctx.close();
  }
}

// where the focus is and whether it shows: an outline of 2 px or more, or a ring (box-shadow), on the focused element
const focus = (p) => p.evaluate(() => {
  const a = document.activeElement, s = a && getComputedStyle(a);
  return { tag: a ? a.tagName + (a.id ? "#" + a.id : "") : "", ring: !!s && ((s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 2) || s.boxShadow !== "none") };
});
const inside = (p, sel) => p.evaluate((x) => { const n = document.querySelector(x); return !!n && n.contains(document.activeElement); }, sel);

async function keys(browser, view) {
  const ctx = await signedIn(browser, "teacher", null, view);
  try {
    const p = await ctx.newPage();
    await p.goto(`${base}/#/teacher/syllabus?course=${X.editor}`, { waitUntil: "networkidle" });
    await p.waitForSelector("#page:not(:has([aria-busy='true']))");
    await p.focus("#user-btn");
    await p.keyboard.press("Enter");
    await p.waitForSelector(".dropdown.menu #logout");
    await sleep(300);
    const first = { inside: await inside(p, ".dropdown.menu"), ...(await focus(p)) };
    await p.keyboard.press("Tab");
    const next = { inside: await inside(p, ".dropdown.menu"), ...(await focus(p)) };
    await p.keyboard.press("Escape");
    await sleep(300);
    const menu = { first, next, closed: !(await p.$(".dropdown")), back: (await focus(p)).tag };
    await p.focus('[data-o-tags="N1"]');
    await p.keyboard.press("Enter");
    await p.waitForSelector("#fw-list .list-item");
    await sleep(300);
    const steps = [{ inside: await inside(p, ".modal"), ...(await focus(p)) }];
    for (let i = 0; i < 4; i++) { await p.keyboard.press("Tab"); steps.push({ inside: await inside(p, ".modal"), ...(await focus(p)) }); }
    await p.keyboard.press("Escape");
    await sleep(500);
    const pick = { steps, closed: !(await p.$(".modal")), back: await p.evaluate(() => (document.activeElement && document.activeElement.dataset.oTags) || "") };
    return { menu, picker: pick };
  } finally {
    await ctx.close();
  }
}

(async () => {
  const out = {};
  const browser = await chromium.launch();
  const each = async (key, fn) => { try { out[key] = await fn(); } catch (e) { out[key] = { error: String((e && e.stack) || e) }; } };
  try {
    for (const pg of PAGES) for (const view of ["desktop", "mobile", "desktop/dark", "mobile/dark"]) await each(`${pg[0]}/${view}`, () => check(browser, pg, view));
    for (const pg of SCREENS) for (const view of ["1280/light", "1280/dark", "390/light", "390/dark"]) await each(`${pg[0]}/${view}`, () => check(browser, pg, view));
    if (X) for (const view of ["1280/light", "1280/dark"]) await each(`keys/${view}`, () => keys(browser, view));
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify(out));
})().catch((e) => console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })));
