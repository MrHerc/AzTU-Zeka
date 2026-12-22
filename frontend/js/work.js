// "My work" (Task 50, CW-13): the student's assignments in all their courses by state, this week's deadlines on the home
// page and the schedule, and an assignment's page: the teacher's text and files, the work handed in version by version
// (a text and up to ten files, each uploaded raw with its progress, one at a time, cancel and retry), the score and the
// feedback once returned, and the private comment thread. User text is always text: never markup, never Markdown (SA-42).
import { api, html, mount, on, ic, toast, route, pageHead, loading, empty, failed, fmtDateTime, fmtDate, fmtSize, progress, num, t, $, LANG, S,
  copyText } from "./core.js";

const STATE = () => ({ assigned: [t("Gözləyir"), "b-blue"], missing: [t("Çatışmır"), "b-red"], submitted: [t("Göndərilib"), "b-green"],
  graded: [t("Qiymətləndirilib"), "b-violet"], returned: [t("Qaytarılıb"), "b-navy"], revision: [t("Yenidən işləməyə qaytarılıb"), "b-amber"] });
const TABS = () => [["todo", t("Görüləcək")], ["missing", t("Çatışmır")], ["submitted", t("Göndərilib")], ["returned", t("Qaytarılıb")]];
const EMPTY = () => ({ todo: [t("Görüləcək iş yoxdur"), t("Yeni tapşırıq verildikdə burada görünəcək.")],
  missing: [t("Çatışmayan iş yoxdur"), t("Son tarixi keçmiş və təhvil verilməmiş işlər burada görünür.")],
  submitted: [t("Göndərilmiş iş yoxdur"), t("Təhvil verdiyiniz işlər müəllim qaytarana qədər burada qalır.")],
  returned: [t("Qaytarılmış iş yoxdur"), t("Müəllim balı və rəyi qaytardıqda iş burada görünəcək.")] });
const CHECK_FIRST = /\.(zip|csv|ipynb|py|c|cpp|h|java|m)$/i;          // SA-19: opened by a program, not just looked at

export const stateBadge = (s, late) => {
  const [label, cls] = STATE()[s] || [s, "b-gray"];
  return html`<span class="badge ${cls}">${label}</span>${late ? html` <span class="badge b-amber">${t("gecikib")}</span>` : ""}`;
};
const due = (x) => html`${fmtDateTime(x.due_at)}${x.assigned_due_at && x.assigned_due_at !== x.due_at
  ? html` <span class="badge b-gray" title="${t("Tapşırığın öz son tarixi: {d}", { d: fmtDateTime(x.assigned_due_at) })}">${t("uzadılıb")}</span>` : ""}`;
export const unscanned = (name) => html`<span class="badge b-gray" title="${t("Fayl yalnız növünə görə yoxlanılıb, antivirusla yoxlanılmayıb")}">${t("yoxlanılmayıb")}</span>${
  CHECK_FIRST.test(name || "") ? html` <span class="tiny muted">${t("Açmazdan əvvəl antivirusla yoxlayın")}</span>` : ""}`;
export const fileLink = (f) => (f.scan === "purged"
  ? html`<span class="file-chip muted">${ic("file", 13)} <span class="ellipsis">${f.filename}</span> <span class="tiny">${t("saxlama müddəti bitib")}</span></span>`
  : html`<a class="file-chip" href="/api/classwork/files/${f.id}" download>${ic("download", 13)} <span class="ellipsis">${f.filename}</span>
  <span class="tiny muted">${fmtSize(f.size)}</span></a> ${unscanned(f.filename)}`);
const workRow = (x) => html`<a class="list-item click work-row" href="#/student/work/${x.id}">
  <span class="stat-ic ${x.tab === "missing" ? "ic-coral" : x.tab === "returned" ? "ic-navy" : "ic-blue"}" style="width:36px;height:36px">${ic("file", 17)}</span>
  <div class="grow"><b class="small">${x.title}</b><div class="tiny muted">${x.course} · ${t("Son tarix")}: ${due(x)}</div></div>
  <div class="work-state">${stateBadge(x.state, x.submission && x.submission.late)}${x.state === "returned" && x.submission && x.submission.score != null
    ? html`<div class="tiny mt-sm"><b>${num(x.submission.score, 2)}</b> / ${num(x.max_score, 2)}</div>` : ""}</div></a>`;

