// Assignments (Task 22): a course's teacher sets them, its students hand in a text and files (Task 50: on the assignment's
// page, #/student/work/:id), the teacher grades on the grading page (classes.js) and the score goes to the grade journal's
// component (a draft there until published); the student sees it once the work is returned.
import { api, html, mount, on, ic, fmtDateTime, empty, go, num, t } from "./core.js";
import { stateBadge } from "./work.js";
import { assignmentForm } from "./classes.js";

const RULE = () => ({ mark: t("Gecikmiş göndəriş qəbul olunur və «gecikib» kimi qeyd edilir"), refuse: t("Son tarixdən sonra qəbul olunmur") });

export async function teacherAssignments(tgt, c) {
  let list, cols = [];
  try {
    [list, cols] = await Promise.all([api.get(`/api/courses/${c.id}/assignments`),
      api.get(`/api/journal/courses/${c.id}/grades`).then((g) => g.columns.filter((x) => x.kind === "component"))]);
  } catch (err) { mount(tgt, html`<div class="card pad">${err.message}</div>`); return; }
  mount(tgt, html`<div class="card"><div class="card-h wrap"><h2>${ic("file", 17)} ${t("Tapşırıqlar")}</h2>
      <div class="row wrap"><a class="btn btn-sm" href="#/teacher/classes">${ic("users", 15)} ${t("Siniflərim")}</a>
        <button class="btn btn-primary btn-sm" id="as-new">${ic("plus", 15)} ${t("Yeni tapşırıq")}</button></div></div>
    ${list.length ? html`<div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${t("Tapşırıqlar")}"><table class="table cls-table"><thead><tr><th>${t("Tapşırıq")}</th><th>${t("Son tarix")}</th><th>${t("Komponent")}</th>
      <th>${t("Göndərilib")}</th><th>${t("Qiymətləndirilib")}</th><th><span class="sr-only">${t("Əməllər")}</span></th></tr></thead><tbody>
      ${list.map((a) => html`<tr><td><a class="small bold" href="#/teacher/assignment/${a.id}">${a.title}</a>${a.published_at ? "" : html` <span class="badge b-gray">${a.publish_at
          ? t("planlanıb: {d}", { d: fmtDateTime(a.publish_at) }) : t("qaralama")}</span>`}
        <div class="tiny muted">${a.week ? `${weekLabel(a)} · ` : ""}${t("maks. {n}", { n: num(a.max_score) })} · ${RULE()[a.late_rule]}</div></td>
        <td class="nowrap small">${fmtDateTime(a.due_at)}</td><td>${(cols.find((x) => x.key === a.component) || {}).name || a.component}</td><td>${a.submitted}</td><td>${a.graded}</td>
        <td class="nowrap"><a class="btn btn-sm" href="#/teacher/grade/${a.id}">${t("Qiymətləndir")}</a></td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("file", t("Hələ tapşırıq yoxdur"), t("Tapşırığın balı qiymət jurnalının seçdiyiniz komponentinə yazılır."))}</div>`}</div>`);
  on(tgt, "click", "#as-new", () => assignmentForm({ course: c, groups: [], components: cols.map((x) => ({ key: x.key, name: x.name, max: x.max })),
    onSaved: (a) => go(`/teacher/assignment/${a.id}`) }));
}

export async function studentAssignments(box, c) {
  let list;
  try { list = await api.get(`/api/courses/${c.id}/assignments`); }
  catch (err) { mount(box, html`<div class="card pad small muted">${t("Tapşırıqlar yüklənmədi")}: ${err.message}</div>`); return; }
  // by the syllabus week each is linked to (CW-41), the unlinked ones last
  const weeks = new Map();
  for (const a of list) { const w = a.week || 0; if (!weeks.has(w)) weeks.set(w, []); weeks.get(w).push(a); }
  const order = [...weeks.keys()].sort((x, y) => (x || 999) - (y || 999));
  const item = (a) => { const s = a.submission; return html`<a class="list-item click" href="#/student/work/${a.id}"><div class="grow"><b class="small">${a.title}</b>
        <div class="tiny muted">${t("Son tarix")}: ${fmtDateTime(a.due_at)} · ${t("maks. {n}", { n: num(a.max_score) })}</div>
        <div class="tiny mt-sm">${stateBadge(a.state, s && s.late)}${s && s.score != null ? html` <span class="badge b-green">${t("Bal: {n}", { n: num(s.score) })}</span>` : ""}</div></div>
      ${ic("chevron", 14)}</a>`; };
  mount(box, html`<div class="card"><div class="card-h"><h2>${ic("file", 17)} ${t("Tapşırıqlar")}</h2></div>
    ${!list.length ? html`<div class="card-b list">${empty("file", t("Tapşırıq yoxdur"))}</div>`
      : order.length === 1 && !order[0] ? html`<div class="card-b list">${list.map(item)}</div>`
      : order.map((w) => html`<div class="card-b"><h3 class="small muted" style="margin:0 0 6px">${w ? weekLabel(weeks.get(w)[0]) : t("Həftəyə bağlanmamış")}</h3>
          <div class="list">${weeks.get(w).map(item)}</div></div>`)}</div>`);
}

const weekLabel = (a) => (a.topic ? `${t("Həftə {n}", { n: a.week })}: ${a.topic}` : t("Həftə {n}", { n: a.week }));
