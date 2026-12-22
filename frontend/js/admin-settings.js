// University settings (Task 17): profile, grading scheme, attendance rules, journal cut-over, lesson times and holidays,
// document register, sessions, single sign-on, activation codes. Each card saves one section; the server checks it.
// List values are edited one item per line: "Name | max | attendance", "A 91", "10 9", "09:00-10:20", "2026-01-01".
import { api, html, raw, mount, on, ic, toast, route, pageHead, loading, failed, $, t, S, secondAdmin, progress, infoTip } from "./core.js";
import { HOME } from "./shell.js";

const lines = (v) => v.split("\n").map((x) => x.trim()).filter(Boolean);
const num = (v) => (v === "" || v == null ? null : Number(String(v).replace(",", ".")));
const list = (v) => v.split(",").map((x) => x.trim()).filter(Boolean);

const READ = {
  university: (w, v) => Object.fromEntries(["name", "name_en", "short", "platform", "semester", "semester_en", "semester_dates", "address", "site", "city", "city_en"]
    .map((k) => [k, $(`[name=u-${k}]`, w).value])),
  grading: (w) => ({
    components: lines($("[name=g-components]", w).value).map((x) => { const [name, max, att] = x.split("|").map((y) => y.trim());
      return { name, max: num(max), ...(att ? { attendance: true } : {}) }; }),
    exam: { name: $("[name=g-exam-name]", w).value.trim(), max: num($("[name=g-exam-max]", w).value), min: num($("[name=g-exam-min]", w).value) },
    pass_mark: num($("[name=g-pass]", w).value),
    scale: lines($("[name=g-scale]", w).value).map((x) => { const [l, lo] = x.split(/\s+/); return [l, num(lo)]; }) }),
  attendance: (w) => ({ limit_percent: num($("[name=a-limit]", w).value), excused_counts_toward_limit: $("[name=a-excused]", w).checked,
    points_rule: lines($("[name=a-rule]", w).value).map((x) => x.split(/[\s→>-]+/).filter(Boolean).map(num)) }),
  journal: (w) => ({ cutover_date: $("[name=j-cutover]", w).value || null, edit_hours: Number($("[name=j-hours]", w).value) }),
  calendar: (w) => ({ lesson_times: lines($("[name=c-times]", w).value).map((x) => x.split(/\s*[-–]\s*/)), holidays: lines($("[name=c-holidays]", w).value) }),
  registry: (w) => ({ prefix: $("[name=r-prefix]", w).value.trim() }),
  syllabus: (w) => Object.fromEntries(["hours_per_credit", "min_outcomes", "min_literature"].map((k) => [k, num($(`[name=y-${k}]`, w).value)])),
  sessions: (w) => ({ staff: { idle_minutes: num($("[name=s-staff-idle]", w).value), absolute_hours: num($("[name=s-staff-abs]", w).value) },
    student: { idle_minutes: num($("[name=s-student-idle]", w).value), absolute_hours: num($("[name=s-student-abs]", w).value) } }),
  sso: (w) => ({ enabled: $("[name=o-enabled]", w).checked, issuer: $("[name=o-issuer]", w).value.trim() || null, client_id: $("[name=o-client]", w).value.trim() || null,
    label: $("[name=o-label]", w).value.trim() || null, student_claim: $("[name=o-claim]", w).value.trim() || null,
    scopes: list($("[name=o-scopes]", w).value), mfa_amr: list($("[name=o-amr]", w).value), mfa_acr: list($("[name=o-acr]", w).value) }),
  activation: (w) => ({ days: num($("[name=v-days]", w).value) }),
  retention: (w) => Object.fromEntries(["chats_days", "community_days", "notifications_days", "logs_days", "audit_days", "classwork_years", "messaging_days"]
    .map((k) => [k, num($(`[name=p-${k}]`, w).value)])),
  messaging: (w) => ({ ...Object.fromEntries(["enabled", "student_dm", "read_receipts"].map((k) => [k, $(`[name=m-${k}]`, w).checked])),
    edit_minutes: num($("[name=m-edit_minutes]", w).value) }),
  planner: (w) => ({ notices: $("[name=pl-notices]", w).checked, model: $("[name=pl-model]", w).checked }),
};

const field = (name, label, value, type = "text", extra = "") => html`<div class="field"><label class="label" for="${name}">${label}</label>
  <input class="input" id="${name}" name="${name}" type="${type}" value="${value ?? ""}" ${extra}></div>`;