// a rubric as a table, the chosen level of each criterion marked (``marks``: level index per criterion)
export function rubricTable(rubric, marks = null) {
  return html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Rubrika")}"><table class="table rub-table"><thead><tr>
      <th scope="col">${t("Meyar")}</th><th scope="col">${t("Səviyyələr")}</th></tr></thead><tbody>
    ${rubric.criteria.map((c, i) => html`<tr><th scope="row"><span class="small">${c.title}</span>${c.text ? html`<div class="tiny muted">${c.text}</div>` : ""}</th>
      <td><ul class="rub-levels">${c.levels.map((l, j) => html`<li class="${marks && marks[i] === j ? "rub-chosen" : ""}">
        <b class="small">${num(l.points, 2)}</b> <span class="small">${l.title}</span>${marks && marks[i] === j ? html` <span class="badge b-navy">${t("seçilib")}</span>` : ""}
        ${l.text ? html`<div class="tiny muted">${l.text}</div>` : ""}</li>`)}</ul></td></tr>`)}</tbody></table></div>`;
}

function isoDay(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function plusDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }

// ---------------------------------------------------------------- "My work"
route("/student/work", async (el, p, q) => {
  const tab = TABS().some(([k]) => k === (q && q.tab)) ? q.tab : "todo";
  const course = q && /^\d+$/.test(q.course || "") ? q.course : "";
  mount(el, loading());
  let w;
  try { w = await api.get(`/api/me/work?status=${tab}${course ? "&course=" + course : ""}`); } catch (e) { return mount(el, failed(e.message)); }
  const link = (k, c) => `#/student/work?tab=${k}${c ? "&course=" + c : ""}`;
  const [eTitle, eText] = EMPTY()[tab];
  mount(el, html`${pageHead(t("İşlərim"), t("Bütün fənlər üzrə tapşırıqlarınız və son tarixləri"),
      html`<label class="sr-only" for="work-course">${t("Fənn")}</label><select class="select" id="work-course" style="max-width:260px">
        <option value="">${t("Bütün fənlər")}</option>${w.courses.map((c) => html`<option value="${c.id}" ${String(c.id) === course ? "selected" : ""}>${c.name}</option>`)}</select>`,
      [[t("Əsas"), "/student"], [t("İşlərim")]],
      { info: t("Bal və rəy müəllim işi qaytardıqdan sonra görünür. Rəsmi bal jurnalda dərc olunduqdan sonra sayılır.") })}
    <nav class="seg mb work-tabs" aria-label="${t("İşlərin vəziyyəti")}">${TABS().map(([k, l]) => html`<a href="${link(k, course)}" class="${k === tab ? "active" : ""}"
      ${k === tab ? 'aria-current="page"' : ""}>${l} <span class="count ${w.counts[k] ? "" : "hidden"}">${w.counts[k]}</span></a>`)}</nav>
    <div class="card"><div class="card-b list">${w.items.length ? w.items.map(workRow) : empty("check", eTitle, eText)}</div></div>
    <div class="grid g-2 mt">
      <div class="card"><div class="card-h"><h3>${ic("quiz", 17)} ${t("Qiymətli testlər")}</h3><a class="small" href="#/student/quizzes">${t("Testlər")} ${ic("arrow", 13)}</a></div>
        <div class="card-b list">${w.tests.length ? w.tests.map((x) => html`<a class="list-item click" href="#/student/quiz/${x.id}"><div class="grow"><b class="small">${x.title}</b>
          <div class="tiny muted">${x.course}</div></div>${x.done ? html`<span class="badge b-green">${t("Test həll edilib")}</span>` : html`<span class="badge b-blue">${t("Həll olunmayıb")}</span>`}</a>`)
          : empty("quiz", t("Qiymətli test yoxdur"))}</div></div>
      <div class="card"><div class="card-h"><h3>${ic("shield", 17)} ${t("İmtahanlar")}</h3></div>
        <div class="card-b list">${w.exams.length ? w.exams.map((x) => html`<div class="list-item"><div class="grow"><b class="small">${x.title}</b>
          <div class="tiny muted">${x.course} · ${fmtDateTime(x.opens_at)} – ${fmtDateTime(x.closes_at)}</div></div></div>`)
          : empty("shield", t("Açıq imtahan yoxdur"), t("İmtahan açıldıqda tarixi burada görünəcək."))}</div></div></div>`);
  $("#work-course", el).addEventListener("change", (e) => { location.hash = link(tab, e.target.value); });
});

