import { api, html, raw, mount, on, ic, toast, modal, route, go, S, pageHead, fmtDate, fmtDateTime, ring, progress, loading, failed, empty,
  infoTip, confirmBox, sparkline, lineChart, barChart, cnt, num, t, LANG, $, $$, registerTour, currentPath } from "./core.js";
import { stat } from "./student.js";
import { HOME, roleName } from "./shell.js";
import { feedbackSummaryCard } from "./support.js";
import { achievementsTeaser } from "./achievements.js";
import { radarLeaderCard } from "./radar.js";

const COL = { wau_student: "#2b5aa8", wau_teacher: "#1a2355", journal: "#0e9f6e", request_hours: "#0e8aa8", request_sla: "#0e8aa8", cited: "#5a9bd3",
  exams: "#c27803", academy: "#ee7c7e" };
// A tile is measured by the server (Task 39): value (null: nothing to measure in its period), unit, target, period.
const unitText = (k) => (k.unit === "pct" ? "%" : k.unit === "hours" ? " " + t("saat") : "");
const kpiValue = (k) => (k.value == null ? "—" : cnt(k.value, { dec: k.unit === "count" ? 0 : 1, suffix: unitText(k) }));
const kpiTarget = (k) => `${k.lower ? "≤" : "≥"} ${num(k.target)}${unitText(k)}`;
const period = (r) => (r.from ? `${fmtDate(r.from)} – ${fmtDate(r.to)}` : t("{date} tarixinədək", { date: fmtDate(r.to) }));
const zeros = (xs) => xs.map((v) => v ?? 0);
const ROLE_NAMES = { student: t("Tələbələr"), teacher: t("Müəllimlər"), dept_head: t("Kafedra müdirləri"), office: t("Dekanlıq"),
  academic_office: t("Tədris hissəsi"), proctor: t("Nəzarətçilər"), leader: t("Rəhbərlik"), admin: t("Administratorlar"), api: "API" };

