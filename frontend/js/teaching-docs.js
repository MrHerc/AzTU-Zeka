// «Tədris materialları» (Task 53, C-30): the teacher's courses, a course's documents, a new document (lab work, lecture notes,
// teaching guide) or a copy of an earlier one. A department head reads the same course pages under /dept/docs. A document is
// opened in teaching-doc-editor.js; the queue and the read screen are teaching-docs-review.js.
import { S, api, html, mount, on, ic, toast, modal, route, go, t, pageHead, loading, empty, failed, fmtDateTime, registerTour, $ } from "./core.js";
import { KIND, SEP, about, statusBadge, weeksText } from "./teaching-doc-view.js";

export const isHead = () => S.user.role === "dept_head";
const HOME_OF = () => (isHead() ? [t("Materialların təsdiqi"), "/dept/docs"] : [t("Tədris materialları"), "/teacher/docs"]);
export const crumbs = (...more) => [[t("Əsas"), isHead() ? "/office" : "/teacher"], ...(more.length ? [HOME_OF(), ...more] : [[HOME_OF()[0]]])];
export const docPath = (id) => (isHead() ? `/dept/doc/${id}` : `/teacher/doc/${id}`);
const coursePath = (cid) => `${isHead() ? "/dept/docs" : "/teacher/docs"}/${cid}`;

// the course cards: the teacher's workspace and the lower half of the department head's page
export const courseCards = (items, start = null) => (items.length ? html`<div class="grid g-3 td-courses">${items.map((x) => html`<div class="card"><div class="card-b stack sm" data-course="${x.id}">
      <div class="tiny muted">${x.code}</div><h2><a href="#${coursePath(x.id)}">${x.name}</a></h2>
      <div class="row wrap"><span class="badge b-gray">${t("{n} sənəd", { n: x.docs })}</span>${x.published ? html`<span class="badge b-green">${t("{n} dərc olunub", { n: x.published })}</span>` : ""}
        ${x.syllabus || isHead() ? "" : html`<span class="badge b-amber">${t("Sillabus dərc olunmayıb")}</span>`}</div>
      ${isHead() ? "" : x.syllabus ? html`<div class="row wrap"><button class="btn btn-sm" data-new="${x.id}">${ic("plus", 14)} ${start ? KIND()[start] : t("Yeni sənəd")}</button></div>`
        : html`<a class="small in-text" href="#/teacher/syllabus?course=${x.id}">${t("Sillabusu açın: sənəd onun həftələri üzrə qurulur")}</a>`}</div></div>`)}</div>`
  : html`<div class="card">${empty("book", t("Fənn yoxdur"), isHead() ? t("Kafedranın fənni əlavə olunduqda burada görünür.") : t("Sizə fənn və ya qrup təyin olunduqda burada görünür."))}</div>`);

route("/teacher/docs", async (el, p, q) => {
  mount(el, loading());
  let r;
  try { r = await api.get("/api/teaching-docs/courses"); } catch (err) { return mount(el, failed(err.message)); }
  const start = KIND()[q.new] ? q.new : null;                       // the quick action «Lab işi hazırla» names the kind
  mount(el, html`${pageHead(t("Tədris materialları"), t("Laboratoriya işi, mühazirə konspekti və metodik vəsait: fənnin sillabusu və öz materiallarınız əsasında."), "", crumbs())}
    ${start ? html`<div class="notice info mb">${ic("info", 16)}<div>${t("Fənni seçin: {kind} onun sillabusu əsasında yaradılır.", { kind: KIND()[start] })}</div></div>` : ""}
    <div data-tour="td-courses">${courseCards(r.items, start)}</div>`);
  on(el, "click", "[data-new]", async (e, b) => {
    try { createForm(await api.get(`/api/teaching-docs/courses/${b.dataset.new}`), start || "lab_work"); } catch (err) { toast(err.message, "err"); }
  });
});

