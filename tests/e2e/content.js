// Teaching documents in a real browser (Task 53, C-30..C-33; SA-C22, SA-C24), driven by tests/integration/test_content_page.py:
//   node tests/e2e/content.js <base url> '{"course": <a course the demo teacher heads, its syllabus published>, "word": "<a word of its material>", "other": "<another teacher's session>"}'
// The teacher makes a lab work, fills it from the material, edits a marked block (its mark changes), confirms another, moves
// a block by the keyboard; the text is there after a reload; two windows: the older one gets the 409 choice, keeps its text
// as a version and compares it. Without a connection the text waits in this tab only: restored after a reload, gone after a
// save and after signing out, never offered to another teacher. The document goes to the department head, who writes a note
// and returns it; the teacher resolves it, sends it again; the head compares, approves with the protocol; the teacher
// publishes and links it to an assignment; the student reads the published one, a draft is a 404. A hostile text runs
// nowhere. 390 px: no sideways scroll. Prints one JSON line.
const { chromium } = require("playwright");

const [base, more] = process.argv.slice(2);
const X = JSON.parse(more);
const HOSTILE = '<img src=x onerror="window.__xss=1"> **qalın** [bura](javascript:window.__xss=2)';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 12000) { const end = Date.now() + ms; for (;;) { let v; try { v = await fn(); } catch { v = false; } if (v || Date.now() > end) return v; await sleep(120); } }