// ---------------------------------------------------------------- leadership dashboard
route("/leader", async (el) => {
  mount(el, loading());
  let a;
  try { a = await api.get("/api/analytics"); } catch (err) { mount(el, failed(err.message)); return; }
  const kpi = Object.fromEntries(a.kpis.map((k) => [k.key, k]));
  mount(el, html`
    ${pageHead(t("Pilot idarə paneli"), t("{faculty} · {courses} fənn · {students} tələbə · {teachers} müəllim",
        { faculty: S.app.faculty.name, courses: a.courses.length, students: a.totals.students, teachers: a.totals.teachers }),
      html`<span class="demo-banner">${t("Pilot ssenarisi")}</span><button class="btn" id="print">${ic("printer", 15)} ${t("Hesabatı çap et")}</button>`,
      [[t("Rəhbərlik"), "/leader"], [t("Pilot idarə paneli")]],
      { info: t("Hər göstərici verilənlər bazasındakı qeydlər əsasında hesablanır: tərifi kartdakı ⓘ işarəsində, zaman aralığı isə kartın aşağı hissəsində göstərilir. Hədəflər universitetin rəqəmsallaşma proqramına uyğundur.") })}
    <div class="grid g-4" id="kpis">${a.kpis.map((k) => html`<div class="card kpi"><div class="kpi-top"><span class="kpi-l">${k.label} ${infoTip(k.definition)}</span>
      ${k.ok == null ? "" : html`<span class="badge ${k.ok ? "b-green" : "b-amber"}">${k.ok ? t("Hədəfə çatılıb") : t("İcrada")}</span>`}</div>
      <div class="row between"><span class="kpi-v">${kpiValue(k)}</span>${sparkline(zeros(k.series), COL[k.key], 96, 34)}</div>
      <span class="kpi-t">${k.target == null ? "" : `${t("Hədəf")}: ${kpiTarget(k)} · `}${period(k.range)}</span></div>`)}</div>
    <div id="leader-radar-slot"></div>

    <div class="grid g-12 mt">
      <div class="card"><div class="card-h"><h3>${ic("users", 17)} ${t("Həftəlik aktiv istifadəçilər")}</h3>
        <div class="row small"><span class="dot" style="background:#2b5aa8;box-shadow:none"></span>${t("Tələbələr")}
          <span class="dot" style="background:#1a2355;box-shadow:none;margin-left:8px"></span>${t("Müəllimlər")}</div></div>
        <div class="card-b">${lineChart({ labels: a.labels, series: [{ name: t("Tələbələr"), values: zeros(a.wau_students), color: "#2b5aa8" }, { name: t("Müəllimlər"), values: zeros(a.wau_teachers), color: "#1a2355" }],
          suffix: "%", target: { value: kpi.wau_student.target, label: t("Hədəf {n}%", { n: kpi.wau_student.target }) }, max: 100, label: t("Həftəlik aktiv istifadəçilər, %") })}
          <div class="small muted mt-sm">${t("Son 7 gün, rol üzrə")}: ${a.active_by_role.length ? a.active_by_role.map((r) => `${ROLE_NAMES[r.role] || r.role} ${num(r.n)}`).join(" · ") : "—"}</div></div></div>
      <div class="card"><div class="card-h"><h3>${ic("sparkles", 17)} ${t("AI keyfiyyəti")}</h3>${infoTip(t("Mənbəli cavablar — AI-ın fənn materialına istinad etdiyi cavabların payı. Faydalı rəylər — tələbələrin müsbət qiymətləndirdiyi cavablar."))}</div>
        <div class="card-b">
          <div class="row" style="justify-content:space-around">${ring(a.ai.cited_rate || 0, 112, "#2b5aa8", a.ai.cited_rate == null ? "—" : num(a.ai.cited_rate, 1) + "%")}${ring(a.ai.positive_rate || 0, 112, "#0e9f6e", a.ai.positive_rate == null ? "—" : a.ai.positive_rate + "%")}</div>
          <div class="row small muted" style="justify-content:space-around;margin-top:6px"><span>${t("Mənbəli cavablar")}</span><span>${t("Faydalı rəylər")}</span></div><div class="divider"></div>
          <div class="row between small"><span class="muted">${t("AI cavabları (cəmi)")}</span><b>${cnt(a.ai.messages)}</b></div>
          <div class="row between small mt-sm"><span class="muted">${t("Təsdiqlənmiş sual bankı")}</span><b>${cnt(a.totals.questions_bank)}</b></div></div></div></div>

    <div class="grid g-4 mt">
      ${stat("grid", "ic-blue", cnt(a.totals.requests), t("Onlayn müraciət"), "/office")}
      ${stat("qr", "ic-green", cnt(a.totals.documents), t("QR kodlu sənəd"), "/office/registry")}
      ${stat("calcheck", "ic-coral", html`${num(a.attendance.rate, 1)}%`, t("Davamiyyət · {n} üzrlü qayıb", { n: a.attendance.excused }))}
      ${stat("cap", "ic-violet", cnt(a.totals.academy_hours, { suffix: " " + t("saat") }), t("Müəllim təlimi · {n} sertifikat", { n: a.totals.certificates }))}</div>

    <div class="grid g-2 mt">
      <div class="card"><div class="card-h"><h3>${ic("message", 17)} ${t("Tutor sualları (həftəlik)")}</h3></div><div class="card-b">${barChart({ labels: a.labels, values: a.tutor_questions, color: "#2b5aa8", label: t("Tutor sualları, həftəlik") })}</div></div>
      <div class="card"><div class="card-h"><h3>${ic("file", 17)} ${t("Müraciətin orta icra müddəti, saat")}</h3></div><div class="card-b">${lineChart({ labels: a.labels, series: [{ name: t("Saat"), values: zeros(a.request_hours), color: "#0e8aa8" }], target: { value: kpi.request_hours.target, label: t("Hədəf {n} saat", { n: kpi.request_hours.target }) }, label: t("Müraciətin orta icra müddəti, saat") })}</div></div></div>

    <div class="grid g-2 mt">
      <div class="card"><div class="card-h"><h3>${ic("grid", 17)} ${t("E-xidmətlər üzrə müraciətlər")}</h3></div><div class="card-b">${a.requests_by_type.length ? a.requests_by_type.map((r) => html`<div class="bar-row"><span class="ellipsis small" title="${r.name}">${r.name}</span>
        ${progress((100 * r.n) / Math.max(1, a.requests_by_type[0].n), "", r.name)}<b class="right small">${cnt(r.n)}</b></div>`) : empty("grid", t("Hələ müraciət yoxdur"))}</div></div>
      <div class="card"><div class="card-h"><h3>${ic("news", 17)} ${t("Ən çox oxunan xəbərlər")}</h3><a class="small" href="#/staff/news">${t("İdarə et")} ${ic("arrow", 13)}</a></div>
        <div class="card-b list">${a.news.length ? a.news.map((n) => html`<a class="list-item click" href="#/news/${n.id}"><div class="grow"><b class="small">${n.title}</b></div>
          <span class="badge b-gray">${ic("eye", 11)} ${cnt(n.reads)}</span>${n.rsvp ? html`<span class="badge b-coral">${t("{n} qeydiyyat", { n: n.rsvp })}</span>` : ""}</a>`) : empty("news", t("Hələ xəbər dərc edilməyib"), "", { label: t("Xəbər dərc et"), go: "/staff/news?new=1", icon: "megaphone" })}</div></div></div>

    <div class="grid g-12 mt">
      <div class="card"><div class="card-h"><h3>${ic("book", 17)} ${t("Fənlər üzrə")}</h3></div><div class="table-wrap" tabindex="0" role="region" aria-label="${t("Fənlər üzrə")}"><table class="table"><thead><tr><th>${t("Fənn")}</th><th>${t("Tutor sualları")}</th><th>${t("Test orta balı")}</th><th>${t("Davamiyyət")}</th><th>${t("Faydalı cavab")}</th><th>${t("Mənbəsiz")}</th></tr></thead><tbody>
        ${a.courses.map((c) => html`<tr><td><div class="row"><span class="dot" style="background:${c.color};box-shadow:none"></span><b class="small">${c.name}</b></div></td><td>${num(c.questions)}</td>
          <td><div class="row" style="min-width:120px">${progress(c.quiz_avg || 0, "", t("Test orta balı"))}<b class="small">${c.quiz_avg == null ? "—" : c.quiz_avg + "%"}</b></div></td>
          <td>${c.attendance == null ? "—" : c.attendance + "%"}</td><td>${c.positive_rate == null ? "—" : c.positive_rate + "%"}</td>
          <td>${c.no_source_rate == null ? "—" : c.no_source_rate > 5 ? html`<span class="badge b-amber">${num(c.no_source_rate, 1)}%</span>` : html`${num(c.no_source_rate, 1)}%`}</td></tr>`)}</tbody></table></div></div>
      <div class="card" id="insights"><div class="card-h"><h3>${ic("bell", 17)} ${t("Diqqət tələb edənlər")}</h3></div><div class="card-b stack">
        ${a.insights.length ? a.insights.map((i) => html`<div class="notice ${i.level === "good" ? "ok" : "warn"}">${ic(i.level === "good" ? "trend" : "alert", 16)}<div>${i.text}${i.link ? html` <a href="#${i.link}">${t("Aç")} ${ic("arrow", 12)}</a>` : ""}</div></div>`) : empty("check", t("Diqqət tələb edən məsələ yoxdur"))}</div></div></div>

    <div class="grid g-2 mt" id="leader-extra"></div>`);
  $("#print", el).addEventListener("click", () => window.print());
  radarLeaderCard($("#leader-radar-slot", el), a.radar);
  // Async cross-module cards (feedback summary + achievements teaser)
  Promise.all([feedbackSummaryCard(true), achievementsTeaser(3)]).then(([fb, ach]) => {
    const box = $("#leader-extra", el);
    if (box) mount(box, html`${fb}${ach}`);
  });
});

