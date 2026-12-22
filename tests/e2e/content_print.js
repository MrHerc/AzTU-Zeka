// The printed teaching document in a browser (Task 53, C-25; F12), driven by tests/integration/test_content_print.py:
//   node tests/e2e/content_print.js <base url> <document id>
// Prints one JSON line: { "<390|1280|print>": {status, errors, math, tex_left, scrollWidth, width, overflow, avoid} }:
// formulas drawn as MathML by doc-math.js (none left as TeX), no sideways scroll on a phone or a desktop, and in print on
// A4 (the content width of the page's own margins) no table wider than the page and every table kept on one page. ``cover``:
// how far down the title page ends (more than the page's 257 mm printed a blank page after it), ``foot``: the city under it.
const { chromium } = require("playwright");

const [base, doc] = process.argv.slice(2);
const A4_CONTENT = Math.floor(((210 - 18 - 25) / 25.4) * 96);     // @page tdoc: 18 mm and 25 mm side margins

async function look(browser, width, media) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 } });
  const r = await ctx.request.post(base + "/api/auth/demo", { data: { role: "teacher" } });
  if (r.status() !== 200) throw new Error(`login ${r.status()}`);
  const p = await ctx.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await p.emulateMedia({ media });
  const res = await p.goto(`${base}/teaching-doc/${doc}`);
  await p.waitForLoadState("networkidle");
  const seen = await p.evaluate(() => {
    const tex = [...document.querySelectorAll("[data-tex]")];
    const tables = [...document.querySelectorAll(".tdoc table")];
    return {
      math: tex.filter((x) => x.querySelector("math")).length,
      tex_left: tex.filter((x) => !x.querySelector("math")).length,
      scrollWidth: document.documentElement.scrollWidth,
      width: window.innerWidth,
      overflow: tables.filter((t) => t.getBoundingClientRect().width > t.parentElement.getBoundingClientRect().width + 1).length,
      cover: Math.round(document.querySelector(".title-page").getBoundingClientRect().bottom - document.querySelector(".tdoc").getBoundingClientRect().top),
      foot: Math.round(document.querySelector(".title-page").getBoundingClientRect().bottom - document.querySelector(".place").getBoundingClientRect().bottom),
      avoid: tables.map((t) => getComputedStyle(t).breakInside === "avoid"),
    };
  });
  await ctx.close();
  return { status: res.status(), ...seen, errors };
}

(async () => {
  const out = {};
  const browser = await chromium.launch();
  try {
    for (const [key, width, media] of [["390", 390, "screen"], ["1280", 1280, "screen"], ["print", A4_CONTENT, "print"]]) {
      try { out[key] = await look(browser, width, media); } catch (e) { out[key] = { error: String(e) }; }
    }
  } catch (e) {
    out.fatal = String(e);
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify(out));
})();
