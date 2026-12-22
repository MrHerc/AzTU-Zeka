// The teaching document editor (Task 53, C-31): sections on the left, one section's blocks in the middle, the side panel
// (sources, checklist, review notes, versions) on the right, a bottom sheet on a phone. The page keeps the text it is given
// and writes only content: who wrote a block, its source and its confirmation are the server's (SA-C13) and are taken back
// after every save. Autosave writes over the revision it read; another person's save is a choice, never an overwrite (D-21).
// Without a connection the text is kept in this tab's sessionStorage under the user, the document and the revision, and
// goes with a successful save and with signing out (SA-C24).
import { S, api, html, mount, on, ic, toast, modal, confirmBox, route, go, t, pageHead, loading, empty, fmtTime, fmtDateTime, fmtDate, num, mdLite, REDUCED, QTYPE, $, $$ } from "./core.js";
import { sendFile } from "./work.js";
import { BLOCK, REASON, RIGHTS, SEP, about, blocking, checkCount, checkList, citeLine, compareView, formula, marked, marks, notesList, readBlock, reload,
  rubricSum, statusBadge, versionBadge } from "./teaching-doc-view.js";
import { crumbs } from "./teaching-docs.js";
import { readPage } from "./teaching-docs-review.js";

const SAVE_AFTER = 3000, RETRY_AFTER = 10000, CHECK_AFTER = 1500;
const PRE = "zeka-doc:";
const URL_OF = (id) => `/api/teaching-docs/${id}`;
const IMAGES = "image/png,image/jpeg", IMAGE_MB = 5;

// ---------------------------------------------------------------- the unsaved text of this tab (SA-C24)
const store = (fn) => { try { return fn(sessionStorage); } catch { return null; } };       // blocked or full: the page works without it
const keysOf = (prefix) => store((s) => Object.keys(s).filter((k) => k.startsWith(prefix))) || [];
const forget = (prefix) => keysOf(prefix).forEach((k) => store((s) => s.removeItem(k)));

let page = null;                 // the open editor: {leave, stop}
let leaving = null;              // the last page's save still on its way: the next page reads after it
window.addEventListener("hashchange", () => { if (page) { leaving = page.leave(); page = null; } });
window.addEventListener("zeka:logout", () => { if (page) { page.stop(); page = null; } forget(PRE); });

route("/teacher/doc/:id", async (el, p, q) => {
  mount(el, loading());
  if (leaving) { await leaving; leaving = null; }
  const v = await api.get(URL_OF(p.id));                                    // a missing document is the router's 404 page
  if (!el.isConnected) return undefined;
  return v.can_edit ? editor(el, v, q) : readPage(el, v);
});

const clone = (x) => JSON.parse(JSON.stringify(x));
const newId = () => `n${Math.random().toString(36).slice(2, 11)}`;
const NEW = {
  text: () => ({ text: "" }), table: () => ({ caption: "", header: true, rows: [["", ""], ["", ""]] }), formula: () => ({ tex: "", caption: "" }),
  questions: () => ({ items: [{ text: "", answer: "" }] }),
  rubric: () => ({ max_score: 10, criteria: [newCrit(10)] }),
};
// words of the document itself: it is Azerbaijani whatever the page's language is (D-6)
const newCrit = (points) => ({ title: "", text: "", levels: [{ title: "Tam", points, text: "" }, { title: "Yoxdur", points: 0, text: "" }] });
const PANELS = () => [["sources", t("Mənbələr"), "book"], ["checks", t("Yoxlama siyahısı"), "check"], ["notes", t("Rəy qeydləri"), "message"], ["versions", t("Versiyalar"), "layers"]];

