// «Materialların təsdiqi» (Task 53, C-32): the department head's queue and the read screen of a submitted version. A reviewer
// writes a note on a section, never an edit (C1); approves with the meeting's protocol, returns with a reason, takes a
// published document down. A teacher of the course who is not its author reads the working copy on the same screen.
import { S, api, html, mount, on, ic, toast, modal, route, go, t, pageHead, loading, empty, failed, fmtDate, fmtDateTime, isoDay, $ } from "./core.js";
import { KIND, SEP, about, blocking, checkList, notesList, noteItem, pager, readDoc, reload, versionBadge } from "./teaching-doc-view.js";
import { courseCards, crumbs } from "./teaching-docs.js";
import { compareModal, noteModal } from "./teaching-doc-editor.js";

route("/dept/docs", async (el, p, q) => {
  mount(el, loading());
  let r, c;
  try { [r, c] = await Promise.all([api.get(`/api/teaching-docs/queue?page=${Number(q.page) || 1}`), api.get("/api/teaching-docs/courses")]); } catch (err) { return mount(el, failed(err.message)); }
  mount(el, html`${pageHead(t("Materialların təsdiqi"), t("Müəllimlərin təsdiqə göndərdiyi laboratoriya işləri, konspektlər və metodik vəsaitlər: oxuyun, qeyd yazın, təsdiqləyin və ya geri qaytarın."), "", crumbs())}
    <div class="card mb" id="tr-queue">${r.items.length ? html`<div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${t("Təsdiq gözləyən sənədlər")}"><table class="table td-list"><thead><tr><th>${t("Sənəd")}</th><th>${t("Fənn")}</th><th>${t("Müəlliflər")}</th>
        <th>${t("Göndərilib")}</th><th>${t("Gözləmə müddəti")}</th><th>${t("Açıq qeydlər")}</th></tr></thead><tbody>
      ${r.items.map((x) => html`<tr data-doc="${x.doc_id}"><th scope="row"><a href="#/dept/doc/${x.doc_id}?v=${x.version_id}">${x.title}</a><div class="tiny muted">${KIND()[x.kind]}${SEP}${t("Versiya {n}", { n: x.version })}</div></th>
        <td class="small"><b>${x.code}</b> ${x.course}</td><td class="small">${x.authors.join(", ") || x.submitted_by || "—"}</td><td class="small nowrap">${fmtDate(x.submitted_at)}</td>
        <td class="nowrap">${t("{n} gün", { n: x.waiting_days })}</td><td>${x.open_notes || "—"}</td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("check", t("Təsdiq gözləyən sənəd yoxdur"), t("Müəllim sənədi təsdiqə göndərdikdə burada görünür."))}</div>`}</div>${pager(r)}
    <h2 class="td-h">${t("Kafedranın fənləri")}</h2>${courseCards(c.items)}`);
  on(el, "click", "[data-page]", (e, b) => go(`/dept/docs?page=${b.dataset.page}`));
  return undefined;
});

route("/dept/doc/:id", async (el, p, q) => { mount(el, loading()); return readPage(el, await api.get(`/api/teaching-docs/${p.id}`), q); });

export async function readPage(root, v, q = {}) {
  const base = `/api/teaching-docs/${v.doc.id}`, head = S.user.role === "dept_head", list = v.versions;
  const wanted = list.find((x) => x.id === Number(q.v)) || list.find((x) => ["submitted", "approved"].includes(x.status)) || list[0];
  const [ver, notes] = await Promise.all([head ? api.get(`${base}/versions/${wanted.id}`) : null, api.get(`${base}/notes`)]);
  if (!root.isConnected) return;
  const el = document.createElement("div");                     // its listeners go with it when the page is drawn again
  root.replaceChildren(el);
  const sections = head ? ver.data.sections : v.sections, before = head ? list[list.indexOf(wanted) + 1] : null;
  const act = (name) => v.actions.find((a) => a.action === name && (name === "retract" || !head || a.version_id === wanted.id));
  const about1 = head ? ver.meta : v.doc;
  mount(el, html`${pageHead(about1.title || v.doc.title, html`${v.course.code}${SEP}${v.course.name}${SEP}${about(v.doc)}`,
      html`<a class="btn" href="/teaching-doc/${v.doc.id}${head ? `?v=${wanted.id}` : ""}" target="_blank" rel="noopener">${ic("printer", 15)} ${t("Çap görünüşü")}</a>`, crumbs([v.course.name, `${head ? "/dept/docs" : "/teacher/docs"}/${v.course.id}`], [v.doc.title]))}
    <div class="td-read-grid"><div>${readDoc(sections, (s) => {
      const own = notes.items.filter((n) => n.section === s.id);
      return html`${own.length ? html`<div class="list td-sec-notes">${own.map((n) => noteItem(n, notes.can_resolve))}</div>` : ""}
        ${head && notes.can_write && wanted.status !== "withdrawn" ? html`<div><button class="btn btn-sm" data-note-on="${s.id}" id="nb-${s.id}">${ic("message", 14)} ${t("Qeyd yaz")}<span class="sr-only">: ${s.title}</span></button></div>` : ""}`;
    })}</div>
    <aside class="stack td-read-side" aria-label="${t("Sənəd haqqında")}">
      <div class="card"><div class="card-b stack sm"><div class="row wrap">${head ? html`<b class="small">${t("Versiya {n}", { n: wanted.version })}</b>${versionBadge(wanted, v.live_id)}` : versionBadge({ status: v.doc.status }, 0)}</div>
        <div class="small">${t("Müəlliflər")}: ${(head ? ver.meta.author_names || [] : v.doc.authors.map((a) => a.full_name)).join(", ") || "—"}</div>
        ${head ? html`<div class="tiny muted">${fmtDateTime(wanted.created_at)}${SEP}${wanted.author || "—"}</div>${ver.llm ? html`<div class="notice ai">${ic("sparkles", 15)}<div>${t("Sənədin hazırlanmasında AI modelindən istifadə olunub: işarəli hissələri müəllim yoxlayıb.")}</div></div>`
          : ver.assisted ? html`<div class="notice info">${ic("info", 15)}<div>${t("Qaralama fənnin materiallarından avtomatik doldurulub: işarəli hissələri müəllim yoxlayıb.")}</div></div>` : ""}` : ""}
        ${act("approve") ? html`<button class="btn btn-primary" id="tr-approve">${ic("check", 15)} ${t("Sənədi təsdiqlə")}</button>` : ""}${act("return") ? html`<button class="btn" data-note-step="return">${t("Geri qaytar")}</button>` : ""}
        ${act("retract") ? html`<button class="btn" data-note-step="retract">${t("Dərcdən çıxar")}</button>` : ""}
        ${before ? html`<button class="btn btn-sm" id="tr-compare">${ic("copy", 14)} ${t("Əvvəlki göndərişlə müqayisə et")}</button>` : ""}
        ${!head ? html`<p class="small muted" style="margin:0">${t("Bu sənədi yalnız müəllifləri və fənnin rəhbər müəllimi dəyişir.")}</p>` : ""}</div></div>
      <div class="card" id="tr-notes"><div class="card-h"><h2>${ic("message", 16)} ${t("Rəy qeydləri")}</h2><span class="badge ${notes.open ? "b-blue" : "b-gray"}" data-open-notes="${notes.open}">${t("{n} açıq qeyd", { n: notes.open })}</span></div><div class="card-b">${notesList({ ...notes, can_resolve: false })}</div></div>
      ${head ? html`<div class="card"><div class="card-h"><h2>${ic("layers", 16)} ${t("Versiyalar")}</h2></div><div class="card-b"><ul class="td-vers">${list.map((x) => html`<li><div class="row wrap"><a class="small" href="#/dept/doc/${v.doc.id}?v=${x.id}" ${x.id === wanted.id ? 'aria-current="true"' : ""}>${t("Versiya {n}", { n: x.version })}</a>${versionBadge(x, v.live_id)}</div>
        <div class="tiny muted">${fmtDateTime(x.created_at)}${x.protocol_no ? html`${SEP}${t("protokol № {n}, {d}", { n: x.protocol_no, d: fmtDate(x.protocol_date) })}` : ""}</div></li>`)}</ul></div></div>` : ""}</aside></div>`);
  const step = async (name, body) => {
    const r = await api.post(`${base}/versions/${act(name).version_id}/${name}`, body);
    toast({ approve: t("Sənəd təsdiqləndi"), return: t("Sənəd müəllifə qaytarıldı"), retract: r.assignments ? t("Sənəd dərcdən çıxarıldı. Ona bağlı tapşırıqlar: {n}", { n: r.assignments }) : t("Sənəd dərcdən çıxarıldı") }[name], "ok");
    if (name === "retract") reload(); else go("/dept/docs");
  };
  on(el, "click", "[data-note-step]", (e, b) => noteModal(b.dataset.noteStep, (body) => step(b.dataset.noteStep, body)));
  on(el, "click", "#tr-approve", () => approveModal(v, (body) => step("approve", body)));
  on(el, "click", "#tr-compare", () => compareModal(v.doc.id, list, before.id, wanted.id, false).catch((err) => toast(err.message, "err")));
  on(el, "click", "[data-note-on]", (e, b) => noteForm(sections.find((s) => s.id === b.dataset.noteOn), async (text) => {
    await api.post(`${base}/notes`, { version: wanted.id, section: b.dataset.noteOn, text });
    toast(t("Qeyd yazıldı"), "ok");
    const y = window.scrollY;
    await readPage(root, await api.get(base), q);                 // drawn again in place: the reviewer reads on from the same section
    window.scrollTo({ top: y, behavior: "instant" });
    setTimeout(() => document.getElementById(`nb-${b.dataset.noteOn}`)?.focus({ preventScroll: true }), 220);
  }));
}

function noteForm(s, done) {
  modal({ title: t("Qeyd yaz"), size: "sm", body: html`<div class="stack"><p class="small" style="margin:0"><b>${s.title}</b></p><div class="field"><label class="label" for="tn-text">${t("Qeydin mətni")}</label><textarea class="textarea" id="tn-text" maxlength="1000" rows="4"></textarea>
      <div class="tiny muted">${t("Müəllif qeyd barədə bildiriş alır; mətni yalnız o dəyişir.")}</div></div><div class="syl-err" role="alert" id="tn-err"></div></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Qeyd yaz"), cls: "btn-primary", onClick: async (w) => {
      try { await done($("#tn-text", w).value.trim()); return true; } catch (err) { $("#tn-err", w).textContent = err.message; $("#tn-text", w).focus(); return false; }
    } }] });
}