const area = (name, label, value, hint) => html`<div class="field"><label class="label" for="${name}">${label}</label>
  <textarea class="textarea" id="${name}" name="${name}" rows="5" spellcheck="false">${value}</textarea>${hint ? html`<span class="tiny muted">${hint}</span>` : ""}</div>`;
const card = (section, icon, title, body) => html`<div class="card" data-section="${section}"><div class="card-h"><h3>${ic(icon, 17)} ${title}</h3>
  <button class="btn btn-sm btn-primary" data-save="${section}">${t("Saxla")}</button></div><div class="card-b stack">${body}</div></div>`;

// Task 52 (MSG-16, MSA-33): the university's totals of messaging, numbers only
const totals = (n) => n ? html`<p class="small muted" style="margin:0">${t("Birbaşa söhbətlər: {a} · sinif söhbətləri: {b} · son 30 gündə mesajlar: {m} · açıq şikayətlər: {r} · fayllar: {mb} MB",
  { a: n.direct, b: n.channels, m: n.messages_30d, r: n.open_reports, mb: Math.round(n.stored_bytes / 1048576) })}</p>` : "";

function view(s, n) {
  const u = s.university, g = s.grading, a = s.attendance, cal = s.calendar, o = s.sso;
  return html`<div class="grid g-2">
    ${card("university", "building", t("Universitet profili"), html`${field("u-name", t("Ad"), u.name)}${field("u-name_en", t("Ad (ingiliscə)"), u.name_en)}
      <div class="row wrap">${field("u-short", t("Qısa ad"), u.short)}${field("u-platform", t("Platformanın adı"), u.platform)}</div>
      ${field("u-semester", t("Cari dövrün adı"), u.semester)}${field("u-semester_en", t("Cari dövrün adı (ingiliscə)"), u.semester_en)}
      ${field("u-semester_dates", t("Dövrün tarixləri (göstərmək üçün)"), u.semester_dates)}
      ${field("u-address", t("Ünvan"), u.address)}<div class="row wrap">${field("u-city", t("Şəhər"), u.city)}${field("u-city_en", t("Şəhər (ingiliscə)"), u.city_en)}</div>
      ${field("u-site", t("Sayt"), u.site)}`)}
    ${card("grading", "target", t("Qiymətləndirmə sxemi"), html`
      ${area("g-components", t("Komponentlər"), g.components.map((x) => `${x.name} | ${x.max}${x.attendance ? " | davamiyyət" : ""}`).join("\n"),
        t("Hər sətirdə: ad | maksimal bal | davamiyyət (yalnız davamiyyət komponentində). Komponentlər və imtahan birlikdə 100 bal təşkil edir."))}
      <div class="row wrap">${field("g-exam-name", t("İmtahan"), g.exam.name)}${field("g-exam-max", t("İmtahanın maksimumu"), g.exam.max, "number")}
        ${field("g-exam-min", t("İmtahanın minimumu"), g.exam.min, "number")}${field("g-pass", t("Keçid balı"), g.pass_mark, "number")}</div>
      ${area("g-scale", t("Hərf şkalası"), g.scale.map((x) => `${x[0]} ${x[1]}`).join("\n"), t("Hər sətirdə: hərf və aşağı hədd, yuxarıdan aşağı; son hədd keçid balıdır."))}`)}
    ${card("attendance", "calcheck", t("Davamiyyət"), html`${field("a-limit", t("Buraxılmış dərslərin həddi, %"), a.limit_percent, "number")}
      <label class="check"><input type="checkbox" name="a-excused" ${a.excused_counts_toward_limit ? "checked" : ""}> ${t("Üzrlü qayıb həddə sayılır")}</label>
      ${area("a-rule", t("Davamiyyət balı cədvəli"), a.points_rule.map((x) => `${x[0]} ${x[1]}`).join("\n"),
        t("Hər sətirdə: buraxılmış faiz (bu həddədək) və bal. Boş qalsa, bal iştirak faizinə mütənasibdir."))}`)}
    ${card("journal", "book", t("Elektron jurnal"), html`${field("j-cutover", t("Kəsid tarixi: jurnalın Zəka platformasında aparılmağa başladığı gün"), s.journal.cutover_date, "date")}
      <p class="small muted" style="margin:0">${t("Boşdursa və ya cari tədris dövründən kənardırsa, kəsid yoxdur.")}</p>
      ${field("j-hours", t("Müəllimin düzəliş müddəti (dərs bitdikdən sonra, saat)"), s.journal.edit_hours ?? 48, "number")}`)}
    ${card("calendar", "calendar", t("Dərs saatları və bayramlar"), html`${area("c-times", t("Dərs saatları"), cal.lesson_times.map((x) => x.join("-")).join("\n"), t("Hər sətirdə: 09:00-10:20"))}
      ${area("c-holidays", t("Bayram günləri"), cal.holidays.join("\n"), t("Hər sətirdə bir tarix: İİİİ-AA-GG"))}`)}
    ${card("registry", "file", t("Sənəd reyestri"), html`${field("r-prefix", t("Reyestr prefiksi"), s.registry.prefix)}
      <p class="small muted" style="margin:0">${t("Yeni sənədlərin nömrəsi bununla başlayır; verilmiş sənədlərin nömrəsi dəyişmir.")}</p>`)}
    ${card("syllabus", "book", t("Sillabus"), html`<div class="row wrap">${field("y-hours_per_credit", t("Bir kreditin saatı"), s.syllabus.hours_per_credit, "number")}
        ${field("y-min_outcomes", t("Təlim nəticələrinin ən az sayı"), s.syllabus.min_outcomes, "number")}
        ${field("y-min_literature", t("Ədəbiyyat mənbələrinin ən az sayı"), s.syllabus.min_literature, "number")}</div>
      <p class="small muted" style="margin:0">${t("Saatların cəmi kredit × saatdan fərqləndikdə sillabusda xəbərdarlıq görünür. Ən az saylar saxlamada yoxlanır.")}</p>`)}
    ${card("sessions", "lock", t("Sessiyalar"), html`<div class="row wrap">${field("s-staff-idle", t("İşçi: boş qalma, dəq."), s.sessions.staff.idle_minutes, "number")}
        ${field("s-staff-abs", t("İşçi: ümumi, saat"), s.sessions.staff.absolute_hours, "number")}</div>
      <div class="row wrap">${field("s-student-idle", t("Tələbə: boş qalma, dəq."), s.sessions.student.idle_minutes, "number")}
        ${field("s-student-abs", t("Tələbə: ümumi, saat"), s.sessions.student.absolute_hours, "number")}</div>`)}
    ${card("sso", "link", t("Vahid giriş (OIDC)"), html`<label class="check"><input type="checkbox" name="o-enabled" ${o.enabled ? "checked" : ""}> ${t("Vahid giriş açıqdır")}</label>
      ${field("o-issuer", t("Issuer (https)"), o.issuer)}${field("o-client", "client_id", o.client_id)}${field("o-label", t("Düymənin adı"), o.label)}
      ${field("o-claim", t("Tələbə nömrəsinin iddiası"), o.student_claim)}${field("o-scopes", t("Əlavə scope-lar (vergüllə)"), (o.scopes || []).join(", "))}
      ${field("o-amr", t("Etibarlı amr dəyərləri (vergüllə)"), (o.mfa_amr || []).join(", "))}${field("o-acr", t("Etibarlı acr dəyərləri (vergüllə)"), (o.mfa_acr || []).join(", "))}
      <p class="small muted" style="margin:0">${t("Müştəri sirri burada saxlanmır: serverdə ZEKA_OIDC_CLIENT_SECRET mühit dəyişənidir.")}</p>`)}
    ${card("activation", "users", t("Aktivləşdirmə kodları"), html`${field("v-days", t("Kodun müddəti, gün"), s.activation.days, "number")}`)}
    ${card("retention", "clock", t("Saxlama müddətləri"), html`<div class="row wrap">${field("p-chats_days", t("AI söhbətləri, gün"), s.retention.chats_days, "number")}
        ${field("p-community_days", t("Klub mesajları, gün"), s.retention.community_days, "number")}${field("p-notifications_days", t("Bildirişlər, gün"), s.retention.notifications_days, "number")}</div>
      <div class="row wrap">${field("p-logs_days", t("Texniki jurnallar, gün"), s.retention.logs_days, "number")}${field("p-audit_days", t("Audit jurnalı, gün"), s.retention.audit_days, "number")}</div>
      <div class="row wrap">${field("p-classwork_years", t("Təhvil verilmiş işlərin faylları, il (0: müddətsiz)"), s.retention.classwork_years, "number")}
        ${field("p-messaging_days", t("Mesajlar və şikayətlər, gün"), s.retention.messaging_days, "number")}</div>
      <p class="small muted" style="margin:0">${t("Gündəlik təmizləmə işi bu müddətdən köhnə sətirləri silir. Akademik qeydlər və imtahan jurnalı silinmir.")}</p>`)}
    ${card("messaging", "message", t("Mesajlaşma"), html`
      <label class="check"><input type="checkbox" name="m-enabled" ${s.messaging.enabled ? "checked" : ""}> ${t("Mesajlaşma açıqdır (bağlandıqda yazmaq dayanır, oxumaq davam edir)")}</label>
      <label class="check"><input type="checkbox" name="m-student_dm" ${s.messaging.student_dm ? "checked" : ""}> ${t("Tələbə müəllimlə yazışma başlada bilər")}</label>
      <label class="check"><input type="checkbox" name="m-read_receipts" ${s.messaging.read_receipts ? "checked" : ""}> ${t("Şəxsi yazışmada «oxundu» göstərilir")}</label>
      ${field("m-edit_minutes", t("Mesajın redaktə müddəti, dəqiqə (0–60)"), s.messaging.edit_minutes, "number")}
      ${totals(n)}`)}
    ${card("planner", "calendar", t("Tələbə köməkçisi"), html`
      <label class="check"><input type="checkbox" name="pl-notices" ${s.planner.notices ? "checked" : ""}> ${t("Davamiyyət xəbərdarlığı və səhər xülasəsi bildirişlə göndərilir (bağlandıqda səhifə işləyir, bildiriş getmir)")}</label>
      <label class="check"><input type="checkbox" name="pl-model" ${s.planner.model ? "checked" : ""}> ${t("Köməkçi yerli AI modelindən istifadə edə bilər (razılıq mətni planlayıcını əhatə edəndən sonra)")}</label>`)}
  </div>`;
}

