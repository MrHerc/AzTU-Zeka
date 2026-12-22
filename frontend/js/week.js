// «Mənim həftəm» (Task 54, U-01…U-07): the student's week with its study suggestions and accepted blocks, the deadlines,
// the early warnings, the settings, the calendar feed's extras and the assistant's panel; the home page's «Bu gün» card.
// Every word and link comes from the server and is shown as text (STA-34); nothing is kept in the browser (STA-44) and a
// link is always a hash route (STA-14). A block is moved with two lists, never by dragging (WCAG 2.5.7).
import { api, html, mount, on, ic, toast, modal, route, go, pageHead, loading, empty, failed, fmtDateTime, fmtDayMonth, WEEKDAYS, isoDay,
  copyText, registerTour, t, $, $$ } from "./core.js";
import { refreshBadges } from "./shell.js";

const HOME = "/student/week";
const TABS = () => [["week", t("Həftə"), "calendar"], ["deadlines", t("Son tarixlər"), "clock"], ["warnings", t("Erkən xəbərdarlıqlar"), "alert"]];
const WARN = () => ({ attendance: t("Davamiyyət"), score: t("Qiymətləndirmə"), work: t("Vaxtı keçmiş iş") });
const LEVEL = () => ({ watch: [t("Diqqət"), "b-amber"], critical: [t("Kritik"), "b-red"], out: [t("Buraxılmır"), "b-red"] });
const WORK = () => ({ assigned: [t("Başlanmayıb"), "b-blue"], revision: [t("Yenidən işləməyə"), "b-amber"], missing: [t("Vaxtı keçib"), "b-red"],
  submitted: [t("Təqdim olunub"), "b-green"], returned: [t("Qaytarılıb"), "b-navy"] });
const URGENT = () => ({ "48h": t("48 saatdan az"), "24h": t("24 saatdan az"), "2h": t("2 saatdan az") });
const STEP_MIN = 30, BLOCK_MIN = 60, HORIZON = 14;