function editor(el, first, q) {
  let v = first, sections = clone(v.sections), rev = v.rev;
  let cur = (sections[0] || {}).id, panel = q.notes ? "notes" : "sources", busy = null, bad = null;      // busy: the request the page waits for; bad: the place of a refused save
  let dirty = false, stale = false, closed = false, saving = null, timer = null, checker = null, failed = false;
  let notes = null, found = null, query = "";
  const did = v.doc.id, uid = S.user.id, base = URL_OF(did), keep = `${PRE}${uid}:${did}:`;

  mount(el, html`<div id="td-head"></div><div id="td-status" tabindex="-1" role="group" aria-label="${t("Sənədin vəziyyəti")}"></div>
    <div id="td-refused"></div><div class="sr-only" role="status" aria-live="polite" id="td-live"></div>
    <div class="td-work"><div class="td-left card" id="td-left"></div><div class="td-mid" id="td-mid" tabindex="-1" role="group" aria-label="${t("Seçilmiş bölmə")}"></div>
      <aside class="td-side card" id="td-side" aria-label="${t("Redaktor paneli")}"><div class="td-tabs" role="tablist" aria-label="${t("Redaktor paneli")}">${PANELS().map(([k, l, i]) => html`<button type="button" role="tab" class="td-tab" id="td-tab-${k}" data-panel="${k}" aria-controls="td-panel" title="${l}">${ic(i, 16)}<span>${l}</span></button>`)}</div>
        <div class="td-panel" id="td-panel" role="tabpanel" tabindex="0"></div></aside></div>`);
  const mid = $("#td-mid", el), side = $("#td-side", el), area = $(".td-work", el);
  const say = (text) => { $("#td-live", el).textContent = text; };
  const section = () => sections.find((s) => s.id === cur) || sections[0];
  const blockOf = (n) => { const id = n.closest("[data-b]").dataset.b; return section().blocks.find((b) => b.id === id); };
  const label = (s) => s.title || t("Adsız bölmə");

  // ---------------------------------------------------------------- saving
  const state = (kind, text) => { const n = $("#td-save", el); if (n) { n.dataset.state = kind; n.className = `badge ${{ saved: "b-green", bad: "b-red" }[kind] || "b-gray"}`; n.textContent = text; } };
  const plan = (ms) => { if (!timer && !closed && !stale) timer = setTimeout(() => { timer = null; if (busy) plan(500); else save(); }, ms); };
  const touch = () => { dirty = true; if (v.unchanged) { v.unchanged = false; drawHead(); } if (!failed) state("wait", t("Saxlanılmamış dəyişiklik")); plan(failed ? RETRY_AFTER : SAVE_AFTER); };
  const stash = () => store((s) => { forget(keep); s.setItem(keep + rev, JSON.stringify(sections)); });
  // the server's own fields of each block and section: the text on the page stays the one being typed
  const adopt = (r) => {
    rev = r.rev;
    const old = new Map(r.sections.map((s) => [s.id, s])), blocks = new Map(r.sections.flatMap((s) => s.blocks).map((b) => [b.id, b]));
    for (const s of sections) {
      if (old.has(s.id)) s.key = old.get(s.id).key;
      for (const b of s.blocks) {
        const o = blocks.get(b.id);
        if (!o) continue;
        const was = marked(b);
        for (const k of ["origin", "cite", "checked", "edited"]) { if (k in o) b[k] = o[k]; else delete b[k]; }
        if (was !== marked(b)) paintMarks(b);
      }
    }
  };
  const take = (r) => { rev = r.rev; sections = clone(r.sections); if (!section()) cur = undefined; else cur = section().id; state("saved", t("Saxlanıldı: {time}", { time: fmtTime(r.work_at) })); drawLeft(); drawMid(); refresh(); };
  function save() {
    clearTimeout(timer); timer = null;
    if (stale) { if (!closed) staleDialog(); return Promise.resolve(false); }
    if (saving) return saving.then((ok) => (ok && dirty ? save() : ok));
    if (!dirty) return Promise.resolve(true);
    saving = push().finally(() => { saving = null; });
    return saving;
  }
  async function push() {
    dirty = false;
    state("wait", t("Saxlanılır…"));
    try {
      const r = await api.put(base, { rev, sections });
      failed = false;
      adopt(r); forget(keep); clearInvalid();
      state("saved", t("Saxlanıldı: {time}", { time: fmtTime(r.work_at) }));
      if (dirty) plan(SAVE_AFTER); else later();
      return true;
    } catch (err) {
      dirty = true;
      if (closed === "logout") return false;
      stash();
      if (closed) { toast(t("Son dəyişikliklər saxlanılmadı: sənədi bu pəncərədə açdıqda bərpa edə bilərsiniz."), "err"); return false; }
      if (err.status === 409 && err.data && err.data.code === "stale") { stale = true; state("bad", t("Saxlanılmayıb")); staleDialog(); return false; }
      if (failed !== err.message) { failed = err.message; say(`${t("Saxlanılmayıb")}: ${err.message}`); }
      state("bad", `${t("Saxlanılmayıb")}: ${err.message}`);
      if (err.status === 400 && err.data && err.data.where) markInvalid(err.data.where, err.message); else plan(RETRY_AFTER);
      return false;
    }
  }
  // the checklist, the steps and the versions follow the saved text
  const later = () => { clearTimeout(checker); checker = setTimeout(refresh, CHECK_AFTER); };
  async function refresh() {
    if (closed) return;
    let r;
    try { r = await api.get(base); } catch { return; }                    // the next save asks again
    if (closed || r.rev !== rev) return;
    v = { ...r, sections: undefined };
    drawHead(); drawLeft(); drawTools(); if (panel !== "sources" && panel !== "notes") drawPanel();
  }
  let asking = false;
  function staleDialog() {
    if (asking) return;
    asking = true;
    modal({ title: t("Sənədi başqası dəyişib"), size: "sm", dismissable: false, onClose: () => { asking = false; },
      body: html`<p>${t("Bu pəncərədəki mətn saxlanılmayıb, çünki sənədin daha yeni nüsxəsi var. Yeni nüsxəni açın və ya öz mətninizi ayrıca versiya kimi saxlayın: sonra ikisini müqayisə edə bilərsiniz.")}</p>`,
      actions: [{ label: t("Yenidən yüklə"), onClick: () => { discard(); reload(); } },
        { label: t("Mənim mətnimi ayrıca versiya kimi saxla"), cls: "btn-primary", onClick: async () => {
          await api.post(`${base}/versions`, { sections });
          toast(t("Mətniniz ayrıca versiya kimi saxlanıldı"), "ok"); discard(); go(`/teacher/doc/${did}?panel=versions`);
        } }] });
  }
  const discard = () => { dirty = false; forget(keep); };
  const guard = (e) => { if (dirty || saving) { if (dirty) stash(); e.preventDefault(); } };
  const online = () => { if (dirty) save(); };
  window.addEventListener("beforeunload", guard);
  window.addEventListener("online", online);
  const stop = () => { closed = closed || true; clearTimeout(timer); clearTimeout(checker); window.removeEventListener("beforeunload", guard); window.removeEventListener("online", online); };
  page = { stop: () => { stop(); closed = "logout"; dirty = false; }, leave: () => { const last = dirty || saving ? save() : null; stop(); return last; } };

  // a request on the saved text: the last keystrokes are saved first and the page waits for the answer
  async function act(fn, raise = false) {
    if (busy) return undefined;
    const at = document.activeElement;
    let free;
    busy = new Promise((res) => { free = res; });
    area.inert = true; mid.setAttribute("aria-busy", "true");             // the answer takes the place of every section (COR-13)
    try { return (await save()) ? await fn() : undefined; }
    catch (err) {
      if (err.status === 409 && err.data && err.data.code === "stale") { stale = true; staleDialog(); }
      else if (err.status === 409 && err.data && Array.isArray(err.data.checks)) { v.checks = err.data.checks; openPanel("checks"); toast(err.message, "err"); }
      else if (raise) throw err;
      else toast(err.message, "err");
      return undefined;
    } finally {
      busy = null; free(); area.inert = false; mid.removeAttribute("aria-busy");
      if (document.activeElement === document.body && el.isConnected) {       // the pressed button, drawn again or not, else its place
        const n = at.isConnected ? at : document.getElementById(at.id || "-");
        n?.focus({ preventScroll: true });
        if (document.activeElement === document.body) (side.contains(at) ? $("#td-panel", el) : mid).focus({ preventScroll: true });
      }
    }
  }

  // ---------------------------------------------------------------- the head: status, steps, links
  const waiting = () => v.versions.find((x) => ["submitted", "approved"].includes(x.status));
  const step = (name) => v.actions.find((a) => a.action === name);
  const returned = () => { for (const x of v.versions) { if (["submitted", "approved", "published", "retracted"].includes(x.status)) return null; if (x.status === "returned") return x; } return null; };
  let backNote = null;
  function drawHead() {
    const blocks = blocking(v.checks), w = waiting(), back = returned(), submit = step("submit"), live = v.live_id;
    const why = blocks ? t("Təsdiqə göndərmək üçün yoxlama siyahısındakı problemləri düzəldin.") : v.unchanged ? t("Mətn dərc olunmuş versiya ilə eynidir: dəyişiklik etdikdən sonra təsdiqə göndərə bilərsiniz.") : "";
    const old = $("#td-save", el), was = old && [old.dataset.state, old.textContent];
    const focus = document.activeElement && document.activeElement.id, inHead = ["#td-head", "#td-status"].some((x) => $(x, el).contains(document.activeElement));
    mount($("#td-head", el), pageHead(v.doc.title, html`${v.course.code}${SEP}${about(v.doc)}`, html`<span class="badge b-gray" id="td-save"></span>
        <button class="btn" id="td-meta">${ic("edit", 15)} ${t("Titul səhifəsi")}</button><a class="btn" id="td-print" href="/teaching-doc/${did}" target="_blank" rel="noopener">${ic("printer", 15)} ${t("Çap görünüşü")}</a>
        <button class="btn" id="td-draft">${ic("wand", 15)} ${t("Materialdan qaralama")}</button>`, crumbs([v.course.name, `/teacher/docs/${v.course.id}`], [v.doc.title])));
    if (was) state(...was); else state("saved", t("Saxlanıldı: {time}", { time: fmtTime(v.doc.work_at) }));
    mount($("#td-status", el), html`${offer()}
      ${back ? html`<div class="notice warn mb" data-returned>${ic("alert", 16)}<div class="grow"><b>${t("Versiya {n} geri qaytarılıb", { n: back.version })}</b><div class="syl-pre" id="td-back">${backNote || ""}</div>
        <div class="tiny muted">${t("Düzəldib yenidən təsdiqə göndərin.")}</div></div></div>` : ""}
      ${w ? html`<div class="notice info mb">${ic("info", 16)}<div>${w.status === "submitted" ? t("Versiya {n} kafedra müdirinin təsdiqini gözləyir. Burada yazdığınız mətn növbəti versiyaya daxil edilir.", { n: w.version })
        : t("Versiya {n} təsdiqlənib: fənnin rəhbər müəllimi onu dərc edə bilər.", { n: w.version })}</div></div>` : ""}
      ${live ? html`<div class="notice ok mb" data-live>${ic("check", 16)}<div class="grow stack sm"><div>${t("Dərc olunmuş versiya dəyişmir. Burada yazdığınız mətn yeni versiyanın qaralamasıdır.")}</div>
        <div class="row wrap"><a class="btn btn-sm" id="td-official" href="/teaching-doc/${did}?v=${live}" target="_blank" rel="noopener">${ic("eye", 14)} ${t("Rəsmi görünüş")}</a>
          ${v.doc.kind === "lab_work" ? html`<button class="btn btn-sm" id="td-assign">${ic("file", 14)} ${t("Tapşırığa bağla")}</button>` : ""}
          <button class="btn btn-sm" id="td-quiz">${ic("quiz", 14)} ${t("Test studiyasına sual göndər")}</button><button class="btn btn-sm" id="td-next">${ic("edit", 14)} ${t("Yeni versiya üzərində işlə")}</button></div></div></div>` : ""}
      <div class="row between wrap mb"><div class="row wrap">${statusBadge(v.doc.status)}<span class="row wrap" id="td-count">${checkCount(v.checks)}</span></div>
        <div class="row wrap">${v.versions.every((x) => x.status === "saved") ? html`<button class="btn btn-ghost" id="td-delete">${ic("trash", 15)} ${t("Sənədi sil")}</button>` : ""}
          ${step("retract") ? html`<button class="btn" id="td-step-retract" data-step="retract">${t("Dərcdən çıxar")}</button>` : ""}${step("withdraw") ? html`<button class="btn" id="td-step-withdraw" data-step="withdraw">${t("Təsdiqdən geri götür")}</button>` : ""}
          ${step("publish") ? html`<button class="btn btn-primary" id="td-step-publish" data-step="publish">${ic("check", 15)} ${t("Sənədi dərc et")}</button>` : ""}
          ${submit ? html`<button class="btn btn-primary" id="td-step-submit" data-step="submit" ${why ? "disabled" : ""} aria-describedby="td-why">${ic("send", 15)} ${t("Təsdiqə göndər")}</button>` : ""}</div></div>
      <p class="small syl-why" id="td-why" ${submit && why ? "" : "hidden"}>${why}</p>`);
    if (focus && document.activeElement && document.activeElement.id !== focus) { const n = document.getElementById(focus); if (n && el.contains(n)) n.focus({ preventScroll: true }); }
    if (inHead && document.activeElement === document.body) $("#td-status", el).focus({ preventScroll: true });          // its button is gone or closed now
    if (back && backNote === null) {
      backNote = "";
      api.get(`${base}/versions/${back.id}`).then((x) => { backNote = x.note || ""; const n = $("#td-back", el); if (n) n.textContent = backNote; }).catch(() => {});
    }
  }
  // text this tab could not save: the same revision comes back into the page, an older one only as a version of its own
  const kept = () => { const k = keysOf(keep)[0]; if (!k || dirty) return null; const list = store((s) => JSON.parse(s.getItem(k))); return Array.isArray(list) ? { same: Number(k.slice(keep.length)) === rev, list } : null; };
  const offer = () => { const k = kept(); return k ? html`<div class="notice warn mb" id="td-kept">${ic("alert", 16)}<div class="grow stack sm"><div>${t("Bu pəncərədə saxlanılmamış mətn qalıb.")}</div>
      <div class="row wrap"><button class="btn btn-sm btn-primary" id="td-restore">${k.same ? t("Mətni bərpa et") : t("Ayrıca versiya kimi saxla")}</button><button class="btn btn-sm" id="td-drop">${t("Mətni sil")}</button></div></div></div>` : ""; };

  // ---------------------------------------------------------------- the section list
  function drawLeft() {
    const mark = (s) => { const m = s.blocks.filter(marked).length, g = s.blocks.filter((b) => b.type === "gap").length;
      return html`${m ? html`<span class="badge b-amber" title="${t("təsdiq gözləyən hissə")}">${m}<span class="sr-only"> ${t("təsdiq gözləyən hissə")}</span></span>` : ""}${g ? html`<span class="badge b-red" title="${t("boş yer")}">${g}<span class="sr-only"> ${t("boş yer")}</span></span>` : ""}`; };
    const had = $("#td-left", el).contains(document.activeElement) ? document.activeElement.id : "";
    mount($("#td-left", el), html`<div class="field td-pick"><label class="label" for="td-pick">${t("Bölmə")}</label><select class="select" id="td-pick">${sections.map((s, i) => html`<option value="${s.id}" ${s.id === cur ? "selected" : ""}>${i + 1}. ${label(s)}</option>`)}</select></div>
      <nav class="td-secs" aria-label="${t("Bölmələr")}"><ol>${sections.map((s, i) => html`<li><button type="button" id="ts-${s.id}" class="${s.level === 2 ? "sub" : ""} ${s.id === cur ? "active" : ""}" data-sec="${s.id}" aria-current="${s.id === cur}"><span class="grow">${i + 1}. ${label(s)}</span>${mark(s)}</button></li>`)}</ol></nav>
      <button type="button" class="btn btn-sm" id="td-sec-add">${ic("plus", 14)} ${t("Bölmə əlavə et")}</button>`);
    if (had) { const n = document.getElementById(had); if (n) n.focus({ preventScroll: true }); }
  }
  const show = (id) => { cur = id; drawLeft(); drawMid(); };

  // ---------------------------------------------------------------- the middle: one section and its blocks
  const tools = () => { const s = section(), mode = s && (v.drafts || {})[s.id]; return html`${mode ? html`<button type="button" class="btn btn-sm" id="td-fill">${ic("wand", 14)} ${t("Materialdan doldur")}</button>
      ${v.model && mode !== "safety" ? html`<button type="button" class="btn btn-sm btn-ai" id="td-ai">${ic("sparkles", 14)} ${t("AI ilə yaz")}</button>` : ""}` : ""}`; };
  const drawTools = () => { const n = $("#td-tools", el); if (n && !n.contains(document.activeElement)) mount(n, tools()); };
  function drawMid() {
    const s = section();
    if (!s) return mount(mid, html`<div class="card">${empty("file", t("Sənəddə bölmə yoxdur"), t("«Bölmə əlavə et» ilə başlayın."))}</div>`);
    const i = sections.indexOf(s);
    mount(mid, html`<div class="card" data-section="${s.id}"><div class="card-b stack">
        <div class="td-sec-h"><div class="field grow"><label class="label" for="td-title">${t("Bölmənin başlığı")}</label><input class="input" id="td-title" maxlength="200" value="${s.title}"></div>
          <div class="field"><label class="label" for="td-level">${t("Başlığın dərəcəsi")}</label><select class="select" id="td-level"><option value="1" ${s.level === 1 ? "selected" : ""}>${t("Bölmə")}</option><option value="2" ${s.level === 2 ? "selected" : ""}>${t("Yarımbölmə")}</option></select></div></div>
        <div class="row between wrap"><div class="row wrap" id="td-tools">${tools()}</div><div class="row">${mover("sec", i, sections.length, label(s))}
          <button type="button" class="btn btn-ghost btn-icon" data-op="sec-del" aria-label="${t("Bölməni sil")}">${ic("trash", 15)}</button></div></div></div></div>
      ${s.blocks.map((b, j) => html`<div class="card td-block ${marked(b) ? "td-marked" : ""}" data-b="${b.id}">${blockBody(b, j, s.blocks.length)}</div>`)}
      ${s.blocks.length ? "" : html`<p class="small muted" data-empty>${t("Bölmə boşdur: blok əlavə edin və ya materialdan doldurun.")}</p>`}
      <div class="card"><div class="card-b row wrap" role="group" aria-label="${t("Blok əlavə et")}"><span class="small muted">${t("Blok əlavə et")}:</span>
        ${["text", "table", "formula", "figure", "questions", "rubric"].map((k) => html`<button type="button" class="btn btn-sm" data-add="${k}">${ic("plus", 13)} ${BLOCK()[k]}</button>`)}<input type="file" id="td-file" accept="${IMAGES}" hidden></div></div>`);
    return paintBad();
  }
  const mover = (op, i, n, name) => html`<button type="button" class="btn btn-ghost btn-icon" data-op="${op}-up" ${i === 0 ? "disabled" : ""} aria-label="${t("Yuxarı apar: {name}", { name })}">${ic("chevron", 15)}</button>
    <button type="button" class="btn btn-ghost btn-icon" data-op="${op}-down" ${i === n - 1 ? "disabled" : ""} aria-label="${t("Aşağı apar: {name}", { name })}">${ic("chevron", 15)}</button>`;
  const markRow = (b) => html`${marks(b)}${marked(b) ? html` <button type="button" class="btn btn-sm" data-op="confirm">${ic("check", 13)} ${t("Təsdiq edirəm")}</button>` : ""}`;
  const paintMarks = (b) => { const box = mid.querySelector(`[data-b="${CSS.escape(b.id)}"]`); if (!box) return; mount($(".td-marks", box), markRow(b)); box.classList.toggle("td-marked", marked(b)); };
  const blockBody = (b, i, n) => html`<div class="card-b stack sm"><div class="row between wrap"><div class="row wrap"><b class="small">${BLOCK()[b.type] || b.type}</b><span class="row wrap td-marks">${markRow(b)}</span></div>
      <div class="row">${mover("b", i, n, BLOCK()[b.type])}<button type="button" class="btn btn-ghost btn-icon" data-op="b-del" aria-label="${t("Bloku sil: {name}", { name: BLOCK()[b.type] })}">${ic("trash", 15)}</button></div></div>
    ${form(b)}${citeLine(b.cite)}</div>`;
  const redraw = (b, focus) => {
    const s = section(), box = mid.querySelector(`[data-b="${CSS.escape(b.id)}"]`);
    mount(box, blockBody(b, s.blocks.indexOf(b), s.blocks.length));
    if (focus) $(focus, box)?.focus();
  };
  const input = (b, path, lab, value, max, extra = "") => html`<div class="field"><label class="label" for="f-${b.id}-${path}">${lab}</label><input class="input" id="f-${b.id}-${path}" data-f="${path}" maxlength="${max}" value="${value}" ${extra}></div>`;
  const drop = (op, name) => html`<button type="button" class="btn btn-ghost btn-icon" data-op="${op}" aria-label="${name}">${ic("x", 14)}</button>`;
  function form(b) {
    if (b.type === "text") return html`<textarea class="textarea td-area" rows="${Math.min(18, Math.max(4, Math.ceil((b.text || "").length / 90) + (b.text || "").split("\n").length))}" data-f="text" maxlength="20000" aria-label="${t("Mətn")}">${b.text}</textarea>
      <details class="td-prev"><summary class="small">${t("Önizləmə")}</summary><div class="td-text" data-live>${mdLite(b.text)}</div></details>`;
    if (b.type === "gap") return html`${readBlock(b)}<div><button type="button" class="btn btn-sm" data-op="gap-text">${ic("edit", 14)} ${t("Mətni özüm yazıram")}</button></div>`;
    if (b.type === "outcomes") return html`${readBlock(b)}<div class="tiny muted">${t("Təlim nəticələri sillabusdan götürülür və burada dəyişmir.")}</div>`;
    if (b.type === "formula") return html`<div class="field"><label class="label" for="f-${b.id}-tex">${t("Düstur (LaTeX)")}</label><textarea class="textarea td-tex" id="f-${b.id}-tex" rows="2" maxlength="2000" data-f="tex" spellcheck="false">${b.tex}</textarea></div>
      <div data-live role="img" aria-label="${t("Düsturun önizləməsi")}">${formula(b.tex)}</div>${input(b, "caption", t("Düsturun izahı"), b.caption, 300)}`;
    if (b.type === "figure") return html`<div class="td-fig-edit"><img src="/api/teaching-docs/files/${Number(b.file_id)}" alt="${b.alt || ""}"><button type="button" class="btn btn-sm" data-op="figure-new">${ic("upload", 14)} ${t("Şəkli əvəz et")}</button></div>
      <div class="form-grid">${input(b, "caption", t("Şəklin adı"), b.caption, 300)}${input(b, "alt", t("Alternativ mətn (şəkli görməyənlər üçün)"), b.alt, 500)}</div>
      <div class="field"><label class="label" for="f-${b.id}-rights">${t("Şəkil kimindir?")}</label><select class="select" id="f-${b.id}-rights" data-f="rights" data-again><option value="">${t("Seçin")}</option>${Object.entries(RIGHTS()).map(([k, l]) => html`<option value="${k}" ${b.rights === k ? "selected" : ""}>${l}</option>`)}</select></div>
      ${b.rights === "third" ? html`<div class="form-grid">${input(b, "credit", t("Şəklin müəllifi"), b.credit, 120)}${input(b, "source", t("Götürüldüyü yer"), b.source, 500)}${input(b, "licence", t("İstifadə şərti (lisenziya)"), b.licence, 120)}</div>
        <label class="check"><input type="checkbox" data-f="permission" ${b.permission ? "checked" : ""}> ${t("Bu şəkli dərs materialında istifadə etməyə icazəm var")}</label>` : ""}`;
    if (b.type === "questions") return html`<ol class="td-items">${b.items.map((x, i) => html`<li class="stack sm"><div class="row top"><textarea class="textarea grow" rows="2" maxlength="1000" data-f="items.${i}.text" aria-label="${t("Sual {n}", { n: i + 1 })}">${x.text}</textarea>${drop(`q-del:${i}`, t("Sualı sil: {n}", { n: i + 1 }))}</div>
        <textarea class="textarea" rows="1" maxlength="2000" data-f="items.${i}.answer" aria-label="${t("Cavab nümunəsi {n}", { n: i + 1 })}" placeholder="${t("Cavab nümunəsi (istəyə görə)")}">${x.answer}</textarea></li>`)}</ol>
      ${b.items.length < 50 ? html`<div><button type="button" class="btn btn-sm" data-op="q-add">${ic("plus", 13)} ${t("Sual əlavə et")}</button></div>` : ""}`;
    if (b.type === "table") {
      const cols = b.rows[0].length;
      return html`${input(b, "caption", t("Cədvəlin adı"), b.caption, 300)}<label class="check small"><input type="checkbox" data-f="header" data-again ${b.header ? "checked" : ""}> ${t("Birinci sətir başlıqdır")}</label>
      <div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${b.caption || t("Məlumat cədvəli")}"><table class="td-grid"><tbody>${b.rows.map((r, i) => html`<tr class="${b.header && !i ? "head" : ""}">${r.map((x, j) => html`<td><textarea class="textarea" rows="1" maxlength="1000" data-f="rows.${i}.${j}" aria-label="${t("Sətir {r}, sütun {c}", { r: i + 1, c: j + 1 })}">${x}</textarea></td>`)}
          <td>${b.rows.length > 1 ? drop(`row-del:${i}`, t("Sətri sil: {n}", { n: i + 1 })) : ""}</td></tr>`)}
        ${cols > 1 ? html`<tr>${b.rows[0].map((x, j) => html`<td>${drop(`col-del:${j}`, t("Sütunu sil: {n}", { n: j + 1 }))}</td>`)}<td></td></tr>` : ""}</tbody></table></div>
      <div class="row wrap">${b.rows.length < 30 ? html`<button type="button" class="btn btn-sm" data-op="row-add">${ic("plus", 13)} ${t("Sətir əlavə et")}</button>` : ""}${cols < 12 ? html`<button type="button" class="btn btn-sm" data-op="col-add">${ic("plus", 13)} ${t("Sütun əlavə et")}</button>` : ""}</div>`;
    }
    if (b.type === "rubric") return html`<div class="field td-num"><label class="label" for="f-${b.id}-max">${t("Maksimum bal")}</label><input class="input" id="f-${b.id}-max" type="number" min="0.5" max="1000" step="0.5" data-f="max_score" value="${b.max_score}"></div>
      <ol class="rub-edit stack-sm">${b.criteria.map((c, i) => html`<li class="rub-crit card"><div class="card-b stack-sm"><div class="row"><input class="input grow" maxlength="200" data-f="criteria.${i}.title" value="${c.title}" aria-label="${t("Meyar {n}", { n: i + 1 })}" placeholder="${t("Meyar, məs. Həllin düzgünlüyü")}">${drop(`c-del:${i}`, t("Meyarı sil: {n}", { n: i + 1 }))}</div>
          <input class="input" maxlength="1000" data-f="criteria.${i}.text" value="${c.text}" aria-label="${t("Meyarın izahı: {n}", { n: i + 1 })}" placeholder="${t("Meyarın izahı (istəyə görə)")}">
          <ul class="rub-levels">${c.levels.map((l, j) => html`<li class="row wrap"><input class="input grow" maxlength="200" data-f="criteria.${i}.levels.${j}.title" value="${l.title}" aria-label="${t("Meyar {n}, səviyyə {m}", { n: i + 1, m: j + 1 })}" placeholder="${t("Səviyyə, məs. Tam")}">
            <input class="input rub-pts" type="number" min="0" max="1000" step="0.25" data-f="criteria.${i}.levels.${j}.points" value="${l.points}" aria-label="${t("Bal: meyar {n}, səviyyə {m}", { n: i + 1, m: j + 1 })}">${c.levels.length > 1 ? drop(`l-del:${i}.${j}`, t("Səviyyəni sil")) : ""}</li>`)}</ul>
          ${c.levels.length < 10 ? html`<div><button type="button" class="btn btn-ghost btn-sm" data-op="l-add:${i}">${ic("plus", 13)} ${t("Səviyyə")}</button></div>` : ""}</div></li>`)}</ol>
      <div class="row wrap">${b.criteria.length < 20 ? html`<button type="button" class="btn btn-sm" data-op="c-add">${ic("plus", 13)} ${t("Meyar əlavə et")}</button>` : ""}<span class="tiny" data-live>${sumLine(b)}</span></div>`;
    return "";
  }
  const sumLine = (b) => html`<span class="${Math.abs(rubricSum(b) - b.max_score) < 0.005 ? "muted" : "rub-off"}">${t("Ən yüksək səviyyələrin cəmi: {sum} / maksimum bal {max}", { sum: num(rubricSum(b), 2), max: num(b.max_score, 2) })}</span>`;

  // ---------------------------------------------------------------- the side panel
  async function openPanel(name, focus = true) {
    panel = name;
    side.classList.add("open");
    if (name === "notes") { notes = null; drawPanel(); try { notes = await api.get(`${base}/notes`); } catch (err) { toast(err.message, "err"); } }
    drawPanel();
    if (focus) $("#td-panel", el).focus({ preventScroll: true });
  }
  function drawPanel() {
    $$(".td-tab", side).forEach((b) => { const x = b.dataset.panel === panel; b.setAttribute("aria-selected", String(x)); b.classList.toggle("active", x); b.tabIndex = x ? 0 : -1; });
    const box = $("#td-panel", el), had = box.contains(document.activeElement) ? document.activeElement.id || "td-panel" : "";
    box.setAttribute("aria-labelledby", `td-tab-${panel}`);
    const title = PANELS().find(([k]) => k === panel)[1];
    mount(box, html`<div class="row between td-panel-h"><h2>${title}</h2><button type="button" class="btn btn-ghost btn-icon td-close" id="td-close" aria-label="${t("Paneli bağla")}">${ic("x", 16)}</button></div>
      ${{ sources: sourcesPanel, checks: () => checkList(v.checks, true), notes: () => (notes ? notesList(notes, true) : loading()), versions: versionsPanel }[panel]()}`);
    if (had) document.getElementById(had)?.focus({ preventScroll: true });
  }
  const FLAG = () => ({ injection: t("Bu hissə təlimat kimi görünür: AI modelinə göndərilmir"), personal: t("Bu hissədə tələbənin adı var: AI modelinə göndərilmir") });
  const sourcesPanel = () => html`<form class="row" id="td-find" role="search"><label class="sr-only" for="td-q">${t("Fənnin materiallarında axtarış")}</label><input class="input grow" id="td-q" type="search" maxlength="200" value="${query}" placeholder="${t("Fənnin materiallarında axtarış")}">
      <button class="btn btn-icon" type="submit" aria-label="${t("Axtar")}">${ic("search", 16)}</button></form>
    <div aria-live="polite">${!found ? html`<p class="tiny muted">${t("Tapılan hissə seçilmiş bölməyə mənbəsi ilə birlikdə əlavə olunur.")}</p>` : found.length ? html`<ul class="td-found">${found.map((x) => html`<li class="stack sm" data-chunk="${x.chunk_id}">${citeLine(x)}<div class="small td-snip">${x.text}</div>
      ${x.flag ? html`<span class="badge b-amber">${FLAG()[x.flag]}</span>` : ""}<div><button type="button" class="btn btn-sm" id="sq-${x.chunk_id}" data-quote="${x.chunk_id}">${ic("plus", 13)} ${t("Bölməyə əlavə et")}</button></div></li>`)}</ul>`
      : html`<p class="small muted">${t("Materiallarda uyğun hissə tapılmadı")}</p>`}</div>`;
  const versionsPanel = () => html`<div><button type="button" class="btn btn-sm" id="td-keep">${ic("check", 14)} ${t("Versiya saxla")}</button></div>
    ${v.versions.length ? html`<ul class="td-vers">${v.versions.map((x) => html`<li class="stack sm" data-version="${x.id}"><div class="row wrap"><b class="small">${t("Versiya {n}", { n: x.version })}</b>${versionBadge(x, v.live_id)}</div>
      <div class="tiny muted">${fmtDateTime(x.created_at)}${SEP}${x.author || "—"}${x.status === "saved" && REASON()[x.reason] ? html`${SEP}${REASON()[x.reason]}` : ""}${x.protocol_no ? html`${SEP}${t("protokol № {n}, {d}", { n: x.protocol_no, d: fmtDate(x.protocol_date) })}` : ""}</div>
      <div class="row wrap"><button type="button" class="btn btn-sm" id="vc-${x.id}" data-compare="${x.id}">${t("Müqayisə et")}</button><button type="button" class="btn btn-sm" id="vr-${x.id}" data-restore="${x.id}">${t("Bu versiyaya qayıt")}</button>
        <a class="btn btn-sm" id="vp-${x.id}" href="/teaching-doc/${did}?v=${x.id}" target="_blank" rel="noopener" aria-label="${t("Çap görünüşü: versiya {n}", { n: x.version })}">${ic("printer", 14)}</a></div></li>`)}</ul>` : html`<p class="small muted">${t("Versiya yoxdur")}</p>`}`;

  // ---------------------------------------------------------------- «where»: a block or a section by its id, a refused save's by its place
  const FIELD = "input:not([hidden]), textarea, select, button";
  const place = (where) => {
    const [root, at, kind, bid, ...path] = String(where || "").split(".");
    const pick = (list, x) => list && (list.find((y) => y.id === x) || (/^\d+$/.test(x || "") ? list[Number(x)] : undefined));
    const s = root === "sections" ? pick(sections, at) : undefined;
    return { root, s, b: s && kind === "blocks" ? pick(s.blocks, bid) : null, path: path.join(".") };
  };
  const nodeOf = ({ b, path }) => {
    const box = b && mid.querySelector(`[data-b="${CSS.escape(b.id)}"]`);
    return box ? (path && box.querySelector(`[data-f="${CSS.escape(path)}"]`)) || box.querySelector("[data-op=confirm]") || box.querySelector("[data-f]") || box.querySelector(FIELD) : $("#td-title", mid);
  };
  function jump(where) {
    const at = place(where);
    if (at.root === "meta") return metaForm();
    if (at.root === "notes") return openPanel("notes");
    if (!at.s) return $("#td-sec-add", el).focus();
    side.classList.remove("open");
    if (at.s.id !== cur) show(at.s.id);
    const n = nodeOf(at);
    (n.closest("[data-b]") || n).scrollIntoView({ block: "center", behavior: REDUCED ? "auto" : "smooth" });
    return n.focus({ preventScroll: true });
  }
  // a refused save names its place and goes nowhere: the person may be typing in another section (LA-01)
  const unmark = () => { $$("[aria-invalid]", mid).forEach((x) => { x.removeAttribute("aria-invalid"); x.removeAttribute("aria-describedby"); }); $("#td-bad", el)?.remove(); };
  const clearInvalid = () => { bad = null; unmark(); };
  const markInvalid = (where, message) => { bad = { where, message }; paintBad(); };
  function paintBad() {
    unmark();
    if (!bad) return;
    const at = place(bad.where), n = at.s && at.s.id === cur ? nodeOf(at) : null;
    const note = Object.assign(document.createElement("div"), { className: n ? "syl-err" : "notice warn mb", id: "td-bad" });
    if (n) { note.textContent = bad.message; n.setAttribute("aria-invalid", "true"); n.setAttribute("aria-describedby", "td-bad"); n.insertAdjacentElement("afterend", note); return; }
    mount(note, html`${ic("alert", 16)}<div class="grow stack sm"><div>${t("Saxlanılmayıb")}: ${bad.message}</div>${at.s ? html`<div><button type="button" class="btn btn-sm" data-jump="${bad.where}">${t("Yerinə keç: {title}", { title: label(at.s) })}</button></div>` : ""}</div>`);
    $("#td-refused", el).append(note);
  }

  // ---------------------------------------------------------------- what the fields and buttons do
  const set = (o, path, value) => { const ks = path.split("."); for (const k of ks.slice(0, -1)) o = o[k]; o[ks.at(-1)] = value; };
  on(mid, "input", "[data-f]", (e, n) => {
    const b = blockOf(n);
    set(b, n.dataset.f, n.type === "checkbox" ? n.checked : n.type === "number" ? Number(n.value) : n.value);
    touch();
    if (n.dataset.again !== undefined) return redraw(b, `[data-f="${n.dataset.f}"]`);
    const out = $("[data-live]", n.closest("[data-b]"));
    if (out && b.type === "text") mount(out, mdLite(b.text));
    else if (out && b.type === "formula" && n.dataset.f === "tex") mount(out, formula(b.tex));
    else if (out && b.type === "rubric" && n.type === "number") mount(out, sumLine(b));
    return undefined;
  });
  on(mid, "input", "#td-title", (e, n) => { section().title = n.value; touch(); drawLeft(); });
  on(mid, "input", "#td-level", (e, n) => { section().level = Number(n.value); touch(); drawLeft(); });
  // the moved row keeps the focus on the same button, or on its other one at an end of the list; its new place is read out
  const move = (list, x, by, refocus, name) => {
    const i = list.indexOf(x);
    list.splice(i, 1); list.splice(i + by, 0, x);
    touch(); drawLeft(); drawMid();
    const box = refocus(); const way = by < 0 ? "up" : "down";
    const n = $(`[data-op$="-${way}"]:not(:disabled)`, box) || $('[data-op$="-up"]:not(:disabled), [data-op$="-down"]:not(:disabled)', box);
    n?.focus();
    say(t("{name}: yeni yeri {n} / {total}", { name, n: i + by + 1, total: list.length }));
  };
  const OPS = {
    "sec-up": () => move(sections, section(), -1, () => mid.firstElementChild, label(section())), "sec-down": () => move(sections, section(), 1, () => mid.firstElementChild, label(section())),
    "sec-del": async () => {
      const s = section();
      if (s.blocks.length && !(await confirmBox(t("Bölmə silinsin?"), t("«{title}» bölməsi bütün blokları ilə silinəcək. Əvvəlki versiyadan qaytarmaq olar.", { title: label(s) }), t("Bölməni sil"), true))) return;
      const i = sections.indexOf(s);
      sections.splice(i, 1); touch();
      show((sections[i] || sections[i - 1] || {}).id);
      setTimeout(() => ($("#td-title", mid) || $("#td-sec-add", el)).focus(), REDUCED ? 0 : 200);
    },
    "b-up": (b) => move(section().blocks, b, -1, () => mid.querySelector(`[data-b="${CSS.escape(b.id)}"]`), BLOCK()[b.type]), "b-down": (b) => move(section().blocks, b, 1, () => mid.querySelector(`[data-b="${CSS.escape(b.id)}"]`), BLOCK()[b.type]),
    "b-del": async (b) => {
      if (!(await confirmBox(t("Blok silinsin?"), t("Blokun mətni silinəcək. Əvvəlki versiyadan qaytarmaq olar."), t("Bloku sil"), true))) return;
      const list = section().blocks;
      list.splice(list.indexOf(b), 1); touch(); drawLeft(); drawMid(); say(t("Blok silindi"));
      setTimeout(() => $("[data-add=text]", mid)?.focus(), REDUCED ? 0 : 200);
    },
    confirm: async (b) => {
      await act(async () => { take(await api.post(`${base}/blocks/${b.id}/confirm`, { rev })); say(t("Hissə təsdiqləndi")); });
      ($("[data-op=confirm]", mid) || $(`[data-b="${CSS.escape(b.id)}"] button:not(:disabled)`, mid) || mid).focus({ preventScroll: true });       // the next part that waits
    },
    "gap-text": (b) => { b.type = "text"; b.text = ""; redraw(b, "[data-f=text]"); touch(); drawLeft(); },
    "figure-new": (b) => pickFile(b),
    "q-add": (b) => { b.items.push({ text: "", answer: "" }); again(b, `[data-f="items.${b.items.length - 1}.text"]`); }, "q-del": (b, i) => { b.items.splice(i, 1); again(b, "[data-op=q-add]"); },
    "row-add": (b) => { b.rows.push(b.rows[0].map(() => "")); again(b, `[data-f="rows.${b.rows.length - 1}.0"]`); }, "row-del": (b, i) => { b.rows.splice(i, 1); again(b, "[data-op=row-add]"); },
    "col-add": (b) => { b.rows.forEach((r) => r.push("")); again(b, `[data-f="rows.0.${b.rows[0].length - 1}"]`); }, "col-del": (b, j) => { b.rows.forEach((r) => r.splice(j, 1)); again(b, "[data-op=col-add]"); },
    "c-add": (b) => { b.criteria.push(newCrit(0)); again(b, `[data-f="criteria.${b.criteria.length - 1}.title"]`); }, "c-del": (b, i) => { b.criteria.splice(i, 1); again(b, "[data-op=c-add]"); },
    "l-add": (b, i) => { b.criteria[i].levels.push({ title: "", points: 0, text: "" }); again(b, `[data-f="criteria.${i}.levels.${b.criteria[i].levels.length - 1}.title"]`); },
    "l-del": (b, i, j) => { b.criteria[i].levels.splice(j, 1); again(b, `[data-op="l-add:${i}"]`); },
  };
  const again = (b, focus) => { redraw(b, focus); touch(); };
  on(mid, "click", "[data-op]", (e, n) => {
    const [op, at = ""] = n.dataset.op.split(":");
    OPS[op](n.closest("[data-b]") ? blockOf(n) : null, ...at.split(".").filter(Boolean).map(Number));
  });
  const add = (type, content) => {
    const b = { id: newId(), type, origin: "teacher", checked: false, edited: false, ...content };
    section().blocks.push(b); touch(); drawLeft(); drawMid();
    const box = mid.querySelector(`[data-b="${b.id}"]`);
    box.scrollIntoView({ block: "center", behavior: REDUCED ? "auto" : "smooth" });
    $("[data-f]", box).focus({ preventScroll: true });
  };
  on(mid, "click", "[data-add]", (e, n) => (n.dataset.add === "figure" ? pickFile(null) : add(n.dataset.add, NEW[n.dataset.add]())));
  let target = null;
  const pickFile = (b) => { target = b; const f = $("#td-file", mid); f.value = ""; f.click(); };
  on(mid, "change", "#td-file", async (e, n) => {
    const file = n.files[0], b = target;
    if (!file) return;
    if (!IMAGES.split(",").includes(file.type)) { toast(t("PNG və ya JPG şəkil seçin"), "err"); return; }
    if (file.size > IMAGE_MB * 1024 * 1024) { toast(t("Şəkil çox böyükdür: maksimum {mb} MB", { mb: IMAGE_MB }), "err"); return; }
    const at = cur;
    state("wait", t("Şəkil yüklənir…"));
    try {
      const f = await sendFile(file, () => {}, "/api/teaching-docs/files").promise;
      await busy;                                                       // an answer that takes the place of every section comes first
      if (closed) return;
      if (at !== cur) show(at);
      if (b) { b.file_id = f.id; redraw(b, "[data-op=figure-new]"); touch(); } else add("figure", { file_id: f.id, caption: "", alt: "", rights: "", credit: "", source: "", licence: "", permission: false });
    } catch (err) { toast(err.message, "err"); state(dirty ? "wait" : "saved", dirty ? t("Saxlanılmamış dəyişiklik") : t("Saxlanıldı: {time}", { time: fmtTime(v.doc.work_at) })); }
  });
  on(el, "click", "[data-sec]", (e, n) => show(n.dataset.sec));
  on(el, "change", "#td-pick", (e, n) => show(n.value));
  on(el, "click", "#td-sec-add", () => { const s = { id: newId(), key: null, title: "Yeni bölmə", level: 1, blocks: [] }; const i = sections.indexOf(section()); sections.splice(i + 1, 0, s); touch(); show(s.id); const n = $("#td-title", mid); n.focus(); n.select(); });

  // ---------------------------------------------------------------- drafting: from the material (offline) or with the model
  const reportBox = (r) => {
    const gaps = r.report.filter((x) => x.gap), name = (x) => label(sections.find((s) => s.id === x.section) || {});
    const WHY = FLAG();
    if (r.report.length === 1 && !r.flagged.length) return toast(r.note || (gaps.length ? t("Materialda bu bölmə üçün mətn tapılmadı") : t("Bölmə dolduruldu: hər hissəni yoxlayıb təsdiq edin")), gaps.length || r.note ? "warn" : "ok");
    const m = modal({ title: t("Qaralama hazırdır"), size: "lg", body: html`<div class="stack">${r.note ? html`<div class="notice info">${ic("info", 16)}<div>${r.note}</div></div>` : ""}
        <p style="margin:0">${t("Əlavə olunan hər hissə təsdiq gözləyir: mənbəsinə baxın, düzəldin və ya «Təsdiq edirəm» seçin.")}</p>
        ${gaps.length ? html`<div><b class="small">${t("Materialda mətn tapılmayan bölmələr")}</b><ul class="syl-checks mt-sm">${gaps.map((x) => html`<li><button type="button" class="syl-jump" data-to="sections.${x.section}">${name(x)}</button></li>`)}</ul></div>` : ""}
        ${r.flagged.length ? html`<div><b class="small">${t("AI modelinə göndərilməyən hissələr")}</b><ul class="small">${r.flagged.map((x) => html`<li>${x.material}${x.heading ? ` › ${x.heading}` : ""}: ${WHY[x.why] || x.why}</li>`)}</ul></div>` : ""}</div>`,
      actions: [{ label: t("Bağla"), cls: "btn-primary" }], onMount: (w, close) => on(w, "click", "[data-to]", (e, b) => { close(); setTimeout(() => jump(b.dataset.to), REDUCED ? 0 : 200); }) });
    return m;
  };
  const draft = (sid) => act(async () => { const r = await api.post(`${base}/draft`, sid ? { rev, section: sid } : { rev }); take(r); reportBox(r); });
  const assist = (sid) => act(async () => {
    const ask = (ack) => api.post(`${base}/sections/${sid}/assist`, ack ? { rev, ack: true } : { rev });
    let r;
    try { r = await ask(false); } catch (err) {
      if (!err.data || err.data.code !== "ack_required") throw err;
      if (!(await confirmBox(t("Material xarici AI xidmətinə göndərilsin?"), err.message, t("Razıyam, göndər")))) return;
      r = await ask(true);
    }
    take(r); reportBox(r);
  });
  on(el, "click", "#td-draft", () => draft());
  on(el, "click", "#td-fill", () => draft(cur));
  on(el, "click", "#td-ai", () => assist(cur));

  // ---------------------------------------------------------------- the panel's own actions
  on(side, "click", "[data-panel]", (e, b) => { const shut = side.classList.contains("open") && panel === b.dataset.panel; if (shut) side.classList.remove("open"); else openPanel(b.dataset.panel, false); });
  on(side, "keydown", "[role=tab]", (e, b) => {
    const list = $$("[role=tab]", side), i = list.indexOf(b), to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: list.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault(); const n = list[(to + list.length) % list.length]; openPanel(n.dataset.panel, false); n.focus();
  });
  const shutSheet = () => { side.classList.remove("open"); $(`#td-tab-${panel}`, side).focus(); };
  on(side, "click", "#td-close", shutSheet);
  side.addEventListener("keydown", (e) => { if (e.key === "Escape" && side.classList.contains("open")) shutSheet(); });
  on(el, "click", "[data-jump]", (e, b) => jump(b.dataset.jump));
  // a required section that was deleted comes back empty, with its key and in its place (COR-2)
  on(side, "click", "[data-back]", (e, b) => {
    const x = v.checks.find((y) => y.section && y.section.key === b.dataset.back);
    if (!x) return;
    const { key, title, level, after } = x.section, s = { id: newId(), key, title, level, blocks: [] };
    sections.splice(sections.findIndex((y) => y.id === after) + 1, 0, s);
    v.checks = v.checks.filter((y) => y !== x);
    touch(); drawPanel(); jump(`sections.${s.id}`);
    say(t("Bölmə qaytarıldı: {title}", { title }));
  });
  on(side, "click", "[data-adopt]", () => act(async () => { load(await api.post(`${base}/syllabus`, { rev })); toast(t("Sənəd yeni sillabusa uyğunlaşdırıldı"), "ok"); }));
  on(side, "submit", "#td-find", async (e) => {
    e.preventDefault();
    query = $("#td-q", side).value.trim();
    try { found = (await api.get(`${base}/sources?q=${encodeURIComponent(query)}`)).items; drawPanel(); } catch (err) { toast(err.message, "err"); }
  });
  on(side, "click", "[data-quote]", (e, b) => section() && act(async () => {
    take(await api.post(`${base}/sections/${cur}/quote`, { rev, chunk_id: Number(b.dataset.quote) }));
    toast(t("Hissə «{title}» bölməsinə əlavə olundu", { title: label(section()) }), "ok");
  }));
  on(side, "click", "[data-resolve]", async (e, b) => { try { notes = await api.post(`${base}/notes/${b.dataset.resolve}/resolve`); drawPanel(); $("#td-panel", el).focus(); toast(t("Qeyd həll olundu"), "ok"); refresh(); } catch (err) { toast(err.message, "err"); } });
  on(side, "click", "#td-keep", () => act(async () => { const r = await api.post(`${base}/versions`, { rev }); toast(r.created ? t("Versiya {n} saxlanıldı", { n: r.version.version }) : t("Mətn dəyişməyib: versiya {n} artıq var", { n: r.version.version }), "ok"); await refresh(); }));
  on(side, "click", "[data-restore]", async (e, b) => {
    const x = v.versions.find((y) => y.id === Number(b.dataset.restore));
    if (await confirmBox(t("Bu versiyaya qayıt"), t("İş nüsxəsinin mətni versiya {n} ilə əvəz olunsun? İndiki mətn ayrıca versiya kimi saxlanılır.", { n: x.version }), t("Bu versiyaya qayıt"))) await act(async () => { take(await api.post(`${base}/versions/${x.id}/restore`, { rev })); toast(t("Versiya {n} bərpa olundu", { n: x.version }), "ok"); });
  });
  on(side, "click", "[data-compare]", (e, b) => act(() => compareModal(did, v.versions, Number(b.dataset.compare))));

  // ---------------------------------------------------------------- the steps and what follows a publication
  const load = (r) => { v = r; backNote = null; take({ ...r, work_at: r.doc.work_at }); drawHead(); drawPanel(); };
  const ASK = {
    withdraw: () => confirmBox(t("Təsdiqdən geri götür"), t("Kafedra müdirinin növbəsindən çıxarılsın?"), t("Təsdiqdən geri götür")),
    submit: () => confirmBox(t("Təsdiqə göndər"), t("Sənəd kafedra müdirinin növbəsinə göndərilir. Göndərilən versiya dəyişmir."), t("Təsdiqə göndər")),
  };
  const DONE = () => ({ submit: t("Sənəd təsdiqə göndərildi"), withdraw: t("Sənəd geri götürüldü"), publish: t("Sənəd dərc olundu"), retract: t("Sənəd dərcdən çıxarıldı") });
  const run = (name, body, raise) => act(async () => {
    const vid = name === "submit" ? (await api.post(`${base}/versions`, { rev, submit: true })).version.id : step(name).version_id;
    load(await api.post(`${base}/versions/${vid}/${name}`, body));
    toast(DONE()[name], "ok");
    $("#td-status", el).focus({ preventScroll: true });
  }, raise);
  on(el, "click", "[data-step]", async (e, b) => {
    const name = b.dataset.step;
    if (ASK[name]) { if (await ASK[name]()) await run(name, {}); return; }
    noteModal(name, (body) => run(name, body, true));
  });
  on(el, "click", "#td-next", () => { const n = $("#td-title", mid); if (n) { n.scrollIntoView({ block: "center" }); n.focus({ preventScroll: true }); } });
  on(el, "click", "#td-assign", () => assignModal(v));
  on(el, "click", "#td-quiz", () => quizModal(v));
  on(el, "click", "#td-delete", async () => {
    if (!(await confirmBox(t("Sənəd silinsin?"), t("Sənəd bütün versiyaları ilə silinəcək. Bu əməliyyat geri qaytarılmır."), t("Sənədi sil"), true))) return;
    try { await api.del(base); discard(); toast(t("Sənəd silindi"), "ok"); go(`/teacher/docs/${v.course.id}`); } catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#td-restore", async () => {
    const k = kept();
    if (!k || busy) return;
    if (k.same) { sections = k.list; cur = (section() || {}).id; dirty = true; drawHead(); drawLeft(); drawMid(); await save(); return; }
    try { await api.post(`${base}/versions`, { sections: k.list }); forget(keep); toast(t("Mətniniz ayrıca versiya kimi saxlanıldı"), "ok"); await refresh(); openPanel("versions"); } catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#td-drop", () => { forget(keep); drawHead(); });
  on(el, "click", "#td-meta", () => metaForm());

  // the title page (SA-C08): the authors are the course's teachers, chosen by its head; a reviewer is a name, a degree, a place
  function metaForm() {
    const d = v.doc, chosen = new Set(d.authors.map((a) => a.id));
    const people = v.teachers.concat(d.authors.filter((a) => !v.teachers.some((x) => x.id === a.id)));
    const row = (r = {}) => html`<div class="td-rev" data-rev><input class="input" maxlength="120" data-r="name" value="${r.name || ""}" aria-label="${t("Rəyçinin adı, soyadı")}" placeholder="${t("Ad, soyad")}"><input class="input" maxlength="120" data-r="degree" value="${r.degree || ""}" aria-label="${t("Rəyçinin elmi dərəcəsi")}" placeholder="${t("Elmi dərəcə")}">
      <input class="input" maxlength="120" data-r="place" value="${r.place || ""}" aria-label="${t("Rəyçinin iş yeri")}" placeholder="${t("İş yeri")}"><button type="button" class="btn btn-ghost btn-icon" data-rev-del aria-label="${t("Rəyçini sil")}">${ic("x", 14)}</button></div>`;
    modal({ title: t("Titul səhifəsi"), size: "lg", body: html`<div class="stack"><div class="field"><label class="label" for="tm-title">${t("Sənədin adı")}</label><input class="input" id="tm-title" maxlength="200" value="${d.title}"></div>
        <fieldset class="field"><legend class="label">${t("Müəlliflər")}</legend>${people.map((x) => html`<label class="check small"><input type="checkbox" name="tm-a" value="${x.id}" ${chosen.has(x.id) ? "checked" : ""} ${v.is_head ? "" : "disabled"}> ${x.full_name || "—"}</label>`)}
          ${v.is_head ? "" : html`<div class="tiny muted">${t("Müəllif siyahısını fənnin rəhbər müəllimi seçir.")}</div>`}</fieldset>
        <fieldset class="field"><legend class="label">${t("Rəyçilər")}</legend><div class="stack sm" id="tm-revs">${d.reviewers.map(row)}</div><div><button type="button" class="btn btn-sm" id="tm-rev-add">${ic("plus", 13)} ${t("Rəyçi əlavə et")}</button></div></fieldset>
        <div class="form-grid"><div class="field"><label class="label" for="tm-city">${t("Şəhər")}</label><input class="input" id="tm-city" maxlength="80" value="${d.city || ""}"></div>
          <div class="field"><label class="label" for="tm-year">${t("Nəşr ili")}</label><input class="input" id="tm-year" type="number" min="2000" max="2100" value="${d.year || ""}"></div></div><div class="syl-err" role="alert" id="tm-err"></div></div>`,
      onMount: (w) => {
        const revs = $("#tm-revs", w), limit = () => { $("#tm-rev-add", w).disabled = revs.children.length >= 6; };
        limit();
        on(w, "click", "#tm-rev-add", () => { revs.insertAdjacentHTML("beforeend", row().__html); limit(); $("[data-rev]:last-child input", revs).focus(); });
        on(w, "click", "[data-rev-del]", (e, b) => { b.closest("[data-rev]").remove(); limit(); $("#tm-rev-add", w).focus(); });
      },
      actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Saxla"), cls: "btn-primary", onClick: async (w) => {
        const picked = $$('[name="tm-a"]:checked', w).map((x) => Number(x.value));
        const authors = [...d.authors.map((a) => a.id).filter((x) => picked.includes(x)), ...picked.filter((x) => !chosen.has(x))];       // the title page keeps its order
        const reviewers = $$("[data-rev]", w).map((r) => Object.fromEntries($$("[data-r]", r).map((n) => [n.dataset.r, n.value.trim()]))).filter((r) => r.name || r.degree || r.place);
        try {
          const r = await api.put(`${base}/meta`, { title: $("#tm-title", w).value, authors, reviewers, city: $("#tm-city", w).value, year: Number($("#tm-year", w).value) || null, meta_rev: d.meta_rev });
          v = { ...r, sections: undefined }; drawHead(); drawPanel(); toast(t("Titul səhifəsi saxlanıldı"), "ok"); return true;
        } catch (err) {
          $("#tm-err", w).textContent = err.message;
          if (err.status === 409) api.get(base).then((r) => { v.doc = r.doc; drawHead(); }).catch(() => {});             // opened again, it shows the other person's
          return false;
        }
      } }] });
  }

  drawHead(); drawLeft(); drawMid();
  if (q.notes || q.panel === "versions") openPanel(q.notes ? "notes" : "versions"); else drawPanel();
  return undefined;
}

