// «Siniflərim» (Task 50, CW-22 to CW-24): the teacher's classes (a card per course and group, with what is left to check,
// missing, late and not returned), the review queue across them, a class's page (its feed, its assignments by week and its
// students' states), the assignment form (files, targets, editing by decision 16), an assignment's status page (who has not
// handed in, extensions, «Hamısını qaytar») and quick grading (J/K, Ctrl+Enter). The student's side of the feed is on the
// course page. User text is always text: never markup, never Markdown (SA-42).
import { api, html, mount, on, ic, toast, route, pageHead, loading, empty, failed, fmtDateTime, fmtSize, num, t, $, modal, confirmBox, go,
  progress } from "./core.js";
import { stateBadge, sendFile, fileLink } from "./work.js";

const KIND = () => ({ lecture: t("Mühazirə"), seminar: t("Məşğələ"), lab: t("Laboratoriya") });
const RULE = () => ({ mark: t("Gecikmiş göndəriş qəbul olunur və «gecikib» kimi qeyd edilir"), refuse: t("Son tarixdən sonra qəbul olunmur") });
const COUNTERS = () => [["ungraded", t("Yoxlanılmamış"), "b-blue"], ["missing", t("Çatışmır"), "b-red"], ["late", t("Gecikmiş"), "b-amber"],
  ["unreturned", t("Qaytarılmamış"), "b-violet"]];
const COLUMNS = () => [["submitted", t("Göndərilib")], ["missing", t("Çatışmır")], ["graded", t("Qiymətləndirilib")], ["returned", t("Qaytarılıb")],
  ["assigned", t("Gözləyir")], ["revision", t("Yenidən işləmədə")]];
const groupName = (g) => (g.subgroup ? t("{group}, yarımqrup {n}", { group: g.group || "—", n: g.subgroup }) : g.group || "—");
const classLink = (cid, g, sub) => `/teacher/class/${cid}/${g}${sub ? `?sub=${sub}` : ""}`;
const crumbs = (...more) => [[t("Əsas"), "/teacher"], [t("Siniflərim"), "/teacher/classes"], ...more];
const region = (label, inner) => html`<div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${label}">${inner}</div>`;

// ---------------------------------------------------------------- the cards
route("/teacher/classes", async (el) => {
  mount(el, loading());
  let d, rv;
  try { [d, rv] = await Promise.all([api.get("/api/classes"), api.get("/api/classes/review")]); } catch (e) { return mount(el, failed(e.message)); }
  mount(el, html`${pageHead(t("Siniflərim"), t("Fənn və qrup üzrə tapşırıqlar, yoxlanılacaq və çatışmayan işlər"), "", crumbs(),
      { info: t("Sayğaclar yalnız dərc olunmuş tapşırıqları və sizin tədris vahidlərinizin tələbələrini sayır.") })}
    <section class="card mb" aria-labelledby="rv-h"><div class="card-h"><h2 class="h3" id="rv-h">${ic("inbox", 17)} ${t("Yoxlama növbəsi")}
        ${rv.total ? html`<span class="badge b-blue">${rv.total}</span>` : ""}</h2>
      ${rv.total > 5 ? html`<a class="small" href="#/teacher/review">${t("Hamısı")} ${ic("arrow", 13)}</a>` : ""}</div>
      <div class="card-b list">${rv.items.length ? rv.items.slice(0, 5).map(reviewRow) : empty("check", t("Yoxlanılacaq iş yoxdur"), t("Tələbələr işi təhvil verdikdə burada, ən köhnəsi birinci görünəcək."))}</div></section>
    ${d.cards.length ? html`<div class="grid g-auto cls-cards">${d.cards.map(card)}</div>`
      : html`<div class="card">${empty("users", t("Sinif yoxdur"), t("Tədris vahidiniz olan fənlərin qrupları burada görünür. Vahidləri kafedra təyin edir."))}</div>`}`);
});

function card(c) {
  return html`<a class="card cls-card" href="#${classLink(c.course_id, c.group_id, c.subgroup)}">
    <div class="card-b"><b>${groupName(c)}</b>${c.kinds.length ? html`<div class="chips mt-sm">${c.kinds.map((k) => html`<span class="badge b-gray">${KIND()[k] || k}</span>`)}</div>` : ""}
      <div class="small mt-sm">${c.course}</div><div class="tiny muted">${c.code} · ${t("{n} tələbə", { n: c.students })} · ${t("{n} tapşırıq", { n: c.assignments })}</div>
      <div class="cls-counts mt">${COUNTERS().map(([k, l, cls]) => html`<span class="cls-count ${c[k] ? cls : ""}"><b>${c[k]}</b> <span>${l}</span></span>`)}</div>
      <div class="tiny muted mt-sm">${c.next_due ? t("Ən yaxın son tarix: {d}", { d: fmtDateTime(c.next_due) }) : t("Qarşıda son tarix yoxdur")}</div></div></a>`;
}

const reviewRow = (x) => html`<a class="list-item click" href="#/teacher/grade/${x.assignment_id}?student=${x.student_id}">
  <span class="stat-ic ic-blue" style="width:36px;height:36px">${ic("file", 17)}</span>
  <div class="grow"><b class="small">${x.student}</b> <span class="tiny muted">${x.group || ""}${x.subgroup ? ` · ${x.subgroup}` : ""}</span>
    <div class="tiny muted">${x.title} · ${x.course}</div></div>
  <div class="work-state tiny">${fmtDateTime(x.submitted_at)}${x.late ? html` <span class="badge b-amber">${t("gecikib")}</span>` : ""}
    ${x.version_no > 1 ? html`<div class="muted">${t("Versiya {n}", { n: x.version_no })}</div>` : ""}</div></a>`;

route("/teacher/review", async (el, p, q) => {
  const page = Math.max(1, Number(q && q.page) || 1);
  mount(el, loading());
  let rv;
  try { rv = await api.get(`/api/classes/review?page=${page}`); } catch (e) { return mount(el, failed(e.message)); }
  mount(el, html`${pageHead(t("Yoxlama növbəsi"), t("Bütün siniflərinizdə təhvil verilib qiymətləndirilməmiş işlər, ən köhnəsi birinci"), "",
      crumbs([t("Yoxlama növbəsi")]))}
    <div class="card"><div class="card-b list">${rv.items.length ? rv.items.map(reviewRow) : empty("check", t("Yoxlanılacaq iş yoxdur"))}</div></div>
    ${rv.pages > 1 ? html`<nav class="row mt" aria-label="${t("Səhifələr")}">${rv.page > 1 ? html`<a class="btn btn-sm" href="#/teacher/review?page=${rv.page - 1}">${ic("back", 14)} ${t("Əvvəlki")}</a>` : ""}
      <span class="small muted">${t("Səhifə {p} / {n}", { p: rv.page, n: rv.pages })}</span>
      ${rv.page < rv.pages ? html`<a class="btn btn-sm" href="#/teacher/review?page=${rv.page + 1}">${t("Növbəti")} ${ic("arrow", 14)}</a>` : ""}</nav>` : ""}`);
});