const tag = (label, cls) => html` <span class="badge ${cls}">${label}</span>`;
const at = (day) => new Date(day + "T12:00");
const plus = (day, n) => { const d = at(day); d.setDate(d.getDate() + n); return isoDay(d); };
const dayName = (day) => `${WEEKDAYS[at(day).getDay()]}, ${fmtDayMonth(at(day))}`;
const mins = (s) => Number(s.slice(0, 2)) * 60 + Number(s.slice(3));
const hhmm = (n) => `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
const times = (from, to) => { const out = []; for (let m = mins(from); m <= mins(to); m += STEP_MIN) out.push(hhmm(m)); return out; };
const options = (list, now) => list.map(([v, l]) => html`<option value="${v}" ${v === now ? "selected" : ""}>${l}</option>`);

// a deadline's status in words, never by its colour alone; never a score
function status(x, now) {
  const near = URGENT()[x.urgency] ? tag(URGENT()[x.urgency], "b-coral") : "";
  if (x.state === "plan") return near;
  if (x.kind === "exam") {
    const [l, c] = x.state === "excluded" ? [t("Buraxılmır"), "b-red"] : x.state === "released" ? [t("Nəticəsi açıqlanıb"), "b-navy"]
      : x.state === "closed" || x.closes_at <= now ? [t("Bitib"), "b-gray"] : x.opens_at <= now ? [t("Davam edir"), "b-coral"] : [t("Keçiriləcək"), "b-blue"];
    return html`${tag(l, c)}${near}`;
  }
  const [l, c] = x.state === "submitted" && x.late ? [t("Gec təqdim olunub"), "b-amber"] : WORK()[x.state] || [x.state, "b-gray"];
  return html`${tag(l, c)}${x.overdue ? tag(x.accepts_late ? t("hələ qəbul olunur") : t("qəbul olunmur"), "b-gray") : ""}${near}`;
}

// ---------------------------------------------------------------- the home page's «Bu gün» card (U-04)
const line = (when, title, sub, badges, cls = "") => html`<li class="wk-line ${cls}"><span class="wk-when">${when}</span>
  <div class="grow"><b class="small">${title}</b>${badges || ""}<div class="tiny muted">${sub}</div></div></li>`;
const part = (title, rows) => (rows.length ? html`<h4 class="wk-h">${title}</h4><ul class="wk-list">${rows}</ul>` : "");
const more = html`<a class="small" href="#${HOME}">${t("Mənim həftəm")} ${ic("arrow", 13)}</a>`;

export function todayCard(d, warn) {
  const head = html`<div class="card-h"><h3>${ic("calendar", 17)} ${t("Bu gün")}</h3>${more}</div>`;
  if (!d) return html`${head}<div class="card-b"><p class="small muted" style="margin:0">${t("Bu günün planını yükləmək mümkün olmadı. Səhifəni yeniləyin.")}</p></div>`;
  const clock = d.now.slice(11, 16);
  const when = (day, start) => (day === d.today ? start : `${fmtDayMonth(at(day))}, ${start}`);
  const lessons = d.lessons.map((x) => line(`${x.start}–${x.end}`, x.course, html`${x.kind}${x.room ? html` · ${ic("pin", 12)} ${x.room}` : ""}`,
    x.start <= clock && clock <= x.end ? tag(t("indi"), "b-coral") : "", x.end < clock ? "past" : ""));
  const dues = d.deadlines.map((x) => (x.type === "exam"
    ? line(when(x.at.slice(0, 10), x.start), html`<a href="#${x.link}">${x.title}</a>`, `${x.course} · ${x.edge === "opens" ? t("İmtahan başlayır") : t("İmtahan bitir")}`, x.excluded ? tag(t("Buraxılmır"), "b-red") : "")
    : line(when(x.at.slice(0, 10), x.start), html`<a href="#${x.link}">${x.title}</a>`, x.course, status(x, d.now))));
  const meetings = d.meetings.map((x) => line(`${x.start}–${x.end}`, html`<a href="#${x.link}">${t("Qəbul görüşü")}</a>`, [x.teacher, x.place].filter(Boolean).join(" · ")));
  const b = d.block || d.suggestion;
  const next = b ? [line(when(b.day, `${b.start}–${b.end}`), b.title || t("Hazırlıq bloku"), b.course || "", d.block ? "" : tag(t("təklif"), "b-gray"))] : [];
  const warns = ((warn && warn.items) || []).slice(0, 3);
  return html`${head}<div class="card-b">
    ${lessons.length || dues.length || meetings.length ? "" : empty("check", t("Bu gün dərs və son vaxt yoxdur"))}
    ${part(t("Dərslər"), lessons)}${part(t("48 saat ərzində son vaxtlar"), dues)}${part(t("Bugünkü görüş"), meetings)}${part(t("Növbəti hazırlıq bloku"), next)}
    ${warns.length ? html`<h4 class="wk-h">${t("Erkən xəbərdarlıqlar")}</h4><ul class="wk-list">${warns.map((w) => html`<li class="wk-line">
      <div class="grow"><b class="small">${WARN()[w.kind]} · ${w.course}</b>${tag(...LEVEL()[w.level])}<div class="tiny muted">${w.lines[0]}</div></div>
      <button class="btn btn-sm" data-go="${w.step.link}" aria-label="${w.step.label}: ${w.course}">${w.step.label}</button></li>`)}</ul>` : ""}</div>`;
}

// ---------------------------------------------------------------- «Həftə»
// A long word may break, with a hyphen, before a consonant and its vowel: a day's column at 1280 px is narrower than
// «Proqramlaşdırmanın», and no browser hyphenates Azerbaijani by itself.
const VOWEL = /[aeıioöuüəаеёиоуыэюя]/i, STARTS = /[^aeıioöuüəаеёиоуыэюяьъ]/i;
const soft = (s) => String(s ?? "").replace(/\p{L}{10,}/gu, (w) => [...w].map((x, i, a) =>
  (i > 2 && i < a.length - 2 && STARTS.test(x) && VOWEL.test(a[i + 1]) ? `\u00AD${x}` : x)).join(""));
const btn = (act, x, icon, label, cls = "") => html`<button class="btn btn-sm ${cls}" data-act-${act} data-ref="${x.key}" aria-label="${label}: ${x.title || t("Hazırlıq bloku")}, ${x.start}">${ic(icon, 13)} ${label}</button>`;
const ROWS = {
  lesson: (x) => html`<b>${soft(x.course)}</b><div class="tiny muted">${soft([x.kind, x.room].filter(Boolean).join(" · "))}</div>`,
  meeting: (x) => html`<a href="#${x.link}"><b>${t("Qəbul görüşü")}</b></a><div class="tiny muted">${soft([x.teacher, x.place].filter(Boolean).join(" · "))}</div>`,
  deadline: (x, now) => html`<div class="tiny muted">${t("Son vaxt")}</div><a href="#${x.link}"><b>${soft(x.title)}</b></a><div class="tiny muted">${soft(x.course)}</div>${status(x, now)}`,
  exam: (x) => html`<div class="tiny muted">${x.edge === "opens" ? t("İmtahan başlayır") : t("İmtahan bitir")}</div><a href="#${x.link}"><b>${soft(x.title)}</b></a>
    <div class="tiny muted">${soft(x.course)}</div>${x.excluded ? tag(t("Buraxılmır"), "b-red") : ""}`,
  plan: (x) => html`<div class="tiny muted">${soft(t("Dəstək planının müddəti"))}</div><a href="#${x.link}"><b>${soft(x.title)}</b></a><div class="tiny muted">${soft(x.course)}</div>`,
  block: (x) => html`<div class="tiny muted">${t("Hazırlıq bloku")}</div>${x.link ? html`<a href="#${x.link}"><b>${soft(x.title)}</b></a>` : html`<b>${t("Bağlanmış iş")}</b>`}
    <div class="tiny muted">${soft(x.course)}</div>${x.done ? tag(t("tamam"), "b-green") : x.closed && x.link ? tag(t("Bağlanıb"), "b-gray") : ""}${x.clash ? tag(t("toqquşur"), "b-red") : ""}
    <div class="wk-acts">${x.done || x.closed ? "" : btn("move", x, "clock", t("Köçür"))}${btn("drop", x, "trash", t("Sil"), "btn-ghost")}</div>`,
  suggestion: (x) => html`${tag(t("təklif"), "b-gray")}<div><b>${soft(x.title)}</b></div><div class="tiny muted">${soft(x.course)}</div><div class="tiny">${soft(x.reason).replace(/≈ (\d+) /g, "≈\u00a0$1\u00a0")}</div>
    <div class="wk-acts">${btn("take", x, "check", t("Qəbul et"), "btn-primary")}${btn("other", x, "clock", t("Başqa vaxt"))}${btn("skip", x, "x", t("Lazım deyil"), "btn-ghost")}</div>`,
};

function weekView(w) {
  const { offset } = w;
  const nav = (n, label, icon, show) => (show ? html`<a class="btn btn-sm" href="#${HOME}?offset=${n}">${ic(icon, 14)} ${label}</a>` : "");
  const hours = w.unplaced.reduce((n, x) => n + x.hours, 0);
  const skipped = w.skipped.filter((x) => x.title);
  return html`<div class="row between wrap mb"><h2 class="h3">${fmtDayMonth(at(w.days[0].date))} – ${fmtDayMonth(at(w.days[6].date))}</h2>
      <nav class="row wrap" aria-label="${t("Həftə seçimi")}">${nav(offset - 1, t("Əvvəlki həftə"), "back", offset > -1)}${nav(0, t("Bu həftə"), "calendar", offset !== 0)}${nav(offset + 1, t("Növbəti həftə"), "arrow", offset < 4)}</nav></div>
    <div class="wk-grid">${w.days.map((d) => html`<section class="card wk-day ${d.today ? "today" : ""}" aria-labelledby="wk-d-${d.date}">
      <h3 class="wk-dh" id="wk-d-${d.date}" tabindex="-1">${WEEKDAYS[d.weekday % 7]} <span class="muted">${fmtDayMonth(at(d.date))}</span>${d.today ? tag(t("bu gün"), "b-coral") : ""}</h3>
      ${d.items.length ? html`<ul class="wk-list">${d.items.map((x) => html`<li class="wk-item ${x.type}"><span class="wk-when">${x.start}${x.end ? `–${x.end}` : ""}</span>
        <div class="grow">${ROWS[x.type](x, w.now)}</div></li>`)}</ul>` : html`<p class="tiny muted wk-none">${t("Heç nə yoxdur")}</p>`}</section>`)}</div>
    <div class="grid g-2 mt">
      ${w.unplaced.length ? html`<section class="card pad" aria-labelledby="wk-un"><h3 class="h3" id="wk-un">${t("{n} saat sığmadı", { n: hours })}</h3>
        <p class="small muted">${t("Boş vaxt tapılmadı: ayarlarda gün və saat əlavə edin və ya gündəlik həddi artırın.")}</p>
        <ul class="wk-list">${w.unplaced.map((x) => html`<li class="wk-line"><div class="grow"><b class="small">${x.title}</b><div class="tiny muted">${x.course}${x.due ? ` · ${fmtDateTime(x.due)}` : ""}</div></div>
          <span class="small">${t("{n} saat", { n: x.hours })}</span></li>`)}</ul></section>` : ""}
      ${w.undated.length ? html`<section class="card pad" aria-labelledby="wk-nd"><h3 class="h3" id="wk-nd">${t("Müddətsiz")}</h3>
        <p class="small muted">${t("Son vaxtı təyin olunmayan qiymətli testlər; onlara blok təklif olunmur.")}</p>
        <ul class="wk-list">${w.undated.map((x) => html`<li class="wk-line"><div class="grow"><a class="small" href="#/student/quiz/${x.id}"><b>${x.title}</b></a><div class="tiny muted">${x.course}</div></div></li>`)}</ul></section>` : ""}
      ${w.steps.length ? html`<section class="card pad" aria-labelledby="wk-st"><h3 class="h3" id="wk-st">${t("Dəstək planının addımları")}</h3>
        <p class="small muted">${t("Addımların vəziyyəti plan səhifəsində yenilənir.")}</p>
        <ul class="wk-list">${w.steps.map((x) => html`<li class="wk-line"><div class="grow"><a class="small" href="#${x.link}"><b>${x.title}</b></a><div class="tiny muted">${x.course}${x.due ? ` · ${fmtDateTime(x.due)}` : ""}</div></div></li>`)}</ul></section>` : ""}
      ${skipped.length ? html`<section class="card pad" aria-labelledby="wk-sk"><h3 class="h3" id="wk-sk">${t("Təklif olunmayan işlər")}</h3>
        <ul class="wk-list">${skipped.map((x) => html`<li class="wk-line"><div class="grow"><b class="small">${x.title}</b><div class="tiny muted">${x.course}</div></div>
          <button class="btn btn-sm" data-back="${x.kind}|${x.ref}" aria-label="${t("Təklifləri qaytar")}: ${x.title}">${ic("refresh", 13)} ${t("Təklifləri qaytar")}</button></li>`)}</ul></section>` : ""}
    </div>
    <details class="card pad mt"><summary><b>${t("Təkliflər necə qurulur")}</b></summary><p class="small">${w.rule}</p></details>`;
}

// The day and the time of a block from two lists; the server's refusal is told inside the form.
function placeForm(x, w, save) {
  const days = Array.from({ length: HORIZON + 1 }, (_, i) => plus(w.today, i)).map((d) => [d, dayName(d)]);
  const last = hhmm(mins(w.prefs.to) - BLOCK_MIN);
  const list = [...new Set([...times(w.prefs.from, last), x.start])].sort();
  modal({ title: t("Blokun vaxtı"), size: "sm", body: html`<div class="stack"><p class="small" style="margin:0"><b>${x.title}</b><br><span class="muted">${x.course}</span></p>
      <div class="field"><label class="label" for="wk-day">${t("Gün")}</label><select class="select" id="wk-day">${options(days, x.day)}</select></div>
      <div class="field"><label class="label" for="wk-start">${t("Başlama vaxtı")}</label><select class="select" id="wk-start">${options(list.map((s) => [s, `${s}–${hhmm(mins(s) + BLOCK_MIN)}`]), x.start)}</select></div>
      <p class="wk-err" role="alert"></p></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Yadda saxla"), cls: "btn-primary", onClick: async (m) => {
      $(".wk-err", m).textContent = "";
      try { await save({ day: $("#wk-day", m).value, start: $("#wk-start", m).value }); }
      catch (err) { $(".wk-err", m).textContent = err.message; return false; }
      return true;
    } }] });
}

