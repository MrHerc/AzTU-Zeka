// The printed syllabus and its public check on a phone and on a desktop (the syllabus program, batch 2: S11, K6), driven by
// tests/integration/test_syllabus_print.py:
//   node tests/e2e/syllabus_print.js <base url> <course id> <verification code> [<course with every Bloom level>]
// Prints one JSON line: { "<page>@<width>": {scrollWidth, width, svg, errors} } and, for a page that threw, {error}; with
// the fourth argument also { "bloom@<width|print>": {split} }: the words of the Bloom column broken across lines (SYL-W5).
const { chromium } = require("playwright");

const [base, course, code, levels] = process.argv.slice(2);

// a Bloom level's word broken between two lines of its cell: «Qiymətləndirm / ə» (SYL-W5), read from the line boxes
async function bloomSplits(browser, width, media) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 } });
  await ctx.request.post(base + "/api/auth/demo", { data: { role: "teacher" } });
  const p = await ctx.newPage();
  await p.emulateMedia({ media });
  await p.goto(`${base}/syllabus/${levels}`);
  const split = await p.evaluate(() => {
    const out = [];
    document.querySelectorAll(".outcomes tbody td:nth-child(3)").forEach((td) => {
      const t = td.firstChild;
      if (!t || t.nodeType !== 3) return;
      for (const m of t.textContent.matchAll(/\S+/g)) {
        const r = document.createRange();
        r.setStart(t, m.index);
        r.setEnd(t, m.index + m[0].length);
        if (new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1) out.push(m[0]);
      }
    });
    return out;
  });
  await ctx.close();
  return { split };
}

async function look(browser, path, width, role) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 } });
  const p = await ctx.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  if (role) {
    const r = await ctx.request.post(base + "/api/auth/demo", { data: { role } });
    if (r.status() !== 200) throw new Error(`login ${role} ${r.status()}`);
  }
  const res = await p.goto(base + path);
  const seen = await p.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth, width: window.innerWidth,
                                         svg: !!document.querySelector(".qr svg") }));
  await ctx.close();
  return { status: res.status(), ...seen, errors };
}

(async () => {
  const out = {};
  const browser = await chromium.launch();
  try {
    for (const width of [390, 1280]) {
      for (const [name, path, role] of [["print", `/syllabus/${course}`, "teacher"], ["verify", `/verify/syllabus/${code}`, null]]) {
        try { out[`${name}@${width}`] = await look(browser, path, width, role); } catch (e) { out[`${name}@${width}`] = { error: String(e) }; }
      }
    }
    if (levels) {
      for (const [key, width, media] of [["print", 794, "print"], ["1280", 1280, "screen"], ["414", 414, "screen"], ["390", 390, "screen"], ["360", 360, "screen"]]) {
        try { out[`bloom@${key}`] = await bloomSplits(browser, width, media); } catch (e) { out[`bloom@${key}`] = { error: String(e) }; }
      }
    }
  } catch (e) {
    out.fatal = String(e);
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify(out));
})();