// the protocol is asked for a teaching guide and for one's own document (D-28, D-29); the server decides again
function approveModal(v, done) {
  const must = v.doc.kind === "guide" || v.doc.created_by === S.user.id || v.doc.authors.some((a) => a.id === S.user.id);
  modal({ title: t("Sənədi təsdiqlə"), size: "sm", body: html`<div class="stack"><p style="margin:0">${t("Təsdiqlənən versiyanı fənnin rəhbər müəllimi dərc edir.")}</p>
      <fieldset class="syl-proto"><legend class="small"><b>${t("Kafedra iclasının protokolu")}</b></legend><div class="stack sm"><div class="field"><label class="label" for="ta-no">${t("Protokolun nömrəsi")}</label><input class="input" id="ta-no" maxlength="40" autocomplete="off" ${must ? "required" : ""}></div>
        <div class="field"><label class="label" for="ta-date">${t("Protokolun tarixi")}</label><input class="input" id="ta-date" type="date" max="${isoDay(new Date())}" ${must ? "required" : ""}></div>
        <div class="tiny muted">${must ? t("Metodik vəsait və öz sənədiniz yalnız protokolla təsdiqlənir.") : t("İstəyə görə yazılır və çap görünüşündə göstərilir.")}</div></div></fieldset><div role="alert" class="syl-err" id="ta-err"></div></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Sənədi təsdiqlə"), cls: "btn-primary", onClick: async (w) => {
      const no = $("#ta-no", w).value.trim(), date = $("#ta-date", w).value;
      try { await done(no || date ? { protocol_no: no, protocol_date: date } : {}); return true; }
      catch (err) {
        const items = (err.data && err.data.checks) || [];
        mount($("#ta-err", w), html`${err.message}${blocking(items) ? checkList(items) : ""}`);
        if (err.status === 400) $(no ? "#ta-date" : "#ta-no", w).focus();
        return false;
      }
    } }] });
}