// ---------------------------------------------------------------- accreditation evidence (Task 39)
route("/leader/evidence", async (el) => {
  mount(el, loading());
  let ev;
  try { ev = await api.get("/api/insight/evidence"); } catch (err) { mount(el, failed(err.message)); return; }
  mount(el, html`${pageHead(t("Akkreditasiya sübutu"), t("Göstəricilər üzrə cari dəyərlər · {period}", { period: period(ev.range) }),
      html`<a class="btn" href="/api/insight/evidence?format=csv&lang=${LANG}" download>${ic("download", 15)} CSV</a><button class="btn" id="print">${ic("printer", 15)} ${t("Çap et")}</button>`,
      [[t("Rəhbərlik"), "/leader"], [t("Akkreditasiya sübutu")]],
      { info: t("Göstəricilər akkreditasiya meyarları (KQ-05, 30.09.2022) üzrə platformanın qeydləri əsasında hesablanır. Göstəricilərin adları qısaldılıb: hesabata daxil etməzdən əvvəl onları qərarın mətni ilə tutuşdurun.") })}
    <div class="card"><div class="table-wrap"><table class="table" id="evidence"><thead><tr><th>${t("Göstərici")}</th><th>${t("Cari dəyər")}</th><th>${t("Sübut")}</th></tr></thead><tbody>
      ${ev.indicators.map((i) => html`<tr><td><b>${i.code}</b> · ${i.title}${i.note ? html`<div class="tiny muted">${i.note}</div>` : ""}</td>
        <td>${i.measures.map((m) => html`<div class="row between small"><span class="muted">${m.label}${m.range.from ? html` <span class="tiny">(${period(m.range)})</span>` : ""}</span><b>${num(m.value)}</b></div>`)}</td>
        <td class="small">${i.links.length ? i.links.map((l) => html`<div><a href="#${l.href}">${l.label} ${ic("arrow", 12)}</a></div>`) : "—"}</td></tr>`)}</tbody></table></div></div>`);
  $("#print", el).addEventListener("click", () => window.print());
});