let browser;
const errors = [], out = {};
async function login(ctx, role, user) {
  for (let i = 0; i < 30; i++) {                             // the demo login allows 30 a minute per client
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role, ...(user ? { user } : {}) } });
    if (r.ok()) break;
    if (r.status() !== 429) throw new Error("login " + r.status());
    await sleep(2500);
  }
  await ctx.request.put(base + "/api/me/prefs", { data: { tours: [role] } });
}
function watch(p, role) {
  p.on("pageerror", (e) => errors.push(`${role} pageerror ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/i.test(m.text())) errors.push(`${role} console ${m.text()}`); });
  p.on("response", (q) => { if (q.url().includes("/api/") && q.status() >= 500) errors.push(`${role} http ${q.status()} ${q.url().replace(base, "")}`); });
}
async function signIn(role, user, viewport = { width: 1360, height: 900 }) {
  const ctx = await browser.newContext({ viewport });
  await ctx.addInitScript(() => { try { localStorage.setItem("zeka-lang", "az"); localStorage.setItem("zeka-theme", "light"); } catch { /* defaults */ } });
  await login(ctx, role, user);
  const p = await ctx.newPage();
  watch(p, role);
  return { ctx, p };
}
const open = async (p, path, sel) => {
  const url = `${base}/#${path}`, same = p.url() === url;       // the same address draws nothing again
  await (same ? p.reload() : p.goto(url)); await p.waitForSelector(sel, { timeout: 20000 });
};
const saved = (p) => until(() => p.$eval("#td-save", (n) => n.dataset.state === "saved"), 15000);
const wide = (p) => p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
const press = async (p, label) => { await p.locator(".modal-back:last-child .modal-f .btn", { hasText: label }).click(); };
const keys = (p) => p.evaluate(() => [...Object.keys(sessionStorage), ...Object.keys(localStorage)].filter((k) => k.startsWith("zeka-doc")));
const calm = (p) => until(async () => !(await p.$(".modal-back")));

// what is left before the submission, over the API: the page's own steps are shown on one block of each kind
async function finish(ctx, id, text) {
  let v = await (await ctx.request.get(`${base}/api/teaching-docs/${id}`)).json();
  const sections = v.sections.map((s) => ({ ...s, blocks: s.blocks.map((b) => (b.type === "gap" ? { id: b.id, type: "text", text: `${s.title}: ${text}` } : b)) }));
  for (const c of v.checks) { const s = sections.find((x) => c.where === `sections.${x.id}`); if (s && c.level === "block") s.blocks.push({ type: "text", text: `${s.title}: ${text}` }); }
  let r = await (await ctx.request.put(`${base}/api/teaching-docs/${id}`, { data: { rev: v.rev, sections } })).json();
  for (const b of r.sections.flatMap((s) => s.blocks)) {
    if (!["material", "ai", "template"].includes(b.origin) || b.checked || b.edited || ["gap", "outcomes"].includes(b.type)) continue;
    r = await (await ctx.request.post(`${base}/api/teaching-docs/${id}/blocks/${b.id}/confirm`, { data: { rev: r.rev } })).json();
  }
  v = await (await ctx.request.get(`${base}/api/teaching-docs/${id}`)).json();
  return v.checks.filter((c) => c.level === "block");
}

async function main() {
  const T = await signIn("teacher"), p = T.p;
  // C-30: the workspace, the dialog
  await open(p, "/teacher/docs", "[data-course]");
  out.nav = await p.$eval('.nav-item[data-path="/teacher/docs"]', (a) => a.getAttribute("aria-current"));
  await p.click(`[data-new="${X.course}"]`);
  await p.waitForSelector("#tdn");
  await p.check('[name="tdn-kind"][value="guide"]');
  out.kind_fields = await p.$$eval("#tdn [data-for]", (xs) => xs.map((x) => `${x.dataset.for}:${!x.hidden}`));
  await press(p, "Sənədi yarat");
  out.refused = await until(() => p.$eval("#tdn-err", (n) => n.textContent));                      // no week chosen
  await p.check('[name="tdn-kind"][value="lab_work"]');
  await press(p, "Sənədi yarat");
  await p.waitForSelector("#td-mid [data-section]");
  const id = Number((await p.evaluate(() => location.hash)).match(/doc\/(\d+)/)[1]);
  out.id = id;
  await calm(p);

  // C-31: from the material, a mark that changes with an edit, one confirmed
  await p.click("#td-draft");
  await p.waitForSelector(".modal-back .modal-f");
  await press(p, "Bağla"); await calm(p);
  const theory = await p.evaluate(async (d) => { const v = await (await fetch(`/api/teaching-docs/${d}`)).json(); return v.sections.find((s) => s.key === "theory").id; }, id);
  await p.click(`.td-secs [data-sec="${theory}"]`);
  const block = p.locator("#td-mid .td-block.td-marked").first();
  out.marks = await block.locator(".td-marks").innerText();
  out.cite = await block.locator(".td-cite").count();
  const bid = await block.getAttribute("data-b");
  const box = p.locator(`#td-mid [data-b="${bid}"]`);
  await box.locator('[data-f="text"]').fill(`Müəllimin düzəltdiyi mətn. ${HOSTILE}`);
  await box.locator("summary").click();
  out.preview = await box.locator("[data-live]").innerHTML();
  out.edited = await until(async () => /Redaktə olunub/.test(await box.locator(".td-marks").innerText()) && !/Təsdiq edirəm/.test(await box.locator(".td-marks").innerText()));
  await saved(p);
  // a formula drawn as it is typed, a table with a row more, a question; the keyboard moves a block and keeps the focus
  await p.click('[data-add="formula"]');
  await p.locator("[data-f=tex]").last().fill("I = \\frac{U}{R}");
  out.math = await p.locator("#td-mid [data-live]").last().locator("math mfrac").count();
  await p.click('[data-add="table"]');
  await p.click('[data-op="row-add"]');
  out.rows = await p.locator(".td-grid textarea").count();
  const up = p.locator("#td-mid .td-block").last().locator('[data-op="b-up"]');
  await up.focus(); await p.keyboard.press("Enter");
  out.moved = await p.$eval("#td-live", (n) => n.textContent);
  out.moved_focus = await p.evaluate(() => document.activeElement.dataset.op);
  await saved(p); await until(() => p.$eval("#td-save", (n) => n.dataset.state === "saved"));
  await p.reload(); await p.waitForSelector("#td-mid [data-section]");
  await p.click(`.td-secs [data-sec="${theory}"]`);
  out.after_reload = await box.locator('[data-f="text"]').inputValue();
  out.after_reload_blocks = await p.locator("#td-mid .td-block").count();
  // the sources panel: a part with its source, confirmed by the button
  await p.fill("#td-q", X.word); await p.keyboard.press("Enter");
  await p.waitForSelector("[data-quote]");
  const before = await p.locator("#td-mid .td-block").count();
  await p.locator("[data-quote]").first().click();
  out.quoted = await until(async () => (await p.locator("#td-mid .td-block").count()) > before);
  const waits = p.locator("#td-mid [data-op=confirm]"), n = await waits.count();
  await waits.last().click();
  out.confirmed = await until(async () => (await waits.count()) === n - 1);

  // D-21: two windows of one document
  const p2 = await T.ctx.newPage(); watch(p2, "teacher2");
  await open(p2, `/teacher/doc/${id}`, "#td-mid [data-section]");
  await p2.click(`.td-secs [data-sec="${theory}"]`);
  await p2.locator('[data-f="text"]').first().fill("İkinci pəncərənin mətni");
  await until(() => p2.$eval("#td-save", (x) => x.dataset.state !== "saved")); await saved(p2);
  await p.locator('[data-f="text"]').first().fill("Birinci pəncərənin mətni");
  out.stale = !!(await until(() => p.$(".modal-back .modal-f"), 15000)) && await p.$eval(".modal-back .modal-h h3", (x) => x.textContent);
  await press(p, "Mənim mətnimi ayrıca versiya kimi saxla");
  await p.waitForSelector(".td-vers [data-compare]"); await calm(p);
  await p.click(`.td-secs [data-sec="${theory}"]`);
  out.other_kept = await p.locator('[data-f="text"]').first().inputValue();
  await p.locator("[data-compare]").first().click();
  out.diff = await until(() => p.$eval("[data-diff]", (x) => x.textContent));
  out.diff_marks = await p.locator("[data-diff] del, [data-diff] ins").count();
  await p.click(".modal-back [data-close]"); await calm(p);
  await p2.close();

  // SA-C24: no connection: the text waits in this tab, comes back after a reload, and goes when it is saved
  await p.route("**/api/teaching-docs/*", (r) => (r.request().method() === "PUT" ? r.abort() : r.continue()));
  await p.locator('[data-f="text"]').first().fill("Bağlantısız yazılmış mətn");
  out.offline = await until(() => p.$eval("#td-save", (x) => x.dataset.state === "bad" && x.textContent), 15000);
  out.offline_keys = await keys(p);
  out.offline_local = await p.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("zeka-doc")).length);
  p.once("dialog", (d) => d.accept());
  await p.reload(); await p.waitForSelector("#td-kept");
  await p.unroute("**/api/teaching-docs/*");
  await p.click("#td-restore");
  out.restored_saved = await until(async () => (await p.$eval("#td-save", (x) => x.dataset.state)) === "saved" && !(await keys(p)).length, 15000);
  out.restored = (await (await T.ctx.request.get(`${base}/api/teaching-docs/${id}`)).text()).includes("Bağlantısız yazılmış mətn");
  // signing out drops what was not saved; another teacher in the same tab is offered nothing
  await p.route("**/api/teaching-docs/*", (r) => (r.request().method() === "PUT" ? r.abort() : r.continue()));
  await p.click(`.td-secs [data-sec="${theory}"]`);
  await p.locator('[data-f="text"]').first().fill("Çıxışdan əvvəl yazılmış mətn");
  await until(async () => (await keys(p)).length, 15000);
  out.before_logout = (await keys(p)).length;
  await p.click("#user-btn"); await p.click("#logout");
  await p.waitForSelector(".login");
  await sleep(500);
  out.after_logout = await keys(p);
  await p.unroute("**/api/teaching-docs/*");
  await T.ctx.addCookies([{ name: "zeka_sid", value: X.other, url: base }]);           // the demo login signs in one teacher
  await p.goto(`${base}/#/teacher/docs`); await p.reload(); await p.waitForSelector("[data-course], .empty");
  await p.goto(`${base}/#/teacher/doc/${id}`); await p.waitForSelector("#page .empty");
  out.other_offer = await p.locator("#td-kept").count();
  await login(T.ctx, "teacher");
  await p.goto(`${base}/#/teacher/docs`); await p.reload(); await p.waitForSelector("[data-course]");

  // C-32: submission, note, return, again
  out.left = await finish(T.ctx, id, "müəllimin mətni");
  await open(p, `/teacher/doc/${id}`, "[data-step=submit]:not(:disabled)");
  await p.click("[data-step=submit]"); await press(p, "Təsdiqə göndər");
  out.submitted = !!(await until(() => p.$("[data-step=withdraw]")));
  const H = await signIn("dept_head"), h = H.p;
  await open(h, "/dept/docs", `#tr-queue [data-doc="${id}"]`);
  await h.click(`#tr-queue [data-doc="${id}"] a`);
  await h.waitForSelector("[data-note-on]");
  out.read_marks = await h.locator(".td-doc .badge").count();
  await h.click(`[data-note-on="${theory}"]`);
  await h.fill("#tn-text", `Nəzəri hissəni qısaldın. ${HOSTILE}`); await press(h, "Qeyd yaz");
  out.note = await until(() => h.$eval(`[data-sec="${theory}"] [data-note]`, (x) => x.textContent));
  await calm(h);
  await h.click("[data-note-step=return]"); await press(h, "Geri qaytar");
  out.return_needs = await until(() => h.$eval("#tn-err", (x) => x.textContent));
  await h.fill("#tn-note", "Nəzəri hissə uzundur"); await press(h, "Geri qaytar");
  const gone = () => h.waitForFunction((x) => document.querySelector("#tr-queue") && !document.querySelector("#tr-queue .skel")
    && !document.querySelector(`#tr-queue [data-doc="${x}"]`) && document.querySelector("#tr-queue [data-doc], #tr-queue .empty"), id);
  await gone();                                                             // the demo's own submitted document stays in the queue
  await open(p, `/teacher/doc/${id}?notes=1`, "[data-resolve]");
  out.returned = await until(() => p.$eval("#td-back", (x) => x.textContent));
  await p.click("[data-resolve]");
  out.resolved = await until(async () => !(await p.$("[data-resolve]")));
  await p.click(`.td-secs [data-sec="${theory}"]`);
  await p.locator('[data-f="text"]').first().fill("Nəzəri hissə qısaldıldı.");
  await until(() => p.$eval("#td-save", (x) => x.dataset.state !== "saved")); await saved(p);
  await p.click("[data-step=submit]"); await press(p, "Təsdiqə göndər");
  await p.waitForSelector("[data-step=withdraw]");
  await open(h, "/dept/docs", `#tr-queue [data-doc="${id}"]`);
  await h.click(`#tr-queue [data-doc="${id}"] a`);
  await h.waitForSelector("#tr-compare"); await h.click("#tr-compare");
  out.head_diff = await until(() => h.$eval("[data-diff]", (x) => x.textContent));
  await h.click(".modal-back [data-close]"); await calm(h);
  await h.click("#tr-approve");
  await press(h, "Sənədi təsdiqlə");                                       // the head's own colleague's lab work: the protocol is optional, half of one is refused
  out.approved = !!(await gone());

  // the publication and what follows it
  await open(p, `/teacher/doc/${id}`, "[data-step=publish]");
  await p.click("[data-step=publish]"); await press(p, "Sənədi dərc et");
  out.published = !!(await until(() => p.$("[data-live].notice")));
  await calm(p);
  const Q = await signIn("student"), s = Q.p;
  await open(s, `/student/course/${X.course}`, "[data-mat]");
  out.official = await s.locator(`a[href="/teaching-doc/${id}"]`).count();
  const r1 = await s.goto(`${base}/teaching-doc/${id}`);
  out.student_page = [r1.status(), await s.evaluate(() => document.body.textContent.includes("Nəzəri hissə qısaldıldı"))];
  const d2 = await (await T.ctx.request.post(`${base}/api/teaching-docs/courses/${X.course}/docs`, { data: { kind: "lab_work", weeks: [2], lab_no: 2 } })).json();
  out.student_draft = (await Q.ctx.request.get(`${base}/teaching-doc/${d2.doc.id}`)).status();
  await p.click("#td-assign"); await p.waitForSelector("#ta-max");
  await p.fill("#ta-due", X.due); await press(p, "Tapşırığa bağla");
  out.assignment = await until(async () => /teacher\/assignment\/\d+/.test(await p.evaluate(() => location.hash)));
  out.assignment_link = await until(() => p.$eval(`a[href^="/teaching-doc/${id}"]`, (a) => a.textContent.trim()));

  // 390 px: nothing scrolls sideways; the sheet opens and Escape shuts it
  const M = await signIn("teacher", null, { width: 390, height: 844 }), m = M.p;
  out.wide = {};
  for (const [name, path, sel] of [["list", "/teacher/docs", "[data-course]"], ["course", `/teacher/docs/${X.course}`, "[data-doc]"], ["editor", `/teacher/doc/${id}`, "#td-mid [data-section]"]]) {
    await open(m, path, sel); out.wide[name] = await wide(m);
  }
  await m.selectOption("#td-pick", theory);
  out.phone_blocks = await m.locator("#td-mid .td-block").count();
  out.wide.section = await wide(m);
  await m.click("#td-tab-checks");
  out.sheet = await m.locator("#td-panel").isVisible(); out.wide.sheet = await wide(m);
  await m.keyboard.press("Escape");
  out.sheet_shut = !(await m.locator("#td-panel").isVisible());
  await h.setViewportSize({ width: 390, height: 844 });
  await open(h, `/dept/doc/${id}`, "[data-note-on]"); out.wide.review = await wide(h);
  await open(h, "/dept/docs", "#tr-queue"); out.wide.queue = await wide(h);

  out.xss = [];
  for (const x of [p, h, s, m]) out.xss.push(await x.evaluate(() => window.__xss === undefined));
}

(async () => {
  browser = await chromium.launch();
  try { await main(); } catch (e) { out.fatal = String(e.stack || e); } finally { await browser.close(); }
  console.log(JSON.stringify({ ...out, errors }));
})();