// ---------------------------------------------------------------- a class
route("/teacher/class/:course/:group", async (el, p, q) => {
  const sub = /^\d$/.test((q && q.sub) || "") ? Number(q.sub) : null;
  const tab = ["stream", "work", "students"].includes(q && q.tab) ? q.tab : "work";
  mount(el, loading());
  let k;
  try { k = await api.get(`/api/classes/${p.course}/${p.group}${sub ? `?subgroup=${sub}` : ""}`); } catch (e) { return mount(el, failed(e.message)); }
  const here = { group_id: k.group_id, subgroup: k.subgroup, group: k.group };
  const base = classLink(k.course.id, k.group_id, k.subgroup);
  const tabLink = (x) => `#${base}${base.includes("?") ? "&" : "?"}tab=${x}`;
  mount(el, html`${pageHead(groupName(here), html`${k.course.name} · ${k.course.code} · ${t("{n} tələbə", { n: k.students.length })}`,
      html`<button class="btn btn-primary" id="cl-new">${ic("plus", 15)} ${t("Yeni tapşırıq")}</button>`, crumbs([`${k.course.code} · ${groupName(here)}`]))}
    <nav class="tabs" aria-label="${t("Sinif bölmələri")}">${[["stream", t("Lent"), "megaphone"], ["work", t("Tapşırıqlar"), "list"], ["students", t("Tələbələr"), "users"]]
      .map(([x, l, i]) => html`<a class="tab ${x === tab ? "active" : ""}" href="${tabLink(x)}" ${x === tab ? 'aria-current="page"' : ""}>${ic(i, 15)} ${l}</a>`)}</nav>
    <div id="cl-body"></div>`);
  const body = $("#cl-body", el);
  const reload = () => window.dispatchEvent(new HashChangeEvent("hashchange"));
  $("#cl-new", el).addEventListener("click", () => assignmentForm({ course: k.course, groups: k.groups, components: k.components,
    targets: [here], onSaved: (a) => go(`/teacher/assignment/${a.id}`) }));
  if (tab === "stream") return stream(body, k.course, k.groups, here);
  if (tab === "students") return mount(body, studentsMatrix(k));
  const weeks = new Map();
  for (const a of k.assignments) { const w = a.week || 0; if (!weeks.has(w)) weeks.set(w, []); weeks.get(w).push(a); }
  mount(body, html`${k.assignments.length ? [...weeks.entries()].sort((x, y) => (x[0] || 99) - (y[0] || 99)).map(([w, list]) => html`
      <section class="card mb" aria-labelledby="wk-${w}"><div class="card-h"><h2 class="h3" id="wk-${w}">${w ? t("Həftə {n}", { n: w }) : t("Həftəyə bağlanmamış")}</h2></div>
        <div class="card-b list">${list.map((a) => html`<a class="list-item click" href="#/teacher/assignment/${a.id}?group=${k.group_id}${k.subgroup ? `&sub=${k.subgroup}` : ""}">
          <span class="stat-ic ic-blue" style="width:36px;height:36px">${ic("file", 17)}</span>
          <div class="grow"><b class="small">${a.title}</b>${a.published_at ? "" : html` <span class="badge b-gray">${t("qaralama")}</span>`}
            <div class="tiny muted">${t("Son tarix")}: ${fmtDateTime(a.due_at)} · ${a.component} · ${t("maks. {n}", { n: num(a.max_score, 2) })}</div></div>
          <div class="cls-counts">${COLUMNS().slice(0, 4).map(([x, l]) => html`<span class="cls-count ${a.counts[x] ? "on" : ""}" title="${l}"><b>${a.counts[x]}</b> <span>${l}</span></span>`)}</div></a>`)}</div></section>`)
    : html`<div class="card">${empty("file", t("Bu sinifdə tapşırıq yoxdur"), t("«Yeni tapşırıq» ilə ilk tapşırığı verin."))}</div>`}
    ${k.archived.length ? html`<details class="card mt"><summary class="card-h"><h2 class="h3">${ic("inbox", 17)} ${t("Arxiv ({n})", { n: k.archived.length })}</h2></summary>
      <div class="card-b list">${k.archived.map((a) => html`<div class="list-item"><div class="grow"><a class="small" href="#/teacher/assignment/${a.id}">${a.title}</a>
        <div class="tiny muted">${fmtDateTime(a.due_at)}</div></div><button class="btn btn-sm" data-restore="${a.id}">${ic("refresh", 14)} ${t("Bərpa et")}</button></div>`)}</div></details>` : ""}`);
  on(body, "click", "[data-restore]", async (e, b) => {
    try { await api.post(`/api/assignments/${b.dataset.restore}/restore`); toast(t("Tapşırıq bərpa olundu"), "ok"); reload(); } catch (err) { toast(err.message, "err"); }
  });
});

function studentsMatrix(k) {
  const shown = k.assignments.filter((a) => a.published_at);
  if (!k.students.length) return html`<div class="card">${empty("users", t("Tələbə yoxdur"))}</div>`;
  return html`<div class="card">${region(t("Tələbələrin tapşırıqlar üzrə vəziyyəti"), html`<table class="table cls-table cls-matrix"><thead><tr><th scope="col">${t("Tələbə")}</th>
    ${shown.map((a) => html`<th scope="col"><a href="#/teacher/assignment/${a.id}" title="${a.title}">${a.title}</a></th>`)}</tr></thead><tbody>
    ${k.students.map((s) => html`<tr><th scope="row"><span class="small">${s.full_name}</span><div class="tiny muted">${s.student_no || ""}</div></th>
      ${shown.map((a) => { const x = a.cells[s.id]; return html`<td>${x ? html`${stateBadge(x.state, x.late)}${x.score != null ? html` <b class="small">${num(x.score, 2)}</b>` : ""}`
        : html`<span class="tiny muted">—</span>`}</td>`; })}</tr>`)}</tbody></table>`)}</div>`;
}

