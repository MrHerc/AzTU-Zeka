// Assignments (Task 22): a course's teacher sets them, its students hand in a text and files (Task 50: on the assignment's
// page, #/student/work/:id), the teacher grades and the score goes to the grade journal's component (a draft there until
// published); the student sees it once the work is returned.
import { api, html, mount, on, ic, toast, modal, fmtDateTime, fmtSize, empty, t } from "./core.js";
import { stateBadge } from "./work.js";

const RULE = () => ({ mark: t("Gecikmiş göndəriş qəbul olunur və «gecikib» kimi qeyd edilir"), refuse: t("Son tarixdən sonra qəbul olunmur") });

export async function teacherAssignments(tgt, c) {
  let list, cols = [];
  try {
    [list, cols] = await Promise.all([api.get(`/api/courses/${c.id}/assignments`),
      api.get(`/api/journal/courses/${c.id}/grades`).then((g) => g.columns.filter((x) => x.kind === "component"))]);
  } catch (err) { mount(tgt, html`<div class="card pad">${err.message}</div>`); return; }
  mount(tgt, html`<div class="card"><div class="card-h wrap"><h3>${ic("file", 17)} ${t("Tapşırıqlar")}</h3>
      <button class="btn btn-primary btn-sm" id="as-new">${ic("plus", 15)} ${t("Yeni tapşırıq")}</button></div>
    ${list.length ? html`<div class="table-wrap"><table class="table"><thead><tr><th>${t("Tapşırıq")}</th><th>${t("Son tarix")}</th><th>${t("Komponent")}</th>
      <th>${t("Göndərilib")}</th><th>${t("Qiymətləndirilib")}</th><th></th></tr></thead><tbody>
      ${list.map((a) => html`<tr><td><b class="small">${a.title}</b><div class="tiny muted">${t("maks. {n}", { n: a.max_score })} · ${RULE()[a.late_rule]}</div></td>
        <td class="nowrap small">${a.due_at.replace("T", " ")}</td><td>${a.component}</td><td>${a.submitted}</td><td>${a.graded}</td>
        <td><button class="btn btn-sm" data-subs="${a.id}">${t("Göndərişlər")}</button></td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("file", t("Hələ tapşırıq yoxdur"), t("Tapşırığın balı qiymət jurnalının seçdiyiniz komponentinə yazılır."))}</div>`}</div>`);
  on(tgt, "click", "#as-new", () => modal({ title: t("Yeni tapşırıq"), size: "lg", body: html`<div class="stack">
      <div class="field"><label class="label" for="as-title">${t("Ad")}</label><input class="input" id="as-title" maxlength="200"></div>
      <div class="field"><label class="label" for="as-body">${t("Tapşırığın mətni")}</label><textarea class="input" id="as-body" rows="5"></textarea></div>
      <div class="row wrap"><div class="field"><label class="label" for="as-due">${t("Son tarix")}</label><input class="input" id="as-due" type="datetime-local"></div>
        <div class="field"><label class="label" for="as-comp">${t("Komponent")}</label><select class="input" id="as-comp">${cols.map((x) => html`<option value="${x.key}">${x.name} (${t("maks. {n}", { n: x.max })})</option>`)}</select></div>
        <div class="field"><label class="label" for="as-max">${t("Maksimum bal")}</label><input class="input" id="as-max" type="number" min="0.5" step="0.5" value="5"></div></div>
      <div class="field"><label class="label" for="as-rule">${t("Gecikmə")}</label><select class="input" id="as-rule">${Object.entries(RULE()).map(([k, l]) => html`<option value="${k}">${l}</option>`)}</select></div></div>`,
    actions: [{ label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
      try {
        await api.post(`/api/courses/${c.id}/assignments`, { title: w.querySelector("#as-title").value, body: w.querySelector("#as-body").value,
          due_at: w.querySelector("#as-due").value, component: w.querySelector("#as-comp").value, max_score: Number(w.querySelector("#as-max").value),
          late_rule: w.querySelector("#as-rule").value });
        toast(t("Saxlanıldı"), "ok"); teacherAssignments(tgt, c);
      } catch (err) { toast(err.message, "err"); return false; }
    } }] }));
  on(tgt, "click", "[data-subs]", async (e, b) => {
    const a = list.find((x) => x.id === Number(b.dataset.subs));
    let subs;
    try { subs = await api.get(`/api/assignments/${a.id}/submissions`); } catch (err) { toast(err.message, "err"); return; }
    const m = modal({ title: a.title, size: "lg", body: subs.length ? html`<div class="stack">${subs.map((s) => html`<div class="card pad">
        <div class="row between wrap"><b>${s.student}</b><span class="small muted">${fmtDateTime(s.submitted_at)}${s.late ? html` <span class="badge b-amber">${t("gecikib")}</span>` : ""}</span></div>
        ${s.versions[0] ? html`<div class="tiny muted">${t("Versiya {n}", { n: s.versions[0].version_no })}${s.versions[0].receipt_ok === false
          ? html` <span class="badge b-red">${t("Qəbz uyğun gəlmir: təhvil sonradan dəyişdirilib")}</span>` : ""}</div>
          ${s.versions[0].text ? html`<p class="small" style="white-space:pre-wrap">${s.versions[0].text}</p>` : ""}
          ${s.versions[0].files.map((f) => html`<div class="mt-sm"><a class="btn btn-sm" href="/api/classwork/files/${f.id}" download>${ic("download", 14)} ${f.filename}
            <span class="tiny muted">${fmtSize(f.size)}</span></a> <span class="badge b-gray">${t("yoxlanılmayıb")}</span>
            <span class="tiny muted">${t("Açmazdan əvvəl antivirusla yoxlayın")}</span></div>`)}` : ""}
        <div class="row wrap mt"><input class="input input-sm" type="number" min="0" max="${a.max_score}" step="0.5" style="width:90px" data-score="${s.id}" value="${s.score ?? ""}" aria-label="${t("Bal")}">
          <input class="input input-sm grow" data-fb="${s.id}" value="${s.feedback || ""}" placeholder="${t("Rəy")}" aria-label="${t("Rəy")}">
          <button class="btn btn-sm btn-primary" data-grade="${s.id}">${t("Qiymətləndir")}</button></div></div>`)}</div>`
      : html`<p class="muted" style="margin:0">${t("Hələ göndəriş yoxdur")}</p>` });
    on(m.el, "click", "[data-grade]", async (ev, g) => {
      const id = g.dataset.grade;
      try {
        await api.post(`/api/submissions/${id}/grade`, { score: Number(m.el.querySelector(`[data-score="${id}"]`).value),
          feedback: m.el.querySelector(`[data-fb="${id}"]`).value });
        toast(t("Bal jurnala yazıldı (qaralama)"), "ok");
      } catch (err) { toast(err.message, "err"); }
    });
  });
}

export async function studentAssignments(box, c) {
  let list;
  try { list = await api.get(`/api/courses/${c.id}/assignments`); }
  catch (err) { mount(box, html`<div class="card pad small muted">${t("Tapşırıqlar yüklənmədi")}: ${err.message}</div>`); return; }
  mount(box, html`<div class="card"><div class="card-h"><h3>${ic("file", 17)} ${t("Tapşırıqlar")}</h3></div><div class="card-b list">
    ${list.length ? list.map((a) => { const s = a.submission; return html`<a class="list-item click" href="#/student/work/${a.id}"><div class="grow"><b class="small">${a.title}</b>
        <div class="tiny muted">${t("Son tarix")}: ${fmtDateTime(a.due_at)} · ${t("maks. {n}", { n: a.max_score })}</div>
        <div class="tiny mt-sm">${stateBadge(a.state, s && s.late)}${s && s.score != null ? html` <span class="badge b-green">${t("Bal: {n}", { n: s.score })}</span>` : ""}</div></div>
      ${ic("chevron", 14)}</a>`; })
      : empty("file", t("Tapşırıq yoxdur"))}</div></div>`);
}