// ---------------------------------------------------------------- «Son tarixlər»
function deadlinesView(d, f) {
  const kind = { work: t("Tapşırıq"), exam: t("İmtahan"), step: t("Dəstək planı") };
  return html`<div class="row wrap mb"><div class="field"><label class="label" for="wk-course">${t("Fənn")}</label><select class="select" id="wk-course">
      ${options([["", t("Bütün fənlər")], ...d.courses.map((c) => [String(c.id), c.name])], f.course)}</select></div>
      <label class="check"><input type="checkbox" id="wk-open" ${f.open ? "checked" : ""}> ${t("Yalnız açıq")}</label></div>
    <section class="card" aria-label="${t("Son tarixlər")}"><div class="card-b">${d.items.length ? html`<ul class="wk-list">${d.items.map((x) => html`<li>
      <a class="list-item click wk-dl" href="#${x.link}"><span class="wk-when">${x.at ? fmtDateTime(x.at) : t("Müddətsiz")}</span>
        <div class="grow"><b class="small">${x.title}</b><div class="tiny muted">${kind[x.kind]} · ${x.course}${x.kind === "exam" && x.closes_at ? ` · ${t("bitir: {d}", { d: fmtDateTime(x.closes_at) })}` : ""}</div></div>
        <div class="wk-state">${status(x, d.now)}</div></a></li>`)}</ul>` : empty("check", t("Son tarix yoxdur"), f.open ? t("Bağlanmış işləri görmək üçün «Yalnız açıq» seçimini götürün.") : "")}</div></section>`;
}

