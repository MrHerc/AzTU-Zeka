// Messages (Task 52, UI-02, UI-03, UI-05). The inbox of a student, a teacher, a department head and a dean's office:
// direct conversations and class chats on the left, the open one on the right (on a phone the list, or the conversation
// full screen with a way back); a new message to whom the server offers (a student their teachers, never a student),
// files through messaging's own raw upload (checked like classwork's, served as an attachment marked «yoxlanılmayıb»),
// edit within the university's window, delete, report, mute, search in one's own conversations; a class chat with @
// mentions and its teacher's tools (hide, silence for 7 days, pause, archive). The academic office's queue of reports at
// /staff/messages/reports: no text in the list, a reason before the frozen copy opens. Polled, never pushed: 5 s while a
// conversation is open and the person is active, 15 s after two idle minutes, nothing while the tab is hidden; the list
// every 30 s. Text is rendered by mdLite only (escaped first, MSA-31); nothing is kept in the browser (MSA-30).
import { api, html, mount, on, ic, toast, modal, route, go, pageHead, loading, failed, empty, confirmBox, fmtDateTime, fmtSize, fold, mdLite,
  t, $, $$, S } from "./core.js";
import { refreshBadges, roleName } from "./shell.js";
import { sendFile, unscanned } from "./work.js";

const TEACHING = ["teacher", "dept_head"];
const FAST = 5000, SLOW = 15000, IDLE = 120000, LIST_EVERY = 30000;
const MAX_FILES = 5, TEXT_MAX = 4000, MAX_MENTIONS = 5;
const REASONS = () => [["abuse", t("Təhqir")], ["spam", t("Spam")], ["threat", t("Təhdid")], ["inappropriate", t("Uyğunsuz məzmun")], ["other", t("Digər")]];
const STATE = () => ({ open: t("Açıq"), paused: t("Dayandırılıb: yalnız müəllim yazır"), archived: t("Arxivdə") });
const key = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(36).slice(2)).replace(/[^A-Za-z0-9_-]/g, "").slice(0, 40);
const crumbs = (...more) => [[t("Mesajlar"), more.length ? "/messages" : null], ...more];

const klass = (x) => (x.subgroup ? t("{group}, yarımqrup {n}", { group: x.group || "—", n: x.subgroup }) : x.group || "—");
const groupsOf = (targets) => (targets || []).map((x) => (x.group_id ? klass(x) : t("Bütün fənn"))).join("; ");
const titleOf = (c) => (c.kind === "direct" ? c.other.full_name : `${c.course.code} · ${groupsOf(c.targets)}`);
const subOf = (c) => (c.kind === "direct" ? roleName(c.other.role) : c.course.name);

// ---------------------------------------------------------------- the list on the left
function listItem(c, open) {
  const unread = c.kind === "direct" ? c.unread : c.unread ? 1 : 0;
  // the link's name is its content (A11Y-2): the name, the role or course, the time, «Susdurulub» and the unread count
  return html`<li><a class="dm-item ${open === c.id ? "active" : ""} ${unread ? "unread" : ""}" href="#/messages/${c.id}"
      ${open === c.id ? html`aria-current="page"` : ""}>
    <span class="dm-ava ${c.kind === "channel" ? "ch" : ""}" aria-hidden="true">${ic(c.kind === "channel" ? "users" : "user", 16)}</span>
    <span class="grow dm-item-txt"><b class="ellipsis">${titleOf(c)}</b> <span class="tiny muted ellipsis">${subOf(c)}${c.last_at ? ` · ${fmtDateTime(c.last_at)}` : ""}</span></span>
    ${c.muted ? html`<span class="dm-muted" title="${t("Susdurulub")}">${ic("bell", 14)}<span class="sr-only">${t("Susdurulub")}</span></span>` : ""}
    ${unread ? html`<span class="sr-only">${c.kind === "direct" ? t("{n} oxunmamış", { n: c.unread }) : t("Oxunmamış")}</span>
      <span class="count-pill dm-unread" aria-hidden="true">${c.kind === "direct" ? c.unread : "•"}</span>` : ""}</a></li>`;
}

function sideHtml(d, open) {
  const teacher = TEACHING.includes(S.user.role);
  return html`<form class="dm-search" role="search" id="dm-search"><label class="sr-only" for="dm-q">${t("Mesajlarda axtar")}</label>
      <input class="input" id="dm-q" type="search" minlength="2" maxlength="100" placeholder="${t("Mesajlarda axtar")}" autocomplete="off">
      <button class="btn btn-ghost btn-icon" aria-label="${t("Axtar")}">${ic("search", 16)}</button></form>
    <div class="row wrap dm-side-acts"><button class="btn btn-primary btn-sm" id="dm-new">${ic("plus", 15)} ${t("Yeni mesaj")}</button>
      ${teacher ? html`<button class="btn btn-sm" id="dm-class">${ic("users", 15)} ${t("Sinif söhbəti aç")}</button>` : ""}</div>
    <div id="dm-found"></div>
    <div id="dm-lists">${listsHtml(d, open)}</div>`;
}

function listsHtml(d, open) {
  const teacher = TEACHING.includes(S.user.role);
  return html`<h2 class="dm-h">${t("Şəxsi mesajlar")}</h2>
    ${d.items.length ? html`<ul class="dm-list" id="dm-direct">${d.items.map((c) => listItem(c, open))}</ul>` : html`<p class="small muted dm-none">${t("Hələ yazışma yoxdur")}</p>`}
    ${d.more ? html`<button class="btn btn-ghost btn-sm" id="dm-older">${t("Daha köhnələr")}</button>` : ""}
    <h2 class="dm-h">${t("Sinif söhbətləri")}</h2>
    ${d.channels.length ? html`<ul class="dm-list">${d.channels.map((c) => listItem(c, open))}</ul>`
      : html`<p class="small muted dm-none">${teacher ? t("Sinif söhbəti yoxdur: «Sinif söhbəti aç» ilə öz sinfiniz üçün açın.") : t("Müəllim sinif söhbəti açdıqda burada görünəcək.")}</p>`}`;
}