// ---------------------------------------------------------------- the assignment's page
route("/student/work/:id", async (el, p) => {
  mount(el, loading());
  let a;
  try { a = await api.get(`/api/assignments/${p.id}`); } catch (e) { return mount(el, failed(e.message)); }
  const sub = a.submission;
  const latest = (a.versions || [])[0];
  const open = !sub || ["assigned", "missing", "revision", "submitted"].includes(a.state);
  const refused = a.late_rule === "refuse" && a.state === "missing";
  mount(el, html`${pageHead(a.title, html`${a.course} · ${t("Son tarix")}: ${due(a)}`, stateBadge(a.state, sub && sub.late),
      [[t("Əsas"), "/student"], [t("İşlərim"), "/student/work"], [a.title]])}
    <div class="grid g-12">
      <div class="stack">
        <section class="card" aria-labelledby="as-h"><div class="card-h"><h3 id="as-h">${ic("file", 17)} ${t("Tapşırıq")}</h3></div><div class="card-b">
          <p class="small pre-wrap">${a.body}</p>
          <div class="tiny muted mt">${t("Maksimum bal: {n}", { n: num(a.max_score, 2) })}${a.week ? html` · ${t("Həftə {n}", { n: a.week })}${a.topic ? ": " + a.topic : ""}` : ""}
            · ${a.late_rule === "refuse" ? t("Son tarixdən sonra qəbul olunmur") : t("Gecikmiş göndəriş qəbul olunur və «gecikib» kimi qeyd edilir")}</div>
          ${a.files.length ? html`<h4 class="small mt">${t("Müəllimin faylları")}</h4><div class="stack-sm">${a.files.map((f) => html`<div>${fileLink(f)}</div>`)}</div>` : ""}
          <div id="as-lab"></div>
        </div></section>
        ${a.rubric ? html`<section class="card" aria-labelledby="rub-h"><div class="card-h"><h3 id="rub-h">${ic("list", 17)} ${t("Rubrika")}</h3></div>
          <div class="card-b">${rubricTable(a.rubric, sub && sub.state === "returned" ? sub.rubric_marks : null)}
          ${sub && sub.state === "returned" && sub.rubric_marks ? "" : html`<p class="tiny muted mt-sm">${t("Müəllim işi bu meyarlarla qiymətləndirir. Seçilən səviyyələr iş qaytarıldıqdan sonra görünür.")}</p>`}</div></section>` : ""}
        ${sub && sub.state === "returned" ? html`<section class="card brand-border" aria-labelledby="res-h"><div class="card-h"><h3 id="res-h">${ic("target", 17)} ${t("Nəticə")}</h3></div>
          <div class="card-b"><div class="work-score"><b>${num(sub.score, 2)}</b> / ${num(a.max_score, 2)}</div>
          ${sub.feedback ? html`<p class="small pre-wrap mt-sm">${sub.feedback}</p>` : ""}
          ${sub.score_reason ? html`<p class="tiny mt-sm"><b>${t("Balın izahı")}:</b> <span class="pre-wrap">${sub.score_reason}</span></p>` : ""}
          <p class="tiny muted mt-sm">${t("Rəsmi bal jurnalda dərc olunduqdan sonra sayılır.")}</p></div></section>` : ""}
        ${a.state === "revision" ? html`<div class="notice warn" role="status">${ic("alert", 18)}<div><b>${t("Müəllim işi yenidən işləməyə qaytarıb")}</b>
          ${sub.revision_note ? html`<p class="small pre-wrap" style="margin:4px 0 0">${sub.revision_note}</p>` : ""}
          ${sub.revision_due ? html`<div class="tiny mt-sm">${t("Yeni son tarix: {d}", { d: fmtDateTime(sub.revision_due) })}</div>` : ""}</div></div>` : ""}
        <section class="card" aria-labelledby="work-h"><div class="card-h"><h3 id="work-h">${ic("upload", 17)} ${t("İşim")}</h3></div><div class="card-b" id="work-form"></div></section>
        ${a.versions && a.versions.length ? html`<section class="card" aria-labelledby="ver-h"><div class="card-h"><h3 id="ver-h">${ic("list", 17)} ${t("Təhvil verilmiş versiyalar")}</h3></div>
          <div class="card-b list">${a.versions.map((v) => html`<div class="list-item version"><div class="grow">
            <div class="row wrap"><b class="small">${t("Versiya {n}", { n: v.version_no })}</b><span class="tiny muted">${fmtDateTime(v.submitted_at)}</span>
              ${v.late ? html`<span class="badge b-amber">${t("gecikib")}</span>` : ""}</div>
            ${v.text ? html`<p class="small pre-wrap mt-sm">${v.text}</p>` : ""}
            ${v.files.length ? html`<div class="stack-sm mt-sm">${v.files.map((f) => html`<div>${fileLink(f)}</div>`)}</div>` : ""}
            ${v.receipt ? html`<div class="tiny muted mt-sm receipt">${t("Qəbz")}: <code>${v.receipt.slice(0, 16)}…</code>
              <button class="btn btn-ghost btn-sm" data-copy="${v.receipt}">${ic("copy", 13)} ${t("Kopyala")}</button></div>` : ""}</div></div>`)}</div></section>` : ""}
      </div>
      <div class="stack"><section class="card" aria-labelledby="th-h"><div class="card-h"><h3 id="th-h">${ic("message", 17)} ${t("Müəllimlə şəxsi şərhlər")}</h3></div>
        <div class="card-b" id="thread"></div></section></div>
    </div>`);
  on(el, "click", "[data-copy]", (e, b) => copyText(b.dataset.copy));
  labLink($("#as-lab", el), a.id);
  if (open && !refused) workForm($("#work-form", el), a, latest);
  else mount($("#work-form", el), html`<p class="small muted" style="margin:0">${refused ? t("Son tarix keçib: bu tapşırıq gecikmiş göndərişi qəbul etmir")
    : t("İş qaytarılıb: dəyişmək üçün müəllim onu yenidən işləməyə qaytarmalıdır.")}</p>`);
  thread($("#thread", el), a);
});

