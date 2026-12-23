// The joint acceptance's walk of a real deployment (STAFF-2, 3, 10, 14), driven by tests/integration/test_acceptance_prod.py:
//   node tests/e2e/acceptance_prod.js <base url> '<{role: session cookie}>'
// Every role opens every page of its menu. One JSON line: { <role>: [{path, failed, words, services, errors}] } or { fatal }.
const { chromium } = require("playwright");

const [base, sessions] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch(), out = {};
  for (const [role, sid] of Object.entries(JSON.parse(sessions))) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: "reduce" });
    await ctx.addCookies([{ name: "zeka_sid", value: sid, url: base, httpOnly: true, sameSite: "Lax" }]);
    await ctx.addInitScript(() => { try { localStorage.setItem("zeka-lang", "az"); } catch { /* the test then finds the wrong words */ } });
    const p = await ctx.newPage();
    let errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    const settled = () => p.waitForSelector("#page:not(:has([aria-busy='true']))", { timeout: 15000 });
    await p.goto(base + "/#/", { waitUntil: "networkidle" });
    await settled();
    const paths = await p.$$eval("#nav .nav-item", (n) => n.map((x) => x.dataset.path));
    out[role] = [];
    for (const path of paths) {
      errors = [];
      await p.evaluate((h) => { location.hash = "#" + h; }, path);
      await p.waitForLoadState("networkidle");
      await settled();
      const seen = await p.evaluate((x) => {
        const text = document.body.innerText + " " + [...document.querySelectorAll("[title], [aria-label], [data-tip]")].map((n) => `${n.title} ${n.getAttribute("aria-label") || ""} ${n.dataset.tip || ""}`).join(" ");
        return { path: x, at: location.hash, failed: /Məlumat yüklənmədi|giriş icazəniz yoxdur/.test(text), words: text.match(/.{0,40}(demo|sintetik|pilot).{0,20}/gi) || [],
          services: [...document.querySelectorAll("[data-go*='new='], [href*='new=']")].map((n) => n.dataset.go || n.getAttribute("href")).filter((h) => h.includes("/student/services")) };
      }, path);
      out[role].push({ ...seen, errors });
    }
    await ctx.close();
  }
  // the first sign-in's guide is read on the sign-in page itself
  const p = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await p.goto(base + "/#/login", { waitUntil: "networkidle" });
  await p.click("#signin-help"); await p.waitForSelector(".modal .how li");
  if (process.env.SHOT) await p.screenshot({ path: process.env.SHOT });
  out.help = await p.evaluate(() => ({ steps: document.querySelectorAll(".modal .how li").length, wide: document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth }));
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })); process.exit(0); });