// ---------------------------------------------------------------- the page: list + conversation
async function inboxPage(el, id, q) {
  if (q && /^\d+$/.test(q.to || "")) {                       // «Mesaj yaz» from office hours or a profile: open or find the conversation
    // in this address's place, not after it: Back leads to the page the person came from
    try { const r = await api.post("/api/messaging/conversations", { user_id: +q.to }); return location.replace(`#/messages/${r.id}`); }
    catch (err) { toast(err.message, "err"); return location.replace("#/messages"); }
  }
  mount(el, loading());
  let d;
  try { d = await api.get("/api/messaging/conversations"); } catch (err) { return mount(el, failed(err.message)); }
  const head = pageHead(t("Mesajlar"), t("Müəllimlərlə, tələbələrlə və həmkarlarla yazışma"), "", null,
    { info: t("Mesajlar yalnız tədris əlaqəniz olan şəxslərlədir. Bildirişdə mətn göstərilmir.") });
  mount(el, html`<div class="dm-head-wrap ${id ? "has-open" : ""}">${head}</div>
    <div class="dm-layout ${id ? "has-open" : ""}">
      <nav class="dm-side card" id="dm-side" aria-label="${t("Söhbətlər")}">${sideHtml(d, id)}</nav>
      <section class="dm-main card" id="dm-main" aria-label="${t("Söhbət")}">${id ? loading() : empty("message", t("Söhbət seçin"), t("Soldakı siyahıdan söhbəti açın və ya «Yeni mesaj» yazın."))}</section>
    </div>`);
  const side = $("#dm-side", el);
  let list = d, older = false;                                // once older pages are shown, the poll leaves the list as it is
  const redrawSide = async () => {
    if (older) return;
    let fresh;
    try { fresh = await api.get("/api/messaging/conversations"); } catch { return; }
    const box = $("#dm-lists", side);
    if (!box || box.contains(document.activeElement)) return;        // never redraw under the person's focus
    list = fresh;
    mount(box, listsHtml(list, id));
  };
  on(side, "click", "#dm-new", () => newMessage());
  on(side, "click", "#dm-class", () => openClass());
  on(side, "click", "#dm-older", async (e, b) => {
    const last = list.items.at(-1);
    try {
      const more = await api.get(`/api/messaging/conversations?before_at=${encodeURIComponent(last.last_at)}&before_id=${last.id}`);
      list.items = list.items.concat(more.items); list.more = more.more; older = true;
      $("#dm-direct", side).insertAdjacentHTML("beforeend", more.items.map((c) => listItem(c, id).__html).join(""));
      if (!more.more) b.remove();
    } catch (err) { toast(err.message, "err"); }
  });
  on(side, "submit", "#dm-search", async (e) => {
    e.preventDefault();
    const qv = $("#dm-q", side).value.trim(), box = $("#dm-found", side);
    if (qv.length < 2) return mount(box, "");
    try {
      const r = await api.get(`/api/messaging/search?q=${encodeURIComponent(qv)}`);
      mount(box, html`<section class="dm-results" aria-labelledby="dm-found-h"><div class="row"><h2 class="dm-h grow" id="dm-found-h">${t("Axtarış nəticələri: {n}", { n: r.items.length })}</h2>
        <button class="btn btn-ghost btn-sm" id="dm-clear">${t("Təmizlə")}</button></div>
        ${r.items.length ? html`<ul class="dm-list">${r.items.map((m) => html`<li><a class="dm-item" href="#/messages/${m.conversation_id}">
          <span class="grow dm-item-txt"><b class="ellipsis">${m.author || t("Silinmiş istifadəçi")}</b>
            <span class="tiny muted dm-snip">${(m.text || "").slice(0, 160)}</span><span class="tiny muted">${fmtDateTime(m.created_at)}</span></span></a></li>`)}</ul>`
          : html`<p class="small muted dm-none">${t("Heç nə tapılmadı")}</p>`}</section>`);
    } catch (err) { toast(err.message, "err"); }
  });
  on(side, "click", "#dm-clear", () => { mount($("#dm-found", side), ""); $("#dm-q", side).value = ""; $("#dm-q", side).focus(); });
  const pane = id ? await conversation($("#dm-main", el), id, () => redrawSide()) : null;
  poll(el, pane, redrawSide);
}

// ---------------------------------------------------------------- the rhythm: 5 s, 15 s when idle, nothing while hidden
function poll(el, pane, redrawSide) {
  let timer = null, lastList = Date.now(), active = Date.now(), busy = false;
  const alive = () => el.isConnected && S.user;
  const stop = () => { clearTimeout(timer); timer = null; document.removeEventListener("visibilitychange", onVis); window.removeEventListener("zeka:logout", stop); };
  const schedule = () => {
    clearTimeout(timer);
    if (!alive()) return stop();
    if (document.visibilityState !== "visible") { timer = null; return; }          // a hidden tab asks nothing (UI-02)
    timer = setTimeout(tick, pane ? (Date.now() - active > IDLE ? SLOW : FAST) : LIST_EVERY);
  };
  const tick = async () => {
    if (!alive()) return stop();
    if (document.visibilityState !== "visible") { timer = null; return; }
    if (!busy) {
      busy = true;
      try {
        if (pane) await pane.refresh();
        if (Date.now() - lastList >= LIST_EVERY || !pane) { lastList = Date.now(); await redrawSide(); }
      } catch { /* a lost connection: the next tick tries again */ } finally { busy = false; }
    }
    schedule();
  };
  const onVis = () => { if (document.visibilityState === "visible" && !timer) tick(); };
  const touch = () => { const slow = Date.now() - active > IDLE; active = Date.now(); if (slow && pane) schedule(); };
  document.addEventListener("visibilitychange", onVis);
  window.addEventListener("zeka:logout", stop);
  for (const ev of ["keydown", "pointerdown", "wheel", "focusin"]) el.addEventListener(ev, touch, { passive: true });
  schedule();
}