// ---------------------------------------------------------------- «Xəbərdarlıqlar»
function how(w, rules) {
  const f = w.facts, name = { attendance: t("jurnal"), score: t("dərc olunmuş ballar"), work: t("tapşırığın səhifəsi") }[w.kind];
  const rows = w.kind === "attendance" ? [[t("Planlaşdırılmış saatlar"), f.planned_hours], [t("Buraxılmış saatlar"), t("{n} (üzrsüz {a}, üzrlü {b})", { n: f.missed_hours, a: f.unexcused_hours, b: f.excused_hours })],
    [t("Hədd"), t("{p}%, yəni {n} saat", { p: f.limit_percent, n: f.allowed_hours })]] : [];
  return html`<details><summary class="small">${t("Necə hesablanıb")}</summary>${rows.length ? html`<dl class="wk-dl2">${rows.map(([k, v]) => html`<dt>${k}</dt><dd>${v}</dd>`)}</dl>` : ""}
    <p class="small">${rules[w.kind]}</p><p class="tiny muted">${t("Mənbə")}: <a class="in-text" href="#${w.source}">${name}</a>, ${t("yoxlanıb: {d}", { d: fmtDateTime(w.checked_at) })}</p></details>`;
}

function warningsView(d) {
  return html`${d.items.length ? html`<div class="grid g-2">${d.items.map((w, i) => html`<section class="card wk-warn ${w.level}" aria-labelledby="wk-w-${i}">
      <div class="card-h"><h2 class="h3" id="wk-w-${i}" tabindex="-1">${ic("alert", 16)} ${WARN()[w.kind]} · ${w.course}</h2>${tag(...LEVEL()[w.level])}</div>
      <div class="card-b stack">${w.lines.map((x) => html`<p class="small" style="margin:0">${x}</p>`)}${how(w, d.rules)}
        <div class="row wrap"><button class="btn btn-primary btn-sm" data-go="${w.step.link}" data-step>${w.step.label}</button>
          <button class="btn btn-ghost btn-sm" data-mute="${w.kind}" aria-label="${t("Bu növü susdur")}: ${WARN()[w.kind]}">${t("Bu növü susdur")}</button></div></div></section>`)}</div>`
    : html`<div class="card">${empty("check", t("Xəbərdarlıq yoxdur"), t("Davamiyyət həddi, dərc olunmuş ballar və vaxtı keçmiş işlər hər gün yoxlanılır."))}</div>`}
    ${d.muted.length ? html`<div class="row wrap mt" id="wk-muted" tabindex="-1"><span class="small">${t("{n} növ susdurulub:", { n: d.muted.length })}</span>
      ${d.muted.map((k) => html`<button class="btn btn-sm" data-unmute="${k}" aria-label="${WARN()[k]} · ${t("Aç")}">${WARN()[k]} · ${t("Aç")}</button>`)}</div>` : ""}`;
}

