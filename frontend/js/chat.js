import { api, html, raw, mount, on, md, icon, ic, toast, modal, confirmBox, esc, highlight, MODE_LABEL, LANG, go, sleep, S, t, infoTip, empty, failed } from "./core.js";
import { aiConsent } from "./privacy.js";

/**
 * Shared chat component — AI tutor (/student/tutor/:cid, teacher tutor test) and campus assistant (/student/campus).
 * cfg: { kind: "tutor"|"campus", base: "/api/tutor/1" | "/api/campus", modes, mode, suggestions,
 *        title, text, locked, policyLocked, canForward, prefill }
 * policyLocked: the course's published syllabus forbids AI (SYL-W3): the lock is the syllabus's, not a teacher's pause
 * Signature chatView(el, cfg) and every cfg field are preserved for student.js / teacher.js callers.
 */
const BLOCK_CODES = ["exam_open", "quiz_open"];
// Why the tutor does not answer now (T-31): the history's ``blocked.reason`` or a refused question's code; the history stays readable.
const REASONS = {
  syllabus: [t("Bu fənn üzrə tutor bağlıdır"), t("Fənnin sillabusu süni intellektdən istifadəni qadağan edir. Suallarınızı müəllimə verin.")],
  locked: [t("Tutor müvəqqəti bağlıdır"), t("Müəllim bu fənn üzrə tutoru müvəqqəti bağlayıb (məsələn, test davam edir). Bir qədər sonra yenidən cəhd edin.")],
  exam_open: [t("İmtahan davam edir"), t("İmtahan bitənə qədər AI tutor bağlıdır. Əvvəlki söhbəti oxuya bilərsiniz.")],
  quiz_open: [t("Bitməmiş testiniz var"), t("Test bitənə qədər AI tutor bağlıdır. Əvvəlki söhbəti oxuya bilərsiniz.")],
  limit: [t("Gündəlik limit bitib"), t("Bu gün üçün sual limitiniz bitib. Limit sabah yenilənir; əvvəlki söhbəti oxuya bilərsiniz.")],
  // WALK-T5: only this course's limit: the other courses' tutors still answer
  course_limit: [t("Bu fənn üzrə gündəlik limit bitib"), t("Bu fənn üzrə bugünkü sual limitiniz bitib. Digər fənlərin tutoru işləyir; limit sabah yenilənir.")],
};

// Where a cited section is in its file: a slide of a presentation, a page of a PDF (T-10); never a selector or markup (SA-T11).
export function placeOf(s) {
  const n = Number(s && s.page);
  if (!Number.isInteger(n) || n < 1) return "";
  return /^(Slayd|Slide|Слайд)\s*\d+/i.test(String(s.heading || "")) ? t("Slayd {n}", { n }) : t("Səh. {n}", { n });
}

// The material in a dialog, scrolled to a section (T-31, «Materialda aç»): found by data-* equality, never a built selector (SA-T11).
export async function openMaterial(mid, focus = {}, actions = null) {
  let m;
  try { m = await api.get(`/api/materials/${Number(mid)}`); } catch (e) { toast(e.message, "err"); return null; }
  const w = modal({ title: m.title, size: "lg", cls: "mat-dialog", actions: actions ? actions(m) : [{ label: t("Bağla") }], body: html`
    ${m.glossary.length ? html`<div class="label mb-sm">${t("Əsas anlayışlar")}</div><div class="chips mb">${m.glossary.map((g) => html`<span class="badge b-navy" title="${g.definition}">${g.term}</span>`)}</div>` : ""}
    <div class="stack">${m.chunks.map((ch) => { const where = placeOf(ch);
      return html`<section class="card pad mat-sec" data-chunk="${ch.id}" data-anchor="${ch.anchor || ""}" tabindex="-1" aria-labelledby="mat-h-${ch.id}">
        <b id="mat-h-${ch.id}">${ch.heading}</b>${where ? html` <span class="badge b-gray">${where}</span>` : ""}
        ${ch.section && ch.section !== ch.heading ? html`<div class="tiny muted">${ch.section}</div>` : ""}<div class="mt-sm">${md(ch.text)}</div></section>`; })}</div>
    ${m.references && m.references.length && focus.refs ? focus.refs(m.references) : ""}` });
  const hit = [...w.el.querySelectorAll(".mat-sec")].find((n) => (focus.anchor && n.dataset.anchor === String(focus.anchor)) || (focus.chunk && n.dataset.chunk === String(focus.chunk)));
  if (hit) {
    hit.classList.add("mat-hit");
    // after modal()'s own first focus (60 ms): a screen reader starts at the cited section
    setTimeout(() => { hit.scrollIntoView({ block: "start" }); hit.focus({ preventScroll: true }); }, 90);
  }
  return w;
}

