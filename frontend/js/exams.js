// Exams of a course (Task 26): the teacher sets an exam (window in local time, duration, plan over the exam question
// pool), opens it (the roster is drawn from the journal's admission), follows the attempts and closes it (grading).
import { api, html, mount, on, ic, toast, modal, confirmBox, fmtDateTime, empty, t, go, route, pageHead, loading, failed, S } from "./core.js";
import { HOME } from "./shell.js";
import { sheetBadge } from "./journal.js";

const KIND = () => ({ main: t("Əsas"), retake: t("Təkrar imtahan"), individual: t("Fərdi vaxt") });
const STATUS = () => ({ draft: [t("Qaralama"), "b-gray"], open: [t("Açıq"), "b-green"], closed: [t("Bağlanıb"), "b-blue"], released: [t("Açıqlanıb"), "b-navy"] });
const ROSTER = () => ({ eligible: [t("Buraxılıb"), "b-green"], excluded: [t("Buraxılmayıb"), "b-red"], exception: [t("İstisna qaydasında"), "b-amber"] });
const badge = (map, k) => { const [l, c] = map()[k] || [k, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };

export async function teacherExams(tgt, c) {
  let list;
  try { list = await api.get(`/api/courses/${c.id}/exams`); } catch (err) { mount(tgt, html`<div class="card pad">${err.message}</div>`); return; }
  mount(tgt, html`<div class="card"><div class="card-h wrap"><h2>${ic("shield", 17)} ${t("İmtahanlar")}</h2>
      <button class="btn btn-primary btn-sm" id="ex-new">${ic("plus", 15)} ${t("Yeni imtahan")}</button></div>
    ${list.length ? html`<div class="table-wrap"><table class="table"><thead><tr><th>${t("İmtahan")}</th><th>${t("Keçirilmə vaxtı")}</th><th>${t("Müddət")}</th>
      <th>${t("Status")}</th><th></th></tr></thead><tbody>
      ${list.map((e) => html`<tr><td><b class="small">${e.title}</b><div class="tiny muted">${KIND()[e.kind] || e.kind}</div></td>
        <td class="small nowrap">${fmtDateTime(e.opens_at)} – ${fmtDateTime(e.closes_at)}</td><td>${t("{n} dəq.", { n: e.duration_min })}</td>
        <td>${badge(STATUS, e.status)}</td><td class="nowrap"><button class="btn btn-sm" data-manage="${e.id}">${t("Bax")}</button>
        ${e.status === "draft" ? html`<button class="btn btn-sm btn-primary" data-open="${e.id}">${t("İmtahanı aç")}</button>` : ""}
        ${e.status === "open" ? html`<button class="btn btn-sm" data-close="${e.id}">${t("Bağla və qiymətləndir")}</button>` : ""}
        ${e.status === "closed" ? html`<button class="btn btn-sm btn-primary" data-release="${e.id}">${t("Nəticəni açıqla")}</button>` : ""}
        ${e.status === "closed" || e.status === "released" ? html`<button class="btn btn-sm" data-results="${e.id}">${t("Nəticələr")}</button>
          <button class="btn btn-sm" data-analysis="${e.id}">${t("Təhlil")}</button>` : ""}</td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("shield", t("Hələ imtahan yoxdur"), t("İmtahan yalnız «imtahan sualı» kimi təsdiqlənmiş suallardan tərtib olunur: bu suallar məşqdə, tutorda və testlərdə istifadə edilmir."))}</div>`}</div>`);
  if (tgt.dataset.examsWired) return;      // a re-render keeps the handlers it has: one click, one request (WALK-INT-6)
  tgt.dataset.examsWired = "1";
  on(tgt, "click", "#ex-new", async () => {
    // the course's published syllabus names the exam and says what it weighs and assesses (plan A12); no syllabus, no defaults
    let d = null;
    try { d = (await api.get(`/api/courses/${c.id}/exam-defaults`)).defaults; } catch { /* the form starts empty */ }
    modal({ title: t("Yeni imtahan"), size: "lg", body: html`<div class="stack">
      ${d ? html`<div class="notice" data-exam-defaults>${ic("layers", 16)}<div class="stack sm">
        <div class="small">${t("Dərc olunmuş sillabusa görə: «{name}», çəkisi {weight} bal.", { name: d.title, weight: d.weight })}</div>
        ${d.outcomes.length ? html`<div class="small">${t("Qiymətləndirdiyi nəticələr")}:</div><ul class="small" style="margin:0">${d.outcomes.map((o) => html`<li><b>${o.id}</b> ${o.text}</li>`)}</ul>` : ""}
        <div class="tiny muted">${t("Müddəti, formanı və sual planını sillabus müəyyən etmir: onları siz təyin edirsiniz.")}</div></div></div>` : ""}
      <div class="field"><label class="label" for="ex-title">${t("Ad")}</label><input class="input" id="ex-title" maxlength="200" value="${d ? d.title : ""}"></div>
      <div class="row wrap"><div class="field"><label class="label" for="ex-kind">${t("Növ")}</label><select class="input" id="ex-kind">${Object.entries(KIND()).map(([k, l]) => html`<option value="${k}">${l}</option>`)}</select></div>
        <div class="field"><label class="label" for="ex-day">${t("Tarix")}</label><input class="input" id="ex-day" type="date"></div>
        <div class="field"><label class="label" for="ex-start">${t("Başlanğıc")}</label><input class="input" id="ex-start" type="time" value="10:00"></div>
        <div class="field"><label class="label" for="ex-end">${t("Son")}</label><input class="input" id="ex-end" type="time" value="12:00"></div>
        <div class="field"><label class="label" for="ex-dur">${t("Müddət, dəq.")}</label><input class="input" id="ex-dur" type="number" min="5" value="90"></div></div>
      <div class="field"><label class="label" for="ex-plan">${t("Plan: hər sətirdə «çətinlik; mövzu; say» (boş xana istənilən dəyər deməkdir)")}</label>
        <textarea class="input" id="ex-plan" rows="3" placeholder="${`${t("Asan")};;10\n${t("Orta çətinlik")};Om qanunu;5`}"></textarea></div>
      <div class="field"><label class="label" for="ex-prot">${t("Qoruma")}</label><select class="input" id="ex-prot">
        <option value="open">${t("Adi brauzer (portal)")}</option><option value="seb">${t("Safe Exam Browser məcburidir")}</option></select></div>
      <div class="field"><label class="label" for="ex-cidrs">${t("Şəbəkə siyahısı: imtahan otağının ünvan blokları, vergüllə (boş: hər yerdən)")}</label>
        <input class="input mono" id="ex-cidrs" placeholder="10.20.30.0/24"></div>
      <div class="tiny muted">${t("Vaxt universitetin saat qurşağı üzrə göstərilir. Hər tələbə öz variantını alır; son vaxtı server saatı müəyyən edir.")}</div></div>`,
    actions: [{ label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
      const plan = w.querySelector("#ex-plan").value.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
        const [difficulty, topic, count] = l.split(";").map((x) => (x || "").trim());
        return { difficulty: difficulty || null, topic: topic || null, count: Number(count) };
      });
      try {
        await api.post(`/api/courses/${c.id}/exams`, { title: w.querySelector("#ex-title").value, kind: w.querySelector("#ex-kind").value,
          day: w.querySelector("#ex-day").value, start: w.querySelector("#ex-start").value, end: w.querySelector("#ex-end").value,
          duration_min: Number(w.querySelector("#ex-dur").value), plan,
          allowed_cidrs: w.querySelector("#ex-cidrs").value.split(/[\s,]+/).filter(Boolean), protection: w.querySelector("#ex-prot").value });
        toast(t("Saxlanıldı"), "ok"); teacherExams(tgt, c);
      } catch (err) { toast(err.message, "err"); return false; }
    } }] });
  });
  on(tgt, "click", "[data-open]", async (e, b) => {
    if (!await confirmBox(t("İmtahan açılsın?"), t("Tələbələrin siyahısı indi jurnal əsasında bir dəfə tərtib olunacaq: qayıb həddini aşan tələbə imtahana buraxılmayacaq."), t("İmtahanı aç"))) return;
    try { await api.post(`/api/exams/${b.dataset.open}/open`); toast(t("İmtahan açıldı: siyahı jurnal əsasında tərtib edildi"), "ok"); teacherExams(tgt, c); }
    catch (err) { toast(err.message, "err"); }
  });
  on(tgt, "click", "[data-close]", async (e, b) => {
    if (!await confirmBox(t("İmtahan bağlansın?"), t("Davam edən cəhdlər təslim olunmuş sayılacaq, bütün işlər qiymətləndiriləcək və protokol veriləcək. Bağlanmış imtahan yenidən açılmır."), t("Bağla və qiymətləndir"), true)) return;
    try { await api.post(`/api/exams/${b.dataset.close}/close`); toast(t("İmtahan bağlandı və qiymətləndirildi"), "ok"); teacherExams(tgt, c); }
    catch (err) { toast(err.message, "err"); }
  });
  on(tgt, "click", "[data-release]", async (e, b) => {
    if (!confirm(t("Ballar jurnalın imtahan sütununa yazılacaq və tələbələrə görünəcək. Açıqlayaq?"))) return;
    try { await api.post(`/api/exams/${b.dataset.release}/release`); toast(t("Nəticə açıqlandı: ballar jurnalda"), "ok"); teacherExams(tgt, c); }
    catch (err) { toast(err.message, "err"); }
  });
  on(tgt, "click", "[data-results]", async (e, b) => {
    let r;
    const eid = Number(b.dataset.results);
    try { r = await api.get(`/api/exams/${eid}/results`); } catch (err) { toast(err.message, "err"); return; }
    // Task 49 (I-13): before the group's statement is closed the teacher grades a released score again here, with a reason
    const w = modal({ title: `${r.exam.title} · ${t("Nəticələr")}`, size: "lg", body: resultsTable(r, r.released
      ? (x) => (x.raw == null ? "" : html`<button class="btn btn-ghost btn-sm" data-regrade="${x.student_id}">${t("Yenidən qiymətləndir")}</button>`) : null) });
    on(w.el, "click", "[data-regrade]", (ev, d) => {
      const x = r.rows.find((y) => y.student_id === Number(d.dataset.regrade));
      modal({ title: `${t("Yenidən qiymətləndir")} · ${x.full_name}`, size: "sm", body: html`<div class="stack">
          <div class="field"><label class="label" for="rg-score">${t("Yeni imtahan balı (0–{max})", { max: r.exam_max })}</label>
            <input class="input" id="rg-score" type="number" min="0" max="${r.exam_max}" step="0.1" value="${x.points ?? ""}"></div>
          <div class="field"><label class="label" for="rg-reason">${t("Səbəb (ən azı 10 simvol)")}</label><textarea class="input" id="rg-reason" rows="2" maxlength="300"></textarea></div></div>`,
        actions: [{ label: t("Saxla"), cls: "btn-primary", onClick: async (m) => {
          try {
            await api.post(`/api/exams/${eid}/scores/${x.student_id}/regrade`, { score: Number(m.querySelector("#rg-score").value),
              reason: m.querySelector("#rg-reason").value });
            toast(t("Saxlanıldı: dəyişiklik imtahan və qiymət jurnallarındadır"), "ok"); w.close();
          } catch (err) { toast(err.message, "err"); return false; }
        } }] });
    });
  });
  on(tgt, "click", "[data-analysis]", async (e, b) => {
    let a;
    try { a = await api.get(`/api/exams/${b.dataset.analysis}/analysis`); } catch (err) { toast(err.message, "err"); return; }
    modal({ title: `${a.exam.title} · ${t("Təhlil")}`, size: "lg", body: html`<div class="stack">
      <h3 style="margin:0;font-size:1em">${t("Suallar: ən çətinindən başlayaraq")}</h3>
      <div class="table-wrap"><table class="table"><thead><tr><th>${t("Sual")}</th><th>${t("Cavab verən")}</th><th>${t("Düzgün")}</th><th>${t("Ən çox verilən səhv cavablar")}</th></tr></thead><tbody>
        ${a.questions.map((q) => html`<tr><td class="small">${q.text}</td><td>${q.answered}</td><td>${q.rate == null ? "—" : `${Math.round(q.rate * 100)}%`}</td>
          <td class="small mono">${q.wrong.map((w) => `${w.value} × ${w.n}`).join(", ") || "—"}</td></tr>`)}</tbody></table></div>
      <h3 style="margin:0;font-size:1em">${t("Eyni səhv cavablar")}</h3>
      <p class="tiny muted" style="margin:0">${t("Bu siyahını yalnız müəllim görür. Siyahı hökm deyil, yalnız diqqət yetirilməli cütləri göstərir.")}</p>
      ${a.pairs.length ? html`<div class="list">${a.pairs.map((p) => html`<div class="list-item"><div class="grow small">${p.a_name} · ${p.b_name}</div>
        <span class="badge b-amber">${t("{n} eyni səhv", { n: p.same })}</span></div>`)}</div>` : html`<p class="small muted" style="margin:0">${t("Belə cüt yoxdur")}</p>`}</div>` });
  });
  on(tgt, "click", "[data-manage]", async (e, b) => {
    let m;
    try { m = await api.get(`/api/exams/${b.dataset.manage}/manage`); } catch (err) { toast(err.message, "err"); return; }
    const att = Object.fromEntries(m.attempts.map((a) => [a.student_id, a]));
    const w = modal({ title: m.exam.title, size: "lg", body: html`<div class="stack">
      <div class="row wrap"><div class="small muted grow">${t("Sual bankında {n} imtahan sualı", { n: m.pool })} · ${badge(STATUS, m.exam.status)}
        · ${m.exam.allowed_cidrs.length ? t("Şəbəkə: {list}", { list: m.exam.allowed_cidrs.join(", ") }) : t("Şəbəkə məhdudiyyəti yoxdur")}</div>
        ${m.exam.status === "open" ? html`<button class="btn btn-sm btn-primary" id="ex-board">${ic("eye", 14)} ${t("Lövhə")}</button>` : ""}
        ${m.exam.protocol_id ? html`<button class="btn btn-sm" data-doc="${m.exam.protocol_id}">${ic("qr", 14)} ${t("Protokol")}</button>` : ""}</div>
      ${m.exam.seb ? html`<div class="card pad stack" style="margin:0"><b class="small">${ic("shield", 14)} Safe Exam Browser</b>
        <div class="tiny muted">${t("Tələbə imtahana SEB vasitəsilə daxil olur. Çıxış parolu nəzarətçidə saxlanılır.")}</div>
        <div class="row wrap small"><span>${t("Çıxış parolu")}: <b class="mono">${m.exam.seb.quit_password}</b></span>
          <a class="btn btn-sm" href="${m.exam.seb.download}">${t("Konfiqurasiyanı yüklə")}</a></div>
        <div class="tiny muted mono" style="word-break:break-all">Config Key: ${m.exam.seb.key}</div></div>` : ""}
      <div class="field"><label class="label" for="ex-proctors">${t("Nəzarətçilər: istifadəçi adları, vergüllə")}</label>
        <div class="row"><input class="input grow mono" id="ex-proctors" value="${m.proctors.map((x) => x.username).join(", ")}">
        <button class="btn btn-sm" id="ex-proctors-save">${t("Saxla")}</button></div></div>
      ${m.roster.length ? html`<div class="table-wrap"><table class="table"><thead><tr><th>${t("Tələbə")}</th><th>${t("Siyahı")}</th><th>${t("Cəhd")}</th><th>${t("Bal")}</th></tr></thead><tbody>
        ${m.roster.map((r) => html`<tr><td>${r.full_name} <span class="tiny muted">${r.student_no || ""}</span></td><td>${badge(ROSTER, r.status)}${r.reason ? html`<div class="tiny muted">${r.reason}</div>` : ""}</td>
          <td class="small">${att[r.student_id] ? att[r.student_id].status : "—"}${att[r.student_id] && att[r.student_id].auto ? html` <span class="badge b-amber">${t("avtomatik")}</span>` : ""}</td>
          <td>${att[r.student_id] && att[r.student_id].score != null ? `${att[r.student_id].score} / ${att[r.student_id].max_score}` : "—"}</td></tr>`)}</tbody></table></div>`
        : html`<p class="small muted" style="margin:0">${t("Siyahı imtahan açıldıqda jurnal əsasında tərtib edilir.")}</p>`}</div>` });
    const box = w.el;
    const board = box.querySelector("#ex-board");
    if (board) board.onclick = () => { w.close(); go(`/proctor/${m.exam.id}`); };
    on(box, "click", "[data-doc]", (ev, d) => openDoc(d.dataset.doc));
    box.querySelector("#ex-proctors-save").onclick = async () => {
      try {
        await api.put(`/api/exams/${m.exam.id}/proctors`, { usernames: box.querySelector("#ex-proctors").value.split(/[\s,]+/).filter(Boolean) });
        toast(t("Saxlanıldı"), "ok");
      } catch (err) { toast(err.message, "err"); }
    };
  });
}

// A student's exams of a course (Task 27): an open one is entered here; the exam page opens in an exam-only session
// (every other session of the student ends).
export async function studentExams(box, c) {
  let list;
  try { list = await api.get(`/api/courses/${c.id}/exams`); } catch (err) { mount(box, failed(err.message)); return; }   // never an empty box (SF-16)
  if (!list.length) return;
  mount(box, html`<div class="card"><div class="card-h"><h2>${ic("shield", 17)} ${t("İmtahanlar")}</h2></div><div class="card-b list">
    ${list.map((e) => html`<div class="list-item"><div class="grow"><b class="small">${e.title}</b>
        <div class="tiny muted">${fmtDateTime(e.opens_at)} – ${fmtDateTime(e.closes_at)} · ${t("{n} dəq.", { n: e.duration_min })}</div>
        ${e.seb_link ? html`<div class="tiny">${t("Bu imtahan yalnız Safe Exam Browser-də açılır.")} <a href="${e.seb_link}">${t("SEB-də aç")}</a></div>` : ""}
        ${e.roster === "excluded" ? html`<div class="tiny" style="color:var(--red)">${t("Davamiyyət həddi keçildiyi üçün imtahana buraxılmırsınız. Dekanlığa müraciət edin.")}</div>` : ""}</div>
      ${e.status === "open" && e.roster !== "excluded" && e.attempt !== "submitted" && e.attempt !== "graded"
        ? html`<button class="btn btn-sm btn-primary" data-enter="${e.id}">${ic("shield", 14)} ${e.attempt ? t("Davam et") : t("İmtahana daxil ol")}</button>`
        : html`${badge(STATUS, e.attempt === "submitted" || e.attempt === "graded" ? "closed" : e.status)}`}</div>`)}</div></div>`);
  on(box, "click", "[data-enter]", async (e, b) => {
    if (!confirm(t("İmtahan səhifəsi açılacaq və bu brauzerdəki digər girişləriniz bağlanacaq. Davam edək?"))) return;
    try { const r = await api.post(`/api/exams/${b.dataset.enter}/enter`); location.href = r.url; }
    catch (err) { toast(err.message, "err"); }
  });
}

const RESULT = () => ({ passed: [t("keçdi"), "b-green"], exam_min: [t("imtahan < minimum"), "b-red"], pass_mark: [t("cəm < keçid"), "b-red"],
  not_admitted: [t("buraxılmayıb"), "b-gray"], absent: [t("gəlməyib"), "b-gray"] });
const num = (v) => (v == null ? "—" : String(v));

async function openDoc(id) {
  try { const r = await api.post(`/api/documents/${id}/link`); window.open(r.url, "_blank", "noopener"); }
  catch (err) { toast(err.message, "err"); }
}

// A released exam's results (Task 30): raw score, the points in the journal, semester, total, letter and status.
function resultsTable(r, act) {
  return html`<div class="table-wrap"><table class="table"><thead><tr><th>${t("Tələbə")}</th><th>${t("Qrup")}</th><th>${t("Xam bal")}</th>
    <th>${t("İmtahan")}</th><th>${t("Semestr")}</th><th>${t("Cəm")}</th><th>${t("Qiymət")}</th><th>${t("Nəticə")}</th>${act ? html`<th></th>` : ""}</tr></thead><tbody>
    ${r.rows.map((x) => html`<tr><td>${x.full_name} <span class="tiny muted">${x.student_no || ""}</span></td><td class="small">${x.group_name || "—"}</td>
      <td>${x.raw == null ? "—" : `${x.raw} / ${x.raw_max}`}</td><td>${num(x.points)}</td><td>${num(x.semester)}</td><td>${num(x.total)}</td><td>${x.letter || "—"}</td>
      <td>${badge(RESULT, x.status)}</td>${act ? html`<td>${act(x)}</td>` : ""}</tr>`)}</tbody></table></div>`;
}

// The dean's office (Task 30): released exams; each group's statement the teacher submitted is closed here (a QR
// document); after that a score changes only by a correction (Task 49: the dean's office and the academic office).
route("/office/exams", async (el) => {
  mount(el, loading());
  const reader = S.user.role !== "office";             // only the faculty's dean's office closes a statement (Task 49)
  let list, out;
  try { [list, out] = await Promise.all([api.get("/api/exam-statements"), S.user.role === "admin" ? [] : api.get("/api/exam-exclusions")]); }
  catch (err) { return mount(el, failed(err.message)); }
  const crumbs = [[t("Əsas"), HOME[S.user.role] || "/"], [t("Nəticəsi açıqlanmış imtahanlar")]];
  mount(el, html`${pageHead(t("Nəticəsi açıqlanmış imtahanlar"), reader ? t("Qrupların cədvəllərini fakültənin dekanlığı bağlayır; burada onların vəziyyətinə və nəticələrə baxılır.")
      : t("Müəllimin təhvil verdiyi qrup cədvəlini bağlayın; bundan sonra bal yalnız düzəliş sorğusu ilə dəyişir."), "", crumbs)}
    ${out.length ? html`<div class="card mb" id="ex-out"><div class="card-h"><h2>${ic("shield", 17)} ${t("Açıq imtahana buraxılmayan tələbələr")}</h2></div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Açıq imtahana buraxılmayan tələbələr")}"><table class="table"><thead><tr><th>${t("Tələbə")}</th><th>${t("Qrup")}</th><th>${t("İmtahan")}</th><th>${t("Keçirilmə vaxtı")}</th><th></th></tr></thead><tbody>
      ${out.map((r, i) => html`<tr><td>${r.full_name} <span class="tiny muted">${r.student_no || ""}</span></td><td class="small">${r.group_name || "—"}</td>
        <td class="small">${r.title}<div class="tiny muted">${r.course_code} · ${r.course_name}</div></td><td class="small nowrap">${fmtDateTime(r.opens_at)} – ${fmtDateTime(r.closes_at)}</td>
        <td><button class="btn btn-sm" data-admit="${i}">${t("İstisna ver")}</button></td></tr>`)}</tbody></table></div></div>` : ""}
    <div class="card">${list.length ? html`<div class="table-wrap"><table class="table"><thead><tr><th>${t("İmtahan")}</th><th>${t("Fənn")}</th>
      <th>${t("Bağlanmış cədvəl")}</th><th></th></tr></thead><tbody>${list.map((e) => html`<tr><td><b class="small">${e.title}</b></td>
      <td class="small">${e.course_code} · ${e.course_name}</td><td>${e.closed} / ${e.groups}</td>
      <td><button class="btn btn-sm" data-groups="${e.id}">${t("Qruplar")}</button></td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("qr", t("Nəticəsi açıqlanmış imtahan yoxdur"), t("Müəllim nəticəni açıqladıqda imtahan burada görünür."))}</div>`}</div>`);
  const groups = async (eid) => {
    let st, res;
    try { [st, res] = await Promise.all([api.get(`/api/exams/${eid}/statements`), api.get(`/api/exams/${eid}/results`)]); } catch (err) { toast(err.message, "err"); return; }
    const w = modal({ title: st.exam.title, size: "lg", body: html`<div class="stack">
      <div class="list">${st.groups.map((g) => html`<div class="list-item"><div class="grow"><b class="small">${g.group_name}</b>
        <div class="tiny muted">${t("{n} tələbə", { n: g.students })}${g.closed ? ` · ${g.reg_no}` : ""}</div></div>
        ${g.closed ? html`<button class="btn btn-sm" data-doc="${g.document_id}">${ic("qr", 14)} ${t("Cədvəlin sənədi")}</button>`
          : !reader && g.status === "submitted" ? html`<button class="btn btn-sm btn-primary" data-close-group="${g.group_id}">${t("Cədvəli bağla")}</button>`
          : sheetBadge(g.status)}</div>`)}</div>
      ${resultsTable(res)}</div>` });
    on(w.el, "click", "[data-doc]", (ev, d) => openDoc(d.dataset.doc));
    on(w.el, "click", "[data-close-group]", async (ev, b) => {
      if (!confirm(t("Cədvəl bağlanacaq və QR kodlu sənəd kimi veriləcək. Bundan sonra bal yalnız düzəliş sorğusu ilə dəyişir. Davam edək?"))) return;
      try { await api.post(`/api/exams/${eid}/statements/${b.dataset.closeGroup}/close`); toast(t("Cədvəl bağlandı"), "ok"); w.close(); groups(eid); }
      catch (err) { toast(err.message, "err"); }
    });
  };
  on(el, "click", "[data-groups]", (e, b) => groups(Number(b.dataset.groups)));
  on(el, "click", "[data-admit]", (e, b) => {
    const r = out[Number(b.dataset.admit)];
    modal({ title: `${t("İstisna ver")} · ${r.full_name}`, size: "sm", body: html`<div class="stack">
        <p class="small" style="margin:0">${t("Tələbə qayıb həddini aşsa da, «{title}» imtahanına buraxılacaq. Səbəb imtahan jurnalında və audit jurnalında qalır.", { title: r.title })}</p>
        <div class="field"><label class="label" for="ad-reason">${t("Səbəb")}</label><textarea class="input" id="ad-reason" rows="2" maxlength="300"></textarea></div></div>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("İstisna ver"), cls: "btn-primary", onClick: async (w) => {
        try {
          await api.post(`/api/exams/${r.exam_id}/roster/${r.student_id}/exception`, { reason: w.querySelector("#ad-reason").value });
          toast(t("Tələbə imtahana buraxıldı"), "ok"); go(location.hash.slice(1));
        } catch (err) { toast(err.message, "err"); return false; }
      } }] });
  });
});