// ---------------------------------------------------------------- the assistant's panel (U-05, STA-34): text only
const ASK = () => [t("Bu gün nə etməliyəm?"), t("Bu həftə nə var?"), t("Nəyi gecikdirmişəm?")];
const askPanel = () => html`<section class="card mt" id="wk-ask" aria-labelledby="wk-ask-h" data-tour="week-ask"><div class="card-h"><h2 class="h3" id="wk-ask-h">${ic("sparkles", 16)} ${t("Köməkçi")}</h2></div>
  <div class="card-b stack"><div class="row wrap">${ASK().map((q) => html`<button class="chip" data-ask="${q}">${q}</button>`)}</div>
    <form class="row wrap" id="wk-ask-f"><label class="sr-only" for="wk-q">${t("Sual")}</label><input class="input grow" id="wk-q" maxlength="500" autocomplete="off" placeholder="${t("Həftəniz haqqında soruşun")}">
      <button class="btn btn-primary">${t("Soruş")}</button></form><div id="wk-answer" aria-live="polite"></div>
    <p class="tiny muted" style="margin:0">${t("Suallar və cavablar saxlanılmır.")}</p></div></section>`;

function answerView(a) {
  const row = Object.fromEntries(a.rows.map((r) => [r.n, r]));
  // the name starts with the visible [n] (WCAG 2.5.3); an offline line is its row's text already, so it is not read twice
  const ref = (n) => (row[n] ? html` <a class="wk-ref" href="#${row[n].link}" data-to="${row[n].link}" aria-label="[${n}] ${a.engine.mode === "llm" ? row[n].text : t("Aç")}">[${n}]</a>` : "");
  return html`<p class="small"><b>${a.head}</b></p>${a.lines.length ? html`<ul class="wk-lines">${a.lines.map((x) => html`<li>${x.text}${x.refs.map(ref)}</li>`)}</ul>` : ""}
    ${a.engine.mode === "llm" ? html`<h3 class="wk-h">${t("İstinad olunan sətirlər")}</h3><ul class="wk-lines">${a.rows.map((r) => html`<li>[${r.n}] <a class="in-text" href="#${r.link}" data-to="${r.link}">${r.text}</a></li>`)}</ul>` : ""}
    ${a.lines.length ? "" : html`<div class="row wrap">${a.links.map((x) => html`<a class="btn btn-sm" href="#${x.link}" data-to="${x.link}">${x.label}</a>`)}</div>`}
    ${a.note ? html`<p class="small muted">${a.note}</p>` : ""}<p class="tiny muted">${t("Cavab verən: {name}", { name: a.engine.label })}</p>`;
}