export async function chatView(el, cfg) {
  const st = { messages: [], mode: cfg.mode || (cfg.modes || ["socratic"])[0], busy: false, usage: null, lastQuestion: "", lastError: null };
  const histUrl = cfg.kind === "tutor" ? `${cfg.base}/history` : "/api/campus/history";
  const askUrl = cfg.kind === "tutor" ? `${cfg.base}/ask` : "/api/campus/ask";
  const clearUrl = cfg.kind === "tutor" ? `${cfg.base}/clear` : "/api/campus/clear";
  // Course quotes stay in the language of instruction (Azerbaijani); flag it for EN/RU users.
  const langTip = LANG !== "az"
    ? infoTip(t("Fənn materialları tədris dilində (Azərbaycan dilində) təqdim olunur; sitatlar orijinal dildə göstərilir.")).__html
    : "";

  mount(el, html`
    <div class="chat-wrap">
      <div class="card chat">
        <div class="chat-top">
          <div class="row wrap">
            ${cfg.modes ? html`<div class="seg" id="modes" data-tour="chat-modes" role="tablist" aria-label="${t("Söhbət rejimi")}">${cfg.modes.map((m) => html`<button data-mode="${m}" role="tab" aria-selected="${m === st.mode}" class="${m === st.mode ? "active" : ""}" title="${modeHint(m)}" aria-label="${t("Rejim: {mode}", { mode: MODE_LABEL[m] })} — ${modeHint(m)}">${MODE_LABEL[m]}</button>`)}</div>` : ""}
            <span class="badge b-navy" id="engine">${ic("cpu", 13)} ${S.app.engine.label}</span>
            ${raw(langTip)}
          </div>
          <button class="btn btn-ghost btn-sm" id="clear">${ic("refresh", 15)} ${t("Yeni söhbət")}</button>
        </div>
        <div id="blocked">${cfg.locked ? lockedBanner(cfg.policyLocked ? "syllabus" : "locked") : ""}</div>
        <div class="chat-scroll" id="cs" aria-live="polite" aria-label="${t("Söhbət")}"></div>
        <div class="composer" data-tour="chat-input">
          <div class="composer-box">
            <textarea id="inp" rows="1" maxlength="2000" aria-label="${cfg.kind === "tutor" ? t("Fənn üzrə sualınız") : t("Universitet qaydaları barədə sualınız")}"
              placeholder="${cfg.kind === "tutor" ? t("Fənn üzrə sualınızı yazın…") : t("Universitet qaydaları barədə soruşun…")}" ${cfg.locked ? "disabled" : ""}></textarea>
            <button class="btn btn-ai btn-icon" id="send" title="${t("Göndər (Enter)")}" aria-label="${t("Göndər")}" ${cfg.locked ? "disabled" : ""}>${ic("send", 17)}</button>
          </div>
          <div class="composer-foot">
            <span>${ic("shield", 13)} ${t("Şəxsi məlumatlar AI-a göndərilməzdən əvvəl maskalanır. AI səhv edə bilər — mənbəni yoxlayın.")}</span>
            <span id="usage" data-tour="chat-usage"></span>
          </div>
        </div>
      </div>
      <div class="card side-panel" data-tour="chat-sources">
        <div class="card-h"><h2>${ic("book", 17)} ${t("Mənbə")}</h2></div>
        <div class="card-b src-view" id="src">${srcPlaceholder(cfg)}</div>
      </div>
    </div>`);
  const cs = el.querySelector("#cs"), inp = el.querySelector("#inp"), srcEl = el.querySelector("#src");
  const isMobile = () => window.matchMedia("(max-width: 1220px)").matches;

  function modeHint(m) {
    return {
      socratic: t("Hazır cavab vermir, addım-addım düşünməyə yönəldir"),
      explain: t("Mövzunu qısa və aydın izah edir"),
      practice: t("Sual verir və cavabınızı yoxlayır"),
    }[m] || "";
  }
  function lockedBanner(reason) {
    const [head, body] = REASONS[reason] || REASONS.locked;
    return html`<div class="notice warn chat-locked" style="margin:12px 16px 0" role="status" data-reason="${reason}">${ic("lock", 16)}
      <div><b>${head}</b><div class="small">${body}</div></div></div>`;
  }
  function showBlocked(reason) {
    const box = el.querySelector("#blocked");
    if (!reason || reason === "consent" || !box) return;
    mount(box, lockedBanner(reason));
    lockComposer(REASONS[reason] ? REASONS[reason][0] : t("Tutor müvəqqəti bağlıdır."));
  }
  async function refreshState() {         // after a refusal: the server says why (an exam, a test, the limit, a lock)
    try { const h = await api.get(histUrl); setUsage(h.usage); if (h.blocked) showBlocked(h.blocked.reason); } catch { /* the toast said it */ }
  }
  function setUsage(u) {
    st.usage = u || st.usage;
    const box = el.querySelector("#usage");
    if (!box) return;
    const uu = st.usage;
    if (uu && uu.limit) {
      const cu = uu.course;
      const left = Math.max(0, Math.min(uu.limit - uu.used, cu ? cu.limit - cu.used : Infinity));
      box.innerHTML = html`<span class="usage ${left === 0 ? "spent" : left <= 2 ? "low" : ""}" title="${t("Gündəlik sual limiti")}">${ic("timer", 13)}
        ${cu ? html`${t("Bu fənn: {used}/{limit}", { used: cu.used, limit: cu.limit })} · ` : ""}${t("Bu gün: {used}/{limit} sual", { used: uu.used, limit: uu.limit })}</span>`.__html;
      if (left === 0) lockComposer(uu.used >= uu.limit ? t("Gündəlik sual limitiniz bitib. Limit sabah yenilənir.") : REASONS.course_limit[0]);
    } else {
      box.textContent = "";
    }
  }
  function lockComposer(reason) {
    const sendBtn = el.querySelector("#send");
    inp.disabled = true; if (sendBtn) sendBtn.disabled = true;
    inp.placeholder = reason;
  }

  function welcome() {
    const sugg = cfg.suggestions || [];
    return html`<div class="welcome">
      <div class="orb">${ic("sparkles", 30)}</div>
      <h2>${cfg.title}</h2><p>${cfg.text}</p>
      ${sugg.length ? html`<div class="suggest-head" data-tour="chat-suggestions">${t("Nümunə suallar")}</div>
        <div class="chips suggest-chips" style="justify-content:center">${sugg.map((s) => html`<button class="chip" data-suggest="${esc(s)}">${ic("message", 13)} ${s}</button>`)}</div>`
        : html`<div class="suggest-head" data-tour="chat-suggestions">${t("Sualınızı aşağıdakı xanaya yazın.")}</div>`}
    </div>`;
  }
  function msgHtml(m) {
    if (m.role === "user") {
      const pii = (m.meta && m.meta.pii) || [];
      return html`<div class="msg user" data-id="${m.id}"><div class="bubble">${m.content}${pii.length ? html`<div class="pii-note">${ic("shield", 12)} ${t("Maskalandı: {items}", { items: pii.join(", ") })}</div>` : ""}</div></div>`;
    }
    const meta = m.meta || {};
    const lastAi = st.messages.filter((x) => x.role === "assistant").at(-1) === m;
    return html`<div class="msg ai" data-id="${m.id}">
      <span class="avatar ai">${ic("sparkles", 16)}</span>
      <div class="grow" style="min-width:0">
        <div class="bubble">${meta.hints_only ? html`<div class="hint-only" role="note">${ic("shield", 14)}<div><b>${t("Yalnız ipucu")}</b>
            <div class="small">${t("Bu sual açıq tapşırığa aiddir: tutor yalnız istiqamət verir.")}${meta.assignment && meta.assignment.title ? html` <span class="hint-task">${t("Tapşırıq: {title}", { title: meta.assignment.title })}</span>` : ""}</div></div></div>` : ""}
          <div class="body">${md(m.content)}</div>
          ${meta.check && lastAi ? html`<div class="check-card"><span class="small"><b>${t("Özünüzü yoxlayın")}</b> · ${t("Cavabınızı aşağıda yazın.")}</span>
            <button class="btn btn-sm btn-ghost" data-skip>${t("Keç")}</button></div>` : ""}
          ${m.cites && m.cites.length ? html`<div class="src-list">${m.cites.map((c) => html`<button class="src" data-cite="${c.n}" aria-label="${t("Mənbə {n}: {title}", { n: c.n, title: `${c.material} · ${c.heading}` })}">${raw(`<b>${c.n}</b>`)}<span class="ellipsis" style="max-width:260px">${c.material} · ${c.heading}</span></button>`)}</div>` : ""}
          ${(meta.actions || []).length ? html`<div class="action-btns">${meta.actions.map((a) => a.type === "link"
            // any room code (İT-214, ƏK-101, EK.101); a link that is neither a room nor office hours is not drawn (SF-E15)
            ? (/^\/(r\/[\p{L}\p{N}._-]+|office-hours)$/u.test(a.href || "")
              ? html`<a class="btn btn-ghost btn-sm" href="${a.href.startsWith("/r/") ? a.href : "#" + a.href}" ${a.href.startsWith("/r/") ? raw('target="_blank" rel="noopener"') : ""}>${ic("pin", 14)} ${a.label}</a>` : "")
            : a.type === "handoff"
            ? html`<button class="btn btn-primary btn-sm" data-handoff="${m.id}">${ic("ticket", 14)} ${a.label}</button>`
            : a.code ? html`<button class="btn btn-primary btn-sm" data-request="${a.code}">${ic("file", 14)} ${a.label}</button>` : "")}</div>` : ""}
        </div>
        <div class="msg-meta">
          ${meta.mode ? html`<span class="badge b-gray">${MODE_LABEL[meta.mode] || meta.mode}</span>` : ""}
          ${meta.guardrail ? html`<span class="badge b-amber">${ic("shield", 12)} ${t("Hazır cavab verilmədi")}</span>` : ""}
          ${meta.hints_only ? html`<span class="badge b-violet">${ic("shield", 12)} ${t("Yalnız ipucu")}</span>` : ""}
          ${meta.no_source ? html`<span class="badge b-amber">${t("Materialda tapılmadı")}</span>` : ""}
          ${meta.note ? html`<span class="badge b-red">${meta.note}</span>` : ""}
          <div class="msg-actions">
            <button data-rate="1" class="${m.rating === 1 ? "on" : ""}" title="${t("Faydalı")}" aria-label="${t("Faydalı")}" aria-pressed="${m.rating === 1}">${ic("up", 14)}</button>
            <button data-rate="-1" class="${m.rating === -1 ? "on" : ""}" title="${t("Faydalı deyil")}" aria-label="${t("Faydalı deyil")}" aria-pressed="${m.rating === -1}">${ic("down", 14)}</button>
            <button data-copy title="${t("Kopyala")}" aria-label="${t("Kopyala")}">${ic("copy", 14)}</button>
            ${cfg.canForward ? html`<button data-forward title="${t("Müəllimə göndər")}" aria-label="${t("Müəllimə göndər")}">${ic("send", 14)} ${t("Müəllimə göndər")}</button>` : ""}
          </div>
        </div>
      </div></div>`;
  }
  function render() {
    mount(cs, st.messages.length ? html`${st.messages.map(msgHtml)}` : welcome());
    cs.scrollTop = cs.scrollHeight;
  }
  // WALK-T1: below 720 px the chat grows with the page (.chat{height:auto}) and scrollTop does nothing: the page scrolls
  // to the node instead, so a new answer is not left under the fixed composer
  function reveal(node) {
    if (node && isMobile() && cs.scrollHeight <= cs.clientHeight + 1) node.scrollIntoView({ block: "start" });
  }
  async function typeOut(node, text) {
    const parts = text.split(/(\s+)/);
    const total = parts.length, step = Math.max(2, Math.ceil(total / 70));
    const body = node.querySelector(".body");
    for (let i = step; i < total + step; i += step) {
      mount(body, md(parts.slice(0, i).join("")));
      cs.scrollTop = cs.scrollHeight;
      await sleep(16);
    }
  }
  async function send(text) {
    text = (text || "").trim();
    if (!text || st.busy || inp.disabled) return;
    st.busy = true;
    st.lastQuestion = text;
    st.lastError = null;
    inp.value = "";
    inp.style.height = "auto";
    const tmp = { id: "tmp", role: "user", content: text, meta: {} };
    st.messages.push(tmp);
    render();
    cs.insertAdjacentHTML("beforeend", `<div class="msg ai" id="typing"><span class="avatar ai">${icon("sparkles", 16)}</span><div class="bubble"><span class="typing" aria-hidden="true"><i></i><i></i><i></i></span> <span class="small muted">${esc(t("Materiallarda axtarılır…"))}</span></div></div>`);
    cs.scrollTop = cs.scrollHeight;
    reveal([...cs.querySelectorAll(".msg.user")].at(-1));         // the question, the «searching» bubble under it
    try {
      const [r] = await Promise.all([api.post(askUrl, { message: text, mode: st.mode }), sleep(650)]);
      st.messages[st.messages.length - 1] = r.user;
      el.querySelector("#typing")?.remove();
      st.messages.push(r.answer);
      render();
      const node = cs.querySelector(`.msg[data-id="${r.answer.id}"]`);
      reveal(node);
      if (node) {
        const full = node.querySelector(".body").innerHTML;
        await typeOut(node, r.answer.content);
        node.querySelector(".body").innerHTML = full;
        reveal(cs.querySelector(`.msg[data-id="${r.answer.id}"]`));
      }
      setUsage(r.usage);
      // a phone opens the source as a sheet only when asked: it would cover the answer it explains
      if (r.answer.cites && r.answer.cites[0] && !isMobile()) showSource(r.answer.cites[0], text);
    } catch (e) {
      el.querySelector("#typing")?.remove();
      st.messages.pop();
      st.lastError = { text, message: e.message };
      render();
      if (e.status === 423 || e.status === 429) {          // closed now: say why instead of offering a retry
        st.lastError = null;
        if (e.data && BLOCK_CODES.includes(e.data.code)) showBlocked(e.data.code); else refreshState();
        inp.value = text;
      } else renderErrorRetry();
      toast(e.message, "err");
    } finally {
      st.busy = false;
      if (!inp.disabled) inp.focus();
    }
  }
  // Inline error card with a retry button that re-sends the failed question.
  function renderErrorRetry() {
    if (!st.lastError) return;
    cs.insertAdjacentHTML("beforeend", `<div class="msg ai chat-error" id="send-error"><span class="avatar ai">${icon("alert", 16)}</span>
      <div class="bubble"><div class="body"><b>${esc(t("Cavab alınmadı"))}</b><div class="small muted mt-sm">${esc(st.lastError.message)}</div></div>
      <div class="action-btns"><button class="btn btn-sm" id="retry-send">${icon("refresh", 14)} ${esc(t("Yenidən cəhd et"))}</button></div></div></div>`);
    cs.scrollTop = cs.scrollHeight;
    el.querySelector("#retry-send")?.addEventListener("click", () => {
      const q = st.lastError.text; el.querySelector("#send-error")?.remove(); st.lastError = null; send(q);
    });
  }
  async function showSource(c, query) {
    const panelHost = document.createElement("div");
    const body = html`<div class="src-view">
      <div class="src-load"><div class="skeleton" style="height:18px;width:60%"></div><div class="skeleton mt-sm" style="height:120px"></div></div></div>`;
    // On mobile the side panel is hidden, so open sources as a bottom-sheet modal (core.js makes modals sheets ≤720px).
    let sheet = null, target;
    if (isMobile()) {
      sheet = modal({ title: t("Mənbə"), size: "lg", cls: "src-sheet", body });
      target = sheet.el.querySelector(".src-view");
    } else {
      mount(srcEl, html`<div class="src-load"><div class="skeleton" style="height:18px;width:60%"></div><div class="skeleton mt-sm" style="height:120px"></div></div>`);
      target = srcEl;
    }
    void panelHost;
    if (c.gone) {                    // the material was replaced: the answer keeps the section's title, its text is gone (T-10)
      mount(target, html`<div class="small muted">${ic("file", 13)} ${c.material}</div><h3 class="src-heading">${c.heading}</h3>
        <div class="notice mt">${ic("info", 15)}<div>${t("Bu mənbə yenilənib: material yeni nəşrlə əvəz olunub və bu bölmə artıq yoxdur.")}</div></div>`);
      return;
    }
    try {
      const s = await api.get(c.kind === "kb" ? `/api/source/kb/${c.id}` : `/api/source/chunk/${c.id}`);
      const bodyHtml = md(s.text).__html;
      const where = placeOf(s);
      mount(target, html`
        <div class="small muted">${ic("file", 13)} ${s.material}</div>
        ${s.section && s.section !== s.heading ? html`<div class="src-path tiny muted">${s.section}</div>` : ""}
        <h3 class="src-heading">${raw(`<span class="cite" style="cursor:default">${c.n}</span>`)} ${s.heading}${where ? html` <span class="badge b-navy src-place">${where}</span>` : ""}</h3>
        ${raw(highlight(bodyHtml, query || st.lastQuestion))}
        ${s.material_id ? html`<button class="btn btn-sm mt-sm" data-open-mat>${ic("book", 14)} ${t("Materialda aç")}</button>` : ""}
        <div class="notice ai mt">${ic("check", 15)}<div>${t("Cavab bu bölməyə əsaslanır. Sarı ilə işarələnmiş sözlər sualınızdakı anlayışlarla üst-üstə düşür.")}</div></div>
        ${LANG !== "az" ? html`<div class="tiny muted mt-sm">${ic("info", 12)} ${t("Sitat orijinal (tədris) dilində göstərilir.")}</div>` : ""}`);
      target.querySelector("[data-open-mat]")?.addEventListener("click", () => openMaterial(s.material_id, { anchor: s.anchor, chunk: s.id }));
    } catch (e) {
      mount(target, failed(t("Mənbə açılmadı. {msg}", { msg: e.message })));
    }
  }
  function srcPlaceholder(c) {
    return empty("book", t("Cavabın mənbəyi burada görünəcək"),
      c.kind === "tutor"
        ? t("Tutor yalnız müəllimin yüklədiyi materiallara əsaslanır. Cavabdakı [1] işarəsinə toxunub mənbəyə baxın.")
        : t("Köməkçi universitetin qaydalarına istinad edir. Cavabdakı istinad işarəsinə toxunun."));
  }

  // ---- events
  inp.addEventListener("input", () => { inp.style.height = "auto"; inp.style.height = Math.min(inp.scrollHeight, 160) + "px"; });
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(inp.value); } });
  el.querySelector("#send").addEventListener("click", () => send(inp.value));
  on(el, "click", "[data-suggest]", (e, b) => send(b.dataset.suggest));
  on(el, "click", "[data-mode]", (e, b) => {
    st.mode = b.dataset.mode;
    el.querySelectorAll("[data-mode]").forEach((x) => { const on_ = x === b; x.classList.toggle("active", on_); x.setAttribute("aria-selected", on_); });
    if (st.mode === "practice" && !st.busy && !inp.disabled) send(t("Mənə bir məşq sualı verin."));
  });
  el.querySelector("#clear").addEventListener("click", async () => {
    if (!st.messages.length) return;
    const ok = await confirmBox(t("Söhbət silinsin?"), t("Bu söhbətin tarixçəsi silinəcək. Bu əməliyyat geri qaytarıla bilməz. Gündəlik limit sıfırlanmır; adsız sual sayı statistikada qalır."), t("Sil"), true);
    if (!ok) return;
    try { await api.post(clearUrl); } catch (e) { return toast(e.message, "err"); }
    st.messages = []; st.lastError = null;
    render();
    if (isMobile()) toast(t("Söhbət silindi"), "ok"); else mount(srcEl, srcPlaceholder(cfg));
    if (!inp.disabled) inp.focus();
  });
  const msgOf = (node) => st.messages.find((m) => String(m.id) === node.closest(".msg").dataset.id);
  // a citation's number is data-cite, never data-src: radar.js opens any [data-src] on the page as a chunk id (ACC-T1)
  on(cs, "click", "[data-cite]", (e, b) => {
    const m = msgOf(b);
    const n = +b.dataset.cite;
    const c = m && (m.cites || []).find((x) => x.n === n);
    const idx = st.messages.indexOf(m);
    const q = idx > 0 ? st.messages[idx - 1].content : "";
    if (c) showSource(c, q);
  });
  on(cs, "click", "[data-rate]", async (e, b) => {
    const m = msgOf(b);
    const v = +b.dataset.rate;
    m.rating = m.rating === v ? null : v;
    try { await api.post(`/api/messages/${m.id}/rate`, { rating: m.rating || 0 }); } catch (err) { return toast(err.message, "err"); }
    b.closest(".msg-actions").querySelectorAll("[data-rate]").forEach((x) => { const on_ = +x.dataset.rate === m.rating; x.classList.toggle("on", on_); x.setAttribute("aria-pressed", on_); });
    if (m.rating) toast(t("Rəyiniz üçün təşəkkürlər — müəllim analitikasında nəzərə alınacaq."), "ok");
  });
  on(cs, "click", "[data-skip]", () => send(t("Keç")));
  on(cs, "click", "[data-copy]", async (e, b) => {
    try { await navigator.clipboard.writeText(msgOf(b).content); toast(t("Kopyalandı"), "ok"); } catch { toast(t("Kopyalamaq mümkün olmadı"), "err"); }
  });
  on(cs, "click", "[data-request]", (e, b) => go(`/student/apply/${b.dataset.request}`));
  on(cs, "click", "[data-handoff]", async (e, b) => {         // the conversation goes to the support desk (Task 32)
    b.disabled = true;
    try {
      const r = await api.post("/api/campus/handoff", { message_id: +b.dataset.handoff });
      toast(t("Dəstək sorğusu № {id} yaradıldı", { id: r.ticket_id }), "ok");
      go(`/support/${r.ticket_id}`);
    } catch (err) { b.disabled = false; toast(err.message, "err"); }
  });
  on(cs, "click", "[data-forward]", (e, b) => {
    const m = msgOf(b);
    const idx = st.messages.indexOf(m);
    const q = idx > 0 ? st.messages[idx - 1].content : "";
    modal({
      title: t("Sualı müəllimə göndər"),
      body: html`<div class="stack">
        <div class="notice info">${ic("info", 16)}<div>${t("Müəllim sualınızı və tutorun cavabını görəcək. Cavab sizə bildiriş kimi gələcək.")}</div></div>
        <div class="field"><label class="label" for="fq">${t("Sual")}</label><textarea class="textarea" id="fq">${q}</textarea></div>
        <label class="check"><input type="checkbox" id="fa"> ${t("Anonim göndər (müəllim adınızı görməyəcək)")}</label></div>`,
      actions: [{ label: t("Ləğv et") }, {
        label: t("Göndər"), cls: "btn-primary", onClick: async (w) => {
          const question = w.querySelector("#fq").value.trim();
          if (!question) { toast(t("Sual mətni boş ola bilməz"), "err"); return false; }
          await api.post(`${cfg.base}/forward`, { question, anonymous: w.querySelector("#fa").checked, message_id: m.id });
          toast(t("Sual müəllimə göndərildi"), "ok");
        },
      }],
    });
  });

  // ---- load history
  try {
    const h = await api.get(histUrl);
    st.messages = h.messages || [];
    setUsage(h.usage);
    st.blocked = h.blocked && h.blocked.reason;
    if (h.engine && h.engine.label) el.querySelector("#engine").lastChild.textContent = ` ${h.engine.label}`;
  } catch (e) {
    render();
    renderHistoryError(e.message);
    return { send };
  }
  render();
  if (cfg.locked) lockComposer(cfg.policyLocked ? t("Bu fənn üzrə tutor bağlıdır.") : t("Tutor müvəqqəti bağlıdır."));
  if (st.blocked) showBlocked(st.blocked);
  const reopen = () => chatView(el, cfg);    // the first view's handlers stay on `el`, but its composer is locked: they send nothing
  if (!(await aiConsent(reopen))) {    // Task 40: an optional study aid; the server refuses questions without the consent
    lockComposer(t("Sual vermək üçün razılığınız lazımdır."));
    el.querySelector(".chat-top").insertAdjacentHTML("afterend", `<div class="notice info" style="margin:12px 16px 0" role="status">${icon("shield", 16)}
      <div class="grow"><b>${esc(t("Razılıq verilməyib"))}</b><div class="small">${esc(t("AI köməkçisi razılığınız olmadan suallara cavab vermir. Portalın qalan bölmələri bu razılıqdan asılı deyil."))}</div></div>
      <button class="btn btn-sm" id="consent-give">${esc(t("Razılıq ver"))}</button></div>`);
    el.querySelector("#consent-give").addEventListener("click", async () => { if (await aiConsent(reopen)) reopen(); });
    return { send };
  }
  const last = [...st.messages].reverse().find((m) => m.role === "assistant" && m.cites && m.cites.length);
  if (last && !isMobile()) showSource(last.cites[0], "");
  if (cfg.prefill) send(cfg.prefill);

  function renderHistoryError(msg) {
    mount(cs, failed(t("Söhbət tarixçəsi yüklənmədi. {msg}", { msg })));
    el.querySelector("#retry-page")?.addEventListener("click", () => chatView(el, cfg));
  }
  return { send };
}