// Task 46: which e-services are offered. A flag per type only (no form or step editor); a type whose effect is not
// registered in code cannot be opened (the server refuses it, the switch is disabled).
const offer = (types) => html`<div class="card mt" data-offer><div class="card-h"><h3>${ic("grid", 17)} ${t("E-xidmətlər")}</h3></div><div class="card-b stack">
  <p class="small muted" style="margin:0">${t("Açılan xidmət tələbələrə təklif olunur; bağlı xidmət kataloqda, axtarışda və köməkçidə görünmür.")}</p>
  ${types.map((x) => html`<label class="row"><span class="switch"><input type="checkbox" data-type="${x.code}" ${x.enabled ? "checked" : ""} ${x.registered ? "" : "disabled"}
    aria-label="${x.name}"><span></span></span><span class="grow small">${x.name} <span class="tiny muted">· ${x.effect}</span></span></label>`)}</div></div>`;

route("/admin/settings", async (el) => {
  const head = pageHead(t("Universitet ayarları"), t("Universitetə aid qaydalar: kod dəyişmədən tətbiq olunur. Hər bölmə ayrıca yoxlanıb saxlanır."), "",
    [[t("Əsas"), HOME[S.user.role]], [t("Universitet ayarları")]]);
  let types = [], counts = null;
  const draw = (s) => mount(el, html`${head}${view(s, counts)}${offer(types)}`);
  mount(el, loading());
  try {
    const [s, ts, n] = await Promise.all([api.get("/api/admin/settings"), api.get("/api/admin/request-types"), api.get("/api/admin/messaging").catch(() => null)]);
    types = ts; counts = n; draw(s);
  }
  catch (err) { mount(el, failed(err.message)); return; }
  on(el, "change", "[data-type]", async (e, b) => {
    try { types = await api.put(`/api/admin/request-types/${b.dataset.type}`, { enabled: b.checked }); toast(t("Saxlanıldı"), "ok"); }
    catch (err) { b.checked = !b.checked; toast(err.message, "err"); }
  });
  on(el, "click", "[data-save]", async (e, b) => {
    const section = b.dataset.save;
    b.classList.add("loading");
    try {
      const s = await api.put(`/api/admin/settings/${section}`, { value: READ[section](b.closest("[data-section]")) });
      if (s.proposal) {                    // Task 49 (I-15): grading and attendance change only by the academic office's approval
        b.classList.remove("loading");
        toast(t("Təklif tədris hissəsinə göndərildi. Təsdiqdən sonra qüvvəyə minir: {term}", { term: s.proposal.term_name || "—" }), "ok");
        return;
      }
      if (section === "university") S.app.university = (await api.get("/api/bootstrap")).app.university;   // in the page's language
      if (section === "grading") S.app.grading = { pass_mark: s.grading.pass_mark, scale: s.grading.scale };
      draw(s);
      toast(t("Saxlanıldı"), "ok");
    } catch (err) { b.classList.remove("loading"); if (!(await secondAdmin(err))) toast(err.message, "err"); }   // Task 49: SSO by two administrators
  });
});