// ---------------------------------------------------------------- one conversation
async function conversation(box, id, onListChange) {
  let v;
  try { v = await api.get(`/api/messaging/conversations/${id}`); }
  catch (err) { mount(box, err.status === 404 ? empty("compass", t("Söhbət tapılmadı"), err.message) : failed(err.message)); return null; }
  const st = { v, dms: v.messages, members: null, mentioned: new Map(), files: [], key: key(), sending: false };
  const direct = v.kind === "direct";
  const teacher = !direct && v.teacher;
  if (!direct) { try { st.members = (await api.get(`/api/messaging/conversations/${id}/members`)).items; } catch { st.members = []; } }
  const roleOf = (uid) => (st.members || []).find((m) => m.id === uid)?.role;
  const title = direct ? v.other.full_name : `${v.course.code} · ${groupsOf(v.targets)}`;
  const sub = direct ? roleName(v.other.role) : html`${v.course.name} · ${STATE()[v.state]}`;

  const dmHtml = (m) => {
    const gone = m.deleted || (m.hidden && !m.mine);
    const body = m.deleted ? html`<p class="dm-gone">${ic("trash", 13)} ${t("Mesaj silinib")}</p>`
      : m.hidden && !m.mine ? html`<p class="dm-gone">${ic("eye", 13)} ${t("Müəllim gizlətdi")}</p>`
      : html`${m.text ? mdLite(m.text) : ""}${m.hidden ? html`<p class="tiny dm-note">${t("Müəllim bu mesajı gizlətdi: onu yalnız siz görürsünüz")}</p>` : ""}`;
    const files = gone ? "" : m.files.map((f) => html`<li><a class="file-chip" href="/api/messaging/files/${f.id}" download>${ic("download", 13)}
      <span class="ellipsis">${f.filename}</span> <span class="tiny muted">${fmtSize(f.size)}</span></a> ${unscanned(f.filename)}</li>`);
    const who = m.author || t("Silinmiş istifadəçi");
    const acts = [];
    if (m.mine && m.editable && !gone) acts.push(html`<button class="btn btn-ghost btn-xs" data-edit="${m.id}" aria-label="${t("Redaktə et")}" title="${t("Redaktə et")}">${ic("edit", 14)}</button>`);
    if (m.mine && !m.deleted) acts.push(html`<button class="btn btn-ghost btn-xs" data-del="${m.id}" aria-label="${t("Sil")}" title="${t("Sil")}">${ic("trash", 14)}</button>`);
    if (!m.mine && !(m.hidden && !m.mine)) acts.push(html`<button class="btn btn-ghost btn-xs" data-report="${m.id}" aria-label="${t("Şikayət et: {name}", { name: who })}" title="${t("Şikayət et")}">${ic("alert", 14)}</button>`);
    if (teacher && !m.mine && !m.hidden && !m.deleted && roleOf(m.author_id) !== "teacher")
      acts.push(html`<button class="btn btn-ghost btn-xs" data-hide="${m.id}" aria-label="${t("Gizlət")}" title="${t("Gizlət")}">${ic("eye", 14)}</button>`);
    return html`<article class="dm ${m.mine ? "mine" : ""} ${gone ? "gone" : ""}" data-mid="${m.id}" aria-label="${t("{name}, {time}", { name: who, time: fmtDateTime(m.created_at) })}">
      <div class="dm-meta"><b>${who}</b> <span class="tiny muted">${fmtDateTime(m.created_at)}</span>${m.edited && !m.deleted ? html` <span class="tiny muted">· ${t("redaktə olunub")}</span>` : ""}</div>
      <div class="dm-body">${body}</div>${files.length ? html`<ul class="dm-files">${files}</ul>` : ""}
      ${acts.length ? html`<div class="dm-acts">${acts}</div>` : ""}</article>`;
  };
  // «Oxundu» under one's own last message once the other member has read it (direct conversations only, decision 10);
  // an answer after it says as much, as in Teams
  const seenHtml = () => {
    const up = st.v.read_up_to, last = st.dms.at(-1);
    return direct && up != null && last && last.mine && last.id <= up ? html`<p class="dm-seen tiny" id="dm-seen">${ic("check", 13)} ${t("Oxundu")}</p>` : "";
  };
  const logHtml = () => html`${st.v.more ? html`<div class="center"><button class="btn btn-ghost btn-sm" id="dm-earlier">${t("Əvvəlki mesajlar")}</button></div>` : ""}
    ${st.dms.length ? st.dms.map(dmHtml) : html`<p class="small muted center dm-none">${t("Hələ mesaj yoxdur")}</p>
      <p class="tiny muted center dm-none">${t("Yazışma universitetin qaydalarına tabedir; şikayət olunan mesajı tədris hissəsi oxuya bilər.")}</p>`}${seenHtml()}`;
  const composeHtml = () => (st.v.can_write ? html`<form class="dm-compose" id="dm-form" novalidate>
      <ul class="dm-up" id="dm-up" aria-label="${t("Əlavə olunan fayllar")}"></ul>
      <div class="dm-in"><label class="sr-only" for="dm-text">${t("Mesaj")}</label>
        <textarea class="input" id="dm-text" rows="2" maxlength="${TEXT_MAX}" placeholder="${direct ? t("Mesaj yazın…") : t("Mesaj yazın… (@ ilə üzvü qeyd edin)")}"
          aria-describedby="dm-help" ${direct ? "" : html`aria-autocomplete="list" aria-controls="dm-mention"`}></textarea>
        ${direct ? "" : html`<ul class="dm-mention" id="dm-mention" role="listbox" aria-label="${t("Qeyd ediləcək üzv")}" hidden></ul>`}
        <input type="file" id="dm-file" multiple hidden>
        <button type="button" class="btn btn-ghost btn-icon" id="dm-attach" aria-label="${t("Fayl əlavə et")}" title="${t("Fayl əlavə et")}">${ic("clip", 17)}</button>
        <button class="btn btn-primary btn-icon" id="dm-send" aria-label="${t("Göndər")}" title="${t("Göndər")}">${ic("send", 17)}</button></div>
      <p class="tiny muted" id="dm-help">${t("Enter göndərir, Shift+Enter yeni sətir. **qalın**, *kursiv*, `kod`, siyahı və https keçidi işləyir.")}</p>
      <p class="sr-only" role="status" id="dm-live"></p></form>`
    : html`<p class="dm-why" role="note">${ic("lock", 15)} ${st.v.why_text || t("Bu söhbətdə yaza bilməzsiniz")}</p>`);

  const muteBtn = () => html`<button class="btn btn-ghost btn-sm" id="dm-mute" aria-pressed="${!!st.v.muted}">${ic("bell", 15)} ${st.v.muted ? t("Səsi aç") : t("Susdur")}</button>`;
  mount(box, html`<header class="dm-top">
      <a class="btn btn-ghost btn-icon dm-back" href="#/messages" aria-label="${t("Söhbətlərə qayıt")}">${ic("back", 17)}</a>
      <div class="grow dm-top-txt"><h2 class="dm-title ellipsis" id="dm-title">${title}</h2><div class="tiny muted ellipsis">${sub}</div></div>
      <div class="row wrap dm-top-acts">
        ${direct && S.user.role === "student" && TEACHING.includes(v.other.role) ? html`<a class="btn btn-ghost btn-sm" href="#/office-hours?teacher=${v.other.id}">${ic("clock", 15)} ${t("Qəbula yazıl")}</a>` : ""}
        ${direct ? "" : html`<button class="btn btn-ghost btn-sm" id="dm-members">${ic("users", 15)} ${t("Üzvlər")}</button>`}
        ${teacher ? html`<label class="sr-only" for="dm-state">${t("Söhbətin vəziyyəti")}</label><select class="select select-sm" id="dm-state" ${v.state === "archived" ? "disabled" : ""}>
          ${Object.entries(STATE()).map(([k, l]) => html`<option value="${k}" ${k === v.state ? "selected" : ""}>${l}</option>`)}</select>` : ""}
        ${muteBtn()}</div></header>
    <div class="dm-log" id="dm-log" role="log" aria-live="polite" aria-relevant="additions" aria-labelledby="dm-title" tabindex="0">${logHtml()}</div>
    <div id="dm-compose">${composeHtml()}</div>`);
  const log = $("#dm-log", box);
  const bottom = () => { log.scrollTop = log.scrollHeight; };
  const nearBottom = () => log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  bottom();

  const markRead = async () => {
    const last = st.dms.at(-1);
    if (!last || document.visibilityState !== "visible") return;
    try { await api.post(`/api/messaging/conversations/${id}/read`, { up_to: st.v.last_id }); refreshBadges(); } catch { /* the next poll tries again */ }
  };
  const redrawLog = (keep) => {
    const y = log.scrollHeight - log.scrollTop;
    log.setAttribute("aria-live", "off");          // a redraw re-inserts every message: a screen reader would read the whole log again
    mount(log, logHtml());
    if (keep) log.scrollTop = log.scrollHeight - y; else bottom();
    requestAnimationFrame(() => log.setAttribute("aria-live", "polite"));
  };
  const full = async () => {
    const nv = await api.get(`/api/messaging/conversations/${id}`);
    const write = nv.can_write !== st.v.can_write || nv.why !== st.v.why;
    st.v = nv; st.dms = nv.messages;
    redrawLog(false);
    if (write) { mount($("#dm-compose", box), composeHtml()); wire(); }
  };
  const refresh = async () => {
    const r = await api.get(`/api/messaging/conversations/${id}?after=${st.v.last_id}`);
    if (r.rev !== st.v.rev) { await full(); await markRead(); return; }   // an edit, a deletion, a hidden message or a new state: read the page again
    const have = new Set(st.dms.map((m) => m.id));
    const fresh = r.messages.filter((m) => !have.has(m.id));
    const seenMoved = r.read_up_to !== st.v.read_up_to;
    st.v.last_id = r.last_id; st.v.read_up_to = r.read_up_to;
    if (fresh.length) {
      const stay = nearBottom();
      $(".dm-none", log)?.remove();
      $("#dm-seen", log)?.remove();
      st.dms = st.dms.concat(fresh);
      log.insertAdjacentHTML("beforeend", fresh.map((m) => dmHtml(m).__html).join(""));
      const s = seenHtml(); if (s) log.insertAdjacentHTML("beforeend", s.__html);
      if (stay) bottom();
      if (fresh.some((m) => !m.mine)) { await markRead(); onListChange(); }
    } else if (seenMoved) {
      const stay = nearBottom();
      $("#dm-seen", log)?.remove();
      const s = seenHtml(); if (s) log.insertAdjacentHTML("beforeend", s.__html);
      if (stay) bottom();
    }
  };

  // -------- the compose box: text, files one at a time, @ mentions in a class chat
  const drawFiles = () => {
    const ul = $("#dm-up", box);
    if (!ul) return;
    mount(ul, html`${st.files.map((x, i) => html`<li class="up-item ${x.state}"><span class="ellipsis small">${x.file.name}</span>
      <span class="tiny muted">${x.state === "up" ? `${Math.round(x.pct * 100)}%` : fmtSize(x.file.size)}</span>${x.state === "done" ? unscanned(x.file.name) : ""}
      ${x.state === "err" ? html`<span class="tiny dm-err">${x.error}</span>` : ""}
      <button type="button" class="btn btn-ghost btn-xs" data-unfile="${i}" aria-label="${t("Çıxar: {name}", { name: x.file.name })}">${ic("x", 13)}</button></li>`)}`);
  };
  const upload = async () => {
    for (const x of st.files) {
      if (x.state !== "wait") continue;
      x.state = "up"; x.pct = 0; drawFiles();
      const live = $("#dm-live", box); if (live) live.textContent = t("Yüklənir: {name}", { name: x.file.name });
      x.up = sendFile(x.file, (p) => { x.pct = p; drawFiles(); }, "/api/messaging/files");
      try { x.id = (await x.up.promise).id; x.state = "done"; } catch (err) { x.state = "err"; x.error = err.message; }
      drawFiles();
    }
  };
  const mention = { list: [], at: -1, pos: 0 };
  const closeMention = () => {
    const ul = $("#dm-mention", box), ta = $("#dm-text", box);
    if (ul) ul.hidden = true;
    if (ta) ta.removeAttribute("aria-activedescendant");
    mention.list = []; mention.at = -1;
  };
  const showMention = () => {
    const ta = $("#dm-text", box), ul = $("#dm-mention", box);
    if (!ta || !ul || !st.members) return;
    const before = ta.value.slice(0, ta.selectionStart);
    const m = before.match(/(^|\s)@([^\s@]{0,30})$/);
    if (!m) return closeMention();
    const want = fold(m[2]);
    mention.list = st.members.filter((x) => x.id !== S.user.id && fold(x.full_name).includes(want)).slice(0, 6);
    mention.pos = before.length - m[2].length - 1;
    if (!mention.list.length) return closeMention();
    mention.at = 0;
    mount(ul, html`${mention.list.map((x, i) => html`<li role="option" id="dm-opt-${i}" data-pick="${i}" aria-selected="${i === mention.at}" class="${i === mention.at ? "on" : ""}">
      ${x.full_name} <span class="tiny muted">${roleName(x.role)}</span></li>`)}`);
    ul.hidden = false;
    ta.setAttribute("aria-activedescendant", "dm-opt-0");
  };
  const moveMention = (d) => {
    mention.at = (mention.at + d + mention.list.length) % mention.list.length;
    $$("#dm-mention [role=option]", box).forEach((o, i) => { o.classList.toggle("on", i === mention.at); o.setAttribute("aria-selected", String(i === mention.at)); });
    $("#dm-text", box).setAttribute("aria-activedescendant", `dm-opt-${mention.at}`);
  };
  const pickMention = (i) => {
    const ta = $("#dm-text", box), who = mention.list[i];
    if (!ta || !who) return;
    const end = ta.selectionStart;
    const ins = `@${who.full_name} `;
    ta.value = ta.value.slice(0, mention.pos) + ins + ta.value.slice(end);
    st.mentioned.set(who.id, who.full_name);
    ta.selectionStart = ta.selectionEnd = mention.pos + ins.length;
    closeMention();
    ta.focus();
  };
  const send = async () => {
    const ta = $("#dm-text", box);
    if (!ta || st.sending) return;
    if (st.files.some((x) => x.state === "up" || x.state === "wait")) return toast(t("Fayllar hələ yüklənir"), "err");
    const text = ta.value.trim();
    const file_ids = st.files.filter((x) => x.state === "done").map((x) => x.id);
    if (!text && !file_ids.length) return ta.focus();
    const mentions = [...st.mentioned].filter(([, n]) => text.includes(`@${n}`)).map(([i]) => i).slice(0, MAX_MENTIONS);
    st.sending = true;
    $("#dm-send", box).disabled = true;
    try {
      await api.post(`/api/messaging/conversations/${id}/messages`, { text, file_ids, ...(mentions.length ? { mentions } : {}), key: st.key });
      st.key = key(); st.files = []; st.mentioned.clear(); ta.value = ""; drawFiles();
      await refresh();
      bottom();
      const live = $("#dm-live", box); if (live) live.textContent = t("Mesaj göndərildi");
      onListChange();
    } catch (err) {
      toast(err.message, "err");
      if (err.status === 403) { await full(); }               // the reason now stands where the input was (final plan §2.3)
    } finally {
      st.sending = false;
      const b = $("#dm-send", box); if (b) b.disabled = false;
    }
  };
  function wire() {
    const ta = $("#dm-text", box);
    if (!ta) return;
    drawFiles();
    ta.addEventListener("keydown", (e) => {
      const open = !$("#dm-mention", box)?.hidden && mention.list.length;
      if (open && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); moveMention(e.key === "ArrowDown" ? 1 : -1); return; }
      if (open && (e.key === "Enter" || e.key === "Tab")) { e.preventDefault(); pickMention(mention.at); return; }
      if (open && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMention(); return; }
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
    });
    if (!direct) { ta.addEventListener("input", showMention); ta.addEventListener("blur", () => setTimeout(closeMention, 150)); }
  }
  wire();

  // -------- actions
  on(box, "mousedown", "[data-pick]", (e, li) => { e.preventDefault(); pickMention(+li.dataset.pick); });
  on(box, "submit", "#dm-form", (e) => { e.preventDefault(); send(); });
  on(box, "click", "#dm-attach", () => $("#dm-file", box).click());
  on(box, "change", "#dm-file", (e, inp) => {
    const room = MAX_FILES - st.files.filter((x) => x.state !== "err").length;
    const picked = [...inp.files];
    if (picked.length > room) toast(t("Bir mesaja ən çox {n} fayl", { n: MAX_FILES }), "err");
    for (const file of picked.slice(0, Math.max(0, room))) st.files.push({ file, state: "wait", pct: 0 });
    inp.value = "";
    drawFiles();
    upload();
  });
  on(box, "click", "[data-unfile]", (e, b) => {
    const x = st.files[+b.dataset.unfile];
    if (x && x.state === "up" && x.up) x.up.xhr.abort();
    st.files.splice(+b.dataset.unfile, 1);
    drawFiles();
    $("#dm-attach", box)?.focus();
  });
  on(box, "click", "#dm-earlier", async (e, b) => {
    b.disabled = true;
    try {
      const r = await api.get(`/api/messaging/conversations/${id}?before=${st.dms[0].id}`);
      st.dms = r.messages.concat(st.dms); st.v.more = r.more;
      redrawLog(true);
      $("#dm-log", box).focus();
    } catch (err) { toast(err.message, "err"); b.disabled = false; }
  });
  on(box, "click", "#dm-mute", async () => {
    try { const r = await api.put(`/api/messaging/conversations/${id}/mute`, { muted: !st.v.muted }); st.v.muted = r.muted;
      $("#dm-mute", box).outerHTML = muteBtn().__html; $("#dm-mute", box).focus();
      toast(r.muted ? t("Söhbət susduruldu: bildiriş göndərilməyəcək") : t("Bildirişlər yenidən açıldı"), "ok"); onListChange(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(box, "change", "#dm-state", async (e, sel) => {
    const want = sel.value;
    if (want === "archived" && !(await confirmBox(t("Söhbət arxivlənsin?"), t("Arxivlənmiş söhbətdə heç kim yaza bilməz və onu yenidən açmaq mümkün deyil."), t("Arxivlə"), true))) { sel.value = st.v.state; return; }
    try { await api.put(`/api/messaging/conversations/${id}/state`, { state: want }); toast(t("Söhbətin vəziyyəti dəyişdi"), "ok"); await full(); sel.disabled = want === "archived"; }
    catch (err) { toast(err.message, "err"); sel.value = st.v.state; }
  });
  on(box, "click", "#dm-members", () => membersModal(id, teacher, st));
  on(box, "click", "[data-edit]", (e, b) => {
    const m = st.dms.find((x) => x.id === +b.dataset.edit);
    modal({ title: t("Mesajı redaktə et"), body: html`<label class="field"><span>${t("Mesaj")}</span>
        <textarea class="input" name="text" rows="5" maxlength="${TEXT_MAX}">${m.text || ""}</textarea></label>
        <p class="tiny muted">${t("Dəyişiklikdən sonra mesajın yanında «redaktə olunub» yazılır.")}</p>`,
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
        await api.put(`/api/messaging/messages/${m.id}`, { text: w.querySelector("[name=text]").value }); await full();
      } }] });
  });
  on(box, "click", "[data-del]", async (e, b) => {
    if (!(await confirmBox(t("Mesaj silinsin?"), t("Mesajın yerində hamı üçün «Mesaj silinib» yazılacaq; fayllar da silinir."), t("Sil"), true))) return;
    try { await api.del(`/api/messaging/messages/${b.dataset.del}`); await full(); toast(t("Mesaj silindi"), "ok"); } catch (err) { toast(err.message, "err"); }
  });
  on(box, "click", "[data-hide]", async (e, b) => {
    if (!(await confirmBox(t("Mesaj gizlədilsin?"), t("Üzvlər onun yerində «Müəllim gizlətdi» görəcək; müəllif öz mətnini görür."), t("Gizlət"), true))) return;
    try { await api.post(`/api/messaging/messages/${b.dataset.hide}/hide`, {}); await full(); toast(t("Mesaj gizlədildi"), "ok"); } catch (err) { toast(err.message, "err"); }
  });
  on(box, "click", "[data-report]", (e, b) => reportModal(+b.dataset.report));
  await markRead();
  onListChange();
  return { refresh };
}