// The server's warning signs (core/ops.py): the same checks the hourly job ops.check reports to the administrators.
const OPS = {
  backup: [t("Ən yeni ehtiyat nüsxə"), (x) => x.age_h == null ? t("Tapılmadı") : t("{h} saat əvvəl (hədd {limit} saat)", { h: num(x.age_h, 1), limit: num(x.limit, 1) })],
  disk: [t("Diskdə boş yer"), (x) => x.free_pct == null ? "—" : t("{pct}% · {gb} GB (hədd {limit}%)", { pct: num(x.free_pct, 1), gb: num(x.free_gb, 1), limit: num(x.limit, 1) })],
  jobs: [t("Ardıcıl uğursuz olan dövri işlər"), (x) => x.failing.length ? x.failing.map((j) => `${j.name} (${j.fails})`).join(", ") : t("Yoxdur")],
  runner: [t("Dövri işlərin icraçısı"), (x) => x.ok === null ? t("Söndürülüb") : x.ok ? t("İşləyir") : x.expired_min == null ? t("Heç işləməyib") : t("{n} dəqiqədir işləmir", { n: x.expired_min })],
  // SYL-R5: a published syllabus whose seal failed in the last day (course code · version)
  seal: [t("Dərc olunmuş sillabusların bütövlüyü"), (x) => x.versions.length ? t("Son sutkada yoxlamadan keçməyən: {list}", { list: x.versions.join(", ") }) : t("Pozuntu yoxdur")],
  integrity: [t("Qiymət dəftərinin qorunması"), (x) => x.problems.length ? x.problems.map((k) => (LEDGER_GUARDS()[k] || k)).join(", ") : t("Yoxdur")],
  push: [t("Push bildirişləri"), (x) => x.key_ok === false ? t("Açar oxunmur") : x.rejected ? t("Son sutkada rədd olunan: {n}", { n: x.rejected }) : x.ok === null ? "—" : t("İşləyir")],
};
// Task 49 (I-27, SA-13, SA-34): what the ops check says of the grade ledger's guards (core/ops.py _integrity)
const LEDGER_GUARDS = () => ({ key: t("açar faylı uyğun deyil"), db_mode: t("baza faylını başqaları oxuya bilir"), sink_unset: t("köklərin kənar qovluğu təyin edilməyib"),
  sink_symlink: t("köklərin kənar qovluğu simvolik keçiddir"), sink_missing: t("köklərin kənar qovluğu yoxdur"), sink_inside_data: t("köklərin kənar qovluğu verilənlər qovluğundadır"),
  sink_open: t("köklərin kənar qovluğunu başqaları oxuya bilir"), audit_sink_unset: t("audit ixracının qovluğu təyin edilməyib"),
  audit_sink_symlink: t("audit ixracının qovluğu simvolik keçiddir"), audit_sink_missing: t("audit ixracının qovluğu yoxdur"),
  audit_sink_inside_data: t("audit ixracının qovluğu verilənlər qovluğundadır"), audit_sink_open: t("audit ixracının qovluğunu başqaları oxuya bilir"),
  smtp: t("e-poçt qurulmayıb"), jobs_off: t("dövri işlər söndürülüb"), check_old: t("gecə yoxlaması 36 saatdır işləməyib"),
  root_old: t("gündəlik kök 36 saatdır yazılmayıb"), undelivered: t("göndərilməmiş kök var") });