// Task 53 (C-26): the published lab work a teaching document linked to this assignment, for a reader of the assignment
// (any other answer is a 404 and shows nothing: no link, a retracted or unpublished document, another course's)
export async function labLink(box, aid) {
  if (!box) return;
  let d;
  try { d = await api.get(`/api/teaching-docs/assignment/${aid}`); } catch { return; }
  mount(box, html`<div class="row wrap mt-sm"><a class="btn btn-sm" href="${d.url}" target="_blank" rel="noopener">${ic("book", 14)} ${t("Lab işini aç")}</a>
    <span class="tiny muted">${d.title}</span></div>`);
}

// ---------------------------------------------------------------- the work form: text and files, uploaded one at a time
export function sendFile(file, onProgress, url = "/api/classwork/files") {      // messaging's own raw route too (Task 52)
  const xhr = new XMLHttpRequest();
  const promise = new Promise((res, rej) => {
    xhr.open("POST", `${url}?name=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.setRequestHeader("X-Lang", LANG);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let d = null;
      try { d = JSON.parse(xhr.responseText); } catch { d = null; }
      if (xhr.status === 200 && d) res(d);
      else rej(new Error((d && d.error) || t("Xəta baş verdi ({status})", { status: xhr.status })));
    };
    xhr.onerror = () => rej(new Error(t("Serverlə əlaqə yoxdur. İnternet bağlantısını yoxlayın.")));
    xhr.onabort = () => rej(Object.assign(new Error(t("Ləğv edildi")), { aborted: true }));
    xhr.send(file);
  });
  return { xhr, promise };
}

function workForm(box, a, latest) {
  const L = a.limits;
  // kept: files of the last version handed in again; items: new files {file, state: wait|up|done|err|cancel, pct, id, error, xhr}
  let kept = latest && a.state !== "returned" ? latest.files.map((f) => ({ ...f })) : [];
  const items = [];
  let running = false;
  const total = () => kept.reduce((s, f) => s + f.size, 0) + items.filter((x) => x.state !== "cancel" && x.state !== "err").reduce((s, x) => s + x.file.size, 0);
  const count = () => kept.length + items.filter((x) => x.state !== "cancel" && x.state !== "err").length;
  const draw = () => mount($("#wf-files", box), html`${kept.map((f, i) => html`<li class="up-item kept"><div class="grow"><div class="row wrap"><span class="ellipsis small">${f.filename}</span>
      <span class="tiny muted">${fmtSize(f.size)} · ${t("əvvəlki versiyadan")}</span> ${unscanned(f.filename)}</div></div>
      <button type="button" class="btn btn-ghost btn-sm" data-unkeep="${i}" aria-label="${t("Çıxar: {name}", { name: f.filename })}">${ic("x", 14)}</button></li>`)}
    ${items.map((x, i) => x.state === "cancel" ? "" : html`<li class="up-item ${x.state}" data-item="${i}"><div class="grow"><div class="row wrap"><span class="ellipsis small">${x.file.name}</span>
      <span class="tiny muted">${fmtSize(x.file.size)}</span>${x.state === "done" ? unscanned(x.file.name) : ""}</div>
      ${x.state === "up" || x.state === "wait" ? progress(x.state === "up" ? x.pct * 100 : 0, "", t("Yüklənir: {name}", { name: x.file.name })) : ""}
      ${x.state === "err" ? html`<div class="tiny" style="color:var(--red)">${x.error}</div>` : ""}</div>
      ${x.state === "err" ? html`<button type="button" class="btn btn-sm" data-retry="${i}">${t("Yenidən cəhd et")}</button>` : ""}
      <button type="button" class="btn btn-ghost btn-sm" data-drop="${i}" aria-label="${x.state === "up" ? t("Ləğv et: {name}", { name: x.file.name }) : t("Çıxar: {name}", { name: x.file.name })}">${ic("x", 14)}</button></li>`)}`);
  const pump = async () => {
    if (running) return;
    const x = items.find((y) => y.state === "wait");
    if (!x) return;
    running = true;
    x.state = "up";
    x.pct = 0;
    $("#wf-live", box).textContent = t("Yüklənir: {name}", { name: x.file.name });
    const up = sendFile(x.file, (pct) => {             // the bar in place: a redraw would take the focus from its cancel button
      x.pct = pct;
      const bar = $(`[data-item="${items.indexOf(x)}"] .progress`, box);
      if (!bar) return;
      bar.setAttribute("aria-valuenow", String(Math.round(pct * 100)));
      bar.firstElementChild.style.width = `${pct * 100}%`;
    });
    x.xhr = up.xhr;
    draw();
    try { x.id = (await up.promise).id; x.state = "done"; } catch (e) { if (x.state !== "cancel") { x.state = "err"; x.error = e.message; } }
    // the outcome is said where the start was (a refused file is not only red text in the list)
    if (x.state !== "cancel") $("#wf-live", box).textContent = x.state === "done" ? t("Yükləndi: {name}", { name: x.file.name }) : `${x.file.name}: ${x.error}`;
    running = false;
    draw();
    pump();
  };
  mount(box, html`<form id="wf" class="stack">
    <div class="field"><label class="label" for="wf-text">${t("Cavab mətni")}</label>
      <textarea class="input" id="wf-text" rows="6" maxlength="${L.text}">${latest && a.state !== "returned" ? latest.text || "" : ""}</textarea></div>
    <div class="field"><label class="label" for="wf-pick">${t("Fayllar")}</label>
      <input class="input" id="wf-pick" type="file" multiple accept="${L.accept.join(",")}" aria-describedby="wf-hint">
      <div class="tiny muted" id="wf-hint">${t("Ən çox {n} fayl, hər biri {mb} MB, cəmi {total} MB. Fayllar yalnız növünə görə yoxlanılır, antivirusla yoxlanılmır.",
        { n: L.files, mb: L.file_mb, total: L.total_mb })}</div></div>
    <ul class="up-list" id="wf-files" aria-label="${t("Seçilmiş fayllar")}"></ul>
    <div class="sr-only" aria-live="polite" id="wf-live"></div>
    <div class="row wrap"><button class="btn btn-primary" id="wf-send">${ic("check", 16)} ${a.versions && a.versions.length ? t("Yeni versiyanı təhvil ver") : t("Təhvil ver")}</button>
      ${a.state === "missing" && a.late_rule === "mark" ? html`<span class="tiny muted">${t("Son tarix keçib: iş «gecikib» kimi qeyd olunacaq")}</span>` : ""}</div></form>`);
  draw();
  $("#wf-pick", box).addEventListener("change", (e) => {
    for (const file of e.target.files) {
      if (count() >= L.files) { toast(t("Ən çox {n} fayl əlavə etmək olar", { n: L.files }), "err"); break; }
      if (file.size > L.file_mb * 1048576) { toast(t("Fayl çox böyükdür ({size}). Maksimum {mb} MB.", { size: fmtSize(file.size), mb: L.file_mb }), "err"); continue; }
      if (total() + file.size > L.total_mb * 1048576) { toast(t("Faylların cəmi {n} MB-dan çox ola bilməz", { n: L.total_mb }), "err"); break; }
      items.push({ file, state: "wait", pct: 0 });
    }
    e.target.value = "";
    draw();
    pump();
  });
  on(box, "click", "[data-drop]", (e, b) => {
    const x = items[Number(b.dataset.drop)];
    if (x.state === "up" && x.xhr) x.xhr.abort();
    x.state = "cancel";
    draw();
  });
  on(box, "click", "[data-retry]", (e, b) => { const x = items[Number(b.dataset.retry)]; x.state = "wait"; x.error = ""; draw(); pump(); });
  on(box, "click", "[data-unkeep]", (e, b) => { kept = kept.filter((_, i) => i !== Number(b.dataset.unkeep)); draw(); });
  $("#wf", box).addEventListener("submit", async (e) => {
    e.preventDefault();
    if (items.some((x) => x.state === "wait" || x.state === "up")) return toast(t("Fayllar hələ yüklənir: bitdikdən sonra təhvil verin"), "err");
    const btn = $("#wf-send", box);
    btn.disabled = true;
    try {
      const r = await api.post(`/api/assignments/${a.id}/submit`, { text: $("#wf-text", box).value,
        file_ids: [...kept.map((f) => f.id), ...items.filter((x) => x.state === "done").map((x) => x.id)] });
      toast(t("Təhvil verildi. Qəbz: {r}", { r: r.receipt.slice(0, 16) + "…" }), "ok");
      location.hash = `#/student/work/${a.id}`;
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    } catch (err) { toast(err.message, "err"); btn.disabled = false; }
  });
}