// ---------------------------------------------------------------- dialogs
function reportModal(mid) {
  modal({ title: t("Mesajdan şikayət et"), body: html`<fieldset class="field dm-reasons"><legend>${t("Səbəb")}</legend>
      ${REASONS().map(([k, l], i) => html`<label class="check"><input type="radio" name="reason" value="${k}" ${i ? "" : "checked"}> ${l}</label>`)}</fieldset>
    <label class="field"><span>${t("Qeyd (istəyə görə)")}</span><textarea class="input" name="note" rows="3" maxlength="500"></textarea></label>
    <p class="tiny muted">${t("Şikayəti mesaj müəllifi görmür. Mesaj və ətrafındakı bir neçə mesaj baxış üçün dondurulur; söhbətin qalanını heç kim oxumur.")}</p>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Göndər"), cls: "btn-danger", onClick: async (w) => {
      const note = w.querySelector("[name=note]").value.trim();
      await api.post(`/api/messaging/messages/${mid}/report`, { reason: w.querySelector("[name=reason]:checked").value, ...(note ? { note } : {}) });
      toast(t("Şikayətiniz göndərildi"), "ok");
    } }] });
}

async function membersModal(id, teacher, st) {
  let items;
  try { items = (await api.get(`/api/messaging/conversations/${id}/members`)).items; } catch (err) { return toast(err.message, "err"); }
  st.members = items;
  const until = (x) => x.silenced_until && new Date(x.silenced_until) > new Date();
  const row = (x) => html`<li class="list-item"><div class="grow"><b class="small">${x.full_name}</b> <span class="tiny muted">${roleName(x.role)}</span>
      ${until(x) ? html`<div class="tiny dm-err">${t("{date} tarixinədək yaza bilməz", { date: fmtDateTime(x.silenced_until) })}</div>` : ""}</div>
    ${teacher && x.role === "student" ? html`<button class="btn btn-sm ${until(x) ? "" : "btn-ghost"}" data-silence="${x.id}" data-days="${until(x) ? 0 : 7}">
      ${until(x) ? t("Məhdudiyyəti götür") : t("7 günlük sustur")}</button>` : ""}</li>`;
  const m = modal({ title: t("Üzvlər: {n}", { n: items.length }), size: "lg", body: html`<p class="small muted">${t("Üzvlər qrupun bu günkü tərkibidir: qeydiyyatı bitən tələbə söhbəti artıq görmür.")}</p>
    <ul class="list dm-plain" id="dm-mem">${items.map(row)}</ul>` });
  on(m.el, "click", "[data-silence]", async (e, b) => {
    try {
      const r = await api.post(`/api/messaging/conversations/${id}/silence`, { user_id: +b.dataset.silence, days: +b.dataset.days });
      const x = items.find((y) => y.id === r.user_id); x.silenced_until = r.silenced_until;
      mount($("#dm-mem", m.el), html`${items.map(row)}`);
      $(`[data-silence="${r.user_id}"]`, m.el)?.focus();
      toast(r.silenced_until ? t("Tələbə bu söhbətdə 7 gün yaza bilməyəcək") : t("Məhdudiyyət götürüldü"), "ok");
    } catch (err) { toast(err.message, "err"); }
  });
}

async function newMessage() {
  let timer = null;
  const m = modal({ title: t("Yeni mesaj"), size: "lg", body: html`<label class="field"><span>${t("Kimə")}</span>
      <input class="input" id="dm-who" type="search" maxlength="100" autocomplete="off" placeholder="${t("Ad yazın (ən azı 2 hərf)")}" aria-describedby="dm-who-help"></label>
    <p class="tiny muted" id="dm-who-help">${S.user.role === "student" ? t("Yalnız bu gün sizə dərs deyən müəllimlər görünür.")
      : TEACHING.includes(S.user.role) ? t("Öz tədris vahidlərinizin tələbələri və işiniz kəsişən həmkarlar görünür.") : t("Əhatənizdəki müəllimlər və kafedra müdirləri görünür.")}</p>
    <div id="dm-people" aria-live="polite"></div>` });
  const out = $("#dm-people", m.el);
  const look = async () => {
    const qv = $("#dm-who", m.el).value.trim();
    if (qv.length < 2) return mount(out, "");
    try {
      const r = await api.get(`/api/messaging/people?q=${encodeURIComponent(qv)}`);
      mount(out, r.items.length ? html`<ul class="list dm-plain">${r.items.map((p) => html`<li class="list-item"><div class="grow"><b class="small">${p.full_name}</b>
          <div class="tiny muted">${roleName(p.role)}${p.group ? ` · ${p.group}` : ""}${p.courses && p.courses.length ? ` · ${p.courses.join(", ")}` : ""}</div></div>
          <button class="btn btn-sm btn-primary" data-start="${p.id}" aria-label="${t("Yaz: {name}", { name: p.full_name })}">${ic("message", 14)} ${t("Yaz")}</button></li>`)}</ul>`
        : html`<p class="small muted">${t("Heç kim tapılmadı")}</p>`);
    } catch (err) { mount(out, html`<p class="small dm-err">${err.message}</p>`); }
  };
  $("#dm-who", m.el).addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 300); });
  on(m.el, "click", "[data-start]", async (e, b) => {
    try { const r = await api.post("/api/messaging/conversations", { user_id: +b.dataset.start }); m.close(); go(`/messages/${r.id}`); }
    catch (err) { toast(err.message, "err"); }
  });
}

// a teacher's class chat: one course, one or more of its classes the teacher teaches (pre-picked from «Siniflərim»)
async function openClass(pre = null) {
  let opts;
  try { opts = (await api.get("/api/messaging/channels/options")).items; } catch (err) { return toast(err.message, "err"); }
  if (!opts.length) return toast(t("Sinif söhbəti açmaq üçün tədris vahidiniz yoxdur"), "err");
  const courses = [...new Map(opts.map((o) => [o.course.id, o.course])).values()];
  let course = pre && courses.some((c) => c.id === pre.course) ? pre.course : courses[0].id;
  const label = (o) => (o.group_id ? klass(o) : t("Bütün fənn (bütün siniflər)"));
  const boxes = () => html`${opts.filter((o) => o.course.id === course).map((o, i) => html`<li class="list-item"><label class="check grow">
      <input type="checkbox" data-o="${o.group_id}|${o.subgroup ?? ""}" ${o.conversation_id ? "disabled" : ""}
        ${pre && !o.conversation_id && o.group_id === pre.group && (o.subgroup ?? null) === pre.sub ? "checked" : ""} id="dm-o-${i}"> ${label(o)}</label>
      ${o.conversation_id ? html`<a class="btn btn-sm btn-ghost" href="#/messages/${o.conversation_id}">${t("Açıqdır: keç")}</a>` : ""}</li>`)}`;
  const m = modal({ title: t("Sinif söhbəti aç"), size: "lg", body: html`<label class="field"><span>${t("Fənn")}</span><select class="select" id="dm-course">
      ${courses.map((c) => html`<option value="${c.id}" ${c.id === course ? "selected" : ""}>${c.code} · ${c.name}</option>`)}</select></label>
    <fieldset class="field"><legend>${t("Siniflər")}</legend><ul class="list dm-plain" id="dm-opts">${boxes()}</ul></fieldset>
    <p class="tiny muted">${t("Üzvlər sinfin bu günkü tələbələri və onu öyrədən müəllimlərdir. Söhbəti istənilən vaxt dayandıra (yalnız siz yazırsınız) və ya arxivləyə bilərsiniz.")}</p>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Aç"), cls: "btn-primary", onClick: async (w) => {
      const targets = $$("[data-o]:checked", w).map((x) => { const [g, s] = x.dataset.o.split("|"); return { group_id: +g, subgroup: s === "" ? null : +s }; });
      if (!targets.length) { toast(t("Ən azı bir sinif seçin"), "err"); return false; }
      const r = await api.post("/api/messaging/channels", { course_id: course, targets });
      toast(t("Sinif söhbəti açıldı"), "ok");
      setTimeout(() => go(`/messages/${r.id}`), 0);
    } }] });
  on(m.el, "change", "#dm-course", (e, sel) => { course = +sel.value; mount($("#dm-opts", m.el), boxes()); });
}

