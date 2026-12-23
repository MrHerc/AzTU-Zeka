// Office hours (Task 34; Task 52, B3). A teacher's weekly ranges and one-off dates with up to ten seats a slot, closed
// days with their reason, the meetings with a reason for each cancel; a student books a free seat with a teacher who
// teaches them, sees the online address once booked and writes to the teacher; the dean's office and the department head
// read numbers per teacher (/staff/office-hours): no student, topic or reason. Nothing is kept in the browser (MSA-30).
import { api, html, mount, on, ic, toast, modal, route, pageHead, loading, failed, empty, confirmBox, fmtDate, t, S } from "./core.js";

const WEEKDAY = () => ["", t("Bazar ertəsi"), t("Çərşənbə axşamı"), t("Çərşənbə"), t("Cümə axşamı"), t("Cümə"), t("Şənbə")];
const region = (label, inner) => html`<div class="table-wrap" tabindex="0" role="region" aria-label="${label}">${inner}</div>`;
const when = (b) => html`${fmtDate(b.day)} ${b.start}–${b.end}`;
const online = (url) => html`<a href="${url}" target="_blank" rel="noopener noreferrer">${t("Onlayn görüşə qoşul")} ${ic("link", 13)}</a>`;
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

const state = (b) => {
  if (b.status === "booked") return html`<span class="badge b-green">${t("Gözlənilir")}</span>`;
  const who = b.cancelled_by === "teacher" ? t("Müəllim ləğv edib") : t("Tələbə ləğv edib");
  return html`<span class="badge b-gray">${who}</span>${b.late ? html` <span class="badge b-amber">${t("son anda ləğv")}</span>` : ""}
    ${b.cancel_reason ? html`<div class="small muted">${t("Səbəb")}: ${b.cancel_reason}</div>` : ""}`;
};

const reasonModal = (title, required, send) => modal({ title,
  body: html`<label class="field"><span>${required ? t("Səbəb") : t("Səbəb (istəyə görə)")}</span>
    <textarea class="input" name="reason" rows="3" maxlength="300" ${required ? "required" : ""}></textarea></label>
    <p class="small muted">${t("Səbəbi yalnız görüşün tələbəsi qəbul saatları səhifəsində görür; bildirişdə və e-poçtda yazılmır.")}</p>`,
  actions: [{ label: t("İmtina"), cls: "btn-ghost" }, { label: t("Ləğv et"), cls: "btn-danger", onClick: async (w) => {
    try { await send(w.querySelector("[name=reason]").value.trim()); } catch (err) { toast(err.message, "err"); return false; }
  } }] });

