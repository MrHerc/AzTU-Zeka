// The teaching documents' browser walk (Task 53, C-45, docs/plans/content/acceptance.md), run by hand against a demo server of
// its own (it changes the database: never the one in data/):
//   ZEKA_DATA=/tmp/walk ZEKA_JOBS=0 python backend/run.py --port 5561 --reset
//   node tests/e2e/content_walk.js http://127.0.0.1:5561 az|en|ru 1440|390 <screenshot dir>
// The demo's physics course: its teacher makes a lab work, drafts it offline from the material, writes the gaps, confirms the
// marked blocks, adds a formula and a figure and submits; the department head writes a note and returns it; the teacher
// corrects and submits again; the head approves with the protocol; the teacher publishes; the student reads and prints; the
// tutor cites the document; the teacher links it to an assignment, sends questions and retracts it. Everything is done on the
// page. A JS error, a 5xx and a page wider than the screen are problems; `az` lists the lines of a screen in another language
// that are still in Azerbaijani (the document's own text is, on purpose). Prints one JSON object.
const { chromium } = require("playwright");
const path = require("path");
const zlib = require("zlib");

const [base, lang = "az", width = "1440", shots = "."] = process.argv.slice(2);
const W = Number(width), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = { lang, width: W, steps: {}, problems: [], az: {} };
let browser, no = 0;
async function until(fn, what, ms = 20000) {
  const end = Date.now() + ms;
  for (;;) { let v; try { v = await fn(); } catch { v = false; } if (v) return v; if (Date.now() > end) throw new Error(`timeout: ${what}`); await sleep(120); }
}
function png() {                                             // a small two-colour picture
  const crc = (b) => { let c, r = ~0; for (const x of b) { c = (r ^ x) & 255; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1; r = (r >>> 8) ^ c; } return ~r >>> 0; };
  const chunk = (k, d) => { const b = Buffer.concat([Buffer.from(k), d]), n = Buffer.alloc(4), s = Buffer.alloc(4); n.writeUInt32BE(d.length); s.writeUInt32BE(crc(b)); return Buffer.concat([n, b, s]); };
  const w = 240, h = 120, head = Buffer.alloc(13); head.writeUInt32BE(w, 0); head.writeUInt32BE(h, 4); head.set([8, 2, 0, 0, 0], 8);
  const rows = Buffer.concat(Array.from({ length: h }, (_, y) => Buffer.concat([Buffer.from([0]), Buffer.from(Array.from({ length: w }, (_, x) => ((x > 30 && x < 210 && y > 50 && y < 62) || (x > 95 && x < 145 && y > 25 && y <= 50) ? [30, 64, 120] : [240, 244, 250])).flat())])));
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", head), chunk("IDAT", zlib.deflateSync(rows)), chunk("IEND", Buffer.alloc(0))]);
}
async function actor(role, user) {
  const ctx = await browser.newContext({ viewport: { width: W, height: W < 600 ? 844 : 900 }, isMobile: W < 600, hasTouch: W < 600 });
  await ctx.addInitScript((l) => { try { localStorage.setItem("zeka-lang", l); localStorage.setItem("zeka-theme", "light"); } catch { /* defaults */ } }, lang);
  await until(async () => (await ctx.request.post(`${base}/api/auth/demo`, { data: { role, ...(user ? { user } : {}) } })).ok(), `login ${role}`, 90000);
  await ctx.request.put(`${base}/api/me/prefs`, { data: { tours: [role] } });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => out.problems.push(`${role} pageerror ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !/status of 4\d\d/.test(m.text())) out.problems.push(`${role} console ${m.text()}`); });
  p.on("response", (r) => { if (r.url().startsWith(base) && r.status() >= 400) out.problems.push(`${role} http ${r.status()} ${r.url().replace(base, "")}`); });
  return p;
}
const open = async (p, hash, sel) => { const u = `${base}/#${hash}`; await (p.url() === u ? p.reload() : p.goto(u)); await p.waitForSelector(sel, { timeout: 25000 }); };
const calm = (p) => until(async () => !(await p.$(".modal-back")), "the dialog closes");
const primary = (p) => p.locator(".modal-back:last-child .modal-f .btn").last().click();
const saved = async (p) => { await sleep(300); await until(() => p.$eval("#td-save", (n) => n.dataset.state === "saved"), "saved", 25000); };
async function shot(p, step, facts = {}) {
  await sleep(450);
  no += 1;
  const wide = await p.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
  if (wide > 0) out.problems.push(`${step}: ${wide} px wider than the screen`);
  if (lang !== "az") {
    const lines = await p.evaluate(() => { const seen = new Set(), walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      while (walk.nextNode()) { const e = walk.currentNode.parentElement, s = walk.currentNode.data.trim(); if (/[əƏğĞıİşŞ]/.test(s) && e.checkVisibility() && !e.closest("script,style,textarea,option")) seen.add(s.slice(0, 70)); } return [...seen]; });
    if (lines.length) out.az[step] = lines.slice(0, 14);
  }
  await p.screenshot({ path: path.join(shots, `${lang}-${W}-${String(no).padStart(2, "0")}-${step}.png`), fullPage: step === "print" });
  out.steps[step] = facts;
}
const pick = async (p, sid) => { if (W < 1100) await p.selectOption("#td-pick", sid); else await p.click(`.td-secs [data-sec="${sid}"]`); await sleep(150); };

async function main() {
  const T = await actor("teacher", "sebine");
  await open(T, "/teacher/docs", "[data-course]");
  const cid = await T.$eval("[data-course]", (n) => n.dataset.course);
  await shot(T, "list");
  await open(T, `/teacher/docs/${cid}`, "[data-doc]");
  await shot(T, "course", { docs: await T.locator("[data-doc]").count() });

  // a lab work, its offline draft, the gaps and the marks
  await open(T, "/teacher/docs", `[data-new="${cid}"]`);
  await T.click(`[data-new="${cid}"]`); await T.waitForSelector("#tdn");
  await T.check('[name="tdn-kind"][value="lab_work"]');
  await shot(T, "new");
  await primary(T); await T.waitForSelector("#td-mid [data-section]");
  const id = Number((await T.evaluate(() => location.hash)).match(/doc\/(\d+)/)[1]);
  await calm(T);
  await T.click("#td-draft"); await T.waitForSelector(".modal-back .modal-f");
  await shot(T, "draft-report");
  await primary(T); await calm(T);
  const sections = (await (await T.request.get(`${base}/api/teaching-docs/${id}`)).json()).sections;
  const theory = sections.find((s) => s.key === "theory").id;
  await pick(T, theory);
  const cites = await T.locator("#td-mid .td-cite").count();
  await shot(T, "draft", { cites });
  let gaps = 0, confirmed = 0;
  for (const s of sections) {
    await pick(T, s.id);
    for (;;) {
      const g = T.locator('#td-mid [data-op="gap-text"]').first();
      if (!(await g.count())) break;
      await g.click(); await sleep(150);
      await T.locator('#td-mid [data-f="text"]').evaluateAll((xs) => { const x = xs.find((y) => !y.value.trim()); x.setAttribute("data-walk", "1"); });
      await T.locator("[data-walk]").fill("Müəllimin yazdığı mətn: ölçmələri üç dəfə təkrar edin, orta qiyməti və xətanı hesablayın.");
      await T.evaluate(() => document.querySelector("[data-walk]")?.removeAttribute("data-walk"));
      gaps += 1; await saved(T);
    }
    for (;;) {
      const n = await T.locator("#td-mid [data-op=confirm]").count();
      if (!n) break;
      await T.locator("#td-mid [data-op=confirm]").first().click();
      await until(async () => (await T.locator("#td-mid [data-op=confirm]").count()) < n, "confirmed"); confirmed += 1;
    }
  }
  await pick(T, theory);
  await T.click('[data-add="formula"]');
  await T.locator("[data-f=tex]").last().fill("\\mu = \\frac{F_s}{N}");
  const fractions = await T.locator("#td-mid [data-live]").last().locator("math mfrac").count();
  await T.setInputFiles("#td-file", { name: "qurgu.png", mimeType: "image/png", buffer: png() });
  await T.waitForSelector("#td-mid .td-fig-edit img");
  await T.locator('[data-f="caption"]').last().fill("Ölçmə qurğusu");
  await T.locator('[data-f="alt"]').last().fill("Üfüqi səth üzərində taxta cisim");
  await T.locator('[data-f="rights"]').last().selectOption("own");
  await saved(T);
  await shot(T, "formula-figure", { gaps, confirmed, fractions });
  await T.click("#td-tab-checks"); await T.waitForSelector("#td-panel"); await sleep(300);
  await shot(T, "checks", { text: (await T.$eval("#td-count", (n) => n.textContent)).trim() });
  // the section only the teacher can write: the list's own link leads to it
  await T.locator("#td-panel button, #td-panel a").filter({ hasText: sections[0].title }).first().click(); await sleep(400);
  await T.click('[data-add="text"]'); await T.locator('#td-mid [data-f="text"]').last().fill("Cismin düşmə müddətini ölçüb təcili hesablamaq.");
  await saved(T); await T.waitForSelector("[data-step=submit]:not(:disabled)"); await shot(T, "ready", { text: (await T.$eval("#td-count", (n) => n.textContent)).trim() });
  const submit = async () => { await saved(T); await T.click("[data-step=submit]:not(:disabled)"); await T.waitForSelector(".modal-back .modal-f"); await primary(T); await T.waitForSelector("[data-step=withdraw]"); await calm(T); };
  await submit(); await shot(T, "submitted");

  // the department head's note and return
  const H = await actor("dept_head");
  await open(H, "/dept/docs", `#tr-queue [data-doc="${id}"]`); await shot(H, "queue", { waiting: await H.locator("#tr-queue [data-doc]").count() });
  await H.click(`#tr-queue [data-doc="${id}"] a`); await H.waitForSelector("[data-note-on]");
  await H.click(`[data-note-on="${theory}"]`); await H.fill("#tn-text", "Fotoelektrik qapının nə üçün lazım olduğunu yazın.");
  await primary(H); await H.waitForSelector(`[data-sec="${theory}"] [data-note]`); await calm(H);
  await shot(H, "note");
  await H.click("[data-note-step=return]"); await H.fill("#tn-note", "Nəzəri hissədəki qeydə baxın."); await shot(H, "return"); await primary(H);
  await until(async () => !(await H.$(`#tr-queue [data-doc="${id}"]`)) && (await H.$("#tr-queue [data-doc], #tr-queue .empty")), "returned");

  // the correction, the second submission, the comparison and the approval
  await open(T, `/teacher/doc/${id}?notes=1`, "[data-resolve]"); await shot(T, "returned");
  await T.locator("[data-resolve]").first().click(); await until(async () => !(await T.$("[data-resolve]")), "resolved");
  if (W < 1100) await T.keyboard.press("Escape");
  await pick(T, theory); await T.click('[data-add="text"]');
  await T.locator('[data-f="text"]').last().fill("Fotoelektrik qapı cismin iki nöqtədən keçmə anını qeyd edir və ölçmə xətasını azaldır.");
  await submit();
  await open(H, `/dept/doc/${id}`, "#tr-compare"); await H.click("#tr-compare"); await H.waitForSelector("[data-diff]");
  await shot(H, "compare", { added: (await H.textContent("[data-diff]")).includes("Fotoelektrik qapı"), marks: await H.locator("[data-diff] del, [data-diff] ins").count() });
  await H.click(".modal-back [data-close]"); await calm(H);
  await H.click("#tr-approve"); await H.fill("#ta-no", "7"); await H.fill("#ta-date", await H.$eval("#ta-date", (n) => n.max));
  await shot(H, "approve"); await primary(H);
  await until(async () => !(await H.$(`#tr-queue [data-doc="${id}"]`)) && (await H.$("#tr-queue [data-doc], #tr-queue .empty")), "approved");

  // the publication, the student, the tutor
  await open(T, `/teacher/doc/${id}`, "[data-step=publish]"); await T.click("[data-step=publish]"); await T.waitForSelector(".modal-back .modal-f"); await shot(T, "publish");
  await primary(T); await T.waitForSelector("[data-live].notice"); await calm(T); await shot(T, "published");
  const S = await actor("student");
  await open(S, `/student/course/${cid}`, `a[href="/teaching-doc/${id}"]`); await shot(S, "student-course");
  await S.goto(`${base}/teaching-doc/${id}`);
  await shot(S, "print", { figure: await S.locator("figure img").count(), math: await S.locator("math").count(), protocol: /7/.test(await S.textContent("body")),
    own: (await S.textContent("body")).includes("Fotoelektrik qapı") });
  await S.emulateMedia({ media: "print" });
  if (lang === "az" && W > 600) await S.pdf({ path: path.join(shots, "print.pdf"), format: "A4", preferCSSPageSize: true });
  await S.emulateMedia({ media: "screen" });
  await open(S, `/student/tutor/${cid}`, "#inp:not([disabled])");
  await S.click('[data-mode="explain"]');
  await S.fill("#inp", "Fotoelektrik qapı nəyi qeyd edir?"); await S.press("#inp", "Enter");
  await until(async () => !(await S.$("#typing")) && (await S.locator("#cs .msg.ai").count()) > 0, "the tutor answers"); await sleep(2500);
  const title = (await (await T.request.get(`${base}/api/teaching-docs/${id}`)).json()).doc.title;
  const answer = await S.locator("#cs .msg.ai").last().innerText();
  await shot(S, "tutor", { cites_document: answer.includes(title) });

  // the assignment, the questions, the retraction
  await open(T, `/teacher/doc/${id}`, "#td-assign"); await T.click("#td-assign"); await T.waitForSelector("#ta-max");
  const due = new Date(Date.now() + 9 * 864e5); await T.fill("#ta-due", due.toISOString().slice(0, 16)); await T.fill("#ta-max", "3"); await shot(T, "assign"); await primary(T);
  await until(async () => /teacher\/assignment\/\d+/.test(await T.evaluate(() => location.hash)), "the assignment opens"); await T.waitForSelector(`a[href^="/teaching-doc/${id}"]`);
  await shot(T, "assignment");
  await open(T, `/teacher/doc/${id}`, "#td-quiz"); await T.click("#td-quiz"); await T.waitForSelector(".modal-back .modal-f"); await shot(T, "questions"); await primary(T);
  await sleep(1500); if (await T.$(".modal-back .syl-err:not(:empty)")) out.problems.push(`questions: ${await T.textContent(".modal-back .syl-err")}`);
  await open(T, `/teacher/doc/${id}`, "[data-step=retract]"); await T.click("[data-step=retract]"); await T.waitForSelector(".modal-back .modal-f");
  if (await T.$("#tn-note")) await T.fill("#tn-note", "Yeni nəşr hazırlanır."); await primary(T);
  await until(async () => !(await T.$("[data-step=retract]")), "retracted"); await calm(T); await shot(T, "retracted");
  const gone = (await S.request.get(`${base}/teaching-doc/${id}`)).status();
  out.steps.retracted.student = gone;
}

(async () => {
  browser = await chromium.launch();
  try { await main(); } catch (e) { out.fatal = String(e.stack || e).slice(0, 600);
    for (const [i, c] of browser.contexts().entries()) for (const p of c.pages()) await p.screenshot({ path: path.join(shots, `fatal-${lang}-${W}-${i}.png`) }).catch(() => {}); }
  await browser.close();
  console.log(JSON.stringify(out, null, 1));
})();