route("/messages/class", async (el, p, q) => {
  const pre = { course: +q.course, group: +(q.group || 0), sub: /^\d$/.test(q.sub || "") ? +q.sub : null };
  try {
    const opt = (await api.get("/api/messaging/channels/options")).items
      .find((o) => o.course.id === pre.course && o.group_id === pre.group && (o.subgroup ?? null) === pre.sub);
    if (opt && opt.conversation_id) return go(`/messages/${opt.conversation_id}`);
  } catch { /* the inbox says what is wrong */ }
  await inboxPage(el, null, null);
  openClass(pre);
});
route("/messages", (el, p, q) => inboxPage(el, null, q));
route("/messages/:id", (el, p) => (/^\d+$/.test(p.id) ? inboxPage(el, +p.id, null) : mount(el, empty("compass", t("Söhbət tapılmadı")))));

// ---------------------------------------------------------------- the academic office's queue of reports (UI-05)
const OUTCOME = () => ({ unfounded: t("Əsassız"), warning: t("Xəbərdarlıq"), restrict: t("Yazma məhdudiyyəti"), incident: t("İnsident") });
const RSTATE = () => ({ open: [t("Yeni"), "b-blue"], reviewing: [t("Baxılır"), "b-amber"], closed: [t("Bağlanıb"), "b-gray"] });
const rbadge = (s) => html`<span class="badge ${RSTATE()[s][1]}">${RSTATE()[s][0]}</span>`;
const kindOf = (k) => (k === "direct" ? t("Şəxsi söhbət") : t("Sinif söhbəti"));
const outcomeOf = (r) => (r.outcome ? `${OUTCOME()[r.outcome]}${r.restrict_days ? ` · ${t("{n} gün", { n: r.restrict_days })}` : ""}` : "—");
const qcrumbs = (...more) => [[t("Mesaj şikayətləri"), more.length ? "/staff/messages/reports" : null], ...more];