const opsCard = (checks) => html`<div class="card mt"><div class="card-h"><h3>${ic("shield", 17)} ${t("Serverin vəziyyəti")}</h3>${infoTip(t("Problem aşkarlanarsa, administratorlara gündə bir dəfə portalda və e-poçtla bildiriş göndərilir. Hədlər mühit dəyişənləri ilə təyin edilir."))}</div><div class="card-b">
  <div class="review-grid">${checks.map((x) => html`<div>${OPS[x.key][0]}</div><div class="small">${x.ok === false ? html`<span class="badge b-red">${t("Problem var")}</span> ` : x.ok ? html`<span class="badge b-green">${t("Qaydasındadır")}</span> ` : ""}${OPS[x.key][1](x)}</div>`)}</div></div></div>`;

// ---------------------------------------------------------------- platform settings (admin)
route("/admin", async (el) => {
  mount(el, loading());
  let s;
  try { s = await api.get("/api/admin/status"); } catch (err) { mount(el, failed(err.message)); return; }
  const NAMES = { users: t("istifadəçi"), courses: t("fənn"), materials: t("material"), chunks: t("mətn bölməsi"), questions: t("sual"), messages: t("mesaj"),
    requests: t("müraciət"), files: t("fayl"), documents: t("sənəd"), news: t("xəbər"), notifications: t("bildiriş"), lessons: t("dərs") };
  mount(el, html`${pageHead(t("Platforma idarəetməsi"), t("AI provayderi, limitlər, məxfilik və demo məlumatları."), "", [[t("Platforma"), "/admin"], [t("İdarəetmə")]],
      { info: t("Bu parametrlər bütün istifadəçilərə təsir edir. Dəyişiklik etməzdən əvvəl pilot komandası ilə razılaşdırın.") })}
    <div class="grid g-2">
      <div class="card"><div class="card-h"><h3>${ic("cpu", 17)} ${t("AI provayderi")}</h3><div class="row">${s.llm.configured ? html`<span class="badge b-green">${t("LLM qoşulub")}</span>` : html`<span class="badge b-navy">${t("Demo rejimi")}</span>`}
        <a class="small" href="#/admin/ai">${t("Limit və büdcə")} ${ic("arrow", 13)}</a></div></div><div class="card-b">
        <div class="review-grid">${[[t("Rejim"), s.engine.label], [t("Provayder"), s.llm.provider], [t("Model"), s.llm.model], [t("Ünvan (endpoint)"), s.llm.host]].map(([k, v]) => html`<div>${k}</div><div class="small">${v}</div>`)}</div>
        <div class="notice info mt">${ic("info", 16)}<div>${t("Real modeli qoşmaq üçün layihə qovluğunda config.example.json faylını config.json adı ilə kopyalayın, API açarını yazın və serveri yenidən başladın. Model əlçatan olmadıqda sistem avtomatik olaraq demo rejiminə keçir.")}</div></div>
        <button class="btn mt" id="test">${ic("bolt", 15)} ${t("Bağlantını yoxla")}</button></div></div>
      <div class="card"><div class="card-h"><h3>${ic("shield", 17)} ${t("Limitlər və məxfilik")}</h3></div><form class="card-b stack" id="settings-form" novalidate>
        <label class="field"><span>${t("Tələbə üçün gündəlik sual limiti")} ${infoTip(t("Bir tələbənin AI tutora və kampus köməkçisinə gün ərzində verə biləcəyi sualların sayı. 5 ilə 500 arasında."))}</span><input class="input" id="dl" type="number" min="5" max="500" value="${s.limits.daily_messages}"></label>
        <label class="row switch-row"><span class="switch"><input type="checkbox" id="pii" ${s.limits.pii_masking ? "checked" : ""}><span></span></span><div><b class="small">${t("Şəxsi məlumatların maskalanması")}</b><div class="tiny muted">${t("FİN, telefon, e-poçt və kart nömrəsi AI-a göndərilmir")}</div></div></label>
        <label class="field"><span>${t("Söhbətlərin saxlanma müddəti (gün)")} ${infoTip(t("Bu müddətdən sonra AI söhbətləri avtomatik silinir. Minimum 30 gün."))}</span><input class="input" id="rd" type="number" min="30" max="3650" value="${s.limits.retention_days}"></label>
        <button class="btn btn-primary" type="submit" style="align-self:flex-start">${ic("check", 15)} ${t("Yadda saxla")}</button></form></div></div>

    <div class="grid g-2 mt">
      <div class="card"><div class="card-h"><h3>${ic("layers", 17)} ${t("Məlumatlar")}</h3></div><div class="card-b"><div class="grid g-4">${Object.entries(s.counts).map(([k, v]) => html`<div><div class="stat-v" style="font-size:20px">${cnt(v)}</div><div class="stat-l">${NAMES[k] || k}</div></div>`)}</div>
        <div class="tiny muted mt">${t("Verilənlər bazası")}: <code>${s.db_path}</code> · ${t("fayllar")}: <code>${s.uploads}</code></div></div></div>
      ${S.app.mode === "prod" ? "" : html`<div class="card"><div class="card-h"><h3>${ic("refresh", 17)} ${t("Demo məlumatları")}</h3></div><div class="card-b stack"><p class="small muted" style="margin:0">${t("Bütün dəyişikliklər (müraciətlər, fayllar, xəbərlər, testlər, söhbətlər) silinəcək və ilkin demo məlumatları yenidən yaradılacaq. Bu əməliyyat geri qaytarılmır.")}</p>
        <button class="btn btn-danger" id="reset" style="align-self:flex-start">${ic("refresh", 15)} ${t("Demo məlumatlarını sıfırla")}</button></div></div>`}</div>
    ${opsCard(s.ops)}`);
  $("#test", el).addEventListener("click", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { const r = await api.post("/api/admin/test-llm"); toast(r.message, r.ok ? "ok" : "err"); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
  $("#settings-form", el).addEventListener("submit", async (e) => {
    e.preventDefault();
    const b = e.target.querySelector("[type=submit]"); b.disabled = true;
    try { await api.put("/api/admin/settings", { daily_messages: +$("#dl", el).value, pii_masking: $("#pii", el).checked, retention_days: +$("#rd", el).value });
      toast(t("Tənzimləmələr yadda saxlanıldı"), "ok"); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
  $("#reset", el).addEventListener("click", async () => {
    if (!(await confirmBox(t("Demo məlumatları sıfırlansın?"), t("Bütün demo dəyişiklikləri silinəcək və ilkin vəziyyət bərpa olunacaq. Bu əməliyyat geri qaytarılmır."), t("Sıfırla"), true))) return;
    try { await api.post("/api/admin/reset"); toast(t("Demo məlumatları sıfırlandı"), "ok"); setTimeout(() => location.reload(), 700); }
    catch (err) { toast(err.message, "err"); }
  });
});

// ---------------------------------------------------------------- audit log (admin + leader)
// Server returns raw rows {ts, full_name, action, entity, detail}; UI chrome is translated and action codes mapped to readable labels.
const ACTIONS = {
  login: [t("Giriş"), "b-gray"], consent: [t("Razılıq verildi"), "b-gray"], request_create: [t("Müraciət yaradıldı"), "b-blue"],
  document_issue: [t("Sənəd verildi"), "b-green"], request_complete: [t("Müraciət tamamlandı"), "b-green"], document_revoke: [t("Sənəd ləğv edildi"), "b-red"],
  file_view: [t("Fayla baxış"), "b-amber"], file_preview: [t("Fayl önizləməsi"), "b-amber"],
  read_file: [t("Başqasının faylına baxış"), "b-amber"], read_document: [t("Başqasının sənədinə baxış"), "b-amber"],
  read_request: [t("Başqasının müraciətinə baxış"), "b-amber"], read_risk_profile: [t("Risk profilinə baxış"), "b-amber"], news_publish: [t("Xəbər dərc edildi"), "b-green"],
  news_update: [t("Xəbər yeniləndi"), "b-blue"], news_delete: [t("Xəbər silindi"), "b-red"], quiz_submit: [t("Test göndərildi"), "b-blue"],
  quiz_publish: [t("Test dərc edildi"), "b-green"], ai_generate: [t("AI sual generasiyası"), "b-violet"], material_upload: [t("Material yükləndi"), "b-blue"],
  material_delete: [t("Material silindi"), "b-red"], tutor_settings: [t("Tutor tənzimləmələri"), "b-navy"], ai_settings: [t("AI ayarları dəyişdi"), "b-violet"], settings_update: [t("Tənzimləmələr dəyişdirildi"), "b-navy"],
  certificate_issue: [t("Sertifikat verildi"), "b-green"], syllabus_generate: [t("Sillabus hazırlandı"), "b-violet"], forward_question: [t("Sual müəllimə göndərildi"), "b-blue"],
  support_create: [t("Dəstək sorğusu yaradıldı"), "b-blue"], support_update: [t("Dəstək sorğusu yeniləndi"), "b-navy"], feedback: [t("Rəy bildirildi"), "b-gray"],
  seed: [t("Demo məlumatları yaradıldı"), "b-gray"], rooms_linked: [t("Cədvəl otaqlarla əlaqələndirildi"), "b-navy"],
  refused: [t("Rədd edilmiş yazı cəhdi"), "b-red"],             // Task 49 (I-28): a refused write, with the answer in the detail
};
const actionLabel = (code) => (ACTIONS[code] || [code, "b-gray"]);

// Task 49 (I-26, SA-30): the filters run on the server, on their own indexes, a page of 100 rows at a time; the CSV holds every
// filtered row (at most 10 000), each cell made safe for a spreadsheet. A typed filter value goes to the server as a
// bound parameter; the rows' text is shown through the escaping html template.
route("/admin/audit", async (el, p, q) => {
  let f = { user: q.user || "", action: q.action || "", object: "", from: "", to: "", ip: "", request: "", page: 1 };
  const back = S.user.role === "admin" ? ["/admin", t("İdarəetmə")] : ["/leader", t("Pilot idarə paneli")];
  const qs = (extra = {}) => Object.entries({ ...f, ...extra }).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  const draw = async () => {
    mount(el, loading());
    let r;
    try { r = await api.get(`/api/admin/audit?${qs()}`); } catch (err) { mount(el, failed(err.message)); return; }
    const field = (name, label, type = "text", mode = "text") => html`<label class="field"><span class="label">${label}</span>
      <input class="input input-sm" name="${name}" type="${type}" inputmode="${mode}" value="${f[name]}"></label>`;
    mount(el, html`${pageHead(t("Audit jurnalı"), t("Mühüm əməliyyatlar qeydə alınır: giriş, müraciət, sənəd, fayla baxış və tənzimləmələr."), "",
        [[back[1], back[0]], [t("Audit jurnalı")]], { info: t("Jurnal yalnız oxunur: qeydləri dəyişmək və ya silmək mümkün deyil. Filtrlər bütün jurnalda axtarır; bir səhifədə 100 qeyd göstərilir. Vaxtlar yerli saatla göstərilir.") })}
      <div class="card"><div class="card-b"><form class="row wrap int-filters" id="af">
        ${field("user", t("İstifadəçi (ID)"), "text", "numeric")}
        <label class="field"><span class="label">${t("Əməliyyat")}</span><select class="input input-sm" name="action"><option value="">${t("Bütün əməliyyatlar")}</option>
          ${Object.keys(ACTIONS).sort((x, y) => actionLabel(x)[0].localeCompare(actionLabel(y)[0], "az")).map((k) => html`<option value="${k}" ${k === f.action ? "selected" : ""}>${actionLabel(k)[0]}</option>`)}
          ${f.action && !ACTIONS[f.action] ? html`<option value="${f.action}" selected>${f.action}</option>` : ""}</select></label>
        ${field("object", t("Obyekt"))}${field("from", t("Başlanğıc"), "date")}${field("to", t("Son"), "date")}${field("ip", t("IP ünvanı"))}${field("request", t("Sorğu ID-si"))}
        <button class="btn btn-sm" type="submit">${ic("search", 14)} ${t("Süz")}</button>
        <button class="btn btn-ghost btn-sm" type="button" id="f-clear">${ic("x", 14)} ${t("Filtrləri sıfırla")}</button>
        <a class="btn btn-ghost btn-sm" href="/api/admin/audit?${qs({ page: "", format: "csv" })}" download>${ic("download", 14)} CSV</a></form>
        <p class="small muted" id="f-count">${t("{n} qeyd", { n: r.total })}</p></div>
      ${r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Audit jurnalı")}"><table class="table"><thead><tr><th>${t("Vaxt")}</th><th>${t("İstifadəçi")}</th>
        <th>${t("Əməliyyat")}</th><th>${t("Obyekt")}</th><th>${t("Təfərrüat")}</th><th>${t("Mənbə")}</th></tr></thead><tbody>
        ${r.items.map((x) => { const [label, cls] = actionLabel(x.action); return html`<tr><td class="small nowrap">${fmtDateTime(x.ts)}</td>
          <td>${x.full_name || t("Sistem")}${x.role ? html`<div class="tiny muted">${roleName(x.role)}</div>` : ""}</td>
          <td><span class="badge ${cls}">${label}</span></td><td class="small">${x.entity || "—"}</td><td class="small muted">${x.detail || "—"}</td>
          <td class="tiny muted">${x.ip || ""}${x.request_id ? html`<div>${x.request_id.slice(0, 12)}</div>` : ""}</td></tr>`; })}</tbody></table></div>
        ${r.pages > 1 ? html`<div class="row wrap card-b">${r.page > 1 ? html`<button class="btn btn-sm" data-page="${r.page - 1}">${t("Əvvəlki")}</button>` : ""}
          <span class="small muted">${t("Səhifə {p} / {n}", { p: r.page, n: r.pages })}</span>
          ${r.page < r.pages ? html`<button class="btn btn-sm" data-page="${r.page + 1}">${t("Növbəti")}</button>` : ""}</div>` : ""}`
      : html`<div class="card-b">${empty("search", t("Bu filtrlərə uyğun qeyd yoxdur"), t("Filtrləri dəyişin və ya sıfırlayın."), { label: t("Filtrləri sıfırla"), id: "empty-clear", cls: "btn", icon: "x" })}</div>`}</div>`);
    $("#af", el).addEventListener("submit", (e) => { e.preventDefault(); f = { ...f, ...Object.fromEntries(new FormData(e.target).entries()), page: 1 }; draw(); });
  };
  const reset = () => { f = { user: "", action: "", object: "", from: "", to: "", ip: "", request: "", page: 1 }; draw(); };
  on(el, "click", "#f-clear", reset);
  on(el, "click", "#empty-clear", reset);
  on(el, "click", "[data-page]", (e, b) => { f.page = Number(b.dataset.page); draw(); });
  draw();
});

// ---------------------------------------------------------------- page guides
registerTour("leader", { route: "/leader", roles: ["leader"], title: t("Pilot idarə paneli"), group: t("Rəhbərlik"), icon: "chart", steps: [
  { sel: "#kpis", title: t("Əsas göstəricilər"), text: t("Ölçülən göstəricilər: aktivlik, jurnal, müraciətlər, AI keyfiyyəti və imtahanlar. Hər kartda dəyər, hədəf, tərif və zaman aralığı var.") },
  { sel: ".grid.g-12 .card", title: t("Dinamika"), text: t("Həftəlik aktivlik və AI keyfiyyəti — tendensiyaları izləyin.") },
  { sel: "#insights", title: t("Diqqət tələb edənlər"), text: t("Sistem avtomatik olaraq diqqət tələb edən məsələləri qeyd edir — məsələn, materialı çatışmayan fənlər.") },
  { sel: "#leader-extra", title: t("Rəy və nailiyyətlər"), text: t("İstifadəçi məmnuniyyəti və universitetin son nailiyyətləri bir baxışda.") },
] });
registerTour("admin", { route: "/admin", roles: ["admin"], title: t("Platforma idarəetməsi"), group: t("Platforma"), icon: "sliders", steps: [
  { sel: ".card", title: t("AI provayderi"), text: t("Cari AI rejimi və provayder. Real modeli config.json ilə qoşmaq olar.") },
  { sel: "#settings-form", title: t("Limitlər və məxfilik"), text: t("Gündəlik sual limiti, şəxsi məlumatların maskalanması və söhbətlərin saxlanma müddəti.") },
  { sel: "#reset", title: t("Demo sıfırlama"), text: t("Pilot nümayişindən əvvəl məlumatları ilkin vəziyyətə qaytarın.") },
] });
registerTour("admin.audit", { route: "/admin/audit", roles: ["admin", "leader"], title: t("Audit jurnalı"), group: t("Nəzarət"), icon: "list", steps: [
  { sel: ".card-h", title: t("Filtrlər"), text: t("Əməliyyat, istifadəçi və tarix üzrə qeydləri süzün.") },
  { sel: "#audit-body", title: t("Qeydlər"), text: t("Hər sətir bir əməliyyatdır: vaxt, kim, nə etdi və hansı obyekt üzərində.") },
] });