const coursePage = async (el, p) => {
  mount(el, loading());
  let r;
  try { r = await api.get(`/api/teaching-docs/courses/${p.cid}`); } catch (err) { return mount(el, failed(err.message)); }
  const teacher = !isHead();
  mount(el, html`${pageHead(r.course.name, r.course.code, teacher ? html`<button class="btn" id="td-copy" ${r.syllabus ? "" : "disabled"} aria-describedby="td-why">${ic("copy", 15)} ${t("Əvvəlki semestrdən köçür")}</button>
      <button class="btn btn-primary" id="td-new" ${r.syllabus ? "" : "disabled"} aria-describedby="td-why">${ic("plus", 15)} ${t("Yeni sənəd")}</button>` : "", crumbs([r.course.name]))}
    <div id="td-why">${teacher && !r.syllabus ? html`<div class="notice warn mb">${ic("alert", 16)}<div>${t("Fənnin sillabusu dərc olunmayıb: sənəd onun həftələri və təlim nəticələri üzrə qurulur.")}
      <a href="#/teacher/syllabus?course=${r.course.id}">${t("Sillabusu aç")}</a></div></div>` : ""}</div>
    <div class="card">${r.docs.length ? html`<div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${t("Fənnin sənədləri")}"><table class="table td-list"><thead><tr><th>${t("Sənəd")}</th><th>${t("Həftə")}</th>
        <th>${t("Müəlliflər")}</th><th>${t("Status")}</th>${teacher ? html`<th>${t("Son dəyişiklik")}</th>` : ""}</tr></thead><tbody>
      ${r.docs.map((d) => html`<tr data-doc="${d.id}"><th scope="row"><a href="#${docPath(d.id)}">${d.title}</a><div class="tiny muted">${[KIND()[d.kind], d.lab_no ? t("№ {n}", { n: d.lab_no }) : ""].filter(Boolean).join(SEP)}</div></th>
        <td class="small">${weeksText(d.weeks)}</td><td class="small">${d.authors.map((a) => a.full_name).filter(Boolean).join(", ") || "—"}</td>
        <td><div class="row wrap">${statusBadge(d.status)}${d.published && d.status !== "published" ? html`<span class="badge b-green">${t("Dərc olunmuş versiyası var")}</span>` : ""}
          ${d.syllabus_changed ? html`<span class="badge b-amber">${t("sillabus dəyişib")}</span>` : ""}${d.source_changed ? html`<span class="badge b-amber">${t("mənbə dəyişib")}</span>` : ""}
          ${d.open_notes ? html`<span class="badge b-blue">${t("{n} açıq qeyd", { n: d.open_notes })}</span>` : ""}</div></td>
        ${teacher ? html`<td class="small nowrap">${fmtDateTime(d.work_at)}</td>` : ""}</tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("file", t("Hələ sənəd yoxdur"), teacher && !r.syllabus ? t("Əvvəlcə fənnin sillabusu dərc olunmalıdır.") : teacher ? t("«Yeni sənəd» ilə başlayın: bölmələr sillabusdan qurulur, mətni materiallarınızdan doldurmaq olar.") : t("Təsdiqə göndərilmiş sənəd burada görünür."))}</div>`}</div>`);
  $("#td-new", el)?.addEventListener("click", () => createForm(r, "lab_work"));
  $("#td-copy", el)?.addEventListener("click", () => copyForm(r));
};
route("/teacher/docs/:cid", coursePage);
route("/dept/docs/:cid", coursePage);

// a notice to a student or a printed link opens the server's own page: the shell writes every notice as a hash route
route("/teaching-doc/:id", (el, p) => {
  mount(el, empty("file", t("Sənəd ayrıca səhifədə açılır"), ""));
  if (/^\d+$/.test(p.id)) location.replace(`/teaching-doc/${p.id}`);
});

const weekName = (w) => `${t("Həftə {n}", { n: w.week })}${w.topic ? `: ${w.topic}` : ""}`;

// «Yeni sənəd»: the kind, then only its own fields. A refusal names its field («weeks», «lab_no», «title»).
function createForm(r, kind) {
  const weeks = r.syllabus ? r.syllabus.weeks : [];
  if (!weeks.length) return toast(t("Fənnin sillabusu dərc olunmayıb: sənəd onun həftələri və təlim nəticələri üzrə qurulur."), "err");
  const labs = r.docs.filter((d) => d.kind === "lab_work"), used = new Set(labs.flatMap((d) => d.weeks));
  const nextNo = Math.min(99, Math.max(0, ...labs.map((d) => d.lab_no || 0)) + 1);
  const firstLab = (weeks.find((w) => w.lab && !used.has(w.week)) || weeks.find((w) => w.lab) || weeks[0]).week;
  modal({ title: t("Yeni sənəd"), size: "lg", body: html`<form class="stack" id="tdn" novalidate>
      <fieldset class="field td-kinds"><legend class="label">${t("Sənədin növü")}</legend><div class="chips">${Object.entries(KIND()).map(([k, l]) => html`<label class="check"><input type="radio" name="tdn-kind" value="${k}" ${k === kind ? "checked" : ""}> ${l}</label>`)}</div></fieldset>
      <div class="form-grid" data-for="lab_work"><div class="field"><label class="label" for="tdn-week">${t("Həftə")}</label>
          <select class="select" id="tdn-week">${weeks.map((w) => html`<option value="${w.week}" ${w.week === firstLab ? "selected" : ""}>${weekName(w)}</option>`)}</select></div>
        <div class="field"><label class="label" for="tdn-no">${t("Laboratoriya işinin nömrəsi")}</label><input class="input" id="tdn-no" type="number" min="1" max="99" value="${nextNo}"></div></div>
      <fieldset class="field" data-for="lecture_notes guide"><legend class="label">${t("Həftələr")}</legend>
        <div class="row wrap"><button type="button" class="btn btn-sm" data-all="1">${t("Hamısını seç")}</button><button type="button" class="btn btn-sm" data-all="">${t("Seçimi təmizlə")}</button></div>
        <div class="td-weeks">${weeks.map((w) => html`<label class="check small"><input type="checkbox" name="tdn-w" value="${w.week}"> ${weekName(w)}</label>`)}</div></fieldset>
      <div class="field" data-for="guide"><label class="label" for="tdn-title">${t("Vəsaitin adı")}</label><input class="input" id="tdn-title" maxlength="200" value="${r.course.name}"></div>
      <div class="syl-err" role="alert" id="tdn-err"></div></form>`,
    onMount: (w) => {
      const show = () => { const k = $('[name="tdn-kind"]:checked', w).value; w.querySelectorAll("[data-for]").forEach((x) => { x.hidden = !x.dataset.for.split(" ").includes(k); }); };
      on(w, "change", '[name="tdn-kind"]', show); show();
      on(w, "click", "[data-all]", (e, b) => w.querySelectorAll('[name="tdn-w"]').forEach((x) => { x.checked = !!b.dataset.all; }));
      $("#tdn", w).addEventListener("submit", (e) => { e.preventDefault(); w.querySelector(".modal-f .btn-primary").click(); });
    },
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Sənədi yarat"), cls: "btn-primary", onClick: async (w) => {
      const k = $('[name="tdn-kind"]:checked', w).value;
      const body = { kind: k, weeks: k === "lab_work" ? [Number($("#tdn-week", w).value)] : [...w.querySelectorAll('[name="tdn-w"]:checked')].map((x) => Number(x.value)) };
      if (k === "lab_work") body.lab_no = Number($("#tdn-no", w).value);
      if (k === "guide") body.title = $("#tdn-title", w).value;
      try { const v = await api.post(`/api/teaching-docs/courses/${r.course.id}/docs`, body); toast(t("Sənəd yaradıldı"), "ok"); go(`/teacher/doc/${v.doc.id}`); }
      catch (err) {
        $("#tdn-err", w).textContent = err.message;
        const at = { weeks: k === "lab_work" ? "#tdn-week" : '[name="tdn-w"]', lab_no: "#tdn-no", title: "#tdn-title" }[err.data && err.data.where];
        if (at) $(at, w).focus();
        return false;
      }
    } }] });
}

// «Əvvəlki semestrdən köçür» (C-28): the caller's own documents of the same course code
async function copyForm(r) {
  let list;
  const weeks = r.syllabus.weeks, of = (w) => list.find((x) => x.id === Number($('[name="tdc"]:checked', w).value));
  try { list = (await api.get(`/api/teaching-docs/courses/${r.course.id}/copy-sources`)).items; } catch (err) { return toast(err.message, "err"); }
  if (!list.length) return toast(t("Bu fənnin əvvəlki semestrlərində sizin sənədiniz yoxdur"), "warn");
  modal({ title: t("Əvvəlki semestrdən köçür"), size: "lg", body: html`<div class="stack"><p class="small muted" style="margin:0">${t("Mətn, cədvəllər və şəkillər köçürülür; təlim nəticələri yeni sillabusdan götürülür, mənbəli hissələr yenidən təsdiq gözləyir.")}</p>
      <div class="list" role="radiogroup" aria-label="${t("Sənədlər")}">${list.map((d, i) => html`<label class="list-item check"><input type="radio" name="tdc" value="${d.id}" ${i ? "" : "checked"}><span class="grow"><b class="small">${d.title}</b>
        <span class="tiny muted" style="display:block">${[about(d), d.term].filter(Boolean).join(SEP)}</span></span></label>`)}</div>
      <fieldset class="field"><legend class="label">${t("Yeni sillabusun həftələri")}</legend><div class="td-weeks">${weeks.map((x) => html`<label class="check small"><input type="checkbox" name="tdc-w" value="${x.week}"> ${weekName(x)}</label>`)}</div></fieldset>
      <div class="field" id="tdc-lab"><label class="label" for="tdc-no">${t("Laboratoriya işinin nömrəsi")}</label><input class="input" id="tdc-no" type="number" min="1" max="99"></div>
      <div class="syl-err" role="alert" id="tdc-err"></div></div>`,
    onMount: (w) => {
      const show = () => {                                      // the earlier document's own weeks and number, until the teacher chooses others
        const d = of(w);
        w.querySelectorAll('[name="tdc-w"]').forEach((x) => { x.checked = d.weeks.includes(Number(x.value)); });
        $("#tdc-lab", w).hidden = d.kind !== "lab_work"; $("#tdc-no", w).value = d.lab_no || "";
      };
      on(w, "change", '[name="tdc"]', show); show();
    },
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Sənədi köçür"), cls: "btn-primary", onClick: async (w) => {
      const d = of(w);
      try { const v = await api.post(`/api/teaching-docs/courses/${r.course.id}/copy`, { from: d.id, weeks: [...w.querySelectorAll('[name="tdc-w"]:checked')].map((x) => Number(x.value)), ...(d.kind === "lab_work" ? { lab_no: Number($("#tdc-no", w).value) } : {}) }); toast(t("Sənəd köçürüldü"), "ok"); go(`/teacher/doc/${v.doc.id}`); }
      catch (err) {
        $("#tdc-err", w).textContent = err.message;
        const at = { weeks: '[name="tdc-w"]', lab_no: "#tdc-no" }[err.data && err.data.where];
        if (at) $(at, w).focus();
        return false;
      }
    } }] });
}

registerTour("teacher.docs", { route: "/teacher/docs", roles: ["teacher"], title: t("Tədris materialları"), steps: [
  { sel: "[data-tour=td-courses]", title: t("Fənləriniz"), text: t("Fənni açın, sonra laboratoriya işi, konspekt və ya vəsait yaradın. Sillabus dərc olunmalıdır.") }] });