route("/staff/messages/reports", async (el, p, q) => {
  const closed = q && q.tab === "closed";
  mount(el, loading());
  let d;
  try { d = await api.get(`/api/messaging/reports${closed ? "?status=closed" : ""}`); } catch (err) { return mount(el, failed(err.message)); }
  const rows = (items) => html`${items.map((r) => html`<tr><td>${fmtDateTime(r.created_at)}</td><td>${r.reason_label}</td><td>${kindOf(r.kind)}</td>
    <td>${r.student ? t("Tələbə") : t("Əməkdaş")}</td><td>${rbadge(r.status)}${r.status === "reviewing" ? html` <span class="tiny muted">${r.mine ? t("siz") : t("başqa moderator")}</span>` : ""}</td>
    ${closed ? html`<td>${outcomeOf(r)}</td>` : ""}<td><a class="btn btn-sm" href="#/staff/messages/reports/${r.id}" aria-label="${t("Şikayət #{id}", { id: r.id })}">${t("Bax")}</a></td></tr>`)}`;
  mount(el, html`${pageHead(t("Mesaj şikayətləri"), t("Yalnız şikayət olunmuş mesajlar; söhbətlər burada oxunmur"), "", qcrumbs(),
      { info: t("Siyahıda mətn və ad yoxdur. Şikayəti açmaq üçün səbəb yazılır və hər açılış audit jurnalına yazılır.") })}
    <nav class="tabs" aria-label="${t("Şikayətlər")}">${[["", t("Baxılmalı")], ["closed", t("Bağlanmış")]].map(([k, l]) =>
      html`<a class="tab ${(k === "closed") === closed ? "active" : ""}" href="#/staff/messages/reports${k ? "?tab=" + k : ""}" ${(k === "closed") === closed ? html`aria-current="page"` : ""}>${l}</a>`)}</nav>
    <div class="card">${d.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Mesaj şikayətləri")}"><table class="table" id="rep-table">
      <thead><tr><th scope="col">${t("Tarix")}</th><th scope="col">${t("Səbəb")}</th><th scope="col">${t("Növ")}</th><th scope="col">${t("Müəllif")}</th>
        <th scope="col">${t("Vəziyyət")}</th>${closed ? html`<th scope="col">${t("Nəticə")}</th>` : ""}<th scope="col"><span class="sr-only">${t("Əməliyyat")}</span></th></tr></thead>
      <tbody>${rows(d.items)}</tbody></table></div>${d.more ? html`<p class="tiny muted">${t("Siyahı uzundur: köhnələri sonra görünəcək.")}</p>` : ""}`
      : empty("check", closed ? t("Bağlanmış şikayət yoxdur") : t("Baxılmalı şikayət yoxdur"))}</div>`);
});

route("/staff/messages/reports/:id", async (el, p) => {
  const id = +p.id;
  mount(el, loading());
  let r;
  try { r = await api.get(`/api/messaging/reports/${id}`); } catch (err) { return mount(el, err.status === 404 ? empty("compass", t("Şikayət tapılmadı"), err.message) : failed(err.message)); }
  const meta = (x) => html`<dl class="dm-dl"><dt>${t("Tarix")}</dt><dd>${fmtDateTime(x.created_at)}</dd><dt>${t("Səbəb")}</dt><dd>${x.reason_label}</dd>
    <dt>${t("Növ")}</dt><dd>${kindOf(x.kind)}</dd><dt>${t("Müəllif")}</dt><dd>${x.student ? t("Tələbə") : t("Əməkdaş")}</dd><dt>${t("Vəziyyət")}</dt><dd>${rbadge(x.status)}</dd>
    ${x.status === "closed" ? html`<dt>${t("Nəticə")}</dt><dd>${outcomeOf(x)}</dd>` : ""}</dl>`;
  const head = pageHead(t("Şikayət #{id}", { id }), t("Dondurulmuş surət yalnız səbəb yazıldıqdan sonra açılır"), "", qcrumbs([t("Şikayət #{id}", { id })]));
  const gate = () => html`<section class="card pad stack" aria-labelledby="rep-open-h"><h2 class="h3" id="rep-open-h">${ic("lock", 16)} ${t("Surəti aç")}</h2>
    <label class="field"><span>${t("Açma səbəbi (ən azı 10 simvol)")}</span><textarea class="input" id="rep-reason" rows="3" minlength="10" maxlength="500" aria-describedby="rep-reason-help"></textarea></label>
    <p class="tiny muted" id="rep-reason-help">${t("Mesajdan sitat gətirməyin. Səbəb və şikayətin nömrəsi audit jurnalına yazılır.")}</p>
    <div><button class="btn btn-primary" id="rep-open" disabled>${ic("eye", 15)} ${t("Aç")}</button></div></section>`;
  const copyHtml = (o) => html`<section class="card pad stack" aria-labelledby="rep-copy-h"><h2 class="h3" id="rep-copy-h">${t("Dondurulmuş surət")}</h2>
    ${o.note ? html`<p class="small"><b>${t("Şikayətçinin qeydi")}:</b> <span class="pre-wrap">${o.note}</span></p>` : ""}
    <ol class="dm-copy">${o.copy.map((x) => html`<li class="dm ${x.reported ? "reported" : ""}"><div class="dm-meta"><b>${x.who}</b>
        ${x.party === "reporter" ? html` <span class="badge b-blue">${t("şikayətçi")}</span>` : x.party === "author" ? html` <span class="badge b-amber">${t("müəllif")}</span>` : ""}
        <span class="tiny muted">${fmtDateTime(x.at)}</span>${x.reported ? html` <span class="badge b-red">${t("şikayət olunan")}</span>` : ""}
        ${x.edited ? html` <span class="tiny muted">· ${t("redaktə olunub")}</span>` : ""}${x.deleted ? html` <span class="tiny muted">· ${t("silinib")}</span>` : ""}${x.hidden ? html` <span class="tiny muted">· ${t("gizlədilib")}</span>` : ""}</div>
      <div class="dm-body">${x.text != null ? html`<p class="pre-wrap">${x.text}</p>` : html`<p class="dm-gone">${t("Mətn surətə daxil edilməyib")}</p>`}</div>
      ${x.before_edit && x.before_edit.length ? html`<details><summary class="tiny">${t("Redaktədən əvvəlki mətn")}</summary>
        <ol class="small">${[].concat(x.before_edit).map((b) => html`<li class="pre-wrap">${b}</li>`)}</ol></details>` : ""}
      ${x.files && x.files.length ? html`<ul class="dm-files">${x.files.map((f) => html`<li><a class="file-chip" href="/api/messaging/reports/${id}/files/${f.id}" download>${ic("download", 13)}
        <span class="ellipsis">${f.filename}</span> <span class="tiny muted">${fmtSize(f.size)}</span></a> ${unscanned(f.filename)}</li>`)}</ul>` : ""}</li>`)}</ol></section>
    <section class="card pad stack" aria-labelledby="rep-dec-h"><h2 class="h3" id="rep-dec-h">${t("Qərar")}</h2>
      <fieldset class="field"><legend>${t("Nəticə")}</legend>
        <label class="check"><input type="radio" name="outcome" value="unfounded" checked> ${OUTCOME().unfounded}</label>
        <label class="check"><input type="radio" name="outcome" value="warning"> ${OUTCOME().warning}</label>
        ${o.student ? html`<label class="check"><input type="radio" name="outcome" value="restrict7"> ${t("Yazma məhdudiyyəti: 7 gün")}</label>
          <label class="check"><input type="radio" name="outcome" value="restrict30"> ${t("Yazma məhdudiyyəti: 30 gün")}</label>` : ""}
        <label class="check"><input type="radio" name="outcome" value="incident"> ${t("İnsident (söhbət bir il saxlanılır; ikinci addım tələb olunur)")}</label></fieldset>
      <label class="field"><span>${t("Qeyd (istəyə görə)")}</span><textarea class="input" id="rep-note" rows="2" maxlength="500"></textarea></label>
      <p class="tiny muted">${t("Şikayətçi yalnız «baxıldı» bildirişi alır; müəllif yalnız tədbir olduqda xəbər tutur.")}</p>
      <div><button class="btn btn-primary" id="rep-decide">${t("Qərarı ver")}</button></div></section>`;
  const draw = (x, extra = "") => mount(el, html`${head}<div class="grid g-12 dm-rep"><div class="stack">${extra}</div><aside class="card pad">${meta(x)}</aside></div>`);
  if (r.status === "closed") return draw(r, html`<div class="card pad">${empty("check", t("Şikayət bağlanıb"), outcomeOf(r))}</div>`);
  if (r.status === "reviewing" && !r.mine) return draw(r, html`<div class="card pad">${empty("lock", t("Bu şikayətə başqa moderator baxır"))}</div>`);
  draw(r, gate());
  const reason = $("#rep-reason", el), openBtn = $("#rep-open", el);
  reason.addEventListener("input", () => { openBtn.disabled = reason.value.trim().length < 10; });
  openBtn.addEventListener("click", async () => {
    openBtn.disabled = true;
    let o;
    try { o = await api.post(`/api/messaging/reports/${id}/open`, { reason: reason.value.trim() }); } catch (err) { toast(err.message, "err"); openBtn.disabled = false; return; }
    draw(o, copyHtml(o));
    $("#rep-copy-h", el).setAttribute("tabindex", "-1"); $("#rep-copy-h", el).focus();
    $("#rep-decide", el).addEventListener("click", async (e) => {
      const v = $("[name=outcome]:checked", el).value, note = $("#rep-note", el).value.trim();
      e.target.disabled = true;
      try {
        if (v === "incident") await api.post(`/api/messaging/reports/${id}/incident`, note ? { note } : {});
        else await api.post(`/api/messaging/reports/${id}/decide`, { outcome: v.startsWith("restrict") ? "restrict" : v, ...(v.startsWith("restrict") ? { days: +v.slice(8) } : {}), ...(note ? { note } : {}) });
        toast(t("Qərar qeydə alındı"), "ok");
        refreshBadges();
        go("/staff/messages/reports");
      } catch (err) { toast(err.message, "err"); e.target.disabled = false; }
    });
  });
});
