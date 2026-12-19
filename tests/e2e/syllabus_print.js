// The printed syllabus and its public check on a phone and on a desktop (the syllabus program, batch 2: S11, K6), driven by
// tests/integration/test_syllabus_print.py:
//   node tests/e2e/syllabus_print.js <base url> <course id> <verification code>
// Prints one JSON line: { "<page>@<width>": {scrollWidth, width, svg, errors} } and, for a page that threw, {error}.
const { chromium } = require("playwright");

const [base, course, code] = process.argv.slice(2);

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
  } catch (e) {
    out.fatal = String(e);
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify(out));
})();