// ---------------------------------------------------------------- the private comment thread
// The list and the form are drawn once; a new comment is added to the list, so its live region stays and reads only
// that comment, and the focus stays in the emptied field.
async function thread(box, a) {
  let th;
  try { th = await api.get(`/api/assignments/${a.id}/comments`); } catch (e) { return mount(box, html`<p class="small muted">${e.message}</p>`); }
  const me = S.user.id;
  const one = (c) => html`<div class="list-item comment ${c.author_id === me ? "mine" : ""}">
      <div class="grow"><div class="tiny muted">${c.author_id === me ? t("Siz") : c.author} · ${fmtDateTime(c.created_at)}</div><p class="small pre-wrap" style="margin:2px 0 0">${c.body}</p></div></div>`;
  mount(box, html`<div class="list thread" aria-live="polite" id="th-list">${th.comments.length ? th.comments.map(one)
      : html`<p class="small muted" id="th-none">${t("Sualınızı yalnız müəllim görəcək.")}</p>`}</div>
    <form id="th-form" class="stack-sm mt"><label class="sr-only" for="th-body">${t("Şərh")}</label>
      <textarea class="input" id="th-body" rows="3" maxlength="2000" placeholder="${t("Müəllimə şəxsi şərh yazın")}"></textarea>
      <button class="btn btn-sm">${ic("send", 14)} ${t("Göndər")}</button></form>`);
  $("#th-form", box).addEventListener("submit", async (e) => {
    e.preventDefault();
    const field = $("#th-body", box), body = field.value.trim();
    if (!body) return;
    try {
      const c = await api.post(`/api/assignments/${a.id}/comments`, { body });
      $("#th-none", box)?.remove();
      $("#th-list", box).insertAdjacentHTML("beforeend", one(c).__html);
      field.value = "";
      field.focus();
    } catch (err) { toast(err.message, "err"); }
  });
}