// ---- the teacher's page
async function teacherPage(el) {
  const [hours, closed, bookings] = await Promise.all([api.get("/api/office-hours"), api.get("/api/office-hours/closed"), api.get("/api/office-hours/bookings")]);
  const today = iso(new Date());
  const rangeRow = (h) => html`<tr><th scope="row">${h.day ? fmtDate(h.day) : WEEKDAY()[h.weekday]}</th><td>${h.start}–${h.end}</td>
    <td>${t("{n} dəq.", { n: h.slot_min })}</td><td>${t("{n} nəfər", { n: h.capacity })}</td><td class="small">${h.place || ""}${h.online_url ? html` ${online(h.online_url)}` : ""}</td>
    <td><button class="btn btn-ghost btn-sm" data-end="${h.id}">${t("Bitir")}</button></td></tr>`;
  const meetingRow = (b) => html`<tr><td>${when(b)}</td><td>${b.student}</td><td class="small">${b.topic || ""}</td><td>${state(b)}</td>
    <td>${b.can_cancel ? html`<button class="btn btn-ghost btn-sm" data-cancel="${b.id}">${t("Ləğv et")}</button>` : ""}</td></tr>`;
  mount(el, html`${pageHead(t("Qəbul saatları"), t("Tələbələriniz iki həftə əvvəlcədən qəbula yazılır; bir görüşə 10 nəfərədək"))}
    <div class="card pad stack"><h2 class="h3 oh-h">${t("Yeni aralıq")}</h2>
      <div class="row wrap" style="gap:8px">
        <label class="field"><span>${t("Təkrarlanma")}</span><select class="input" name="kind"><option value="weekly">${t("Hər həftə")}</option><option value="once">${t("Bir tarixdə")}</option></select></label>
        <label class="field" data-weekly><span>${t("Həftənin günü")}</span><select class="input" name="weekday">${WEEKDAY().slice(1).map((d, i) => html`<option value="${i + 1}">${d}</option>`)}</select></label>
        <label class="field" data-once hidden><span>${t("Tarix")}</span><input class="input" name="day" type="date" min="${today}"></label>
        <label class="field"><span>${t("Başlanğıc")}</span><input class="input" name="start" type="time" value="14:00"></label>
        <label class="field"><span>${t("Son")}</span><input class="input" name="end" type="time" value="16:00"></label>
        <label class="field"><span>${t("Görüşün müddəti")}</span><select class="input" name="slot_min">${[10, 15, 20, 30, 45, 60].map((m) => html`<option value="${m}" ${m === 15 ? "selected" : ""}>${t("{n} dəq.", { n: m })}</option>`)}</select></label>
        <label class="field"><span>${t("Bir görüşə tələbə")}</span><input class="input" name="capacity" type="number" min="1" max="10" value="1"></label>
        <label class="field"><span>${t("Otaq")}</span><input class="input" name="place" maxlength="80" placeholder="${t("Otaq, məsələn, EK-305")}"></label>
        <label class="field"><span>${t("Onlayn keçid")}</span><input class="input" name="online_url" type="url" maxlength="300" placeholder="https://…"></label>
      </div>
      <div><button class="btn btn-primary" data-add>${t("Əlavə et")}</button></div></div>
    <div class="card pad mt"><h2 class="h3 oh-h">${t("Aralıqlar")}</h2>${hours.length ? region(t("Aralıqlar"), html`<table class="table"><thead><tr><th scope="col">${t("Gün")}</th><th scope="col">${t("Vaxt")}</th>
      <th scope="col">${t("Görüş")}</th><th scope="col">${t("Yer sayı")}</th><th scope="col">${t("Yer")}</th><th scope="col"><span class="sr-only">${t("Əməliyyat")}</span></th></tr></thead>
      <tbody>${hours.map(rangeRow)}</tbody></table>`) : empty("clock", t("Qəbul saatı yoxdur"))}</div>
    <div class="card pad mt stack"><h2 class="h3 oh-h">${t("Bağlanmış günlər")}</h2>
      <p class="small muted">${t("Bağlanan günün görüşləri ləğv olunur; səbəbi yalnız həmin tələbələr bu səhifədə görür.")}</p>
      ${closed.length ? html`<ul class="stack" style="list-style:none;padding:0;margin:0">${closed.map((x) => html`<li class="row" style="gap:8px"><b>${fmtDate(x.day)}</b><span class="small">${x.reason}</span>
        <button class="btn btn-ghost btn-sm" data-reopen="${x.day}">${t("Yenidən aç")}</button></li>`)}</ul>` : ""}
      <div class="row wrap" style="gap:8px"><label class="field"><span>${t("Tarix")}</span><input class="input" name="close_day" type="date" min="${today}"></label>
        <label class="field" style="flex:1;min-width:200px"><span>${t("Səbəb")}</span><input class="input" name="close_reason" maxlength="300"></label></div>
      <div><button class="btn" data-close>${t("Bu günü bağla")}</button></div></div>
    <div class="card pad mt"><h2 class="h3 oh-h">${t("Görüşlər")}</h2>${bookings.length ? region(t("Görüşlər"), html`<table class="table"><thead><tr><th scope="col">${t("Vaxt")}</th>
      <th scope="col">${t("Tələbə")}</th><th scope="col">${t("Mövzu")}</th><th scope="col">${t("Vəziyyət")}</th><th scope="col"><span class="sr-only">${t("Əməliyyat")}</span></th></tr></thead>
      <tbody>${bookings.map(meetingRow)}</tbody></table>`) : empty("inbox", t("Görüş yoxdur"))}</div>`);
}