// ---------------------------------------------------------------- the class feed (CW-24): the teacher's side
async function stream(box, course, groups, here) {
  let f;
  try { f = await api.get(`/api/courses/${course.id}/posts`); } catch (e) { return mount(box, failed(e.message)); }
  const mine = f.items.filter((x) => !x.targets.length || x.targets.some((tg) => tg.group_id === here.group_id && (!here.subgroup || tg.subgroup == null || tg.subgroup === here.subgroup)));
  const files = [];
  mount(box, html`<section class="card mb" aria-labelledby="ps-h"><div class="card-h"><h2 class="h3" id="ps-h">${ic("megaphone", 17)} ${t("Yeni elan")}</h2></div><div class="card-b">
      <form id="ps-form" class="stack"><label class="sr-only" for="ps-body">${t("Elanın mətni")}</label>
        <textarea class="input" id="ps-body" rows="3" maxlength="10000" placeholder="${t("Sinfə elan yazın")}"></textarea>
        ${targetsField("ps", groups, [here], t("Heç biri seçilməsə, elan bütün qruplarınıza gedir."))}
        ${filesField("ps")}
        <div><button class="btn btn-primary" id="ps-send">${ic("send", 15)} ${t("Dərc et")}</button>
          <span class="tiny muted">${t("Tələbələr bildiriş alır; bildirişdə mətnin yalnız əvvəli görünür.")}</span></div></form></div></section>
    <div class="stack" id="ps-list">${mine.length ? mine.map((x) => postCard(x, groups)) : html`<div class="card">${empty("megaphone", t("Hələ elan yoxdur"))}</div>`}</div>`);
  uploader($("#ps-files", box), files, "ps");
  $("#ps-form", box).addEventListener("submit", async (e) => {
    e.preventDefault();
    if (files.some((x) => x.state === "wait" || x.state === "up")) return toast(t("Fayllar hələ yüklənir: bitdikdən sonra göndərin"), "err");
    const btn = $("#ps-send", box);
    btn.disabled = true;
    try {
      await api.post(`/api/courses/${course.id}/posts`, { body: $("#ps-body", box).value, targets: pickedTargets(box, "ps", groups),
        file_ids: files.filter((x) => x.state === "done").map((x) => x.id) });
      toast(t("Elan dərc olundu"), "ok");
      stream(box, course, groups, here);
    } catch (err) { toast(err.message, "err"); btn.disabled = false; }
  });
  on(box, "click", "[data-post-del]", async (e, b) => {
    if (!(await confirmBox(t("Elanı silmək"), t("Elan lentdən silinəcək."), t("Sil"), true))) return;
    try { await api.del(`/api/posts/${b.dataset.postDel}`); toast(t("Elan silindi"), "ok"); stream(box, course, groups, here); } catch (err) { toast(err.message, "err"); }
  });
  on(box, "click", "[data-post-edit]", (e, b) => {
    const x = mine.find((y) => y.id === Number(b.dataset.postEdit));
    modal({ title: t("Elanı dəyiş"), size: "lg", body: html`<label class="label" for="pe-body">${t("Elanın mətni")}</label>
        <textarea class="input" id="pe-body" rows="6" maxlength="10000">${x.body}</textarea>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
        try { await api.put(`/api/posts/${x.id}`, { body: $("#pe-body", w).value }); toast(t("Saxlanıldı"), "ok"); stream(box, course, groups, here); }
        catch (err) { toast(err.message, "err"); return false; }
      } }] });
  });
}

// a post; ``groups`` (the teacher's view) names its targets and offers editing
export const postCard = (x, groups) => html`<article class="card post"><div class="card-b">
  <div class="row between wrap"><div class="small"><b>${x.author}</b> <span class="tiny muted">${fmtDateTime(x.created_at)}${x.edited_at ? ` · ${t("dəyişdirilib")}` : ""}</span></div>
    ${groups && x.can_edit ? html`<div class="row"><button class="btn btn-ghost btn-sm" data-post-edit="${x.id}" aria-label="${t("Elanı dəyiş")}">${ic("edit", 14)}</button>
      <button class="btn btn-ghost btn-sm" data-post-del="${x.id}" aria-label="${t("Elanı sil")}">${ic("trash", 14)}</button></div>` : ""}</div>
  <p class="small pre-wrap mt-sm">${x.body}</p>
  ${x.files.length ? html`<div class="stack-sm mt-sm">${x.files.map((fl) => html`<div>${fileLink(fl)}</div>`)}</div>` : ""}
  ${groups && x.targets ? html`<div class="tiny muted mt-sm">${t("Kimə")}: ${x.targets.length ? x.targets.map((g) => groupName({ ...g, group: (groups.find((y) => y.group_id === g.group_id) || {}).group })).join(", ")
    : t("Bütün fənn")}</div>` : ""}</div></article>`;

// the student's side, on the course page
export async function studentStream(box, course) {
  let f;
  try { f = await api.get(`/api/courses/${course.id}/posts`); } catch { return box.remove(); }
  mount(box, html`<section class="card" aria-labelledby="st-h"><div class="card-h"><h3 id="st-h">${ic("megaphone", 17)} ${t("Sinif elanları")}</h3></div>
    <div class="card-b stack">${f.items.length ? f.items.map((x) => postCard(x, null)) : empty("megaphone", t("Hələ elan yoxdur"), t("Müəllim elan yazdıqda burada görünəcək."))}</div></section>`);
}

// ---------------------------------------------------------------- shared form parts: targets and the teacher's files
function targetsField(id, groups, chosen, hint = t("Heç biri seçilməsə, tapşırıq bütün qruplarınıza verilir.")) {
  if (!groups || groups.length < 2) return "";
  const on_ = (g) => chosen.some((c) => c.group_id === g.group_id && (c.subgroup ?? null) === (g.subgroup ?? null));
  return html`<fieldset class="field cls-targets"><legend class="label">${t("Kimə")}</legend><div class="chips">
    ${groups.map((g, i) => html`<label class="check"><input type="checkbox" name="${id}-tg" value="${i}" ${on_(g) ? "checked" : ""}> ${groupName(g)}</label>`)}</div>
    <div class="tiny muted">${hint}</div></fieldset>`;
}

// the targets ticked, or undefined when the field is not shown or nothing is ticked (the teacher's own groups by default)
function pickedTargets(root, id, groups) {
  const picked = [...root.querySelectorAll(`input[name="${id}-tg"]:checked`)].map((b) => groups[Number(b.value)]).filter(Boolean);
  return picked.length ? picked.map((g) => ({ group_id: g.group_id, ...(g.subgroup ? { subgroup: g.subgroup } : {}) })) : undefined;
}
const sameTargets = (x, y) => JSON.stringify((x || []).map((g) => [g.group_id, g.subgroup || null]).sort())
  === JSON.stringify((y || []).map((g) => [g.group_id, g.subgroup || null]).sort());

const filesField = (id) => html`<div class="field"><label class="label" for="${id}-pick">${t("Fayllar")}</label>
  <input class="input" id="${id}-pick" type="file" multiple aria-describedby="${id}-hint">
  <div class="tiny muted" id="${id}-hint">${t("Hər fayl ən çox 10 MB. Tələbələr faylı yalnız endirə bilər.")}</div>
  <ul class="up-list" id="${id}-files" aria-label="${t("Seçilmiş fayllar")}"></ul><div class="sr-only" aria-live="polite" id="${id}-live"></div></div>`;

// one file at a time, with its progress, cancel and retry; ``items`` collects {file, state, id}
function uploader(list, items, id) {
  const root = list.closest("form") || list.parentElement;
  let running = false;
  const draw = () => mount(list, html`${items.map((x, i) => x.state === "cancel" ? "" : html`<li class="up-item ${x.state}" data-item="${i}"><div class="grow">
      <div class="row wrap"><span class="ellipsis small">${x.file.name}</span><span class="tiny muted">${fmtSize(x.file.size)}</span></div>
      ${x.state === "up" || x.state === "wait" ? progress(x.state === "up" ? x.pct * 100 : 0, "", t("Yüklənir: {name}", { name: x.file.name })) : ""}
      ${x.state === "err" ? html`<div class="tiny" style="color:var(--red)">${x.error}</div>` : ""}</div>
      ${x.state === "err" ? html`<button type="button" class="btn btn-sm" data-retry="${i}">${t("Yenidən cəhd et")}</button>` : ""}
      <button type="button" class="btn btn-ghost btn-sm" data-drop="${i}" aria-label="${t("Çıxar: {name}", { name: x.file.name })}">${ic("x", 14)}</button></li>`)}`);
  const pump = async () => {
    if (running) return;
    const x = items.find((y) => y.state === "wait");
    if (!x) return;
    running = true;
    x.state = "up"; x.pct = 0;
    $(`#${id}-live`, root).textContent = t("Yüklənir: {name}", { name: x.file.name });
    const up = sendFile(x.file, (pct) => {
      x.pct = pct;
      const bar = $(`[data-item="${items.indexOf(x)}"] .progress`, list);
      if (bar) { bar.setAttribute("aria-valuenow", String(Math.round(pct * 100))); bar.firstElementChild.style.width = `${pct * 100}%`; }
    });
    x.xhr = up.xhr;
    draw();
    try { x.id = (await up.promise).id; x.state = "done"; } catch (e) { if (x.state !== "cancel") { x.state = "err"; x.error = e.message; } }
    running = false;
    draw();
    pump();
  };
  $(`#${id}-pick`, root).addEventListener("change", (e) => {
    for (const file of e.target.files) {
      if (file.size > 10 * 1048576) { toast(t("Fayl çox böyükdür ({size}). Maksimum {mb} MB.", { size: fmtSize(file.size), mb: 10 }), "err"); continue; }
      items.push({ file, state: "wait", pct: 0 });
    }
    e.target.value = "";
    draw();
    pump();
  });
  on(list, "click", "[data-drop]", (e, b) => { const x = items[Number(b.dataset.drop)]; if (x.state === "up" && x.xhr) x.xhr.abort(); x.state = "cancel"; draw(); });
  on(list, "click", "[data-retry]", (e, b) => { const x = items[Number(b.dataset.retry)]; x.state = "wait"; x.error = ""; draw(); pump(); });
}

// ---------------------------------------------------------------- the assignment form: new or edited (decision 16)
export function assignmentForm({ course, groups, components, targets = [], a = null, onSaved }) {
  const files = [];
  const graded = a && a.ever_graded, handed = a && a.handed_in;
  const chosen = a ? a.targets : targets;
  modal({ title: a ? t("Tapşırığı dəyiş") : t("Yeni tapşırıq"), size: "lg", body: html`<form class="stack" id="af" novalidate>
      <div class="field"><label class="label" for="af-title">${t("Ad")}</label><input class="input" id="af-title" maxlength="200" value="${a ? a.title : ""}"></div>
      <div class="field"><label class="label" for="af-body">${t("Tapşırığın mətni")}</label><textarea class="input" id="af-body" rows="5" maxlength="20000">${a ? a.body : ""}</textarea></div>
      <div class="form-grid">
        <div class="field"><label class="label" for="af-due">${t("Son tarix")}</label><input class="input" id="af-due" type="datetime-local" value="${a ? a.due_at : ""}" aria-describedby="af-due-h">
          ${handed ? html`<div class="tiny muted" id="af-due-h">${t("Təhvil verən var: son tarixi yalnız uzatmaq olar.")}</div>` : html`<span id="af-due-h" hidden></span>`}</div>
        <div class="field"><label class="label" for="af-comp">${t("Komponent")}</label><select class="select" id="af-comp" ${graded ? "disabled" : ""}>
          ${components.map((x) => html`<option value="${x.key}" ${a && a.component === x.key ? "selected" : ""}>${x.key} (${t("maks. {n}", { n: num(x.max, 2) })})</option>`)}</select></div>
        <div class="field"><label class="label" for="af-max">${t("Maksimum bal")}</label><input class="input" id="af-max" type="number" min="0.5" step="0.5" value="${a ? a.max_score : 5}" ${graded ? "disabled" : ""}></div>
        <div class="field"><label class="label" for="af-rule">${t("Gecikmə")}</label><select class="select" id="af-rule">
          ${Object.entries(RULE()).map(([x, l]) => html`<option value="${x}" ${a && a.late_rule === x ? "selected" : ""} ${handed && a.late_rule === "mark" && x === "refuse" ? "disabled" : ""}>${l}</option>`)}</select></div></div>
      ${graded ? html`<p class="tiny muted" style="margin:0">${t("Qiymət verilib: maksimum bal və komponent artıq dəyişmir.")}</p>` : ""}
      ${targetsField("af", groups, chosen)}
      ${a && a.files.length ? html`<div class="field"><span class="label">${t("Əlavə olunmuş fayllar")}</span><ul class="up-list">${a.files.map((fl) => html`<li class="up-item">
        <div class="grow">${fileLink(fl)}</div><button type="button" class="btn btn-ghost btn-sm" data-unattach="${fl.id}" aria-label="${t("Çıxar: {name}", { name: fl.filename })}">${ic("x", 14)}</button></li>`)}</ul></div>` : ""}
      ${filesField("af")}</form>`,
    onMount: (w) => {
      uploader($("#af-files", w), files, "af");
      on(w, "click", "[data-unattach]", async (e, b) => {
        try { await api.del(`/api/assignments/${a.id}/files/${b.dataset.unattach}`); b.closest("li").remove(); toast(t("Fayl çıxarıldı"), "ok"); }
        catch (err) { toast(err.message, "err"); }
      });
    },
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: a ? t("Saxla") : t("Tapşırığı ver"), cls: "btn-primary", onClick: async (w) => {
      if (files.some((x) => x.state === "wait" || x.state === "up")) { toast(t("Fayllar hələ yüklənir: bitdikdən sonra göndərin"), "err"); return false; }
      const ids = files.filter((x) => x.state === "done").map((x) => x.id);
      const body = { title: $("#af-title", w).value, body: $("#af-body", w).value, due_at: $("#af-due", w).value, late_rule: $("#af-rule", w).value };
      if (!graded) Object.assign(body, { component: $("#af-comp", w).value, max_score: Number($("#af-max", w).value) });
      const tg = pickedTargets(w, "af", groups || []);
      if (!a) body.targets = tg;
      else if (groups && groups.length > 1) {                   // only a changed choice is sent; none ticked is all of the teacher's groups
        const now = tg || groups.map((g) => ({ group_id: g.group_id, ...(g.subgroup ? { subgroup: g.subgroup } : {}) }));
        if (!sameTargets(now, a.targets.length ? a.targets : groups)) body.targets = now;
      }
      try {
        let saved;
        if (a) {
          saved = await api.put(`/api/assignments/${a.id}`, body);
          if (ids.length) saved = await api.post(`/api/assignments/${a.id}/files`, { file_ids: ids });
        } else saved = await api.post(`/api/courses/${course.id}/assignments`, { ...body, file_ids: ids });
        toast(t("Saxlanıldı"), "ok");
        onSaved && onSaved(saved);
      } catch (err) { toast(err.message, "err"); return false; }
    } }] });
}

// ---------------------------------------------------------------- an assignment's status page
route("/teacher/assignment/:id", async (el, p, q) => {
  const group = /^\d+$/.test((q && q.group) || "") ? q.group : "";
  const sub = /^\d$/.test((q && q.sub) || "") ? q.sub : "";
  mount(el, loading());
  let s;
  try { s = await api.get(`/api/assignments/${p.id}/status${group ? `?group=${group}${sub ? `&subgroup=${sub}` : ""}` : ""}`); } catch (e) { return mount(el, failed(e.message)); }
  const course = { id: s.course_id, name: s.course, code: s.course_code };
  const back = group ? classLink(s.course_id, group, sub) : `/teacher/course/${s.course_id}?tab=assignments`;
  const missing = s.rows.filter((r) => ["missing", "assigned", "revision"].includes(r.state));
  const remindable = s.published_at ? missing.filter((r) => !r.left) : [];
  const unreturned = s.rows.filter((r) => r.state === "graded").length;
  const reload = () => window.dispatchEvent(new HashChangeEvent("hashchange"));
  mount(el, html`${pageHead(s.title, html`${s.course} · ${t("Son tarix")}: ${fmtDateTime(s.due_at)}${s.archived ? html` <span class="badge b-gray">${t("arxivdə")}</span>` : ""}`,
      html`<a class="btn btn-primary" href="#/teacher/grade/${s.id}${group ? `?group=${group}${sub ? `&sub=${sub}` : ""}` : ""}">${ic("check", 15)} ${t("Qiymətləndir")}</a>
        ${unreturned && !s.archived ? html`<button class="btn" id="as-return">${ic("send", 15)} ${t("Hamısını qaytar ({n})", { n: unreturned })}</button>` : ""}
        ${s.can_edit && !s.archived ? html`<button class="btn" id="as-edit">${ic("edit", 15)} ${t("Dəyiş")}</button>
          <button class="btn btn-ghost" id="as-del">${ic("trash", 15)} ${t("Sil")}</button>` : ""}
        ${s.archived && s.can_edit ? html`<button class="btn" id="as-restore">${ic("refresh", 15)} ${t("Bərpa et")}</button>` : ""}`,
      crumbs([t("Sinif"), back], [s.title]))}
    <div class="cls-columns mb">${COLUMNS().map(([x, l]) => html`<div class="card cls-col"><div class="card-b"><b>${s.counts[x]}</b><span class="small muted">${l}</span></div></div>`)}</div>
    <div class="grid g-12">
      <div class="stack">
        <section class="card" aria-labelledby="as-rows-h"><div class="card-h"><h2 class="h3" id="as-rows-h">${ic("users", 17)} ${t("Tələbələr")}</h2></div>
          ${s.rows.length ? region(t("Tələbələrin vəziyyəti"), html`<table class="table cls-table"><thead><tr><th scope="col">${t("Tələbə")}</th><th scope="col">${t("Vəziyyət")}</th>
            <th scope="col">${t("Təhvil")}</th><th scope="col">${t("Bal")}</th><th scope="col"><span class="sr-only">${t("Əməllər")}</span></th></tr></thead><tbody>
            ${s.rows.map((r) => html`<tr><th scope="row"><span class="small">${r.full_name}</span><div class="tiny muted">${groupName(r)}${r.left ? html` · <span class="badge b-gray">${t("fəndən çıxıb")}</span>` : ""}</div></th>
              <td>${stateBadge(r.state, r.late)}${r.extended ? html`<div class="tiny muted">${t("uzadılıb: {d}", { d: fmtDateTime(r.extended) })}</div>` : ""}</td>
              <td class="small nowrap">${r.submitted_at ? fmtDateTime(r.submitted_at) : "—"}${r.version_no > 1 ? html`<div class="tiny muted">${t("Versiya {n}", { n: r.version_no })}</div>` : ""}</td>
              <td class="small">${r.score != null ? html`<b>${num(r.score, 2)}</b> / ${num(s.max_score, 2)}` : "—"}</td>
              <td class="nowrap"><a class="btn btn-sm" href="#/teacher/grade/${s.id}?student=${r.student_id}">${t("Aç")}</a>
                ${!s.archived && !r.left ? html`<button class="btn btn-ghost btn-sm" data-extend="${r.student_id}" aria-label="${t("Uzat: {name}", { name: r.full_name })}">${ic("clock", 14)}</button>` : ""}</td></tr>`)}
            </tbody></table>`) : html`<div class="card-b">${empty("users", t("Bu tapşırığın tələbəsi yoxdur"))}</div>`}</section>
      </div>
      <div class="stack">
        <section class="card" aria-labelledby="as-miss-h"><div class="card-h"><h2 class="h3" id="as-miss-h">${ic("alert", 17)} ${t("Kim göndərməyib")}
          <span class="badge ${missing.length ? "b-red" : "b-green"}">${missing.length}</span></h2></div>
          <div class="card-b list">${missing.length ? missing.map((r) => html`<div class="list-item"><div class="grow"><b class="small">${r.full_name}</b>
            <div class="tiny muted">${groupName(r)} · ${t("Son tarix")}: ${fmtDateTime(r.due_at)}</div>
            ${r.reminded_at ? html`<div class="tiny muted">${t("Xatırladılıb: {d}", { d: fmtDateTime(r.reminded_at) })}</div>` : ""}</div>${stateBadge(r.state)}</div>`)
            : empty("check", t("Hamı təhvil verib"))}</div>
          ${!s.archived && (s.groups.length || remindable.length) ? html`<div class="card-b row wrap">
            ${remindable.length ? html`<button class="btn btn-sm" id="as-remind">${ic("bell", 14)} ${t("Xatırlat")}</button>` : ""}
            ${s.groups.length ? html`<button class="btn btn-sm" id="as-ext-group">${ic("clock", 14)} ${t("Qrupa uzat")}</button>` : ""}</div>` : ""}</section>
        <section class="card" aria-labelledby="as-info-h"><div class="card-h"><h2 class="h3" id="as-info-h">${ic("file", 17)} ${t("Tapşırıq")}</h2></div><div class="card-b">
          <p class="small pre-wrap">${s.body}</p>
          <div class="tiny muted mt">${s.component} · ${t("maks. {n}", { n: num(s.max_score, 2) })} · ${RULE()[s.late_rule]}</div>
          <div class="tiny muted mt-sm">${t("Kimə")}: ${s.targets.length ? s.targets.map((g) => groupName({ ...g, group: (s.groups.find((x) => x.group_id === g.group_id) || {}).group })).join(", ") : t("Bütün fənn")}</div>
          ${s.group_extensions.length ? html`<div class="tiny muted mt-sm">${s.group_extensions.map((x) => t("Qrup uzatması: {g} — {d}", { g: (s.groups.find((y) => y.group_id === x.group_id) || {}).group || x.group_id, d: fmtDateTime(x.due_at) })).join("; ")}</div>` : ""}
          ${s.files.length ? html`<div class="stack-sm mt">${s.files.map((fl) => html`<div>${fileLink(fl)}</div>`)}</div>` : ""}</div></section>
      </div></div>`);
  const extend = (who, label) => modal({ title: t("Son tarixi uzat"), size: "sm", body: html`<p class="small" style="margin-top:0">${label}</p>
      <label class="label" for="ex-due">${t("Yeni son tarix")}</label><input class="input" id="ex-due" type="datetime-local" value="${s.due_at}">`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Uzat"), cls: "btn-primary", onClick: async (w) => {
      try { await api.post(`/api/assignments/${s.id}/extend`, { ...who, due_at: $("#ex-due", w).value }); toast(t("Son tarix uzadıldı"), "ok"); reload(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] });
  on(el, "click", "[data-extend]", (e, b) => {
    const r = s.rows.find((x) => x.student_id === Number(b.dataset.extend));
    extend({ student_id: r.student_id }, t("Tələbə: {name}", { name: r.full_name }));
  });
  // «Xatırlat» (CW-32): the fixed reminder to the ticked students; one reminded in the last 12 hours starts unticked
  $("#as-remind", el)?.addEventListener("click", () => modal({ title: t("Xatırlat"), size: "sm", body: html`
      <p class="small" style="margin-top:0">${t("Seçilən tələbələr son tarix haqqında bildiriş alacaq. Eyni tələbəyə 12 saatda bir dəfə gedir.")}</p>
      <fieldset class="field"><legend class="label">${t("Tələbələr")}</legend><div class="stack sm">
        ${remindable.map((r) => html`<label class="check"><input type="checkbox" name="rm-who" value="${r.student_id}" ${r.reminded_recently ? "" : "checked"}> ${r.full_name}
          ${r.reminded_recently ? html`<span class="tiny muted">${t("12 saat içində xatırladılıb")}</span>` : ""}</label>`)}</div></fieldset>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Göndər"), cls: "btn-primary", onClick: async (w) => {
      const ids = [...w.querySelectorAll('input[name="rm-who"]:checked')].map((b) => Number(b.value));
      if (!ids.length) { toast(t("Tələbə seçin"), "err"); return false; }
      try {
        const r = await api.post(`/api/assignments/${s.id}/remind`, { student_ids: ids });
        const skipped = r.skipped.handed_in + r.skipped.closed + r.skipped.recent;
        toast(skipped ? t("{n} tələbəyə xatırlatma göndərildi, {m} tələbə atlandı", { n: r.sent, m: skipped })
          : t("{n} tələbəyə xatırlatma göndərildi", { n: r.sent }), "ok");
        reload();
      } catch (err) { toast(err.message, "err"); return false; }
    } }] }));
  $("#as-ext-group", el)?.addEventListener("click", () => {
    const whole = s.groups.filter((g) => !g.subgroup);
    if (!whole.length) return toast(t("Qrupun hamısı sizin vahidinizdə deyil: tələbələrə ayrı-ayrı uzadın"), "err");
    modal({ title: t("Qrupa uzat"), size: "sm", body: html`<label class="label" for="eg-g">${t("Qrup")}</label><select class="select" id="eg-g">
        ${whole.map((g) => html`<option value="${g.group_id}">${g.group}</option>`)}</select>
        <label class="label mt" for="eg-due">${t("Yeni son tarix")}</label><input class="input" id="eg-due" type="datetime-local" value="${s.due_at}">`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Uzat"), cls: "btn-primary", onClick: async (w) => {
        try { await api.post(`/api/assignments/${s.id}/extend`, { group_id: Number($("#eg-g", w).value), due_at: $("#eg-due", w).value }); toast(t("Son tarix uzadıldı"), "ok"); reload(); }
        catch (err) { toast(err.message, "err"); return false; }
      } }] });
  });
  $("#as-return", el)?.addEventListener("click", async () => {
    if (!(await confirmBox(t("Hamısını qaytar"), t("{n} tələbə balını və rəyini görəcək və bildiriş alacaq.", { n: unreturned }), t("Qaytar")))) return;
    try { const r = await api.post(`/api/assignments/${s.id}/return`, group ? { student_ids: s.rows.map((x) => x.student_id) } : {}); toast(t("{n} iş qaytarıldı", { n: r.returned }), "ok"); reload(); }
    catch (err) { toast(err.message, "err"); }
  });
  $("#as-edit", el)?.addEventListener("click", () => assignmentForm({ course, groups: s.groups, components: s.components, a: s, onSaved: reload }));
  $("#as-del", el)?.addEventListener("click", async () => {
    const work = s.handed_in || s.ever_graded;
    if (!(await confirmBox(t("Tapşırığı silmək"), work ? t("Təhvil verilmiş iş var: tapşırıq arxivlənəcək, işlər və ballar qalacaq, tələbələr onu artıq görməyəcək.")
      : t("Tapşırıq silinəcək."), work ? t("Arxivlə") : t("Sil"), true))) return;
    try { const r = await api.del(`/api/assignments/${s.id}`); toast(r.archived ? t("Tapşırıq arxivləndi") : t("Tapşırıq silindi"), "ok"); go(back); }
    catch (err) { toast(err.message, "err"); }
  });
  $("#as-restore", el)?.addEventListener("click", async () => {
    try { await api.post(`/api/assignments/${s.id}/restore`); toast(t("Tapşırıq bərpa olundu"), "ok"); reload(); } catch (err) { toast(err.message, "err"); }
  });
});

// ---------------------------------------------------------------- quick grading: J/K the next and the previous student, Ctrl+Enter save and next
route("/teacher/grade/:id", async (el, p, q) => {
  const group = /^\d+$/.test((q && q.group) || "") ? q.group : "";
  const sub = /^\d$/.test((q && q.sub) || "") ? q.sub : "";
  mount(el, loading());
  let s;
  try { s = await api.get(`/api/assignments/${p.id}/status${group ? `?group=${group}${sub ? `&subgroup=${sub}` : ""}` : ""}`); } catch (e) { return mount(el, failed(e.message)); }
  const rows = s.rows;
  let at = Math.max(0, rows.findIndex((r) => String(r.student_id) === String((q && q.student) || "")));
  if (!(q && q.student)) { const first = rows.findIndex((r) => r.state === "submitted"); if (first >= 0) at = first; }
  mount(el, html`<div id="grading">${pageHead(t("Qiymətləndirmə"), html`${s.title} · ${s.course}`,
      html`<span class="tiny muted cls-keys"><span class="kbd">J</span> / <span class="kbd">K</span> ${t("növbəti / əvvəlki")} · <span class="kbd">Ctrl</span>+<span class="kbd">Enter</span> ${t("saxla və növbəti")}</span>`,
      crumbs([s.title, `/teacher/assignment/${s.id}${group ? `?group=${group}` : ""}`], [t("Qiymətləndirmə")]))}
    ${rows.length ? html`<div class="cls-grade"><nav class="card cls-roster" aria-label="${t("Tələbələr")}"><ol class="list" id="gr-list"></ol></nav>
      <section class="card cls-work" aria-labelledby="gr-name" id="gr-work"></section></div>` : html`<div class="card">${empty("users", t("Bu tapşırığın tələbəsi yoxdur"))}</div>`}</div>`);
  if (!rows.length) return;
  const root = $("#grading", el);
  const list = $("#gr-list", el), work = $("#gr-work", el);
  const drawList = () => mount(list, html`${rows.map((r, i) => html`<li><button type="button" class="list-item click cls-who ${i === at ? "active" : ""}" data-i="${i}" ${i === at ? 'aria-current="true"' : ""}>
      <div class="grow"><b class="small">${r.full_name}</b><div class="tiny muted">${groupName(r)}</div></div>
      <div class="work-state">${stateBadge(r.state, r.late)}${r.score != null ? html`<div class="tiny mt-sm"><b>${num(r.score, 2)}</b></div>` : ""}</div></button></li>`)}`);
  const show = async (focus) => {
    const r = rows[at];
    drawList();
    mount(work, html`<div class="card-b">${progress(0, "", t("Yüklənir…"))}</div>`);
    let sub_ = null, th = null;
    try {
      [sub_, th] = await Promise.all([r.submission_id ? api.get(`/api/submissions/${r.submission_id}`) : null,
        api.get(`/api/assignments/${s.id}/comments?student=${r.student_id}`).catch(() => null)]);
    } catch (e) { return mount(work, html`<div class="card-b">${failed(e.message)}</div>`); }
    if (rows[at] !== r) return;                              // moved on meanwhile
    const latest = sub_ && sub_.versions[0];
    const can = !s.archived && r.state !== "revision";
    mount(work, html`<div class="card-h"><h2 class="h3" id="gr-name">${r.full_name}</h2><span>${stateBadge(r.state, r.late)}</span></div><div class="card-b stack">
      ${latest ? html`<div><div class="tiny muted">${t("Versiya {n}", { n: latest.version_no })} · ${fmtDateTime(latest.submitted_at)}${latest.late ? html` <span class="badge b-amber">${t("gecikib")}</span>` : ""}
          ${latest.receipt_ok === false ? html` <span class="badge b-red">${t("Qəbz uyğun gəlmir: təhvil sonradan dəyişdirilib")}</span>` : ""}</div>
        ${latest.text ? html`<p class="small pre-wrap mt-sm cls-text">${latest.text}</p>` : ""}
        ${latest.files.length ? html`<div class="stack-sm mt-sm">${latest.files.map((fl) => html`<div>${fileLink(fl)}</div>`)}</div>` : ""}</div>`
        : html`<p class="small muted" style="margin:0">${t("Tələbə heç nə təhvil verməyib. Kağızda və ya şifahi qəbul olunan iş üçün balı burada yaza bilərsiniz.")}</p>`}
      ${sub_ && sub_.versions.length > 1 ? html`<details><summary class="small">${t("Əvvəlki versiyalar ({n})", { n: sub_.versions.length - 1 })}</summary>
        <div class="stack-sm mt-sm">${sub_.versions.slice(1).map((v) => html`<div class="tiny"><b>${t("Versiya {n}", { n: v.version_no })}</b> · ${fmtDateTime(v.submitted_at)}
          ${v.text ? html`<p class="pre-wrap">${v.text}</p>` : ""}${v.files.map((fl) => html`<div>${fileLink(fl)}</div>`)}</div>`)}</div></details>` : ""}
      ${sub_ && sub_.revisions.length ? html`<details><summary class="small">${t("Yenidən işləmə tarixçəsi ({n})", { n: sub_.revisions.length })}</summary>
        <div class="stack-sm mt-sm">${sub_.revisions.map((v) => html`<div class="tiny">${t("Versiya {n}", { n: v.version_no })} · ${fmtDateTime(v.revised_at)}
          ${v.score != null ? html` · ${t("bal {n}", { n: num(v.score, 2) })}` : ""}<p class="pre-wrap">${v.note}</p></div>`)}</div></details>` : ""}
      ${r.state === "revision" ? html`<div class="notice warn" role="status">${ic("alert", 18)}<div class="small">${t("Yenidən işləməyə qaytarılıb: tələbənin yeni versiyasını gözləyin.")}</div></div>` : ""}
      <form id="gr-form" class="stack" ${can ? "" : "hidden"}>
        <div class="row wrap"><div class="field"><label class="label" for="gr-score">${t("Bal (maks. {n})", { n: num(s.max_score, 2) })}</label>
          <input class="input" id="gr-score" type="number" min="0" max="${s.max_score}" step="0.25" value="${r.score ?? ""}" style="width:120px"></div></div>
        <div class="field"><label class="label" for="gr-fb">${t("Rəy")}</label><textarea class="input" id="gr-fb" rows="3" maxlength="5000">${(sub_ && sub_.feedback) || ""}</textarea></div>
        <div class="row wrap"><button class="btn btn-primary" id="gr-save">${ic("check", 15)} ${t("Saxla və növbəti")}</button>
          ${r.state === "graded" ? html`<button type="button" class="btn" id="gr-return">${ic("send", 15)} ${t("Qaytar")}</button>` : ""}
          ${r.submission_id && (r.submitted_at || r.score != null) ? html`<button type="button" class="btn btn-ghost" id="gr-revise">${ic("refresh", 15)} ${t("Yenidən işləməyə qaytar")}</button>` : ""}</div>
        <p class="tiny muted" style="margin:0">${t("Bal jurnala qaralama kimi yazılır; tələbə onu iş qaytarıldıqdan sonra görür.")}</p></form>
      <section aria-labelledby="gr-th-h"><h3 class="small" id="gr-th-h">${ic("message", 15)} ${t("Şəxsi şərhlər")}</h3>
        <div class="list thread">${th && th.comments.length ? th.comments.map((c) => html`<div class="list-item comment"><div class="grow"><div class="tiny muted">${c.author} · ${fmtDateTime(c.created_at)}</div>
          <p class="small pre-wrap" style="margin:2px 0 0">${c.body}</p></div></div>`) : html`<p class="tiny muted">${t("Şərh yoxdur.")}</p>`}</div>
        <form id="gr-th" class="stack-sm mt-sm"><label class="sr-only" for="gr-th-body">${t("Şərh")}</label>
          <textarea class="input" id="gr-th-body" rows="2" maxlength="2000" placeholder="${t("Tələbəyə şəxsi şərh")}"></textarea><div><button class="btn btn-sm">${ic("send", 14)} ${t("Göndər")}</button></div></form></section></div>`);
    if (focus && can) $("#gr-score", work).focus();
    $("#gr-form", work).addEventListener("submit", (e) => { e.preventDefault(); save(true); });
    $("#gr-return", work)?.addEventListener("click", async () => {
      try { await api.post(`/api/submissions/${r.submission_id}/return`); r.state = "returned"; toast(t("Qaytarıldı: tələbə balı görür"), "ok"); show(); }
      catch (err) { toast(err.message, "err"); }
    });
    $("#gr-revise", work)?.addEventListener("click", () => modal({ title: t("Yenidən işləməyə qaytar"), body: html`<div class="stack">
        <div class="field"><label class="label" for="rv-note">${t("Nəyi düzəltməli")}</label><textarea class="input" id="rv-note" rows="4" maxlength="2000"></textarea></div>
        <div class="field"><label class="label" for="rv-due">${t("Yeni son tarix (istəyə görə)")}</label><input class="input" id="rv-due" type="datetime-local"></div>
        <p class="tiny muted" style="margin:0">${t("Bal işdən götürülür və jurnaldakı cəm yenidən yazılır; köhnə bal tarixçədə qalır.")}</p></div>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Qaytar"), cls: "btn-primary", onClick: async (w) => {
        const due = $("#rv-due", w).value;
        try {
          const x = await api.post(`/api/submissions/${r.submission_id}/revision`, { version_no: r.version_no || 0, note: $("#rv-note", w).value, ...(due ? { due_at: due } : {}) });
          Object.assign(r, { state: x.state, score: null });
          toast(t("Yenidən işləməyə qaytarıldı"), "ok"); show();
        } catch (err) { toast(err.message, "err"); return false; }
      } }] }));
    $("#gr-th", work).addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = $("#gr-th-body", work).value.trim();
      if (!body) return;
      try { await api.post(`/api/assignments/${s.id}/comments?student=${r.student_id}`, { body }); show(); } catch (err) { toast(err.message, "err"); }
    });
  };
  let saving = false;
  const save = async (next) => {
    const r = rows[at];
    const score = $("#gr-score", work);
    if (!score || score.closest("[hidden]") || saving) return;
    if (score.value === "") { toast(t("Balı yazın"), "err"); return score.focus(); }
    saving = true;
    const url = r.submission_id ? `/api/submissions/${r.submission_id}/grade` : `/api/assignments/${s.id}/students/${r.student_id}/grade`;
    try {
      const x = await api.post(url, { version_no: r.version_no || 0, score: Number(score.value), feedback: $("#gr-fb", work).value });
      Object.assign(r, { score: x.score, state: x.state, submission_id: x.id, version_no: x.version_no });
      toast(t("Saxlanıldı: {name}", { name: r.full_name }), "ok");
      if (next && at < rows.length - 1) at += 1;
      show(true);
    } catch (err) { toast(err.message, "err"); } finally { saving = false; }
  };
  const move = (d) => { const n = at + d; if (n >= 0 && n < rows.length) { at = n; show(); $(`[data-i="${at}"]`, list)?.focus(); } };
  const onKey = (e) => {
    if (!root.isConnected) return document.removeEventListener("keydown", onKey);
    if (document.querySelector(".modal-back")) return;
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); return save(true); }
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "");
    if (typing || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "j" || e.key === "J") { e.preventDefault(); move(1); }
    else if (e.key === "k" || e.key === "K") { e.preventDefault(); move(-1); }
  };
  document.addEventListener("keydown", onKey);
  on(list, "click", "[data-i]", (e, b) => { at = Number(b.dataset.i); show(true); });
  show();
});