// ---------------------------------------------------------------- the home page's card and the schedule's deadlines
export async function weekDeadlinesCard(box) {
  let w;
  try { w = await api.get("/api/me/work?days=7"); } catch { return box.remove(); }
  const open = w.items.filter((x) => x.tab === "todo" || x.tab === "missing").slice(0, 5);
  mount(box, html`<div class="card"><div class="card-h"><h3>${ic("clock", 17)} ${t("Bu həftənin son tarixləri")}</h3><a class="small" href="#/student/work">${t("Hamısı")} ${ic("arrow", 13)}</a></div>
    <div class="card-b list">${open.length ? open.map(workRow) : empty("check", t("Bu həftə təhvil veriləsi iş yoxdur"), t("Bütün tapşırıqlarınız «İşlərim» səhifəsindədir."))}</div></div>`);
}

export async function scheduleDeadlines(el, days) {
  if (!days.length) return;
  const first = days[0].date;
  const last = isoDay(plusDays(new Date(days[days.length - 1].date + "T12:00"), 2));   // the weekend after the last weekday too
  let w;
  try { w = await api.get(`/api/me/work?from=${first}&to=${last}`); } catch { return; }
  const shown = new Set(days.map((d) => d.date));
  for (const d of days) {
    const slot = el.querySelector(`[data-deadlines="${d.date}"]`);
    const mine = w.items.filter((x) => x.due_at.slice(0, 10) === d.date);
    if (slot && mine.length) mount(slot, html`<div class="wdue-h tiny">${t("Son tarixlər")}</div>${mine.map((x) => html`<a class="wdue" href="#/student/work/${x.id}">
      <span class="tiny">${x.due_at.slice(11, 16)}</span> <b class="tiny">${x.title}</b><span class="tiny muted">${x.course}</span>${stateBadge(x.state)}</a>`)}`);
  }
  const later = w.items.filter((x) => !shown.has(x.due_at.slice(0, 10)));
  const rest = el.querySelector("[data-deadlines-rest]");
  if (rest && later.length) mount(rest, html`<div class="card mt"><div class="card-h"><h3>${ic("clock", 17)} ${t("Həftə sonu son tarixləri")}</h3></div><div class="card-b list">
    ${later.map((x) => html`<a class="list-item click" href="#/student/work/${x.id}"><div class="grow"><b class="small">${x.title}</b>
      <div class="tiny muted">${x.course} · ${fmtDate(x.due_at)} ${x.due_at.slice(11, 16)}</div></div>${stateBadge(x.state)}</a>`)}</div></div>`);
}