// ---- the student's page
async function studentPage(el, pick) {
  const [teachers, bookings] = await Promise.all([api.get("/api/office-hours/teachers"), api.get("/api/office-hours/bookings")]);
  if (!teachers.some((x) => x.id === pick.id)) pick.id = teachers[0] && teachers[0].id;
  const slots = pick.id ? await api.get(`/api/office-hours/teachers/${pick.id}/free`) : [];
  const days = [...new Set(slots.map((s) => s.day))];
  const cur = teachers.find((x) => x.id === pick.id);
  const row = (b) => html`<tr><td>${when(b)}</td><td>${b.teacher}</td><td class="small">${b.place || ""}${b.online_url ? html` ${online(b.online_url)}` : ""}</td>
    <td class="small">${b.topic || ""}</td><td>${state(b)}</td><td>${b.can_cancel ? html`<button class="btn btn-ghost btn-sm" data-cancel="${b.id}" data-at="${b.day}T${b.start}">${t("Ləğv et")}</button>` : ""}</td></tr>`;
  mount(el, html`${pageHead(t("Qəbul saatları"), t("Sizə dərs deyən müəllimin qəbuluna yazılın"))}
    <div class="card pad stack">${teachers.length ? html`<div class="row wrap" style="gap:8px;align-items:flex-end">
        <label class="field"><span>${t("Müəllim")}</span><select class="input" id="oh-teacher">
          ${teachers.map((x) => html`<option value="${x.id}" ${x.id === pick.id ? "selected" : ""}>${x.full_name}</option>`)}</select></label>
        <a class="btn btn-ghost" href="#/messages?to=${pick.id}">${ic("message", 15)} ${t("Mesaj yaz")}</a></div>
        ${cur ? html`<p class="small muted">${cur.courses.join(" · ")}</p>` : ""}
        ${days.length ? days.map((d) => html`<div><h3 style="font-size:1rem;margin:0 0 4px">${fmtDate(d)}</h3><div class="row wrap" style="gap:6px">${slots.filter((s) => s.day === d).map((s) =>
          html`<button class="btn btn-sm" data-slot="${s.hours_id}|${s.day}|${s.start}" aria-label="${t("{day} {start}, {n} boş yer", { day: fmtDate(s.day), start: s.start, n: s.left }) + (s.online ? `, ${t("onlayn")}` : "")}">
            ${s.start}${s.capacity > 1 ? html` · ${t("{n} yer", { n: s.left })}` : ""}${s.online ? html` · ${t("onlayn")}` : ""}</button>`)}</div></div>`) : empty("clock", t("Boş vaxt yoxdur"))}`
      : empty("users", t("Bu gün sizə dərs deyən müəllim tapılmadı"))}</div>
    <div class="card pad mt"><h2 class="h3 oh-h">${t("Görüşlərim")}</h2>${bookings.length ? region(t("Görüşlərim"), html`<table class="table"><thead><tr><th scope="col">${t("Vaxt")}</th>
      <th scope="col">${t("Müəllim")}</th><th scope="col">${t("Yer")}</th><th scope="col">${t("Mövzu")}</th><th scope="col">${t("Vəziyyət")}</th><th scope="col"><span class="sr-only">${t("Əməliyyat")}</span></th></tr></thead>
      <tbody>${bookings.map(row)}</tbody></table>`) : empty("inbox", t("Görüş yoxdur"))}</div>`);
}

