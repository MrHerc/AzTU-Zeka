// The test page (frontend/js/student.js, /student/quiz/:id) after the races audit, driven by
// tests/integration/test_quiz_page.py:
//   node tests/e2e/quiz.js <base url> <JSON {opened, shared, reopened, offline: quiz ids, right: {quiz id: {question id: answer}}}>
// The page's timers run on Playwright's fake clock; the network is real unless a scenario routes it.
// Prints one JSON line: { <scenario>: {...what was seen} } and, for a scenario that threw, { <scenario>: {error} }.
const { chromium } = require("playwright");

const base = process.argv[2], given = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 8000) { const end = Date.now() + ms; for (;;) { const v = await fn(); if (v || Date.now() > end) return v; await sleep(40); } }
let browser;

// A device of the demo student, on the test's page, its fake clock at the server's time (``wrong``: this machine's, weeks off).
async function device(quiz, wrong) {
  const ctx = await browser.newContext({ timezoneId: "Asia/Baku" });
  const p = await ctx.newPage();
  await p.clock.install(wrong ? {} : { time: (await (await ctx.request.get(base + "/healthz")).json()).server_time });
  await ctx.request.post(base + "/api/auth/demo", { data: { role: "student" } });
  await ctx.request.post(base + "/api/consent", { data: { ai: true } });     // the consent modal would cover the page
  await p.goto(`${base}/#/student/quiz/${quiz}`);
  const api = async (method, path, data) => (await ctx.request[method](base + path, data ? { data } : {})).json();
  return { ctx, p, row: async () => (await api("get", "/api/quizzes")).find((x) => x.id === quiz), kept: async () => (await api("post", `/api/quizzes/${quiz}/start`)).answers };
}

const begin = async (p) => { await p.waitForSelector("#quiz-start, .q-card"); if (await p.$("#quiz-start")) await p.click("#quiz-start"); await p.waitForSelector(".q-card"); };
const result = (p) => until(() => p.$eval(".result-card h2", (x) => x.textContent.match(/\d+ \/ \d+/)[0]).catch(() => ""));

// Every question answered right, as a student does it: a click for an option, a typed number, then the next question.
async function answerAll(p, right) {
  const all = Object.values(right);
  for (let i = 0; i < all.length; i++) {
    if (await p.$("#numans")) await p.fill("#numans", String(all[i]));
    else await p.click(typeof all[i] === "boolean" ? `[data-tf="${all[i]}"]` : `[data-opt="${all[i]}"]`);
    if (i < all.length - 1) await p.click("#next");
  }
}

async function run(id, fn, out) {
  try { out[id] = await fn(); } catch (e) { out[id] = { error: String((e && e.stack) || e) }; }
}

(async () => {
  browser = await chromium.launch();
  const out = {};

  // A link opened by mistake uses no attempt: the button does.
  await run("opened", async () => {
    const { ctx, p, row } = await device(given.opened);
    await p.waitForSelector("#quiz-start, .q-card");
    const before = (await row()).used;
    await begin(p);
    const after = (await row()).used;
    await ctx.close();
    return { before, after };
  }, out);

  // Two devices on one attempt: the phone's page, opened first and left empty, is the first to run out of time.
  await run("shared", async () => {
    const right = given.right[given.shared], laptop = await device(given.shared);
    await begin(laptop.p);
    const phone = await device(given.shared);
    await begin(phone.p);
    await answerAll(laptop.p, right);
    await laptop.p.clock.runFor(1500);                             // the tick that keeps a typed number
    const kept = await until(async () => Object.keys(await laptop.kept() || {}).length === Object.keys(right).length, 3000);
    const stored = await laptop.p.evaluate(() => Object.keys(localStorage).filter((k) => k.includes("quiz")));
    await phone.p.clock.fastForward(16 * 60000);
    const onPhone = await result(phone.p);
    await laptop.p.clock.fastForward(16 * 60000);
    const onLaptop = await result(laptop.p);
    await phone.ctx.close(); await laptop.ctx.close();
    return { kept, stored, phone: onPhone, laptop: onLaptop };
  }, out);

  // The browser closed before the end and opened again a minute after it: the kept answers are sent.
  await run("reopened", async () => {
    const { ctx, p } = await device(given.reopened);
    await p.waitForSelector(".q-card, .result-card, .quiz-meta, .toast");
    await p.clock.runFor(1500);
    const shown = await result(p);
    await ctx.close();
    return { shown };
  }, out);

  // No connection from the first answer to past the end: the page keeps the answers and sends them once it is back.
  await run("offline", async () => {
    const { ctx, p } = await device(given.offline, true);          // a wrong clock does not end the test early
    await begin(p);
    await p.route(/\/api\/attempts\//, (r) => r.abort());
    await answerAll(p, given.right[given.offline]);
    await p.clock.fastForward(15 * 60000 + 30000);
    await sleep(500);
    const waits = await p.evaluate(() => location.hash.includes("/student/quiz/") && !!document.querySelector(".q-card"));
    await p.unroute(/\/api\/attempts\//);
    await p.clock.runFor(7000);
    const shown = await result(p);
    await ctx.close();
    return { waits, shown };
  }, out);

  await browser.close();
  console.log(JSON.stringify(out));
})().catch(async (e) => { console.log(JSON.stringify({ fatal: String((e && e.stack) || e) })); if (browser) await browser.close(); });
