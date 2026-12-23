// The attendance journal (Task 20): a teacher marks a lesson's list (on its first save everyone not marked otherwise is
// present, said explicitly; later saves send only the changed students, Task 49);
// after the edit window a department head corrects with a reason; each student's share of missed hours per course.
import { api, html, mount, on, ic, toast, modal, route, pageHead, loading, failed, go, $, $$, t, S, num, fmtDate, fmtDateTime } from "./core.js";
import { HOME } from "./shell.js";

const MARK = () => ({ present: t("İştirak edir"), absent: t("Qayıb"), late: t("Gecikmə"), excused: t("Üzrlü") });
const STAND = () => ({ normal: [t("Normal"), "b-green"], warning: [t("Həddə yaxındır"), "b-amber"],
  not_admitted: [t("İmtahana buraxılmır"), "b-red"], incomplete: [t("Məlumat natamam"), "b-gray"] });
const TEACHES = ["teacher", "dept_head"];                     // the others have no lessons of their own (STAFF-14)
const CORRECTORS = ["dept_head", "admin"];
const DEBT_READERS = ["office", "academic_office", "admin", "leader"];
const crumbs = (x) => [[t("Əsas"), HOME[S.user.role]], [t("Elektron jurnal"), "/journal"], ...(x ? [[x]] : [])];
// Task 49: a group's statement (vedomost) and why a cell is not written now
export const SHEET = () => ({ open: [t("Açıq"), "b-gray"], submitted: [t("Təhvil verilib"), "b-amber"], closed: [t("Bağlanıb"), "b-green"] });
export const sheetBadge = (s) => { const [l, c] = SHEET()[s] || [s, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };
const BLOCKED = () => ({ statement_closed: t("Cədvəl bağlanıb: bal yalnız düzəliş sorğusu ilə dəyişir"),
  statement_submitted: t("Cədvəl təhvil verilib: dəyişmək üçün dekanlıq onu qaytarmalıdır"),
  statement_late: t("Tələbə bağlanmış cədvəldə yoxdur: dekanlıq əlavə vərəq açmalıdır") });
const standBadge = (s) => { const [l, c] = STAND()[s] || [s, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };

route("/journal", async (el, p, q) => {
  const role = S.user.role;
  let view = ["standing", "grades", "debts"].includes(q.view) ? q.view : TEACHES.includes(role) ? "lessons" : "standing";
  let course = q.course || "", courses = [];
  try {
    courses = role === "teacher" ? await api.get("/api/courses") : await api.all("/api/directory/courses?active=1");
  } catch (err) { mount(el, failed(err.message)); return; }
  const head = () => html`${pageHead(t("Elektron jurnal"), t("Dərslərə davamiyyət, buraxılmış saatlar və imtahana buraxılış."), "", crumbs())}
    <div class="seg mb" role="tablist">
      ${TEACHES.includes(role) ? html`<button role="tab" aria-selected="${view === "lessons"}" class="${view === "lessons" ? "active" : ""}" data-view="lessons">${t("Dərslərim")}</button>` : ""}
      <button role="tab" aria-selected="${view === "standing"}" class="${view === "standing" ? "active" : ""}" data-view="standing">${t("Fənn üzrə vəziyyət")}</button>
      <button role="tab" aria-selected="${view === "grades"}" class="${view === "grades" ? "active" : ""}" data-view="grades">${t("Qiymətlər")}</button>
      ${DEBT_READERS.includes(role) ? html`<button role="tab" aria-selected="${view === "debts"}" class="${view === "debts" ? "active" : ""}" data-view="debts">${t("Akademik borclar")}</button>` : ""}</div>`;
  const coursePick = () => html`<select class="input input-sm" id="j-course" aria-label="${t("Fənn")}" style="max-width:min(360px,100%)"><option value="">${t("Fənni seçin")}</option>
    ${courses.map((c) => html`<option value="${c.id}" ${String(c.id) === String(course) ? "selected" : ""}>${c.code} · ${c.name}</option>`)}</select>`;
  let grid = null;
  const edits = new Map();                                  // "student:component" -> typed value
  const drawGrades = async () => {
    grid = null;
    edits.clear();
    if (course) { try { grid = await api.get(`/api/journal/courses/${course}/grades`); } catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; } }
    const cols = grid ? grid.columns : [];
    const cell = (s, c) => {
      if (c.kind === "attendance") return html`<td class="center muted" title="${t("Jurnaldan hesablanır")}">${num(s.attendance)}</td>`;
      const v = s.cells[c.key];
      const why = (s.blocked || {})[c.key];
      const online = c.kind === "exam" && v && v.exam_id && !s.retake;      // V1: changed on the exam's page only
      if (!s.writable || why || online) {
        const tip = why ? BLOCKED()[why] : online ? t("Onlayn imtahanın balı: imtahan səhifəsində yenidən qiymətləndirilir") : "";
        return html`<td class="center" title="${tip}">${num(v && v.score)}${why || online ? html` <span class="sr-only">${tip}</span>${ic("lock", 12)}` : ""}</td>`;
      }
      return html`<td class="center"><input class="input input-sm grade-in${v && v.status === "draft" ? " draft" : ""}" inputmode="decimal" style="width:64px"
        data-s="${s.id}" data-c="${c.key}" value="${v && v.score != null ? v.score : ""}" aria-label="${s.full_name}: ${c.name}"></td>`;
    };
    mount(el, html`${head()}<div class="card"><div class="card-h wrap">${coursePick()}
        ${grid && grid.students.some((s) => s.writable) ? html`<button class="btn btn-primary btn-sm" id="g-save">${t("Saxla")}</button>
          <button class="btn btn-sm" id="g-publish">${t("Dərc et ({n} qaralama)", { n: grid.drafts })}</button>` : ""}
        ${grid ? html`<button class="btn btn-ghost btn-sm" id="g-log">${t("Dəyişiklik jurnalı")}</button>
          <button class="btn btn-ghost btn-sm" data-go="/ledger?course=${course}">${t("Qiymət dəftəri")}</button>
          <button class="btn btn-ghost btn-sm" data-go="/journal/corrections">${t("Düzəliş sorğuları")}</button>` : ""}</div>
      ${grid ? sheets() : ""}
      ${grid ? html`<div class="card-b"><p class="small muted" style="margin:0">${t("Yeni bal qaralamadır: tələbə onu dərc olunduqdan sonra görür. Dərc olunmuş balın dəyişdirilməsi üçün səbəb göstərilməlidir. Excel-dən köçürülmüş sütunları xanaya yapışdıra bilərsiniz.")}</p></div>
        <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Qiymətlər")}"><table class="table" id="g-table"><thead><tr><th>${t("Tələbə")}</th>${cols.map((c) => html`<th class="center">${c.name}<br><span class="tiny">${t("maks. {n}", { n: c.max })}</span></th>`)}
          <th class="center">${t("Cəmi")}</th><th class="center">${t("Qiymət")}</th></tr></thead><tbody>
        ${grid.students.map((s) => html`<tr><td>${s.full_name} <span class="tiny muted">${s.group || ""}</span></td>${cols.map((c) => cell(s, c))}
          <td class="center"><b>${num(s.result.total ?? s.result.semester)}</b></td><td class="center">${s.result.letter || "—"}</td></tr>`)}</tbody></table></div>`
        : html`<div class="card-b"><p class="muted" style="margin:0">${t("Qiymətləri görmək üçün fənni seçin.")}</p></div>`}</div>`);
  };
  // the groups' statements (Task 49, I-11): submit an open one, ask a correction of a closed one
  const sheets = () => {
    const mine = (g) => grid.students.some((s) => s.writable && s.group_id === g.group_id);
    return html`<div class="card-b"><div class="table-wrap" tabindex="0" role="region" aria-label="${t("Qrupların cədvəlləri")}"><table class="table">
      <thead><tr><th>${t("Qrup")}</th><th>${t("Tələbə")}</th><th>${t("Cəhd")}</th><th>${t("Vəziyyət")}</th><th></th></tr></thead><tbody>
      ${grid.groups.map((g) => html`<tr><td>${g.group_name || t("Qrupsuz tələbələr")}</td><td>${g.students}</td><td>${g.attempt_no || 1}</td>
        <td>${sheetBadge(g.status)}${g.status === "open" && g.returned_note ? html`<div class="tiny muted">${t("Qaytarılıb: {note}", { note: g.returned_note })}</div>` : ""}</td>
        <td class="nowrap">${g.status === "open" && mine(g) && !grid.term_closed ? html`<button class="btn btn-sm" data-submit="${g.group_id}">${t("Cədvəli təhvil ver")}</button>` : ""}
          ${g.status === "closed" && g.id ? html`<button class="btn btn-ghost btn-sm" data-fix="${g.id}" data-g="${g.group_id}">${t("Düzəliş sorğusu")}</button>` : ""}</td></tr>`)}
      </tbody></table></div>${grid.overdue ? html`<p class="small muted" style="margin:8px 0 0">${t("Semestr bitdikdən 14 gün keçib: təhvil verilməmiş cədvəldə dərc olunmuş bal dəyişmir.")}</p>` : ""}</div>`;
  };
  const submitSheet = (gid) => {
    const exam = grid.columns.find((c) => c.kind === "exam");
    // a later sheet's own students only (the others' exam cell is locked); a retake's earlier score is no result of it (INT-R1)
    const missing = grid.students.filter((s) => s.group_id === gid && !(s.blocked && s.blocked[exam.key])
      && (s.retake || !(s.cells[exam.key] && s.cells[exam.key].status === "published" && s.cells[exam.key].score != null)));
    modal({ title: t("Cədvəli təhvil ver"), size: "sm", body: html`<div class="stack"><p class="muted" style="margin:0">${t("Təhvildən sonra bal dəyişmir: cədvəli dekanlıq bağlayır və ya qaytarır.")}</p>
      ${missing.length ? html`<fieldset class="stack"><legend class="label">${t("İmtahana gəlməyənlər")}</legend>
        ${missing.map((s) => html`<label class="check"><input type="checkbox" data-absent="${s.id}"> ${s.full_name}</label>`)}</fieldset>` : ""}</div>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Cədvəli təhvil ver"), cls: "btn-primary", onClick: async (w) => {
        const absent = [...w.querySelectorAll("[data-absent]:checked")].map((x) => Number(x.dataset.absent));
        try { await api.post(`/api/journal/courses/${course}/groups/${gid}/submit`, { absent }); toast(t("Cədvəl təhvil verildi"), "ok"); drawGrades(); }
        catch (err) {
          const who = err.data && err.data.students ? err.data.students.map((x) => x.full_name).join(", ") : "";
          toast(who ? `${err.message}: ${who}` : err.message, "err"); return false;
        }
      } }] });
  };
  const askCorrection = (sid, gid) => {
    const students = grid.students.filter((s) => s.group_id === gid);
    const cols = grid.columns.filter((c) => c.kind !== "attendance");
    modal({ title: t("Düzəliş sorğusu"), body: html`<div class="stack"><p class="muted" style="margin:0">${t("Bağlanmış cədvəldə bal yalnız dekanlığın və tədris hissəsinin təsdiqi ilə, reyestrdəki əmr əsasında dəyişir.")}</p>
      <div class="row wrap"><div class="field"><label class="label" for="k-s">${t("Tələbə")}</label><select class="input" id="k-s">${students.map((s) => html`<option value="${s.id}">${s.full_name}</option>`)}</select></div>
        <div class="field"><label class="label" for="k-c">${t("Komponent")}</label><select class="input" id="k-c">${cols.map((c) => html`<option value="${c.key}">${c.name}</option>`)}</select></div>
        <div class="field"><label class="label" for="k-v">${t("Təklif olunan bal")}</label><input class="input" id="k-v" inputmode="decimal" style="width:90px"></div></div>
      <div class="field"><label class="label" for="k-r">${t("Səbəb (ən azı 10 simvol)")}</label><input class="input" id="k-r" maxlength="500"></div>
      <div class="row wrap"><div class="field"><label class="label" for="k-o">${t("Əmrin nömrəsi")}</label><input class="input" id="k-o" maxlength="40"></div>
        <div class="field"><label class="label" for="k-d">${t("Əmrin tarixi")}</label><input class="input" id="k-d" type="date"></div></div></div>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Sorğu göndər"), cls: "btn-primary", onClick: async (w) => {
        const v = (id) => w.querySelector(id).value.trim();
        try {
          await api.post("/api/journal/corrections", { statement_id: sid, student_id: Number(v("#k-s")), component: v("#k-c"), new: v("#k-v"),
            reason: v("#k-r"), order_no: v("#k-o"), order_date: v("#k-d") });
          toast(t("Düzəliş sorğusu dekanlığa göndərildi"), "ok");
        } catch (err) { toast(err.message, "err"); return false; }
      } }] });
  };
  // as a dialog's button (core.js): off while its request runs; a redrawn table brings a new button
  const busy = async (b, act) => { b.disabled = true; try { await act(); } finally { b.disabled = false; } };
  const saveGrades = async (reason) => {
    const cells = [...edits].map(([k, v]) => { const [s, ...c] = k.split(":"); return { student_id: Number(s), component: c.join(":"), score: v }; });
    if (!cells.length) { toast(t("Dəyişiklik yoxdur"), "ok"); return; }
    try { grid = await api.put(`/api/journal/courses/${course}/grades`, { cells, reason }); toast(t("Saxlanıldı"), "ok"); await drawGrades(); }
    catch (err) {
      if (err.data && err.data.cells) {
        for (const x of err.data.cells) { const i = el.querySelector(`[data-s="${x.student_id}"][data-c="${CSS.escape(String(x.component))}"]`); if (i) { i.classList.add("bad"); i.title = x.reason; } }
        toast(t("{n} xana saxlanılmadı: {x}", { n: err.data.cells.length, x: err.data.cells[0].reason }), "err");
      } else if (err.status === 400 && !reason && /səbəb|reason|причин/i.test(err.message)) {
        modal({ title: t("Dərc olunmuş balın dəyişdirilməsi"), size: "sm", body: html`<div class="field"><label class="label" for="g-why">${t("Səbəb (ən azı 10 simvol)")}</label><input class="input" id="g-why" maxlength="300"></div>
          <p class="small muted" style="margin:8px 0 0">${t("Tələbəyə dəyişiklik barədə bildiriş gedəcək.")}</p>`,
          actions: [{ label: t("Saxla"), cls: "btn-primary", onClick: (w) => saveGrades(w.querySelector("#g-why").value) }] });
      } else toast(err.message, "err");
    }
  };
  const drawDebts = async () => {
    let res;
    try { res = await api.get("/api/journal/debts"); } catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; }
    const list = res.items;
    mount(el, html`${head()}<div class="card"><div class="card-h wrap"><h2>${ic("alert", 17)} ${t("Keçid balı toplanmayan fənlər")}</h2>
        <a class="btn btn-sm" href="/api/journal/debts?format=csv" download>${t("CSV yüklə")}</a></div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Keçid balı toplanmayan fənlər")}"><table class="table"><thead><tr><th>${t("Tələbə")}</th><th>${t("Qrup")}</th><th>${t("Semestr")}</th><th>${t("Fənn")}</th><th>${t("Kredit")}</th><th>${t("Bal")}</th><th>${t("Qiymət")}</th></tr></thead><tbody>
      ${list.map((x) => html`<tr><td>${x.full_name} <span class="tiny muted">${x.student_no || ""}</span></td><td>${x.grp || "—"}</td><td>${x.term_name}</td><td>${x.course_name}</td>
        <td>${x.credits}</td><td>${num(x.score)}</td><td>${x.letter}</td></tr>`)}</tbody></table></div>
      ${list.length ? "" : html`<div class="card-b"><p class="muted" style="margin:0">${t("Akademik borc yoxdur")}</p></div>`}
      ${res.total > list.length ? html`<div class="card-b"><p class="small muted" style="margin:0">${t("İlk {n} borc göstərilir, cəmi {total}: tam siyahı CSV faylındadır.", { n: list.length, total: res.total })}</p></div>` : ""}</div>`);
  };

  const drawLessons = async () => {
    let list;
    try { list = await api.get("/api/journal/lessons"); } catch (err) { mount(el, failed(err.message)); return; }
    mount(el, html`${head()}<div class="card"><div class="card-h"><h2>${ic("calendar", 17)} ${t("Son iki həftənin dərsləri")}</h2></div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Son iki həftənin dərsləri")}"><table class="table"><thead><tr><th>${t("Tarix")}</th><th>${t("Vaxt")}</th><th>${t("Fənn")}</th><th>${t("Növ")}</th><th>${t("Vəziyyət")}</th><th></th></tr></thead><tbody>
      ${list.map((x) => html`<tr><td class="nowrap">${fmtDate(x.day)}</td><td class="nowrap">${x.start}–${x.end}</td><td>${x.course}</td><td>${x.kind || "—"}</td>
        <td>${x.status === "cancelled" ? html`<span class="badge b-red">${t("Ləğv edilib")}</span>` : x.marked ? html`<span class="badge b-green">${t("Qeyd olunub")}</span>`
          : html`<span class="badge b-amber">${t("Qeyd olunmayıb")}</span>`}</td>
        <td>${x.status !== "cancelled" ? html`<button class="btn btn-sm" data-go="/journal/lesson/${x.id}">${t("Aç")}</button>` : ""}</td></tr>`)}</tbody></table></div>
      ${list.length ? "" : html`<div class="card-b"><p class="muted" style="margin:0">${t("Son iki həftədə dərsiniz olmayıb")}</p></div>`}</div>`);
  };

  const drawStanding = async () => {
    let list = [], lessons = [];
    if (course) {
      try {
        [list, lessons] = await Promise.all([api.get(`/api/journal/courses/${course}/standing`),
          CORRECTORS.includes(role) ? api.get(`/api/journal/courses/${course}/lessons`) : []]);
      } catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; }
    }
    mount(el, html`${head()}<div class="card"><div class="card-h wrap">${coursePick()}</div>
      ${course ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Fənn üzrə vəziyyət")}"><table class="table"><thead><tr><th>${t("Tələbə")}</th><th>${t("Qrup")}</th><th>${t("Plan saatı")}</th>
          <th>${t("Buraxılmış saat")}</th><th>${t("Faiz")}</th><th>${t("Vəziyyət")}</th><th></th></tr></thead><tbody>
        ${list.map((x) => html`<tr><td>${x.full_name} <span class="tiny muted">${x.student_no || ""}</span></td><td>${x.group || "—"}</td><td>${num(x.planned_hours)}</td>
          <td>${num(x.missed_hours)}${x.excused_hours ? html` <span class="tiny muted">(${t("üzrlü: {n}", { n: num(x.excused_hours) })})</span>` : ""}</td>
          <td><b>${num(x.percent)}%</b> <span class="tiny muted">/ ${num(x.limit_percent)}%</span></td>
          <td>${standBadge(x.status)}${x.as_of ? html`<div class="tiny muted">${t("{d} tarixinədək idxal", { d: fmtDate(x.as_of) })}</div>` : ""}</td>
          <td>${x.opening_id && CORRECTORS.includes(S.user.role) ? html`<button class="btn btn-ghost btn-sm" data-open="${x.opening_id}" data-u="${x.unexcused_hours}" data-e="${x.excused_hours}">${t("Qalığı düzəlt")}</button>` : ""}</td></tr>`)}
        </tbody></table></div>${list.length ? "" : html`<div class="card-b"><p class="muted" style="margin:0">${t("Bu fənndə tələbə yoxdur")}</p></div>`}`
        : html`<div class="card-b"><p class="muted" style="margin:0">${t("Tələbələrin buraxılmış saatlarını görmək üçün fənni seçin.")}</p></div>`}</div>
      ${lessons.length ? html`<div class="card mt"><div class="card-h"><h2>${ic("calendar", 17)} ${t("Fənnin dərsləri")}</h2>
        <span class="small muted">${t("Davamiyyətə düzəliş etmək və ya əvəzedici müəllim təyin etmək üçün dərsi açın")}</span></div>
        <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Fənnin dərsləri")}"><table class="table"><thead><tr><th>${t("Tarix")}</th><th>${t("Vaxt")}</th><th>${t("Növ")}</th><th>${t("Müəllim")}</th><th>${t("Vəziyyət")}</th><th></th></tr></thead><tbody>
        ${lessons.map((x) => html`<tr><td class="nowrap">${fmtDate(x.day)}</td><td class="nowrap">${x.start}–${x.end}</td><td>${x.kind || "—"}</td><td>${x.teacher || "—"}</td>
          <td>${x.status === "cancelled" ? html`<span class="badge b-red">${t("Ləğv edilib")}</span>` : x.marked ? html`<span class="badge b-green">${t("Qeyd olunub")}</span>`
            : html`<span class="badge b-amber">${t("Qeyd olunmayıb")}</span>`}</td>
          <td>${x.status !== "cancelled" ? html`<button class="btn btn-sm" data-go="/journal/lesson/${x.id}">${t("Aç")}</button>` : ""}</td></tr>`)}</tbody></table></div></div>` : ""}`);
  };
  const draw = () => ({ lessons: drawLessons, standing: drawStanding, grades: drawGrades, debts: drawDebts })[view]();
  on(el, "input", ".grade-in", (e, i) => { edits.set(`${i.dataset.s}:${i.dataset.c}`, i.value.trim()); i.classList.remove("bad"); });
  on(el, "paste", ".grade-in", (e, i) => {                  // a block copied from Excel: rows by newline, cells by tab
    const text = (e.clipboardData || window.clipboardData).getData("text");
    if (!/[\t\n]/.test(text)) return;
    e.preventDefault();
    const inputs = [...el.querySelectorAll("#g-table tbody tr")].map((tr) => [...tr.querySelectorAll(".grade-in")]);
    const r0 = inputs.findIndex((r) => r.includes(i)), c0 = inputs[r0].indexOf(i);
    text.replace(/\r/g, "").split("\n").filter((l, k, a) => l !== "" || k < a.length - 1).forEach((line, dr) => line.split("\t").forEach((v, dc) => {
      const target = (inputs[r0 + dr] || [])[c0 + dc];
      if (target) { target.value = v.trim(); edits.set(`${target.dataset.s}:${target.dataset.c}`, v.trim()); }
    }));
  });
  on(el, "click", "#g-save", (e, b) => busy(b, () => saveGrades("")));
  on(el, "click", "[data-submit]", (e, b) => submitSheet(Number(b.dataset.submit)));
  on(el, "click", "[data-fix]", (e, b) => askCorrection(Number(b.dataset.fix), Number(b.dataset.g)));
  on(el, "click", "#g-publish", (e, b) => busy(b, async () => {
    try { grid = await api.post(`/api/journal/courses/${course}/grades/publish`); toast(grid.held ? t("Ballar dərc olundu. Hələ qaytarılmamış işlərin {n} balı qaralama qaldı.", { n: grid.held }) : t("Ballar dərc olundu"), "ok"); await drawGrades(); }
    catch (err) { toast(err.message, "err"); }
  }));
  on(el, "click", "#g-log", async () => {
    let log = [];
    try { log = await api.get(`/api/journal/courses/${course}/grades/log`); } catch (err) { toast(err.message, "err"); return; }
    modal({ title: t("Dəyişiklik jurnalı"), size: "lg", body: log.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Dəyişiklik jurnalı")}"><table class="table"><thead><tr><th>${t("Tarix")}</th><th>${t("Tələbə")}</th>
        <th>${t("Komponent")}</th><th>${t("Əvvəlki bal")}</th><th>${t("Yeni bal")}</th><th>${t("Kim")}</th><th>${t("Səbəb")}</th></tr></thead><tbody>
      ${log.map((x) => html`<tr><td class="nowrap small">${fmtDateTime(x.changed_at)}</td><td>${x.student}</td><td>${x.component}</td><td>${num(x.old_score)}</td><td>${num(x.new_score)}</td>
        <td>${x.changed_by_name || "—"}</td><td class="small">${x.reason}</td></tr>`)}</tbody></table></div>`
      : html`<p class="muted" style="margin:0">${t("Dərc olunmuş bal hələ dəyişdirilməyib")}</p>` });
  });
  on(el, "click", "[data-view]", (e, b) => { view = b.dataset.view; draw(); });
  on(el, "click", "[data-go]", (e, b) => go(b.dataset.go));
  on(el, "change", "#j-course", (e, s) => { course = s.value; (view === "grades" ? drawGrades : drawStanding)(); });
  on(el, "click", "[data-open]", (e, b) => modal({ title: t("Açılış qalığının düzəlişi"), size: "sm",
    body: html`<div class="stack"><div class="row wrap">
      <div class="field"><label class="label" for="o-u">${t("Üzrsüz qayıb saatı")}</label><input class="input" id="o-u" type="number" min="0" value="${b.dataset.u}"></div>
      <div class="field"><label class="label" for="o-e">${t("Üzrlü qayıb saatı")}</label><input class="input" id="o-e" type="number" min="0" value="${b.dataset.e}"></div></div>
      <div class="field"><label class="label" for="o-why">${t("Səbəb")}</label><input class="input" id="o-why" maxlength="300"></div></div>`,
    actions: [{ label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
      try {
        await api.put(`/api/journal/openings/${b.dataset.open}`, { unexcused_hours: Number(w.querySelector("#o-u").value),
          excused_hours: Number(w.querySelector("#o-e").value), reason: w.querySelector("#o-why").value });
        toast(t("Saxlanıldı"), "ok"); drawStanding();
      } catch (err) { toast(err.message, "err"); return false; }
    } }] }));
  mount(el, loading());
  draw();
});