route("/office-hours", async (el, p, q) => {
  const teacher = ["teacher", "dept_head"].includes(S.user.role);
  const pick = { id: q && /^\d+$/.test(q.teacher || "") ? +q.teacher : null };      // «Qəbula yazıl» from a conversation (Task 52)
  const load = async () => {
    try { await (teacher ? teacherPage(el) : studentPage(el, pick)); } catch (err) { mount(el, failed(err.message)); }
  };
  const v = (k) => el.querySelector(`[name=${k}]`).value;
  on(el, "change", "[name=kind]", (e, s) => {
    el.querySelector("[data-weekly]").hidden = s.value !== "weekly";
    el.querySelector("[data-once]").hidden = s.value === "weekly";
  });
  on(el, "change", "#oh-teacher", (e, s) => { pick.id = +s.value; load(); });
  on(el, "click", "[data-slot]", (e, b) => {
    const [hours_id, day, start] = b.dataset.slot.split("|");
    modal({ title: t("Qəbula yazıl: {day} {start}", { day: fmtDate(day), start }),
      body: html`<label class="field"><span>${t("Mövzu (istəyə görə)")}</span><input class="input" name="topic" maxlength="300"></label>
        <p class="small muted">${t("Mövzunu yalnız müəllim görür.")}</p>`,
      actions: [{ label: t("İmtina"), cls: "btn-ghost" }, { label: t("Qəbula yazıl"), cls: "btn-primary", onClick: async (w) => {
        try { await api.post("/api/office-hours/book", { hours_id: +hours_id, day, start, topic: w.querySelector("[name=topic]").value }); toast(t("Qəbula yazıldınız"), "ok"); load(); }
        catch (err) { toast(err.message, "err"); load(); }
      } }] });
  });
  on(el, "click", "[data-cancel]", async (e, b) => {
    const id = b.dataset.cancel;
    const done = () => { toast(t("Görüş ləğv olundu"), "ok"); return load(); };
    if (teacher) return reasonModal(t("Görüşü ləğv et"), true, async (reason) => { await api.post(`/api/office-hours/bookings/${id}/cancel`, { reason }); done(); });
    const soon = new Date(b.dataset.at) - Date.now() < 2 * 3600 * 1000;
    if (!(await confirmBox(t("Görüş ləğv olunsun?"), soon ? t("Görüşə iki saatdan az qalıb: müəllim bunu son anda ləğv kimi görəcək.") : t("Yer başqa tələbəyə açılacaq."), t("Görüşü ləğv et"), true))) return;
    b.disabled = true;
    try { await api.post(`/api/office-hours/bookings/${id}/cancel`); await done(); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
  on(el, "click", "[data-end]", (e, b) => reasonModal(t("Aralığı bitir"), false, async (reason) => {
    await api.post(`/api/office-hours/${b.dataset.end}/end`, reason ? { reason } : {}); load();
  }));
  on(el, "click", "[data-add]", async (e, b) => {
    const once = v("kind") === "once";
    const body = { start: v("start"), end: v("end"), slot_min: +v("slot_min"), capacity: +v("capacity"), place: v("place"), online_url: v("online_url"),
      ...(once ? { day: v("day") } : { weekday: +v("weekday") }) };
    b.disabled = true;
    try { await api.post("/api/office-hours", body); toast(t("Aralıq əlavə olundu"), "ok"); await load(); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
  on(el, "click", "[data-close]", async (e, b) => {
    const day = v("close_day"), reason = v("close_reason");
    if (!(await confirmBox(t("Gün bağlansın?"), t("Bu günün bütün görüşləri ləğv olunacaq və tələbələrə bildiriləcək."), t("Bu günü bağla"), true))) return;
    b.disabled = true;
    try { const r = await api.post("/api/office-hours/close", { day, reason }); toast(t("Gün bağlandı; ləğv olunan görüş: {n}", { n: r.cancelled }), "ok"); await load(); }
    catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
  on(el, "click", "[data-reopen]", async (e, b) => {
    b.disabled = true;
    try { await api.post("/api/office-hours/reopen", { day: b.dataset.reopen }); await load(); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
  mount(el, loading());
  await load();
});

// ---- the dean's office's and the department head's numbers (OH-05)
route("/staff/office-hours", async (el) => {
  mount(el, loading());
  let s;
  try { s = await api.get("/api/office-hours/stats"); } catch (err) { return mount(el, failed(err.message)); }
  const fill = (f) => (f === null ? "—" : f === "few" ? t("az (5 görüşdən az)") : `${f}%`);
  mount(el, html`${pageHead(t("Qəbul saatları statistikası"), t("{first} – {last}: müəllim üzrə saylar; tələbə, mövzu və səbəb göstərilmir", { first: fmtDate(s.first), last: fmtDate(s.last) }))}
    <div class="card pad">${s.teachers.length ? region(t("Qəbul saatları statistikası"), html`<table class="table"><thead><tr><th scope="col">${t("Müəllim")}</th>
      <th scope="col">${t("Həftəlik saat")}</th><th scope="col">${t("Slot (30 gün)")}</th><th scope="col">${t("Doluluq")}</th><th scope="col">${t("Bağlanmış gün")}</th></tr></thead>
      <tbody>${s.teachers.map((x) => html`<tr><th scope="row">${x.full_name}</th><td>${x.weekly_hours}</td><td>${x.slots}</td><td>${fill(x.fill)}</td><td>${x.closed_days}</td></tr>`)}</tbody></table>`)
      : empty("users", t("Əhatənizdə müəllim yoxdur"))}</div>`);
});
