// The academic record's closing acts (Task 49, batch B2): a term's grade statements for the dean's office (close, return,
// a retake sheet), the corrections of closed statements (the dean's office approves first, then the academic office
// applies them), the academic office's registry of orders, the grading scheme proposals and the term's close. Every text
// a person typed (a note, a reason, an order's subject) is shown through the escaping html template, never raw().
import { api, html, mount, on, ic, toast, modal, confirmBox, route, pageHead, loading, failed, empty, go, askCode, t, S, fmtDate, fmtDateTime } from "./core.js";
import { HOME } from "./shell.js";
import { sheetBadge } from "./journal.js";

const crumbs = (title) => [[t("Əsas"), HOME[S.user.role] || "/"], [title]];
const KSTATUS = () => ({ requested: [t("Sorğu verilib"), "b-gray"], office_ok: [t("Dekanlıq təsdiqlədi"), "b-amber"], applied: [t("Tətbiq olundu"), "b-green"],
  rejected: [t("Rədd edildi"), "b-red"], cancelled: [t("Ləğv edildi"), "b-gray"], expired: [t("Vaxtı keçdi"), "b-gray"], stale: [t("Köhnəlib"), "b-gray"] });
const day = (s) => (s ? fmtDate(`${String(s).slice(0, 10)}T00:00`) : "—");   // a calendar day, read in local time (LA-11)
const kBadge = (s) => { const [l, c] = KSTATUS()[s] || [s, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };
const RESULT = () => ({ passed: t("keçdi"), exam_min: t("imtahan < minimum"), pass_mark: t("cəm < keçid"), not_admitted: t("buraxılmayıb"),
  absent: t("gəlməyib"), late: t("bağlanmadan sonra yazılıb") });
const pager = (r, attr) => (r.pages > 1 ? html`<div class="row wrap card-b">${r.page > 1 ? html`<button class="btn btn-sm" ${attr}="${r.page - 1}">${t("Əvvəlki")}</button>` : ""}
  <span class="small muted">${t("Səhifə {p} / {n}", { p: r.page, n: r.pages })}</span>
  ${r.page < r.pages ? html`<button class="btn btn-sm" ${attr}="${r.page + 1}">${t("Növbəti")}</button>` : ""}</div>` : "");

// a proposed grading or attendance rule, by the settings page's own labels (LA-6): never its stored JSON
function schemeValue(section, v) {
  const line = (label, value) => html`<div><span class="muted">${label}:</span> ${value}</div>`;
  if (section === "grading") {
    return html`<div class="tiny stack sm" style="margin-top:6px">
      ${line(t("Komponentlər"), (v.components || []).map((x) => `${x.name} — ${x.max}`).join("; "))}
      ${line(t("İmtahan"), `${v.exam.name} — ${v.exam.max}`)}${line(t("İmtahanın minimumu"), v.exam.min)}${line(t("Keçid balı"), v.pass_mark)}
      ${line(t("Hərf şkalası"), (v.scale || []).map((x) => `${x[0]} ${x[1]}`).join(" · "))}</div>`;
  }
  return html`<div class="tiny stack sm" style="margin-top:6px">${line(t("Buraxılmış dərslərin həddi, %"), v.limit_percent)}
    ${line(t("Üzrlü qayıb həddə sayılır"), v.excused_counts_toward_limit ? t("Bəli") : t("Xeyr"))}
    ${line(t("Davamiyyət balı cədvəli"), (v.points_rule || []).map((x) => `${x[0]}% → ${x[1]}`).join(" · ") || "—")}</div>`;
}

async function openDoc(id) {
  try { const r = await api.post(`/api/documents/${id}/link`); window.open(r.url, "_blank", "noopener"); }
  catch (err) { toast(err.message, "err"); }
}

// ---------------------------------------------------------------- a statement: its rows and the dean's office's acts
async function statementModal(id, after) {
  let v;
  try { v = await api.get(`/api/journal/statements/${id}`); } catch (err) { toast(err.message, "err"); return; }
  const st = v.statement;
  const keys = v.rows.length ? Object.keys(v.rows[0].cells) : [];
  const w = modal({ title: `${st.course_code} · ${st.group_name || t("Qrupsuz tələbələr")} · ${t("Cəhd")} ${st.attempt_no}`, size: "lg",
    body: html`<div class="stack"><div class="row wrap">${sheetBadge(st.status)}${v.overdue ? html`<span class="badge b-red">${t("Gecikir")}</span>` : ""}
        ${st.document_id ? html`<button class="btn btn-sm" data-doc="${st.document_id}">${ic("qr", 14)} ${t("Sənəd")}</button>` : ""}</div>
      ${st.returned_note && st.status === "open" ? html`<p class="small muted" style="margin:0">${t("Qaytarılıb: {note}", { note: st.returned_note })}</p>` : ""}
      <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Cədvəlin sətirləri")}"><table class="table"><thead><tr><th>${t("Tələbə")}</th>
        ${keys.map((k) => html`<th class="center">${k}</th>`)}<th class="center">${t("Davamiyyət")}</th><th class="center">${t("Cəm")}</th><th class="center">${t("Qiymət")}</th>
        <th>${t("Nəticə")}</th></tr></thead><tbody>
        ${v.rows.map((r) => html`<tr><td>${r.full_name} <span class="tiny muted">${r.student_no || ""}</span></td>${keys.map((k) => html`<td class="center">${r.cells[k] ?? "—"}</td>`)}
          <td class="center">${r.attendance ?? "—"}</td><td class="center">${r.total ?? "—"}</td><td class="center">${r.letter || "—"}</td><td>${RESULT()[r.result] || r.result}</td></tr>`)}
      </tbody></table></div></div>`,
    actions: [
      ...(v.can_return ? [{ label: t("Qaytar"), cls: "btn-ghost", onClick: () => { giveBack(id, after); } }] : []),
      ...(v.can_retake && v.eligible.length ? [{ label: t("Təkrar imtahan vərəqi"), cls: "btn-ghost", onClick: () => { retake(id, v.eligible, after); } }] : []),
      ...(v.can_close ? [{ label: t("Cədvəli bağla"), cls: "btn-primary", onClick: async () => {
        if (!(await confirmBox(t("Cədvəli bağla"), t("Cədvəl bağlanacaq və QR kodlu sənəd kimi veriləcək. Bundan sonra bal yalnız düzəliş sorğusu ilə dəyişir. Davam edək?"), t("Cədvəli bağla")))) return false;
        try { await api.post(`/api/journal/statements/${id}/close`); toast(t("Cədvəl bağlandı"), "ok"); after(); }
        catch (err) { toast(err.message, "err"); return false; }
      } }] : [])] });
  on(w.el, "click", "[data-doc]", (e, b) => openDoc(b.dataset.doc));
}

function giveBack(id, after) {
  modal({ title: t("Cədvəli qaytar"), size: "sm", body: html`<div class="field"><label class="label" for="ret-note">${t("Qaytarmanın səbəbi")}</label>
      <textarea class="input" id="ret-note" rows="3" maxlength="500"></textarea></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Qaytar"), cls: "btn-primary", onClick: async (w) => {
      try { await api.post(`/api/journal/statements/${id}/return`, { note: w.querySelector("#ret-note").value }); toast(t("Cədvəl müəllimə qaytarıldı"), "ok"); after(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] });
}

function retake(id, eligible, after) {
  modal({ title: t("Təkrar imtahan vərəqi"), size: "sm", body: html`<fieldset class="stack"><legend class="small muted">${t("Vərəqə düşən tələbələrin yalnız imtahan xanası və yekunu açılır.")}</legend>
      ${eligible.map((x) => html`<label class="check"><input type="checkbox" data-st="${x.id}" ${x.result !== "late" ? "checked" : ""}> ${x.full_name}
        <span class="tiny muted">${RESULT()[x.result] || x.result}</span></label>`)}</fieldset>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Vərəqi aç"), cls: "btn-primary", onClick: async (w) => {
      const ids = [...w.querySelectorAll("[data-st]:checked")].map((x) => Number(x.dataset.st));
      try { await api.post(`/api/journal/statements/${id}/retake`, { student_ids: ids }); toast(t("Təkrar imtahan vərəqi açıldı"), "ok"); after(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] });
}

// the terms a list may show (newest first) and the one shown: ?term=, else the server's current one (Task 49: a summer
// school's or the last term's statements are closed while the next term runs)
async function termsList() {
  try { return await api.all("/api/directory/terms?active=1"); } catch { return []; }
}
const termPick = (terms, shown, id) => (terms.length > 1 ? html`<label class="sr-only" for="${id}">${t("Semestr")}</label>
  <select class="input input-sm" id="${id}" style="max-width:min(280px,100%)">${terms.map((x) => html`<option value="${x.id}" ${shown && x.id === shown.id ? "selected" : ""}>${x.name}</option>`)}</select>` : "");

// ---------------------------------------------------------------- the dean's office: the term's statements (E3)
route("/office/statements", async (el, p, q) => {
  let status = q.status || "", page = 1, term = /^\d+$/.test(q.term || "") ? q.term : "";
  const terms = await termsList();
  const draw = async () => {
    let r;
    try { r = await api.get(`/api/journal/statements?page=${page}${status ? `&status=${status}` : ""}${term ? `&term=${term}` : ""}`); } catch (err) { mount(el, failed(err.message)); return; }
    mount(el, html`${pageHead(t("Qiymət cədvəlləri"), t("Fənn, qrup və cəhd üzrə cədvəllər: müəllim təhvil verir, dekanlıq bağlayır və ya qaytarır."), "", crumbs(t("Qiymət cədvəlləri")))}
      <div class="card"><div class="card-h wrap"><h2>${r.term ? r.term.name : "—"}</h2>${termPick(terms, r.term, "st-term")}
        <label class="sr-only" for="st-status">${t("Vəziyyət")}</label><select class="input input-sm" id="st-status" style="max-width:min(220px,100%)">
          ${[["", t("Hamısı")], ["open", t("Açıq")], ["submitted", t("Təhvil verilib")], ["closed", t("Bağlanıb")]].map(([k, l]) => html`<option value="${k}" ${k === status ? "selected" : ""}>${l}</option>`)}</select></div>
      ${r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Qiymət cədvəlləri")}"><table class="table"><thead><tr><th>${t("Fənn")}</th><th>${t("Qrup")}</th>
        <th>${t("Cəhd")}</th><th>${t("Tələbə")}</th><th>${t("Vəziyyət")}</th><th>${t("Təhvil verilib")}</th><th></th></tr></thead><tbody>
        ${r.items.map((x) => html`<tr><td class="small">${x.course_code} · ${x.course_name}</td><td>${x.group_name || t("Qrupsuz tələbələr")}</td><td>${x.attempt_no}</td><td>${x.students}</td>
          <td>${sheetBadge(x.status)}${x.overdue ? html` <span class="badge b-red">${t("Gecikir")}</span>` : ""}</td><td class="small nowrap">${fmtDateTime(x.submitted_at)}</td>
          <td>${x.id ? html`<button class="btn btn-sm" data-st="${x.id}">${t("Aç")}</button>` : ""}</td></tr>`)}</tbody></table></div>${pager(r, "data-page")}`
        : html`<div class="card-b">${empty("list", t("Cədvəl yoxdur"), t("Bu semestrdə sizin əhatənizdə cədvəl tapılmadı."))}</div>`}</div>`);
  };
  on(el, "change", "#st-status", (e, s) => { status = s.value; page = 1; draw(); });
  on(el, "change", "#st-term", (e, s) => { term = s.value; page = 1; draw(); });
  on(el, "click", "[data-page]", (e, b) => { page = Number(b.dataset.page); draw(); });
  on(el, "click", "[data-st]", (e, b) => statementModal(Number(b.dataset.st), draw));
  mount(el, loading());
  draw();
});

// ---------------------------------------------------------------- corrections: a list with the acts of each role (E4)
function correctionsTable(r, acts) {
  return html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Düzəliş sorğuları")}"><table class="table"><thead><tr><th>${t("Fənn")}</th><th>${t("Tələbə")}</th>
    <th>${t("Komponent")}</th><th>${t("Bal")}</th><th>${t("Əmr")}</th><th>${t("Səbəb")}</th><th>${t("Vəziyyət")}</th><th></th></tr></thead><tbody>
    ${r.items.map((k) => html`<tr><td class="small">${k.course_code}</td><td>${k.student} <span class="tiny muted">${k.student_no || ""}</span></td><td class="small">${k.component}</td>
      <td class="nowrap">${k.old ?? "—"} → <b>${k.new}</b></td><td class="small nowrap">${k.order_no} · ${day(k.order_date)}</td><td class="small">${k.reason}
        ${k.note && k.status === "rejected" ? html`<div class="tiny muted">${t("Rədd səbəbi: {note}", { note: k.note })}</div>` : ""}</td>
      <td>${kBadge(k.status)}<div class="tiny muted">${k.requested_by_name || ""}</div></td><td class="nowrap">${acts(k)}</td></tr>`)}</tbody></table></div>`;
}

function rejectCorrection(id, after) {
  modal({ title: t("Düzəlişi rədd et"), size: "sm", body: html`<div class="field"><label class="label" for="kr-note">${t("Rədd etmənin səbəbi")}</label>
      <textarea class="input" id="kr-note" rows="3" maxlength="500"></textarea></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Rədd et"), cls: "btn-primary", onClick: async (w) => {
      try { await api.post(`/api/journal/corrections/${id}/reject`, { note: w.querySelector("#kr-note").value }); toast(t("Rədd edildi"), "ok"); after(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] });
}

route("/office/corrections", async (el) => {
  let page = 1;
  const draw = async () => {
    let r;
    try { r = await api.get(`/api/journal/corrections?status=requested&page=${page}`); } catch (err) { mount(el, failed(err.message)); return; }
    mount(el, html`${pageHead(t("Düzəliş sorğuları"), t("Bağlanmış cədvəldə balın düzəlişi: dekanlığın təsdiqindən sonra tədris hissəsi tətbiq edir."), "", crumbs(t("Düzəliş sorğuları")))}
      <div class="card">${r.items.length ? html`${correctionsTable(r, (k) => (k.can_approve ? html`<button class="btn btn-sm btn-primary" data-ok="${k.id}">${t("Təsdiqlə")}</button>
          <button class="btn btn-sm btn-ghost" data-no="${k.id}">${t("Rədd et")}</button>` : ""))}${pager(r, "data-page")}`
        : html`<div class="card-b">${empty("check", t("Gözləyən sorğu yoxdur"))}</div>`}</div>`);
  };
  on(el, "click", "[data-ok]", async (e, b) => {
    try { await api.post(`/api/journal/corrections/${b.dataset.ok}/approve`); toast(t("Təsdiqləndi: tədris hissəsinə göndərildi"), "ok"); draw(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "[data-no]", (e, b) => rejectCorrection(b.dataset.no, draw));
  on(el, "click", "[data-page]", (e, b) => { page = Number(b.dataset.page); draw(); });
  mount(el, loading());
  draw();
});

route("/journal/corrections", async (el) => {
  let page = 1;
  const draw = async () => {
    let r;
    try { r = await api.get(`/api/journal/corrections?page=${page}`); } catch (err) { mount(el, failed(err.message)); return; }
    mount(el, html`${pageHead(t("Düzəliş sorğuları"), t("Bağlanmış cədvəldə bal yalnız dekanlığın və tədris hissəsinin təsdiqi ilə, reyestrdəki əmr əsasında dəyişir."), "",
        [[t("Əsas"), HOME[S.user.role] || "/"], [t("Elektron jurnal"), "/journal"], [t("Düzəliş sorğuları")]])}
      <div class="card">${r.items.length ? html`${correctionsTable(r, (k) => (k.can_cancel ? html`<button class="btn btn-sm btn-ghost" data-cancel="${k.id}">${t("Geri götür")}</button>` : ""))}${pager(r, "data-page")}`
        : html`<div class="card-b">${empty("check", t("Düzəliş sorğusu yoxdur"), t("Sorğu qiymət cədvəlindəki bağlanmış qrupdan verilir."))}</div>`}</div>`);
  };
  on(el, "click", "[data-cancel]", async (e, b) => {
    try { await api.post(`/api/journal/corrections/${b.dataset.cancel}/cancel`); toast(t("Sorğu geri götürüldü"), "ok"); draw(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "[data-page]", (e, b) => { page = Number(b.dataset.page); draw(); });
  mount(el, loading());
  draw();
});

// ---------------------------------------------------------------- the academic office: the academic record (E5)
const TABS = () => [["corrections", t("Düzəlişlər")], ["orders", t("Əmrlər reyestri")], ["schemes", t("Sxem təklifləri")], ["term", t("Semestrin bağlanması")]];

route("/academic/records", async (el, p, q) => {
  let tab = TABS().some(([k]) => k === q.tab) ? q.tab : "corrections";
  let pending = [], tm = null;                                // the corrections waiting and the term shown (the handlers below read them)
  const head = () => html`${pageHead(t("Akademik qeyd"), t("Əmrlər reyestri, bağlanmış cədvəllərə düzəlişlər, qiymətləndirmə sxemi və semestrin bağlanması."), "", crumbs(t("Akademik qeyd")))}
    <div class="seg mb" role="tablist">${TABS().map(([k, l]) => html`<button role="tab" aria-selected="${k === tab}" class="${k === tab ? "active" : ""}" data-tab="${k}">${l}</button>`)}</div>`;
  const draw = () => ({ corrections, orders, schemes, term })[tab]();
  const corrections = async () => {
    let r;
    try { r = await api.get("/api/journal/corrections?status=office_ok"); } catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; }
    pending = r.items;
    mount(el, html`${head()}<div class="card"><div class="card-h wrap"><h2>${t("Dekanlığın təsdiqlədiyi düzəlişlər")}</h2>
        ${r.items.length > 1 ? html`<button class="btn btn-sm btn-primary" id="k-all">${t("Hamısını tətbiq et ({n})", { n: r.items.length })}</button>` : ""}</div>
      ${r.items.length ? correctionsTable(r, (k) => (k.can_approve ? html`<button class="btn btn-sm btn-primary" data-apply="${k.id}">${t("Tətbiq et")}</button>
          <button class="btn btn-sm btn-ghost" data-no="${k.id}">${t("Rədd et")}</button>` : ""))
        : html`<div class="card-b">${empty("check", t("Tətbiq gözləyən düzəliş yoxdur"))}</div>`}</div>`);
  };
  const orders = async () => {
    let r;
    try { r = await api.get("/api/academic/orders"); } catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; }
    mount(el, html`${head()}<div class="card"><div class="card-h wrap"><h2>${t("Əmrlər reyestri")}</h2>
        <button class="btn btn-sm btn-primary" id="o-new">${ic("plus", 14)} ${t("Əmr daxil et")}</button></div>
      ${r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Əmrlər reyestri")}"><table class="table"><thead><tr><th>${t("Nömrə")}</th><th>${t("Tarix")}</th>
        <th>${t("Mövzu")}</th><th>${t("Daxil edən")}</th><th>${t("Düzəliş")}</th><th></th></tr></thead><tbody>
        ${r.items.map((o) => html`<tr><td class="nowrap">${o.order_no}</td><td class="nowrap">${day(o.order_date)}</td><td class="small">${o.subject}</td><td class="small">${o.entered_by_name || "—"}</td>
          <td>${o.used}</td><td><a class="btn btn-sm btn-ghost" href="/api/academic/orders/${o.id}/file" target="_blank" rel="noopener">${ic("file", 14)} ${t("Skan")}</a></td></tr>`)}</tbody></table></div>`
        : html`<div class="card-b">${empty("file", t("Reyestrdə əmr yoxdur"))}</div>`}</div>`);
  };
  const newOrder = () => modal({ title: t("Əmr daxil et"), body: html`<div class="stack">
        <div class="row wrap"><div class="field"><label class="label" for="o-no">${t("Nömrə")}</label><input class="input" id="o-no" maxlength="40"></div>
          <div class="field"><label class="label" for="o-date">${t("Tarix")}</label><input class="input" id="o-date" type="date"></div></div>
        <div class="field"><label class="label" for="o-subj">${t("Mövzu")}</label><input class="input" id="o-subj" maxlength="300"></div>
        <div class="field"><label class="label" for="o-file">${t("Əmrin skanı (PDF, JPG və ya PNG)")}</label><input class="input" id="o-file" type="file" accept=".pdf,.jpg,.jpeg,.png"></div></div>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
        const f = w.querySelector("#o-file").files[0];
        if (!f) { toast(t("Əmrin skan faylını (PDF, JPG və ya PNG) özünüz yükləyin"), "err"); return false; }
        try {
          const b64 = await new Promise((ok, bad) => { const rd = new FileReader(); rd.onload = () => ok(String(rd.result).split(",", 2)[1] || ""); rd.onerror = bad; rd.readAsDataURL(f); });
          const up = await api.post("/api/files", { filename: f.name, content_b64: b64 });
          await api.post("/api/academic/orders", { order_no: w.querySelector("#o-no").value, order_date: w.querySelector("#o-date").value,
            subject: w.querySelector("#o-subj").value, kind: "grade_correction", file_id: up.id });
          toast(t("Əmr reyestrə daxil edildi"), "ok"); orders();
        } catch (err) { toast(err.message, "err"); return false; }
      } }] });
  const schemes = async () => {
    let r;
    try { r = await api.get("/api/academic/schemes"); } catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; }
    const STATE = { pending: t("Təsdiq gözləyir"), approved: t("Təsdiqləndi"), rejected: t("Rədd edildi") };
    mount(el, html`${head()}<div class="card"><div class="card-h"><h2>${t("Qiymətləndirmə və davamiyyət ayarlarının dəyişməsi")}</h2></div>
      ${r.items.length ? html`<div class="list card-b">${r.items.map((x) => html`<div class="list-item"><div class="grow"><b class="small">${x.section === "grading" ? t("Qiymətləndirmə") : t("Davamiyyət")}</b>
          · <span class="small">${t("Qüvvəyə minir: {term}", { term: x.term_name || "—" })}</span> · <span class="small muted">${x.proposed_by_name || ""}</span>
          ${schemeValue(x.section, x.value)}
          ${x.note ? html`<div class="tiny muted">${x.note}</div>` : ""}</div>
        ${x.status === "pending" && S.user.role === "academic_office" ? html`<button class="btn btn-sm btn-primary" data-sok="${x.id}">${t("Təsdiqlə")}</button>
          <button class="btn btn-sm btn-ghost" data-sno="${x.id}">${t("Rədd et")}</button>` : html`<span class="badge b-gray">${STATE[x.status] || x.status}</span>`}</div>`)}</div>`
        : html`<div class="card-b">${empty("check", t("Təklif yoxdur"), t("Administrator ayarlarda qiymətləndirmə və ya davamiyyət qaydasını dəyişdikdə təklif burada görünür."))}</div>`}</div>`);
  };
  let terms = null, termId = /^\d+$/.test(q.term || "") ? q.term : "";
  const term = async () => {
    let r, open;
    const of = termId ? `&term=${termId}` : "";
    try { [r, open] = await Promise.all([api.get(`/api/journal/statements?page=1${of}`), api.get(`/api/journal/statements?status=open${of}`)]); }
    catch (err) { mount(el, html`${head()}${failed(err.message)}`); return; }
    terms = terms || await termsList();
    tm = r.term;
    mount(el, html`${head()}<div class="card"><div class="card-h wrap"><h2>${tm ? tm.name : "—"}</h2>${termPick(terms, tm, "t-term")}</div><div class="card-b stack">
      ${tm && tm.closed_at ? html`<p style="margin:0">${sheetBadge("closed")} ${t("Semestr bağlanıb: {d}", { d: day(tm.closed_at) })}</p>`
        : html`<p class="small muted" style="margin:0">${t("Semestr yalnız bütün cədvəllər bağlandıqdan sonra bağlanır. Bundan sonra onun balları, davamiyyəti və dərsləri dəyişmir.")}</p>
          <p class="small" style="margin:0">${t("Bağlanmamış cədvəl: {n}", { n: open.total })}</p>
          ${tm ? html`<button class="btn btn-primary" id="t-close" style="align-self:flex-start">${t("Semestri bağla")}</button>` : ""}`}</div></div>`);
  };
  // the delegated handlers, once for the page (a tab's redraw adds none)
  on(el, "click", "#k-all", async () => {
    const code = await askCode(t("Düzəlişlərin tətbiqi"));
    if (code === null) return;
    try {
      const res = await api.post("/api/journal/corrections/apply", { ids: pending.map((k) => k.id), code });
      const ok = res.items.filter((x) => x.status === "ok").length;
      toast(t("Tətbiq olundu: {n} / {total}", { n: ok, total: res.items.length }), ok === res.items.length ? "ok" : "err"); corrections();
    } catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#o-new", () => newOrder());
  on(el, "click", "[data-sok]", async (e, b) => {
    const code = await askCode(t("Sxemin təsdiqi"));
    if (code === null) return;
    try { await api.post(`/api/academic/schemes/${b.dataset.sok}/approve`, { code }); toast(t("Təsdiqləndi"), "ok"); schemes(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "[data-sno]", (e, b) => modal({ title: t("Təklifi rədd et"), size: "sm", body: html`<div class="field"><label class="label" for="sr-note">${t("Rədd etmənin səbəbi")}</label>
      <textarea class="input" id="sr-note" rows="3" maxlength="500"></textarea></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Rədd et"), cls: "btn-primary", onClick: async (w) => {
      try { await api.post(`/api/academic/schemes/${b.dataset.sno}/reject`, { note: w.querySelector("#sr-note").value }); toast(t("Rədd edildi"), "ok"); schemes(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] }));
  on(el, "click", "#t-close", async () => {
    if (!tm || !(await confirmBox(t("Semestrin bağlanması"), t("Semestr bağlanacaq və bu geri qaytarılmır. Davam edək?"), t("Təsdiqlə"), true))) return;
    const code = await askCode(t("Semestrin bağlanması"));
    if (code === null) return;
    try { await api.post(`/api/academic/terms/${tm.id}/close`, { code }); toast(t("Semestr bağlandı"), "ok"); term(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "[data-tab]", (e, b) => { tab = b.dataset.tab; draw(); });
  on(el, "change", "#t-term", (e, s) => { termId = s.value; term(); });
  on(el, "click", "[data-apply]", async (e, b) => {
    const code = await askCode(t("Düzəlişin tətbiqi"));
    if (code === null) return;
    try { await api.post(`/api/journal/corrections/${b.dataset.apply}/approve`, { code }); toast(t("Düzəliş tətbiq olundu"), "ok"); draw(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "[data-no]", (e, b) => rejectCorrection(b.dataset.no, draw));
  on(el, "click", "[data-go]", (e, b) => go(b.dataset.go));
  mount(el, loading());
  draw();
});
