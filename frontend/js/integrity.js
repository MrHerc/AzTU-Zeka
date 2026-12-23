// The integrity screen (Task 49, I-23, E6): the alerts the rules raised (the academic office acknowledges each with a note,
// never one of its own acts), the nightly check's runs with every finding, the ledger's roots, and the grade ledger read in
// the caller's scope. /ledger is the same ledger for a teacher, a department head, a dean's office (one course) and a
// student (their own published values). Every text a person typed (a reason, a note, a detail) goes through the escaping
// html template, never raw().
import { api, html, mount, on, ic, toast, modal, route, pageHead, loading, failed, empty, t, S, fmtDate, fmtDateTime, num } from "./core.js";
import { HOME, ROLE_LABEL, roleName } from "./shell.js";

const crumbs = (title) => [[t("Əsas"), HOME[S.user.role] || "/"], [title]];
const SEV = () => ({ critical: [t("Kritik"), "b-red"], high: [t("Yüksək"), "b-amber"], info: [t("Məlumat üçün"), "b-gray"] });
const sevBadge = (s) => { const [l, c] = SEV()[s] || [s, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };
const CHECKS = () => ({ chain: t("Zəncir və qoruyucu triggerlər"), roots: t("Göndərilmiş köklər"), state: t("Qeydlər dəftərlə"),
  finals: t("Yekun qiymətlər"), exams: t("İmtahanların jurnalı"), documents: t("QR sənədlər"), backup: t("Ehtiyat nüsxə") });
const RUN = () => ({ clean: [t("Təmiz"), "b-green"], findings: [t("Uyğunsuzluq var"), "b-red"], ok: [t("Qaydasındadır"), "b-green"],
  skipped: [t("Yoxlanmadı"), "b-gray"] });
const runBadge = (s) => { const [l, c] = RUN()[s] || [s, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };
const KINDS = () => ({ genesis: t("Dəftərin başlanğıcı"), baseline: t("İlkin vəziyyət"), draft: t("Qaralama"), publish: t("Dərc"),
  change: t("Dərc olunmuş balın dəyişməsi"), exam: t("İmtahan nəticəsi"), regrade: t("Yenidən qiymətləndirmə"), import: t("İdxal"),
  attendance: t("Davamiyyət"), excuse: t("Üzrlü buraxılış"), opening: t("Açılış saatları"), final: t("Yekun qiymət"), final_drop: t("Yekun silindi"),
  scheme: t("Qiymətləndirmə sxemi"), submit: t("Cədvəl təhvil verildi"), return: t("Cədvəl qaytarıldı"), close: t("Cədvəl bağlandı"),
  retake: t("Təkrar imtahan vərəqi"), unlock: t("Kilid açıldı"), lock: t("Kilid qoyuldu"), correct: t("Düzəlişin tətbiqi"), term_close: t("Semestr bağlandı"),
  restore: t("Ehtiyat nüsxədən bərpa"), work: t("Tapşırığın balı") });
const pager = (r, attr) => (r.pages > 1 ? html`<div class="row wrap card-b">${r.page > 1 ? html`<button class="btn btn-sm" ${attr}="${r.page - 1}">${t("Əvvəlki")}</button>` : ""}
  <span class="small muted">${t("Səhifə {p} / {n}", { p: r.page, n: r.pages })}</span>
  ${r.page < r.pages ? html`<button class="btn btn-sm" ${attr}="${r.page + 1}">${t("Növbəti")}</button>` : ""}</div>` : "");

// A ledger value as a person reads it: a score with its state, a final grade, a lesson's marks, or the raw text.
// a passed check, a sent or written root: the icon is decorative, the words are read (A11Y-2)
const ok = () => html`${ic("check", 14)}<span class="sr-only">${t("Qaydasındadır")}</span>`;

function value(v) {
  if (v == null) return "—";
  if (typeof v !== "object") return String(v);
  if ("letter" in v) return `${num(v.score)} · ${v.letter}`;
  if ("sha256" in v) return t("sxem {code}", { code: String(v.sha256).slice(0, 8) });
  if ("score" in v) return `${num(v.score)}${v.status === "draft" ? " · " + t("qaralama") : ""}${v.exam_id ? " · " + t("imtahan #{id}", { id: v.exam_id }) : ""}`;
  if ("held_hours" in v) return t("{held} saat, {missed} buraxılıb", { held: num(v.held_hours), missed: num(v.unexcused_hours + v.excused_hours) });
  const keys = Object.keys(v);
  if (keys.length && keys.every((k) => /^\d+$/.test(k))) return t("{n} tələbənin qeydi", { n: keys.length });
  return JSON.stringify(v).slice(0, 120);
}

// the ledger's own components in words; a course's component by the name its syllabus gives it is shown as it is
const COMPONENTS = () => ({ attendance: t("Davamiyyət"), final: t("Yekun qiymət"), snapshot: t("Qiymətləndirmə sxemi"), opening: t("Açılış saatları"), exam: t("İmtahan") });

// an alert's stored detail names a code and an id: the ones about grades and accounts are read as words, the rest as written
function detailText(s) {
  const k = String(s).match(/^correction#(\d+) (requested|office_ok|applied|rejected)( · ×\d+)?$/);
  if (k) {
    return { requested: t("Düzəliş № {n}: sorğu açıldı", { n: k[1] }), office_ok: t("Düzəliş № {n}: dekanlıq təsdiqlədi", { n: k[1] }),
      applied: t("Düzəliş № {n}: tətbiq olundu", { n: k[1] }), rejected: t("Düzəliş № {n}: rədd edildi", { n: k[1] }) }[k[2]] + (k[3] || "");
  }
  const o = String(s).match(/^order#(\d+)$/);
  if (o) return t("Əmr № {n}", { n: o[1] });
  const WORDS = { create: t("hesab yaradıldı"), update: t("hesab dəyişdirildi"), import: t("idxal"), publish: t("dərc"), final: t("yekun qiymət"), link: t("e-poçtla link"),
    role_grant: t("rol verildi"), temp_password_shown: t("müvəqqəti parol göstərildi"), staff_account: t("işçi hesabı"), temp_password: t("müvəqqəti parol"),
    mfa_reset: t("ikinci addım sıfırlandı"), sso_link: t("universitet hesabı bağlandı"), ...ROLE_LABEL };
  return String(s).split(" · ").map((x) => WORDS[x] || x).join(" · ");
}

// ---------------------------------------------------------------- the alerts
function ackModal(a, after) {
  modal({ title: t("Xəbərdarlığı qəbul et"), size: "sm",
    body: html`<div class="stack"><p class="small muted" style="margin:0">${a.text} · ${a.course_code || "—"}</p>
      <div class="field"><label class="label" for="ack-note">${t("Qeyd: nə yoxlandı və nə edildi (ən azı 10 simvol)")}</label>
        <textarea class="input" id="ack-note" rows="3" maxlength="1000"></textarea></div></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Qəbul et"), cls: "btn-primary", onClick: async (w) => {
      try { await api.post(`/api/integrity/alerts/${a.id}/ack`, { note: w.querySelector("#ack-note").value }); toast(t("Xəbərdarlıq qəbul edildi"), "ok"); after(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] });
}

async function alertsTab(box, state, page, redraw) {
  let r;
  try { r = await api.get(`/api/integrity/alerts?state=${state}&page=${page}`); } catch (err) { mount(box, failed(err.message)); return; }
  const mayAck = S.user.role === "academic_office" && state === "open";
  mount(box, html`<div class="seg mb wrap" role="tablist" aria-label="${t("Vəziyyət")}">${[["open", t("Açıq")], ["done", t("Qəbul edilmiş")]].map(([k, l]) =>
      html`<button role="tab" aria-selected="${k === state}" class="${k === state ? "active" : ""}" data-state="${k}">${l}</button>`)}</div>
    ${r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Xəbərdarlıqlar")}"><table class="table"><thead><tr>
      <th>${t("Ciddilik")}</th><th>${t("Qayda")}</th><th>${t("Fənn")}</th><th>${t("Kim")}</th><th class="center">${t("Say")}</th><th>${t("Vaxt")}</th><th></th></tr></thead><tbody>
      ${r.items.map((a) => html`<tr><td>${sevBadge(a.severity)}${a.escalated_at ? html` <span class="badge b-navy">${t("Rəhbərliyə çatdırılıb")}</span>` : ""}</td>
        <td>${a.text}${a.detail ? html`<div class="tiny muted">${detailText(a.detail)}</div>` : ""}</td><td>${a.course_code || "—"}</td><td>${a.actor || (a.actor_id ? `#${a.actor_id}` : t("Sistem"))}</td>
        <td class="center">${a.count}</td><td class="small nowrap">${fmtDateTime(a.first_at)}${a.count > 1 ? html`<div class="tiny muted">${fmtDateTime(a.last_at)}</div>` : ""}</td>
        <td>${mayAck && a.actor_id !== S.user.id ? html`<button class="btn btn-sm" data-ack="${a.id}">${t("Qəbul et")}</button>` : ""}
          ${a.ack_at ? html`<div class="small">${a.ack_name || ""} · ${fmtDateTime(a.ack_at)}</div><div class="tiny muted">${a.ack_note || ""}</div>` : ""}</td></tr>`)}
      </tbody></table></div>${pager(r, "data-apage")}` : empty("check", state === "open" ? t("Açıq xəbərdarlıq yoxdur") : t("Qəbul edilmiş xəbərdarlıq yoxdur"))}`);
  on(box, "click", "[data-state]", (e, b) => redraw({ state: b.dataset.state, page: 1 }));
  on(box, "click", "[data-apage]", (e, b) => redraw({ state, page: Number(b.dataset.apage) }));
  on(box, "click", "[data-ack]", (e, b) => ackModal(r.items.find((x) => x.id === Number(b.dataset.ack)), () => redraw({ state, page })));
}

// ---------------------------------------------------------------- the nightly check's runs
async function runModal(id) {
  let r;
  try { r = await api.get(`/api/integrity/runs/${id}`); } catch (err) { toast(err.message, "err"); return; }
  const found = r.findings.checks || {};
  modal({ title: t("Yoxlama #{id}", { id: r.id }), size: "lg",
    body: html`<div class="stack"><div class="row wrap">${runBadge(r.status)}<span class="small muted">${fmtDateTime(r.started_at)} · ${t("son hadisə № {n}", { n: r.head_seq ?? "—" })}</span></div>
      ${Object.entries(r.summary).map(([k, v]) => html`<div><div class="row wrap"><b>${CHECKS()[k] || k}</b> ${runBadge(v.status)}
          ${v.findings ? html`<span class="small muted">${t("{n} uyğunsuzluq", { n: v.findings })}</span>` : ""}${v.note ? html`<span class="tiny muted">${v.note}</span>` : ""}</div>
        ${(found[k] || []).length ? html`<ul class="int-findings">${found[k].slice(0, 50).map((f) => html`<li class="small"><code>${Object.entries(f).map(([a, b]) => `${a}=${b}`).join(" ")}</code></li>`)}</ul>` : ""}</div>`)}
      ${(r.findings.restore || []).length ? html`<p class="small" style="margin:0">${t("Ehtiyat nüsxədən bərpa: itən aralıq ayrıca göstərilir")}</p>` : ""}</div>` });
}

async function runsTab(box) {
  let r;
  try { r = await api.get("/api/integrity/runs"); } catch (err) { mount(box, failed(err.message)); return; }
  mount(box, r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Gecə yoxlamaları")}"><table class="table"><thead><tr>
      <th>${t("Vaxt")}</th><th>${t("Nəticə")}</th>${Object.values(CHECKS()).map((l) => html`<th class="center">${l}</th>`)}<th></th></tr></thead><tbody>
      ${r.items.map((x) => html`<tr><td class="small nowrap">${fmtDateTime(x.started_at)}</td><td>${runBadge(x.status)}</td>
        ${Object.keys(CHECKS()).map((k) => { const v = x.summary[k] || {}; return html`<td class="center">${v.status === "ok" ? ok() : v.status === "skipped" ? "—" : html`<b class="int-bad">${v.findings}</b>`}</td>`; })}
        <td><button class="btn btn-ghost btn-sm" data-run="${x.id}">${t("Ətraflı")}</button></td></tr>`)}</tbody></table></div>`
    : empty("clock", t("Gecə yoxlaması hələ işləməyib"), t("Yoxlama hər gecə 03:00-da işləyir; açıq imtahan olduqda gözləyir.")));
  on(box, "click", "[data-run]", (e, b) => runModal(b.dataset.run));
}

const ROOTS = { daily: t("Gündəlik"), genesis: t("Başlanğıc"), close: t("Cədvəl bağlandı"), correct: t("Düzəlişin tətbiqi"), term_close: t("Semestr bağlandı"),
  restore: t("Ehtiyat nüsxədən bərpa") };
// the audit row of undelivered roots in words: «#1 genesis 2026-12-22: mail, sink; …» (LANG-15)
export const undelivered = (detail) => detail.split("; ").map((x) => { const [, id, kind, day, where] = x.match(/^#(\d+) (\w+) ([\d-]+): (.+)$/) || [];
  return id ? t("Kök № {id} ({kind}, {day}) çatdırılmayıb: {where}", { id, kind: ROOTS[kind] || kind, day: fmtDate(day),
    where: where.split(", ").map((w) => ({ mail: t("E-poçt"), sink: t("Kənar fayl") })[w] || w).join(", ") }) : x; }).join("; ");
async function rootsTab(box) {
  let r;
  try { r = await api.get("/api/integrity/roots"); } catch (err) { mount(box, failed(err.message)); return; }
  mount(box, html`<p class="small muted">${t("Kök dəftərin son hadisəsinin imzasıdır. O, hər gün tədris hissəsinə və təhlükəsizlik əlaqəsinə e-poçtla göndərilir və kənar fayla yazılır: bazanı dəyişən şəxs onu geri ala bilmir.")}</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Köklər")}"><table class="table"><thead><tr><th>${t("Gün")}</th><th>${t("Növ")}</th><th class="center">${t("Hadisə №")}</th>
      <th>${t("Kök")}</th><th>${t("E-poçt")}</th><th>${t("Kənar fayl")}</th></tr></thead><tbody>
      ${r.items.map((x) => html`<tr><td class="nowrap">${fmtDate(x.day)}</td><td>${ROOTS[x.kind] || x.kind}</td><td class="center">${x.seq}</td>
        <td><code class="int-mac" title="${x.mac}">${x.mac.slice(0, 16)}…</code></td>
        <td>${x.sent_at ? ok() : html`<span class="badge b-red">${t("Göndərilməyib")}</span>`}</td>
        <td>${x.sink_at ? ok() : html`<span class="badge b-red">${t("Yazılmayıb")}</span>`}</td></tr>`)}</tbody></table></div>`);
}

// ---------------------------------------------------------------- the ledger
async function ledgerView(box, f, redraw) {
  const qs = Object.entries(f).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  let r, refused = "";
  try { r = await api.get(`/api/integrity/ledger?${qs}`); }
  catch (err) { r = { items: [], total: 0, page: 1, pages: 1 }; refused = err.message; }      // the filters stay with the reason
  const student = S.user.role === "student";
  const ctx = r.items.length && "request_id" in r.items[0];
  mount(box, html`<form class="row wrap mb int-filters" id="lf">
      ${student ? "" : html`<label class="field"><span class="label">${t("Fənnin kodu")}</span><input class="input input-sm" name="course" value="${f.course || ""}"></label>
        <label class="field"><span class="label">${t("Tələbə: ad və ya bilet №")}</span><input class="input input-sm" name="student" value="${f.student || ""}"></label>
        <label class="field"><span class="label">${t("Kim: ad və ya istifadəçi adı")}</span><input class="input input-sm" name="actor" value="${f.actor || ""}"></label>`}
      <label class="field"><span class="label">${t("Növ")}</span><select class="input input-sm" name="kind"><option value="">${t("Hamısı")}</option>
        ${Object.entries(KINDS()).map(([k, l]) => html`<option value="${k}" ${k === f.kind ? "selected" : ""}>${l}</option>`)}</select></label>
      <label class="field"><span class="label">${t("Başlanğıc")}</span><input class="input input-sm" type="date" name="from" value="${f.from || ""}"></label>
      <label class="field"><span class="label">${t("Son")}</span><input class="input input-sm" type="date" name="to" value="${f.to || ""}"></label>
      <button class="btn btn-sm" type="submit">${ic("search", 14)} ${t("Süz")}</button></form>
    ${refused ? "" : html`<p class="small muted">${t("{n} hadisə", { n: r.total })}</p>`}
    ${r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Qiymət dəftəri")}"><table class="table"><thead><tr>
      <th class="center">№</th><th>${t("Vaxt")}</th><th>${t("Növ")}</th><th>${t("Fənn")}</th>${student ? "" : html`<th>${t("Tələbə")}</th>`}<th>${t("Komponent")}</th>
      <th>${t("Əvvəl")}</th><th>${t("Sonra")}</th><th>${t("Kim")}</th><th>${t("Səbəb")}</th>${ctx ? html`<th>${t("Mənbə")}</th>` : ""}</tr></thead><tbody>
      ${r.items.map((x) => html`<tr><td class="center tiny">${x.seq}</td><td class="small nowrap">${fmtDateTime(x.at)}</td><td>${KINDS()[x.kind] || x.kind}</td>
        <td>${x.course_code || x.course_name || "—"}</td>${student ? "" : html`<td>${x.student || (x.user_id ? `#${x.user_id}` : "—")}</td>`}<td class="small">${COMPONENTS()[x.component] || x.component || "—"}</td>
        <td class="small">${value(x.old)}</td><td class="small">${value(x.new)}</td><td class="small">${x.actor || (x.actor_id ? `#${x.actor_id}` : t("Sistem"))}</td>
        <td class="small">${x.reason || ""}</td>${ctx ? html`<td class="tiny muted">${roleName(x.actor_role)} ${x.ip || ""} ${x.session || ""}</td>` : ""}</tr>`)}
      </tbody></table></div>${pager(r, "data-lpage")}` : refused ? empty("search", refused, t("Filtrləri dəyişin və ya sıfırlayın.")) : empty("search", t("Bu filtrlərə uyğun hadisə yoxdur"))}`);
  box.querySelector("#lf").addEventListener("submit", (e) => {
    e.preventDefault();
    redraw({ ...Object.fromEntries(new FormData(e.target).entries()), page: 1 });
  });
  on(box, "click", "[data-lpage]", (e, b) => redraw({ ...f, page: Number(b.dataset.lpage) }));
}

const TABS = () => [["alerts", t("Xəbərdarlıqlar")], ["runs", t("Gecə yoxlaması")], ["roots", t("Köklər")], ["ledger", t("Qiymət dəftəri")]];

route("/academic/integrity", async (el, p, q) => {
  let tab = TABS().some(([k]) => k === q.tab) ? q.tab : "alerts";
  let alerts = { state: "open", page: 1 };
  let ledger = { page: 1 };
  const draw = () => {
    mount(el, html`${pageHead(t("Bütövlük"), t("Qiymət və davamiyyət yazılarının izi: xəbərdarlıqlar, gecə yoxlaması, köklər və qiymət dəftəri."), "", crumbs(t("Bütövlük")),
        { info: t("Xəbərdarlığı tədris hissəsi qeydlə qəbul edir; öz əməlinin xəbərdarlığını qəbul edə bilməz. Üç gün qəbul edilməyən yüksək xəbərdarlıq rəhbərliyə çatdırılır. Zəncir, trigger və kök uyğunsuzluğu administratora yox, tədris hissəsinə, rəhbərliyə və təhlükəsizlik əlaqəsinə göndərilir.") })}
      <div class="card"><div class="card-b"><div class="seg mb wrap" role="tablist" aria-label="${t("Bölmələr")}">${TABS().map(([k, l]) =>
        html`<button role="tab" aria-selected="${k === tab}" class="${k === tab ? "active" : ""}" data-tab="${k}">${l}</button>`)}</div>
      <div id="int-box">${loading()}</div></div></div>`);
    const box = el.querySelector("#int-box");
    if (tab === "alerts") alertsTab(box, alerts.state, alerts.page, (v) => { alerts = v; draw(); });
    else if (tab === "runs") runsTab(box);
    else if (tab === "roots") rootsTab(box);
    else ledgerView(box, ledger, (v) => { ledger = v; draw(); });
  };
  draw();
  on(el, "click", "[data-tab]", (e, b) => { tab = b.dataset.tab; draw(); });
});

route("/ledger", async (el, p, q) => {
  let f = { course: q.course || "", student: q.student || "", page: 1 };
  const draw = () => {
    mount(el, html`${pageHead(t("Qiymət dəftəri"), t("Bal, yekun və davamiyyət yazılarının hər biri: kim, nə vaxt, nəyi nəyə dəyişdi və niyə."), "", crumbs(t("Qiymət dəftəri")),
        { info: t("Dəftər yalnız əlavə olunur: heç bir hadisə dəyişdirilmir və silinmir. Hər kəs öz əhatəsini görür.") })}
      <div class="card"><div class="card-b" id="int-box">${loading()}</div></div>`);
    ledgerView(el.querySelector("#int-box"), f, (v) => { f = v; draw(); });
  };
  draw();
});