// ---------------------------------------------------------------- AI (Task 51, T-33; SA-T06)
// The provider is the operator's (config.json / env): shown, never edited here, and never its key or full address. The
// administrator opens or closes the model and sets the limits, the budget and the prices; every change is audited.
const AI_NUM = [["course_daily", () => t("Bir fənn üzrə tələbənin gündəlik sualı"), 1, () => t("5–500")],
  ["teacher_daily", () => t("Müəllimin gündəlik model çağırışı"), 1, () => t("0–2000; sonra oflayn mühərrik")],
  ["monthly_budget", () => t("Aylıq büdcə, AZN"), 0.01, () => t("0: büdcə yoxdur")],
  ["monthly_tokens", () => t("Aylıq token həddi"), 1, () => t("0: hədd yoxdur")],
  ["daily_share", () => t("Bir günün payı, %"), 1, () => t("Aylıq büdcənin bir gündə işlənə bilən hissəsi")],
  ["price_in", () => t("Qiymət: 1 mln giriş tokeni, AZN"), 0.0001, () => ""],
  ["price_out", () => t("Qiymət: 1 mln çıxış tokeni, AZN"), 0.0001, () => ""],
  ["max_tokens", () => t("Cavabın ən çox tokeni"), 1, () => t("100–2000")]];