// ---------------------------------------------------------------- dialogs of the steps, shared with the review screen
// publish: a note if they want one; return and retract: why, always (3–1000 characters)
export function noteModal(name, done) {
  const TEXT = { publish: [t("Sənədi dərc et"), t("Tələbələr sənədi fənnin materiallarında görür və AI tutor ona istinad edir."), t("Qeyd (istəyə görə)")],
    return: [t("Geri qaytar"), t("Müəllif qeydi görür, sənədi düzəldib yenidən göndərir."), t("Nəyi düzəltmək lazımdır?")],
    retract: [t("Dərcdən çıxar"), t("Tələbələr sənədi daha görmür və AI tutor ona istinad etmir. Bağlı tapşırıqlar qalır."), t("Səbəb")] }[name];
  modal({ title: TEXT[0], size: "sm", body: html`<div class="stack"><p style="margin:0">${TEXT[1]}</p><div class="field"><label class="label" for="tn-note">${TEXT[2]}</label><textarea class="textarea" id="tn-note" maxlength="1000" rows="3"></textarea></div><div class="syl-err" role="alert" id="tn-err"></div></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: TEXT[0], cls: name === "retract" ? "btn-danger" : "btn-primary", onClick: async (w) => {
      const note = $("#tn-note", w).value.trim();
      if (name !== "publish" && note.length < 3) { $("#tn-err", w).textContent = t("Ən azı 3 simvol yazın"); $("#tn-note", w).focus(); return false; }
      try { await done(note ? { note } : {}); return true; }
      catch (err) { $("#tn-err", w).textContent = err.message; $("#tn-note", w).focus(); return false; }
    } }] });
}

// two versions, or a version and the working copy (staff who may read it), word by word
export async function compareModal(did, versions, a, b = null, work = true) {
  const url = (x, y) => `${URL_OF(did)}/compare?a=${x}${y ? `&b=${y}` : ""}`;
  const d = await api.get(url(a, b));
  const opt = (x, on) => html`<option value="${x.id}" ${x.id === on ? "selected" : ""}>${t("Versiya {n}", { n: x.version })}</option>`;
  modal({ title: t("Versiyaların müqayisəsi"), size: "xl", body: html`<div class="stack"><div class="form-grid"><div class="field"><label class="label" for="tq-a">${t("Əvvəlki versiya")}</label><select class="select" id="tq-a">${versions.map((x) => opt(x, a))}</select></div>
      <div class="field"><label class="label" for="tq-b">${t("Yeni versiya")}</label><select class="select" id="tq-b">${work ? html`<option value="">${t("İş nüsxəsi (indiki mətn)")}</option>` : ""}${versions.map((x) => opt(x, b))}</select></div></div>
      <div id="tq-out" aria-live="polite">${compareView(d)}</div></div>`,
    onMount: (w) => on(w, "change", "select", async () => { try { mount($("#tq-out", w), compareView(await api.get(url($("#tq-a", w).value, $("#tq-b", w).value)))); } catch (err) { toast(err.message, "err"); } }) });
}

// «Tapşırığa bağla» (C-26): a new draft assignment with the lab's rubric, or the rubric of one nobody has a score on
async function assignModal(v) {
  let list, cols;
  try {
    [list, cols] = await Promise.all([api.get(`/api/courses/${v.course.id}/assignments`).then((x) => x.filter((a) => !a.graded)),
      api.get(`/api/journal/courses/${v.course.id}/grades`).then((g) => g.columns.filter((x) => x.kind === "component"))]);
  } catch (err) { toast(err.message, "err"); return; }
  modal({ title: t("Tapşırığa bağla"), size: "lg", body: html`<div class="stack"><p class="small muted" style="margin:0">${t("Laboratoriya işinin rubrikası tapşırığa köçürülür və tapşırığın maksimum balına uyğunlaşdırılır. Yeni tapşırıq qaralama qalır: siz onu dərc etdikdə tələbələrə görünür.")}</p>
      <div class="field"><label class="label" for="ta-to">${t("Tapşırıq")}</label><select class="select" id="ta-to"><option value="">${t("Yeni tapşırıq")}</option>${list.map((a) => html`<option value="${a.id}">${a.title}</option>`)}</select></div>
      <div class="form-grid" id="ta-new"><div class="field"><label class="label" for="ta-due">${t("Son tarix")}</label><input class="input" id="ta-due" type="datetime-local"></div>
        <div class="field"><label class="label" for="ta-comp">${t("Komponent")}</label><select class="select" id="ta-comp">${cols.map((x) => html`<option value="${x.key}">${x.name || x.key} (${t("maks. {n}", { n: num(x.max, 2) })})</option>`)}</select></div>
        <div class="field"><label class="label" for="ta-max">${t("Maksimum bal")}</label><input class="input" id="ta-max" type="number" min="0.5" step="0.5" value="5"></div></div><div class="syl-err" role="alert" id="ta-err"></div></div>`,
    onMount: (w) => on(w, "change", "#ta-to", (e, n) => { $("#ta-new", w).hidden = !!n.value; }),
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Tapşırığa bağla"), cls: "btn-primary", onClick: async (w) => {
      const aid = Number($("#ta-to", w).value);
      try {
        const r = await api.post(`${URL_OF(v.doc.id)}/assignment`, aid ? { assignment_id: aid } : { due_at: $("#ta-due", w).value, component: $("#ta-comp", w).value, max_score: Number($("#ta-max", w).value) });
        toast(r.scaled ? t("Bağlandı: rubrikanın balları tapşırığın maksimum balına uyğunlaşdırıldı") : t("Laboratoriya işi tapşırığa bağlandı"), "ok");
        go(`/teacher/assignment/${r.assignment.id}`); return true;
      } catch (err) { $("#ta-err", w).textContent = err.message; return false; }
    } }] });
}

// «Test studiyasına sual göndər» (C-27): draft questions of the passages the live version cites
function quizModal(v) {
  modal({ title: t("Test studiyasına sual göndər"), size: "sm", body: html`<div class="stack"><p class="small muted" style="margin:0">${t("Suallar sənədin istinad etdiyi material hissələrindən qurulur və studiyada qaralama kimi gözləyir.")}</p>
      <div class="field td-num"><label class="label" for="tz-n">${t("Sualların sayı")}</label><input class="input" id="tz-n" type="number" min="1" max="20" value="5"></div>
      <fieldset class="field"><legend class="label">${t("Sual növləri")}</legend>${Object.entries(QTYPE).map(([k, l]) => html`<label class="check small"><input type="checkbox" name="tz-t" value="${k}" checked> ${l}</label>`)}</fieldset><div class="syl-err" role="alert" id="tz-err"></div></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Sualları göndər"), cls: "btn-primary", onClick: async (w) => {
      try {
        const r = await api.post(`${URL_OF(v.doc.id)}/questions`, { count: Number($("#tz-n", w).value), types: $$('[name="tz-t"]:checked', w).map((x) => x.value) });
        toast(t("{n} sual studiyaya göndərildi", { n: r.questions.length }), "ok"); go(r.studio); return true;
      } catch (err) { $("#tz-err", w).textContent = err.message; return false; }
    } }] });
}