// ---------------------------------------------------------------- the settings and the calendar's window (U-03, U-07)
async function settingsForm(done) {
  let p;
  try { p = await api.get("/api/planner/prefs"); } catch (err) { return toast(err.message, "err"); }
  const slots = times("00:00", "23:30").map((s) => [s, s]);
  const box = (name, v, label, checked) => html`<label class="check"><input type="checkbox" name="${name}" value="${v}" ${checked ? "checked" : ""}> ${label}</label>`;
  modal({ title: t("Həftə ayarları"), body: html`<div class="stack">
      <fieldset class="field"><legend>${t("Hazırlıq günləri")}</legend><div class="wk-checks">${[1, 2, 3, 4, 5, 6, 7].map((n) => box("day", n, WEEKDAYS[n % 7], p.days.includes(n)))}</div></fieldset>
      <div class="row wrap"><div class="field"><label class="label" for="wk-from">${t("Boş vaxtın başlanğıcı")}</label><select class="select" id="wk-from">${options(slots, p.from)}</select></div>
        <div class="field"><label class="label" for="wk-to">${t("Boş vaxtın sonu")}</label><select class="select" id="wk-to">${options(slots, p.to)}</select></div></div>
      <div class="field"><label class="label" for="wk-max">${t("Gündə təklif olunan blokların ən çox sayı")}</label><select class="select" id="wk-max">
        ${options([0, 1, 2, 3, 4, 5, 6].map((n) => [String(n), n ? String(n) : t("0 (təklif olunmasın)")]), String(p.daily_max))}</select></div>
      <fieldset class="field"><legend>${t("Susdurulan xəbərdarlıqlar")}</legend><div class="wk-checks">${Object.entries(WARN()).map(([k, l]) => box("mute", k, l, p.mute.includes(k)))}</div></fieldset>
      <div>${box("digest", "1", t("Səhər xülasəsi"), p.digest)}<p class="tiny muted" style="margin:4px 0 0 26px">${t("08:00-dan sonra, gündə bir dəfə, yalnız saylar.")}</p></div>
      <p class="wk-err" role="alert"></p></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Yadda saxla"), cls: "btn-primary", onClick: async (m) => {
      const picked = (name) => $$(`input[name=${name}]:checked`, m).map((x) => x.value);
      $(".wk-err", m).textContent = "";
      try {
        await api.put("/api/planner/prefs", { days: picked("day").map(Number), from: $("#wk-from", m).value, to: $("#wk-to", m).value,
          daily_max: Number($("#wk-max", m).value), mute: picked("mute"), digest: picked("digest").length > 0 });
      } catch (err) { $(".wk-err", m).textContent = err.message; return false; }
      toast(t("Yadda saxlanıldı"), "ok"); refreshBadges(); done();
      return true;
    } }] });
}

async function exportForm() {
  let extra, active, stopped = false;
  try { [extra, active] = await Promise.all([api.get("/api/planner/prefs").then((p) => p.feed_extra), api.get("/api/me/calendar").then((f) => f.active)]); }
  catch (err) { return toast(err.message, "err"); }
  // the live region stays in the window while its text changes: a region put in with its text is not announced
  const { el } = modal({ title: t("Təqvimə ixrac"), body: html`<div class="stack"><div class="stack" id="wk-cal"></div><div id="wk-cal-note" aria-live="polite"></div></div>` });
  // the address is in the page only from its creation to the window's closing (STA-44)
  const draw = (url) => {
    mount($("#wk-cal", el), html`<p class="small muted" style="margin:0">${t("Dərslərinizi Google Calendar, Outlook və ya telefonun təqviminə əlavə edin. Ləğv və köçürmələr orada da görünür.")}</p>
    <p class="small" style="margin:0">${active ? t("Təqvim lenti aktivdir.") : t("Təqvim lenti yaradılmayıb.")}</p>
    ${url ? html`<input class="input" id="wk-url" readonly value="${url}" aria-label="${t("Təqvim ünvanı")}">
      <p class="small muted" style="margin:0">${t("Ünvanı indi kopyalayın: o bir dəfə göstərilir və şəxsidir, heç kimə verməyin.")}</p>
      <button class="btn btn-sm" id="wk-copy" style="align-self:flex-start">${ic("copy", 15)} ${t("Kopyala")}</button>` : ""}
    <div class="row wrap"><button class="btn btn-sm" id="wk-new">${active ? t("Yeni ünvan (köhnəsi işləməz)") : t("Ünvan yarat")}</button>
      ${active ? html`<button class="btn btn-sm btn-ghost" id="wk-off">${t("Lenti söndür")}</button>` : ""}</div>
    <label class="check"><input type="checkbox" id="wk-extra" ${extra ? "checked" : ""}> ${t("Son vaxtları, imtahan vaxtlarını və hazırlıq bloklarını da göndər")}</label>
    <p class="tiny muted" style="margin:0">${t("Seçdiyiniz təqvim xidməti bu məlumatları görür. Ballar və xəbərdarlıqlar lentə heç vaxt daxil edilmir.")}</p>`);
    mount($("#wk-cal-note", el), extra && active ? html`<div class="notice warn">${ic("alert", 17)}<div class="grow">${t("Bu ünvanı bilən hər kəs son vaxtları da görəcək; əmin deyilsinizsə, ünvanı yeniləyin.")}</div>
        <button class="btn btn-sm" id="wk-renew">${t("Yenilə")}</button></div>`
      : stopped ? html`<div class="notice info">${ic("info", 17)}<div class="grow">${t("Təqvim xidmətinin artıq götürdüyü hadisələr onun özündə qala bilər.")}</div></div>` : "");
  };
  draw();
  const act = async (fn, back) => { try { draw(await fn()); $(back, el)?.focus(); } catch (err) { toast(err.message, "err"); } };
  on(el, "click", "#wk-new, #wk-renew", () => act(async () => { const r = await api.post("/api/me/calendar"); active = true; return r.url; }, "#wk-copy"));
  on(el, "click", "#wk-off", () => act(async () => { await api.del("/api/me/calendar"); active = false; toast(t("Təqvim lenti söndürüldü"), "ok"); }, "#wk-new"));
  on(el, "click", "#wk-copy", () => copyText($("#wk-url", el).value));
  on(el, "change", "#wk-extra", (e, x) => {
    const want = x.checked, url = $("#wk-url", el)?.value;
    act(async () => {
      try { await api.put("/api/planner/prefs", { feed_extra: want }); } catch (err) { x.checked = !want; throw err; }
      extra = want; stopped = !want;
      return url;
    }, "#wk-extra");
  });
}

// ---------------------------------------------------------------- the page
route(HOME, async (el, p, q) => {
  const tab = TABS().some(([k]) => k === (q && q.tab)) ? q.tab : "week";
  const offset = /^(-1|[0-4])$/.test((q && q.offset) || "") ? Number(q.offset) : 0;
  const filter = { course: "", open: true };
  mount(el, html`${pageHead(t("Mənim həftəm"), t("Dərslər, son vaxtlar və hazırlıq blokları bir yerdə"),
      html`<button class="btn btn-sm" id="wk-set">${ic("sliders", 15)} ${t("Ayarlar")}</button><button class="btn btn-sm" id="wk-exp">${ic("calendar", 15)} ${t("Təqvimə ixrac")}</button>
        <a class="btn btn-sm" href="#/student/schedule">${t("Dərs cədvəli")}</a>`, [[t("Əsas"), "/student"], [t("Mənim həftəm")]])}
    <nav class="tabs" aria-label="${t("Həftənin bölmələri")}" data-tour="week-tabs">${TABS().map(([k, l, i]) => html`<a class="tab ${k === tab ? "active" : ""}" href="#${HOME}${k === "week" ? "" : `?tab=${k}`}" aria-current="${k === tab ? "page" : false}">${ic(i, 15)} ${l}</a>`)}</nav>
    <div id="wk-body">${loading()}</div>${askPanel()}`);
  const body = $("#wk-body", el);
  let d = null;
  // the part drawn again after an act; the first of ``back`` found takes the focus of the control it replaced
  const draw = async (...back) => {
    try {
      if (tab === "week") {
        d = await api.get(`/api/planner/week?offset=${offset}`);
        d.items = d.days.flatMap((x) => x.items).filter((x) => x.type === "block" || x.type === "suggestion");
        d.items.forEach((x, i) => { x.key = String(i); });
      } else d = await api.get(tab === "warnings" ? "/api/planner/warnings" : `/api/planner/deadlines?${new URLSearchParams({ ...(filter.course && { course: filter.course }), ...(filter.open && { open: 1 }) })}`);
    } catch (e) { return mount(body, failed(e.message)); }
    mount(body, tab === "week" ? weekView(d) : tab === "warnings" ? warningsView(d) : deadlinesView(d, filter));
    for (const s of back) { const n = $(s, body); if (n) { n.focus(); return; } }
  };
  const act = async (fn, said, ...back) => {
    try { await fn(); } catch (err) { return toast(err.message, "err"); }
    toast(said, "ok");
    await draw(...back);
  };
  const item = (b) => d.items[Number(b.dataset.ref)];
  const day = (x) => `#wk-d-${x.day}`;
  const moved = (x) => `[data-act-move][data-ref="${x}"]`;
  // the block that was just written, found again among the drawn ones
  const drawAt = async (id, ...back) => { await draw(); const x = d.items && d.items.find((y) => y.id === id); for (const s of [x && moved(x.key), ...back]) { const n = s && $(s, body); if (n) return n.focus(); } };
  const add = (x, where) => api.post("/api/planner/blocks", { kind: x.kind, ref: x.ref, day: x.day, start: x.start, ...where });
  on(el, "click", "[data-act-take]", async (e, b) => {
    const x = item(b);
    try { const r = await add(x, {}); toast(t("Blok həftənizə əlavə olundu"), "ok"); await drawAt(r.id, day(x)); } catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "[data-act-other]", (e, b) => { const x = item(b); placeForm(x, d, async (w) => { const r = await add(x, w); toast(t("Blok həftənizə əlavə olundu"), "ok"); drawAt(r.id, day(x)); }); });
  on(el, "click", "[data-act-move]", (e, b) => { const x = item(b); placeForm(x, d, async (w) => { await api.put(`/api/planner/blocks/${x.id}`, w); toast(t("Blok köçürüldü"), "ok"); drawAt(x.id, day(x)); }); });
  on(el, "click", "[data-act-drop]", (e, b) => { const x = item(b); act(() => api.del(`/api/planner/blocks/${x.id}`), t("Blok silindi"), day(x)); });
  on(el, "click", "[data-act-skip]", (e, b) => { const x = item(b); act(() => api.put("/api/planner/skips", { kind: x.kind, ref: x.ref }), t("Bu iş üçün blok təklif olunmayacaq"), day(x)); });
  on(el, "click", "[data-back]", (e, b) => {
    const [kind, ref] = b.dataset.back.split("|");
    act(() => api.del("/api/planner/skips", { kind, ref }), t("Təkliflər qaytarıldı"), "[data-back]", ".wk-day.today .wk-dh", ".wk-dh");
  });
  const mute = (change) => async () => { const { muted } = d; await api.put("/api/planner/prefs", { mute: change(muted) }); refreshBadges(); };
  on(el, "click", "[data-mute]", (e, b) => act(mute((m) => [...m, b.dataset.mute]), t("Bu növ susduruldu"), "#wk-muted"));
  on(el, "click", "[data-unmute]", (e, b) => act(mute((m) => m.filter((k) => k !== b.dataset.unmute)), t("Bu növ yenidən göstərilir"), "#wk-w-0", "#wk-muted"));
  on(el, "change", "#wk-course, #wk-open", (e, x) => { filter.course = $("#wk-course", el).value; filter.open = $("#wk-open", el).checked; draw(`#${x.id}`); });
  $("#wk-set", el).addEventListener("click", () => settingsForm(draw));
  $("#wk-exp", el).addEventListener("click", () => exportForm());
  let asked = 0;
  const ask = async (question) => {
    const mine = ++asked, box = $("#wk-answer", el);
    mount(box, loading(t("Cavab hazırlanır…")));
    let out;
    try { out = answerView(await api.post("/api/planner/ask", { question })); }
    catch (err) { out = html`<p class="notice warn">${err.message}</p>`; }
    if (mine === asked) mount(box, out);
  };
  on(el, "click", "[data-ask]", (e, b) => ask(b.dataset.ask));
  $("#wk-ask-f", el).addEventListener("submit", (e) => { e.preventDefault(); const v = $("#wk-q", el).value.trim(); if (v) ask(v); });
  on(el, "click", "[data-to]", (e, a) => { e.preventDefault(); go(a.dataset.to); });       // the week's own address too opens it again
  await draw();
});

registerTour("student.week", { route: HOME, roles: ["student"], title: t("Mənim həftəm"), group: t("Əsas"), icon: "list", go: HOME, steps: [
  { sel: "[data-tour=week-tabs]", title: t("Üç bölmə"), text: t("Həftənin günləri, bütün son tarixlər və erkən xəbərdarlıqlar.") },
  { sel: "#wk-body", title: t("Hazırlıq blokları"), text: t("Təklif üçün «Qəbul et», «Başqa vaxt» və ya «Lazım deyil» düyməsini seçin; qəbul etdiyiniz bloku köçürmək və silmək olar.") },
  { sel: "[data-tour=week-ask]", title: t("Köməkçi"), text: t("Həftəniz haqqında soruşun: cavab yalnız sizin cədvəl və işlərinizdən qurulur.") },
] });