function aiView(d) {
  const p = d.provider, u = d.usage, s = d.settings;
  const money = (x) => (Math.round(x * 100) / 100).toLocaleString(S.lang === "az" ? "az-Latn-AZ" : S.lang, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const pct = u.budget_pct;
  return html`<div class="grid g-2">
    <div class="card" data-ai="provider"><div class="card-h"><h3>${ic("cpu", 17)} ${t("AI provayderi")}</h3>
      ${d.effective ? html`<span class="badge b-green">${t("Model istifadə olunur")}</span>` : html`<span class="badge b-navy">${t("Oflayn mühərrik")}</span>`}</div>
      <div class="card-b stack">
        ${d.reason_text ? html`<div class="notice info" role="status">${ic("info", 15)}<div class="small">${d.reason_text}</div></div>` : ""}
        <div class="review-grid">${[[t("Provayder"), p.name || "—"], [t("Model"), p.model || "—"], [t("Server (host)"), p.host || "—"],
          [t("Yerləşmə"), !p.configured ? "—" : p.local ? t("Universitetin öz serveri") : t("Xarici xidmət")],
          [t("Operatorun icazəsi"), p.operator_open ? t("Açıq") : t("Bağlı")]].map(([k, v]) => html`<div>${k}</div><div class="small">${v}</div>`)}</div>
        <p class="small muted" style="margin:0">${t("Provayder, ünvan və açar yalnız serverdə (config.json və ya mühit dəyişənləri) dəyişir. Açar heç vaxt göstərilmir.")}</p>
        <div><button class="btn btn-sm" id="ai-test">${ic("bolt", 14)} ${t("Bağlantını yoxla")}</button></div></div></div>
    <div class="card" data-ai="usage"><div class="card-h"><h3>${ic("chart", 17)} ${t("Bu ayın istifadəsi")}</h3><span class="small muted">${u.month}</span></div>
      <div class="card-b stack">
        <div><div class="row between small"><span>${t("Büdcə")}</span><b id="ai-pct">${pct == null ? t("Büdcə təyin edilməyib") : t("{p}% istifadə olunub", { p: pct })}</b></div>
          ${progress(Math.min(100, pct || 0), pct >= 100 ? "coral" : pct >= 80 ? "amber" : "green", t("Büdcənin istifadəsi"))}</div>
        <div class="review-grid">${[[t("Tutora suallar"), u.questions.tutor], [t("Kampus köməkçisinə suallar"), u.questions.campus], [t("Tələbə köməkçisinin model sualları"), u.questions.planner ?? 0], [t("Model çağırışları"), u.calls],
          [t("Tokenlər"), u.tokens], [t("Xərc, AZN"), money(u.cost)]].map(([k, v]) => html`<div>${k}</div><div class="small"><b>${v}</b></div>`)}</div>
        ${u.providers.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Provayderlər üzrə")}"><table class="table"><thead><tr><th>${t("Provayder")}</th><th>${t("Çağırış")}</th><th>${t("Token")}</th><th>${t("Xərc, AZN")}</th></tr></thead>
          <tbody>${u.providers.map((x) => html`<tr><td>${x.provider}</td><td>${x.calls}</td><td>${x.tokens_in + x.tokens_out}</td><td>${money(x.cost)}</td></tr>`)}</tbody></table></div>` : ""}
        ${u.courses.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Fənlər üzrə")}"><table class="table"><thead><tr><th>${t("Fənn")}</th><th>${t("Sual")}</th><th>${t("Çağırış")}</th><th>${t("Xərc, AZN")}</th></tr></thead>
          <tbody>${u.courses.map((x) => html`<tr><td class="small">${x.code || "—"} ${x.name || ""}</td><td>${x.questions}</td><td>${x.calls}</td><td>${money(x.cost)}</td></tr>`)}</tbody></table></div>`
          : html`<p class="small muted" style="margin:0">${t("Bu ay tutora sual verilməyib.")}</p>`}
        <p class="tiny muted" style="margin:0">${t("Saylar adsızdır: şəxs üzrə istifadə və söhbətlərin mətni burada göstərilmir.")}</p></div></div>
    <div class="card" data-ai="settings"><div class="card-h"><h3>${ic("sliders", 17)} ${t("Limitlər və büdcə")}</h3>
      <button class="btn btn-sm btn-primary" id="ai-save">${t("Saxla")}</button></div><div class="card-b stack">
      <label class="row switch-row"><span class="switch"><input type="checkbox" id="ai-on" aria-describedby="ai-on-d" ${s.llm_enabled ? "checked" : ""}><span></span></span>
        <div><b class="small">${t("AI modelindən istifadə")}</b><div class="tiny muted" id="ai-on-d">${t("Bağlı olduqda tutor oflayn mühərriklə işləyir. Büdcə bitdikdə model özü bağlanır.")}</div></div></label>
      <div class="grid g-2">${AI_NUM.map(([k, label, step, hint]) => html`<div class="field"><label class="label" for="ai-${k}">${label()}</label>
        <input class="input" id="ai-${k}" data-k="${k}" type="number" min="0" step="${step}" value="${s[k]}" ${hint() ? raw(`aria-describedby="ai-${k}-h"`) : ""}>${hint() ? html`<span class="tiny muted" id="ai-${k}-h">${hint()}</span>` : ""}</div>`)}</div>
      <p class="small muted" style="margin:0">${t("Tələbənin gündəlik ümumi limiti «İdarəetmə» səhifəsindədir.")} ${infoTip(t("Xarici xidmət yalnız qiymət və büdcə (və ya token həddi) ilə açılır: büdcə dolmayan model açılmır."))}</p></div></div>
  </div>`;
}

route("/admin/ai", async (el) => {
  const head = pageHead(t("AI tutor və model"), t("Modelin istifadəsi, limitlər, büdcə və bu ayın istifadəsi. Tələbə söhbətləri burada görünmür."), "",
    [[t("Əsas"), HOME[S.user.role]], [t("AI tutor və model")]]);
  mount(el, loading());
  let d;
  try { d = await api.get("/api/admin/ai"); } catch (err) { mount(el, failed(err.message)); return; }
  const draw = () => mount(el, html`${head}${aiView(d)}`);
  draw();
  on(el, "click", "#ai-save", async (e, b) => {
    const body = { llm_enabled: $("#ai-on", el).checked };
    for (const [k] of AI_NUM) body[k] = Number($(`#ai-${k}`, el).value);
    b.classList.add("loading");
    try { d = await api.put("/api/admin/ai", body); draw(); toast(t("Saxlanıldı"), "ok"); }
    catch (err) { b.classList.remove("loading"); toast(err.message, "err"); }
  });
  on(el, "click", "#ai-test", async (e, b) => {
    b.disabled = true;
    try { const r = await api.post("/api/admin/test-llm"); toast(r.message, r.ok ? "ok" : "err"); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
});