route("/journal/lesson/:id", async (el, p) => {
  let v;
  const marks = new Map();
  const reset = () => { marks.clear(); for (const s of v.students) marks.set(s.id, s.status || "present"); };
  const draw = () => {
    const l = v.lesson;
    const lock = (s) => s.status === "excused" && s.request_id;
    mount(el, html`${pageHead(`${l.course} · ${l.kind || ""}`, `${fmtDate(l.day)} · ${l.start}–${l.end}${l.room ? " · " + l.room : ""}${l.teacher ? " · " + l.teacher : ""}`, "",
        crumbs(fmtDate(l.day)))}
      ${l.status === "cancelled" ? html`<div class="notice warn mb">${ic("alert", 16)}<div>${t("Dərs ləğv edilib")}${l.note ? ": " + l.note : ""}</div></div>` : ""}
      ${v.before_cutover ? html`<div class="notice warn mb">${ic("alert", 16)}<div>${t("Bu dərs kəsid tarixindən əvvəldir: davamiyyəti köhnə sistemdən idxal olunur.")}</div></div>` : ""}
      ${v.reader ? html`<div class="notice info mb">${ic("info", 16)}<div>${t("Davamiyyəti yalnız görürsünüz: onu dərsin müəllimi, düzəliş müddəti bitdikdən sonra isə kafedra müdiri yazır.")}</div></div>`
        : !v.can_mark && !v.before_cutover && l.status !== "cancelled" ? html`<div class="notice warn mb">${ic("alert", 16)}<div>${v.window_open ? t("Bu dərs hələ keçirilməyib.")
        : t("Düzəliş müddəti ({n} saat) bitib: dəyişikliyi kafedra müdiri səbəb göstərməklə edir.", { n: v.edit_hours })}</div></div>` : ""}
      <div class="card"><div class="card-h wrap"><h2>${ic("users", 17)} ${t("Siyahı: {n} tələbə", { n: v.students.length })}</h2>
        ${v.can_mark ? html`<button class="btn btn-sm" id="all-present">${t("Hamısı iştirak edir")}</button>` : ""}
        ${v.can_substitute ? html`<button class="btn btn-sm btn-ghost" id="substitute">${t("Əvəzedici müəllim")}</button>` : ""}</div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Siyahı: {n} tələbə", { n: v.students.length })}"><table class="table"><thead><tr><th>${t("Tələbə")}</th><th>${t("Qrup")}</th><th>${t("Davamiyyət")}</th></tr></thead><tbody>
        ${v.students.map((s) => html`<tr><td>${s.full_name} <span class="tiny muted">${s.student_no || ""}</span>${s.source === "legacy" ? html` <span class="badge b-gray">${t("idxal")}</span>` : ""}</td>
          <td>${s.group || "—"}${s.subgroup ? " · " + s.subgroup : ""}</td>
          <td>${lock(s) ? html`<span class="badge b-blue">${MARK().excused}</span>` : v.can_mark
            ? html`<div class="seg" role="radiogroup" aria-label="${s.full_name}">${["present", "absent", "late"].map((m) => html`<button type="button" role="radio"
                aria-checked="${marks.get(s.id) === m}" class="${marks.get(s.id) === m ? "active" : ""}" data-s="${s.id}" data-m="${m}">${MARK()[m]}</button>`)}</div>`
            : html`<span>${s.status ? MARK()[s.status] : "—"}</span>`}</td></tr>`)}</tbody></table></div>
      ${v.can_mark ? html`<div class="card-b stack">${v.needs_reason ? html`<div class="field"><label class="label" for="why">${t("Düzəlişin səbəbi")}</label>
          <input class="input" id="why" maxlength="300"></div>` : ""}
        ${v.recorded ? "" : html`<p class="small muted">${t("İlk qeyd: «qayıb» və ya «gecikmə» seçilməyən hər kəs «iştirak edir» kimi yazılır.")}</p>`}
        <button class="btn btn-primary" id="save" style="align-self:flex-start">${t("Davamiyyəti saxla")}</button></div>` : ""}</div>`);
  };
  on(el, "click", "[data-m]", (e, b) => {
    marks.set(Number(b.dataset.s), b.dataset.m);
    $$(`[data-s="${b.dataset.s}"]`, el).forEach((x) => { const sel = x.dataset.m === b.dataset.m; x.classList.toggle("active", sel); x.setAttribute("aria-checked", sel); });
  });
  on(el, "click", "#all-present", () => { for (const k of marks.keys()) marks.set(k, "present"); draw(); });
  // Only the students whose mark differs from the stored one are sent (Task 49, V8); a lesson's first save says
  // «everyone else was here» explicitly, with their number, which the server checks.
  const body0 = () => {
    if (v.recorded) return { marks: Object.fromEntries(v.students.filter((s) => marks.get(s.id) !== s.status).map((s) => [s.id, marks.get(s.id)])) };
    const named = Object.fromEntries([...marks].filter(([, m]) => m !== "present"));
    return { marks: named, all_present: v.students.length - Object.keys(named).length };
  };
  on(el, "click", "#save", async (e, b) => {
    const body = body0();
    const why = $("#why", el);
    if (why) body.reason = why.value;
    b.disabled = true;
    try { v = await api.put(`/api/journal/lessons/${p.id}/attendance`, body); reset(); toast(t("Davamiyyət saxlanıldı"), "ok"); draw(); }
    catch (err) { toast(err.message, "err"); b.disabled = false; }
  });
  on(el, "click", "#substitute", async () => {
    let teachers = [];
    try {
      teachers = (await Promise.all(["teacher", "dept_head"].map((r) => api.all(`/api/directory/users?role=${r}&active=1`)))).flat();
    } catch (err) { toast(err.message, "err"); return; }
    modal({ title: t("Əvəzedici müəllim"), size: "sm", body: html`<div class="stack">
        <div class="field"><label class="label" for="sub-t">${t("Müəllim")}</label><select class="input" id="sub-t">${teachers.map((x) => html`<option value="${x.id}">${x.full_name}</option>`)}</select></div>
        <div class="field"><label class="label" for="sub-why">${t("Səbəb")}</label><input class="input" id="sub-why" maxlength="300"></div></div>`,
      actions: [{ label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
        try { v = await api.post(`/api/journal/lessons/${p.id}/teacher`, { teacher_id: Number(w.querySelector("#sub-t").value), reason: w.querySelector("#sub-why").value });
          reset(); toast(t("Saxlanıldı"), "ok"); draw(); }
        catch (err) { toast(err.message, "err"); return false; }
      } }] });
  });
  mount(el, loading());
  try { v = await api.get(`/api/journal/lessons/${p.id}`); } catch (err) { mount(el, failed(err.message)); return; }
  reset();
  draw();
});
