// The structured syllabus (Task 23): outcomes with a Bloom level, a weekly plan that names its outcomes, weighted
// assessment, rules, prerequisites, literature and the workload from Forma №3. Every save is a new version; the server
// checks the university's rules (weights, the exam's weight, the attendance limit) and says what is wrong, and names the
// field (``where``) the editor marks. The syllabus program (B4, S12 and S16): the checklist (blocks stop a submission and
// a publication, C2), the reviewers' section notes, the read screen of the staff, the decision window and the overview.
// SA-15: every value is put in with the html template; a server path never reaches a selector unchecked (fieldAt).
import { api, html, raw, mount, on, ic, toast, route, go, t, pageHead, fmtDate, fmtDateTime, loading, empty, failed, confirmBox, openSyllabus, registerTour, modal, S, LANG, WEEKDAYS, REDUCED, isoDay } from "./core.js";
import { HOME } from "./shell.js";
import { DAYS, PAIR } from "./timetable-prep.js";

// the levels as the revised taxonomy names them (verbs), the built-in Bloom framework's own keys: «Qiymətləndirmə» is the
// assessment section's key, «Təhlil» and «Tətbiq» are other senses elsewhere (SYL-W8: one key, one sense)
const BLOOM = () => [["remember", t("Xatırlamaq")], ["understand", t("Anlamaq")], ["apply", t("Tətbiq etmək")], ["analyze", t("Təhlil etmək")],
  ["evaluate", t("Qiymətləndirmək")], ["create", t("Yaratmaq")]];
const KIND = () => [["component", t("Cari qiymətləndirmə")], ["attendance", t("Davamiyyət")], ["exam", t("İmtahan")]];
const AI = () => [["allowed", t("İcazə verilir")], ["limited", t("Məhdud: izah və məşq üçün")], ["forbidden", t("Qadağandır")]];
const LIT = () => [["main", t("Əsas")], ["extra", t("Əlavə")]];
const WORK = () => [["lecture", t("Mühazirə")], ["seminar", t("Məşğələ")], ["lab", t("Laboratoriya")], ["independent", t("Sərbəst iş")]];
const STATUS = () => ({ draft: [t("Qaralama"), "b-gray"], submitted: [t("Təqdim olunub"), "b-blue"], approved: [t("Kafedra təsdiqləyib"), "b-amber"],
  published: [t("Dərc olunub"), "b-green"], returned: [t("Geri qaytarılıb"), "b-red"], withdrawn: [t("Geri götürülüb"), "b-gray"] });
const SECTION = () => ({ aim: t("Fənnin məqsədi"), description: t("Fənnin təsviri"), outcomes: t("Təlim nəticələri"), plan: t("Həftəlik plan"),
  assessment: t("Qiymətləndirmə"), rules: t("Qaydalar"), prerequisites: t("Prerekvizitlər"), literature: t("Ədəbiyyat"), workload: t("İş yükü, saat") });
const CHANGE = () => ({ added: [t("əlavə olunub"), "b-green"], removed: [t("çıxarılıb"), "b-red"], changed: [t("dəyişib"), "b-amber"] });
const STEP = () => ({ submit: t("Təsdiqə göndər"), approve: t("Sillabusu təsdiqlə"), publish: t("Dərc et"), return: t("Geri qaytar") });
// a version's history as the read screen lists it (syllabus_steps)
const DONE_STEP = () => ({ submit: t("Təsdiqə göndərildi"), approve: t("Kafedra təsdiqlədi"), publish: t("Dərc olundu"), return: t("Geri qaytarıldı"),
  withdraw: t("Geri götürüldü: yeni versiya göndərildi") });
const NOTE_ROLE = () => ({ dept_head: t("Kafedra müdiri"), office: t("Dekanlıq"), academic_office: t("Tədris hissəsi") });
const RULE = () => ({ attendance_limit: t("Buraxılmış dərslərin həddi, %"), ai_policy: t("Süni intellektdən istifadə"), late_policy: t("Gecikmiş işlər"),
  ai_note: t("AI siyasətinin izahı") });
const QUEUE_ROLES = ["dept_head", "academic_office", "admin"], OVERVIEW_ROLES = ["office", "academic_office", "dept_head", "leader"];
const MINE_ROLES = ["dept_head", "office", "academic_office"];             // who reads the head teacher's «Cədvəlim» (S9)
const badge = (status) => { const [l, c] = STATUS()[status] || [status, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };
const label = (list, k) => (list().find(([x]) => x === k) || [k, k])[1];
// a prerequisite is a registry course ({code, name}); an older version's free text is shown as written
// a separator is glued to the text before it (no-break space): a wrapped line never starts with «·» (Q-5)
const SEP = "\u00a0· ";
const preText = (x) => (typeof x === "string" ? x : [x.code, x.name].filter(Boolean).join(SEP));

// What changed between two versions, section by section (Task 25), each with its value before and after (S16): a value is
// text, never markup or Markdown (SA-15); a rule or a workload kind is named by its own label.
function valueOf(section, x) {
  if (x == null || x === "") return "—";
  if (section === "outcomes") return `${x.text} (${label(BLOOM, x.bloom)})`;
  if (section === "plan") return [x.topic, (x.outcomes || []).join(", "), x.activity].filter(Boolean).join(SEP);
  if (section === "assessment") return [x.name, label(KIND, x.kind), x.weight, (x.outcomes || []).join(", ")].filter((y) => y !== "" && y != null).join(SEP);
  if (section === "literature") return `${x.title} (${label(LIT, x.kind)})`;
  if (section === "prerequisites") return (Array.isArray(x) ? x : []).map(preText).join(", ") || "—";
  return String(x);
}
function changeRows(x) {
  if (x.section === "rules" || x.section === "workload") {
    const a = x.before || {}, b = x.after || {}, name = x.section === "rules" ? RULE() : Object.fromEntries(WORK());
    const shown = (k, v) => (v == null || v === "" ? "—" : k === "ai_policy" ? label(AI, v) : String(v));
    return [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => a[k] !== b[k]).map((k) => [name[k] || k, shown(k, a[k]), shown(k, b[k])]);
  }
  return [["", x.change === "added" ? "—" : valueOf(x.section, x.before), x.change === "removed" ? "—" : valueOf(x.section, x.after)]];
}
const keyLabel = (x) => (x.key === x.section ? "" : x.section === "plan" ? t("Həftə {n}", { n: x.key }) : x.key);
function diffList(changes) {
  if (!changes.length) return html`<p class="small muted" style="margin:0">${t("Fərq yoxdur")}</p>`;
  return html`<div class="list">${changes.map((x) => html`<div class="list-item"><div class="grow stack sm">
    <div><b class="small">${SECTION()[x.section] || x.section}</b>${keyLabel(x) ? html` <span class="tiny muted">${keyLabel(x)}</span>` : ""}
      <span class="badge ${CHANGE()[x.change][1]}">${CHANGE()[x.change][0]}</span></div>
    ${changeRows(x).map(([what, a, b]) => html`<div class="syl-diff">${what ? html`<div class="tiny muted">${what}</div>` : ""}
      <div><b class="tiny">${t("Əvvəl")}:</b> <span class="syl-pre">${a}</span></div>
      <div><b class="tiny">${t("Sonra")}:</b> <span class="syl-pre">${b}</span></div></div>`)}</div></div>`)}</div>`;
}

// The checklist (S3, S12): the server's findings ({id, level, where, text}), blocks first. A block stops the submission and the
// publication (C2), a warning never does. In the editor each line is a button to its field.
const byLevel = (items) => [...items].sort((a, b) => (a.level === "block" ? 0 : 1) - (b.level === "block" ? 0 : 1));
function checkList(items, jumps = false) {
  if (!items.length) return html`<p class="small muted" style="margin:0">${ic("check", 14)} ${t("Yoxlama problem tapmadı")}</p>`;
  return html`<ul class="syl-checks">${byLevel(items).map((x) => html`<li data-check="${x.id}"><span class="badge ${x.level === "block" ? "b-red" : "b-amber"}">${x.level === "block" ? t("Blok") : t("Xəbərdarlıq")}</span>
      ${jumps && x.where ? html`<button type="button" class="syl-jump" data-jump="${x.where}">${x.text}</button>` : html`<span>${x.text}</span>`}</li>`)}</ul>
    <div class="tiny muted">${items.some((x) => x.level === "block") ? t("Bloklar düzəlməyincə sillabus təsdiqə göndərilmir və dərc olunmur.") : t("Xəbərdarlıqlar saxlamağa və təsdiqə mane olmur.")}</div>`;
}
const checkCount = (items) => {
  const b = items.filter((x) => x.level === "block").length, w = items.length - b;
  return html`${b ? html`<span class="badge b-red" data-blocks="${b}">${t("{n} blok", { n: b })}</span>` : ""}${w ? html`<span class="badge b-amber">${t("{n} xəbərdarlıq", { n: w })}</span>` : ""}`;
};

// The editor's own checks while it is edited (as domain.checks, for what the page judges alone): an outcome no week teaches
// or no component assesses and a week whose topic is the assistant's placeholder (blocks, C2), a Bloom tag of another level,
// no main book and the open notes. The server's other findings stay as the last save gave them; a save replaces the list.
const LOCAL = new Set(["untaught", "unassessed", "placeholder", "bloom_tag", "no_main_book", "open_notes"]);
function localChecks(d, tags, holders, openNotes) {
  const out = [], add = (id, level, where, text) => out.push({ id, level, where, text });
  const taught = new Set(d.plan.flatMap((p) => p.outcomes)), assessed = new Set(d.assessment.flatMap((a) => a.outcomes || []));
  d.outcomes.forEach((o, i) => {
    if (!taught.has(o.id)) add("untaught", "block", `outcomes.${i}`, t("{id}: həftəlik planın heç bir həftəsində tədris olunmur", { id: o.id }));
    if (!assessed.has(o.id)) add("unassessed", "block", `outcomes.${i}`, t("{id}: heç bir qiymətləndirmə komponentində yoxlanmır", { id: o.id }));
  });
  d.outcomes.forEach((o, i) => {
    const other = (tags[o.id] || []).filter((x) => x.key === "bloom" && x.code !== o.bloom).map((x) => label(BLOOM, x.code));
    if (other.length) add("bloom_tag", "warn", `outcomes.${i}.bloom`, t("{id}: Bloom səviyyəsi «{level}», Bloom bəndi isə «{tag}»", { id: o.id, level: label(BLOOM, o.bloom), tag: other.join(", ") }));
  });
  d.plan.forEach((p, i) => { if (holders.has(p.topic)) add("placeholder", "block", `plan.${i}.topic`, t("Həftə {n}: mövzu yazılmayıb", { n: p.week })); });
  if (!d.literature.some((x) => x.kind === "main")) add("no_main_book", "warn", "literature", t("Əsas dərslik göstərilməyib"));
  if (openNotes) add("open_notes", "warn", "notes", t("Açıq şərhlər: {n}", { n: openNotes }));
  return out;
}

// A server path (``outcomes.2.text``, ``rules.attendance_limit``) is matched by shape, then found by its data-where attribute
// (CSS.escape); a path the page has no field for falls back to its row, then its section (SA-15).
const WHERE = /^[a-z_]{2,20}(\.\d{1,3})?(\.[a-z_]{2,20})?$/;
const FIELD = "input, select, textarea, button";
function fieldAt(root, where) {
  if (typeof where !== "string" || !WHERE.test(where)) return null;
  const parts = where.split(".");
  for (let n = parts.length; n > 0; n--) {
    const box = root.querySelector(`[data-where="${CSS.escape(parts.slice(0, n).join("."))}"]`);
    if (box) return box.matches(FIELD) ? box : box.querySelector("[data-focus]") || box.querySelector(FIELD) || box;
  }
  return null;
}
function jump(root, where) {
  const n = fieldAt(root, where);
  if (!n) return null;
  if (!n.matches(FIELD)) n.setAttribute("tabindex", "-1");
  n.scrollIntoView({ block: "center", behavior: REDUCED ? "auto" : "smooth" });
  n.focus({ preventScroll: true });
  return n;
}
// a refused save (400): the field is marked, gets the focus and says why next to it
function clearInvalid(root) {
  root.querySelectorAll("[aria-invalid]").forEach((x) => { x.removeAttribute("aria-invalid"); x.removeAttribute("aria-describedby"); });
  root.querySelectorAll(".syl-err").forEach((x) => x.remove());
}
function markInvalid(root, where, message) {
  clearInvalid(root);
  const n = jump(root, where);
  if (!n) return false;
  const e = document.createElement("div");
  e.className = "syl-err";
  e.id = "syl-err";
  e.textContent = message;
  n.setAttribute("aria-invalid", "true");
  n.setAttribute("aria-describedby", "syl-err");
  n.insertAdjacentElement("afterend", e);
  return true;
}

// A version as the reviewers read it: everything the approver approves, with the outcomes' tags frozen at submission.
function readOnly(d, tags = {}) {
  const rules = d.rules || {};
  return html`<div class="stack">
    ${d.aim ? html`<div><b class="small">${t("Fənnin məqsədi")}</b><p class="small syl-pre" style="margin:4px 0 0">${d.aim}</p></div>` : ""}
    ${d.description ? html`<div><b class="small">${t("Fənnin təsviri")}</b><p class="small syl-pre" style="margin:4px 0 0">${d.description}</p></div>` : ""}
    <div><b class="small">${t("Təlim nəticələri")}</b><div class="table-wrap" tabindex="0" role="region" aria-label="${t("Təlim nəticələri")}"><table class="table"><tbody>${d.outcomes.map((o) => html`<tr><td><b>${o.id}</b></td>
      <td>${o.text}${tagChips(tags[o.id] || [])}</td><td class="nowrap">${label(BLOOM, o.bloom)}</td></tr>`)}</tbody></table></div></div>
    <div><b class="small">${t("Həftəlik plan")}</b><div class="table-wrap" tabindex="0" role="region" aria-label="${t("Həftəlik plan")}"><table class="table"><thead><tr><th>${t("Həftə")}</th><th>${t("Mövzu")}</th><th>${t("Təlim nəticələri")}</th><th>${t("Fəaliyyət")}</th></tr></thead>
      <tbody>${d.plan.map((p) => html`<tr><td>${p.week}</td><td>${p.topic}</td><td class="nowrap">${p.outcomes.join(", ")}</td><td>${p.activity}</td></tr>`)}</tbody></table></div></div>
    <div><b class="small">${t("Qiymətləndirmə")}</b><div class="table-wrap" tabindex="0" role="region" aria-label="${t("Qiymətləndirmə")}"><table class="table"><thead><tr><th>${t("Komponent")}</th><th>${t("Növ")}</th><th>${t("Çəki")}</th><th>${t("Təlim nəticələri")}</th></tr></thead>
      <tbody>${d.assessment.map((a) => html`<tr><td>${a.name}</td><td>${label(KIND, a.kind)}</td><td>${a.weight}</td><td>${(a.outcomes || []).join(", ") || "—"}</td></tr>`)}</tbody></table></div></div>
    <div class="small">${t("Buraxılmış dərslərin həddi, %")}: <b>${rules.attendance_limit}</b>${SEP}${t("Süni intellektdən istifadə")}: <b>${label(AI, rules.ai_policy)}</b></div>
    <div class="small"><b>${t("AI siyasətinin izahı")}</b>: <span class="syl-pre">${rules.ai_note || "—"}</span></div>
    <div class="small"><b>${t("Gecikmiş işlər")}</b>: <span class="syl-pre">${rules.late_policy || "—"}</span></div>
    <div class="small"><b>${t("Prerekvizitlər")}</b>: ${(d.prerequisites || []).map(preText).join(", ") || "—"}</div>
    <div><b class="small">${t("Ədəbiyyat")}</b>${(d.literature || []).length ? html`<ul class="small" style="margin:4px 0 0">${d.literature.map((x) => html`<li>${x.title} <span class="badge b-gray">${label(LIT, x.kind)}</span></li>`)}</ul>` : html` <span class="small">—</span>`}</div>
    <div class="small">${t("İş yükü, saat")}: ${WORK().map(([k, l]) => html`${l} <b>${d.workload[k]}</b> `)}</div></div>`;
}

// The reviewers' notes on the sections (S4, C1): open ones first, each with its version, author and role; the course's head
// teacher closes one with «Həll olundu». A note is the reviewer's text, as written.
function notesCard(n, form = "") {
  // the heading is where a jump lands (data-focus): the first field of the card is a resolve button (LA-1)
  return html`<div class="card" id="syl-notes" data-where="notes"><div class="card-h wrap"><h3 data-focus>${ic("message", 17)} ${t("Rəy şərhləri")}</h3>
      <span class="badge ${n.open ? "b-blue" : "b-gray"}" data-open-notes="${n.open}">${t("Açıq şərhlər: {n}", { n: n.open })}</span></div>
    <div class="card-b stack sm">${form}
      ${n.items.length ? html`<div class="list">${n.items.map((x) => html`<div class="list-item syl-li" data-note="${x.id}"><div class="grow">
          <div class="small"><b>${SECTION()[x.section] || x.section}</b>${x.item ? html`${SEP}${x.item}` : ""}<span class="tiny muted">${SEP}${t("Versiya {n}", { n: x.version })}</span>
            ${x.resolved_at ? html` <span class="badge b-green">${t("Həll olunub")}</span>` : ""}</div>
          <div class="small syl-pre">${x.text}</div>
          <div class="tiny muted">${x.author || "—"} (${NOTE_ROLE()[x.author_role] || x.author_role})${SEP}${fmtDateTime(x.created_at)}${x.resolved_at ? html`${SEP}${t("həll edən: {who}, {d}", { who: x.resolver || "—", d: fmtDateTime(x.resolved_at) })}` : ""}</div></div>
          ${n.can_resolve && !x.resolved_at ? html`<button class="btn btn-sm" data-resolve="${x.id}">${ic("check", 13)} ${t("Həll olundu")}</button>` : ""}</div>`)}</div>`
        : html`<p class="small muted" style="margin:0">${t("Şərh yoxdur")}</p>`}</div></div>`;
}
// the section and the item: a top-aligned row, so the item's hint under its field moves neither input (Q-4); the item keeps
// 10rem, wide enough for its label on one line in every language, or takes its own line under a long section name
const noteForm = () => html`<form id="note-form" class="stack sm"><div class="row wrap top">
    <div class="field"><label class="label" for="nt-sec">${t("Bölmə")}</label><select class="select" id="nt-sec">${Object.entries(SECTION()).map(([k, l]) => html`<option value="${k}">${l}</option>`)}</select></div>
    <div class="field syl-item"><label class="label" for="nt-item">${t("Bənd (istəyə görə)")}</label><input class="input" id="nt-item" maxlength="100" aria-describedby="nt-item-hint">
      <div class="tiny muted" id="nt-item-hint">${t("Məsələn: N2, həftə 3")}</div></div></div>
  <div class="field"><label class="label" for="nt-text">${t("Şərh")}</label><textarea class="textarea" id="nt-text" maxlength="1000" required style="min-height:70px"></textarea></div>
  <div class="tiny muted">${t("Şərh barədə müəllimə bildiriş göndərilir; mətni yalnız fənnin rəhbər müəllimi dəyişir.")}</div>
  <button class="btn btn-primary btn-sm" type="submit" style="align-self:flex-start;max-width:100%;white-space:normal">${ic("message", 14)} ${t("Şərh yaz")}</button></form>`;
// the latest returned version a resubmission has not answered yet: its note is the editor's banner (S12)
const unanswered = (versions) => {
  for (const v of versions) {
    if (["submitted", "approved", "published"].includes(v.status)) return null;
    if (v.status === "returned") return v;
  }
  return null;
};

// Framework items of one outcome (Task 24): the server searches, a page at a time, within a framework, a kind and, for NICE,
// one work role's statements. One outcome may carry items of several frameworks; the key is the course and the outcome.
let FWS = null;
// A version imported from a file NIST did not publish under that version is marked as such (SEC-FW-3).
const fwName = (f) => `${f.title} · ${f.version}${f.verified ? "" : ` · ${t("yoxlanmamış nüsxə")}`}`;
const tagText = (x) => `${x.key ? `${x.key.toUpperCase()} ${x.version} · ` : ""}${x.code}`;
const tagChips = (list) => (list.length ? html`<div class="chips">${list.map((x) => html`<span class="badge b-navy" title="${x.title ? `${x.title}: ${x.text}` : x.text}">${tagText(x)}</span>`)}</div>` : "");

async function pickTags(cid, oid, current, done) {
  try { FWS = FWS || await api.get("/api/frameworks"); } catch (err) { toast(err.message, "err"); return; }
  const chosen = new Map(current.map((x) => [x.id, x]));
  let fw = FWS.find((f) => !f.builtin) || FWS[0], kind = "", role = "", q = "", page = 1, items = [], timer = null;
  modal({ title: t("{id} nəticəsinin çərçivə bəndləri", { id: oid }), size: "lg", body: html`<div class="stack sm">
      <div class="row wrap"><select class="select" id="fw-f" style="width:auto" aria-label="${t("Çərçivə")}">${FWS.map((f) => html`<option value="${f.id}" ${f.id === fw.id ? "selected" : ""}>${fwName(f)}</option>`)}</select>
        <select class="select" id="fw-k" style="width:auto" aria-label="${t("Növ")}"></select>
        <select class="select" id="fw-r" style="width:auto;max-width:260px" aria-label="${t("İş rolu")}"></select>
        <input class="input grow" id="fw-q" type="search" maxlength="100" placeholder="${t("Kod və ya mətn üzrə axtarış")}" aria-label="${t("Axtar")}"></div>
      <div class="tiny muted" id="fw-note"></div>
      <div class="list" id="fw-list" aria-live="polite"></div>
      <div class="row between"><button class="btn btn-sm" id="fw-prev">${t("Əvvəlki")}</button><span class="tiny muted" id="fw-page"></span><button class="btn btn-sm" id="fw-next">${t("Növbəti")}</button></div>
      <div><b class="small">${t("Seçilmiş bəndlər")}</b><div class="chips mt-sm" id="fw-chosen"></div></div></div>`,
    actions: [{ label: t("Bağla") }, { label: t("Yadda saxla"), cls: "btn-primary", onClick: async () => {
      done(await api.put(`/api/syllabi/${cid}/outcomes/${encodeURIComponent(oid)}/items`, { items: [...chosen.keys()] }));
      toast(t("Saxlanıldı"), "ok");
    } }],
    onMount: (w) => {
      const $ = (sel) => w.querySelector(sel);
      const drawChosen = () => mount($("#fw-chosen"), chosen.size ? html`${[...chosen.values()].map((x) => html`<button class="badge b-navy" data-unpick="${x.id}" aria-label="${t("Sil")}: ${tagText(x)}">${tagText(x)} ×</button>`)}`
        : html`<span class="tiny muted">${t("Hələ seçilməyib")}</span>`);
      const load = async () => {
        const p = new URLSearchParams({ page: String(page), size: "10" });
        if (q) p.set("q", q);
        if (kind) p.set("kind", kind);
        if (role) p.set("role", role);
        let r;
        try { r = await api.get(`/api/frameworks/${fw.id}/items?${p}`); } catch (err) { mount($("#fw-list"), html`<span class="small muted">${err.message}</span>`); return; }
        items = r.items;
        mount($("#fw-list"), items.length ? html`${items.map((x) => html`<label class="list-item"><input type="checkbox" data-pick="${x.id}" ${chosen.has(x.id) ? "checked" : ""}>
          <div class="grow"><b class="small">${x.code}</b> <span class="badge b-gray">${x.label}</span><div class="small">${x.title ? html`<b>${x.title}</b> ` : ""}${x.text}</div></div></label>`)}`
          : html`<span class="small muted">${t("Heç nə tapılmadı")}</span>`);
        $("#fw-prev").disabled = page <= 1;
        $("#fw-next").disabled = !r.more;
        $("#fw-page").textContent = t("Səhifə {n}", { n: page });
      };
      const setFw = async () => {
        kind = (fw.kinds.find((k) => k.mappable) || {}).kind || "";
        role = "";
        page = 1;
        q = "";                                           // a word searched in one framework finds nothing in another (D6)
        clearTimeout(timer);
        $("#fw-q").value = "";
        mount($("#fw-k"), html`${fw.kinds.filter((k) => k.mappable).map((k) => html`<option value="${k.kind}" ${k.kind === kind ? "selected" : ""}>${k.label}</option>`)}`);
        let roles = [];
        try { roles = fw.counts.work_role ? (await api.get(`/api/frameworks/${fw.id}/items?kind=work_role&size=100`)).items : []; } catch (err) { toast(err.message, "err"); }
        $("#fw-r").hidden = !roles.length;
        mount($("#fw-r"), html`<option value="">${t("Bütün iş rolları")}</option>${roles.map((r) => html`<option value="${r.code}">${r.code} · ${r.title}</option>`)}`);
        $("#fw-note").textContent = fw.note || "";
        await load();
      };
      on(w, "change", "#fw-f", (e, n) => { fw = FWS.find((f) => f.id === +n.value) || fw; setFw(); });
      on(w, "change", "#fw-k", (e, n) => { kind = n.value; page = 1; load(); });
      on(w, "change", "#fw-r", (e, n) => { role = n.value; page = 1; load(); });
      on(w, "input", "#fw-q", (e, n) => { clearTimeout(timer); timer = setTimeout(() => { q = n.value.trim(); page = 1; load(); }, 300); });
      on(w, "click", "#fw-prev", () => { page = Math.max(1, page - 1); load(); });
      on(w, "click", "#fw-next", () => { page += 1; load(); });
      on(w, "change", "[data-pick]", (e, n) => {
        const x = items.find((y) => y.id === +n.dataset.pick);
        if (n.checked && x) chosen.set(x.id, { ...x, key: fw.key, version: fw.version });
        else chosen.delete(+n.dataset.pick);
        drawChosen();
      });
      on(w, "click", "[data-unpick]", (e, b) => { chosen.delete(+b.dataset.unpick); drawChosen(); load(); });
      drawChosen();
      setFw();
    } });
}

const opts = (list, cur) => list.map(([k, l]) => html`<option value="${k}" ${k === cur ? "selected" : ""}>${l}</option>`);
const clone = (x) => JSON.parse(JSON.stringify(x));
// A code that still has framework items is never reused (BR-F2): a new outcome must not inherit another one's items.
const nextId = (outs, tags = {}) => `N${Math.max(0, ...[...outs.map((o) => o.id), ...Object.keys(tags)].map((id) => +id.slice(1) || 0)) + 1}`;

// «Cədvəlim» (the owner, 2026-12-04): the teacher's hours as the dean's office approved them and the course's lessons of
// the term by teaching week (7-day blocks from the first teaching day, the plan's weeks, S9), each with its weekday. A
// reviewer reads the head teacher's (``own`` false).
const LEVEL_SHORT = () => ({ unavailable: t("Məşğul"), undesired: t("Arzuolunmaz"), preferred: t("Üstünlük") });
const lessonText = (x) => `${WEEKDAYS[new Date(`${x.day}T00:00`).getDay()]} ${fmtDate(x.day)} ${x.start} (${x.kind ? t(x.kind) : "—"})`;
const weekLessons = (mine, week, label = t("Dərslər")) => {
  const w = mine && (mine.weeks || []).find((x) => x.week === +week);
  return w ? html`<div class="tiny muted syl-week-dates" data-n="${w.lessons.length}">${ic("calendar", 12)} ${label}: ${w.lessons.map(lessonText).join(", ")}</div>` : "";
};
// a week with lessons but no row in the plan is listed only while the plan is shorter than the term's weeks (weeks_expected)
function myTimetable(mine, plan, own = true) {
  const a = mine.availability, cells = new Map((a.cells || []).map((c) => [`${c.weekday}:${c.period}`, c]));
  const count = mine.weeks.reduce((n, w) => n + w.lessons.length, 0);
  const planned = new Set(plan.map((w) => +w.week));
  // a week missing from a plan shorter than the term (S12); no plan yet (no syllabus) has nothing to compare
  const extra = plan.length && plan.length < (mine.term.weeks_expected || 0) ? mine.weeks.filter((w) => !planned.has(w.week)) : [];
  return html`<div class="card" id="syl-mine"><div class="card-h wrap"><h3>${ic("clock", 17)} ${own ? t("Cədvəlim") : t("Müəllimin cədvəli")}</h3>
      ${a.approved_at ? html`<span class="badge b-green">${t("Dekanlıq təsdiqləyib: {d}", { d: fmtDateTime(a.approved_at) })}</span>`
        : a.waiting ? html`<span class="badge b-blue">${t("Dekanlığın təsdiqini gözləyir")}</span>`
          : html`<span class="badge b-amber">${own ? t("Vaxtlarınız hələ təsdiqlənməyib") : t("Müəllimin vaxtları hələ təsdiqlənməyib")}</span>`}</div>
    <div class="card-b stack sm">
      ${a.approved_at ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Təsdiqlənmiş məşğulluq vaxtları")}"><table class="table tt-avail"><thead><tr><th>${t("Cüt")}</th>${a.days.map((d) => html`<th>${DAYS()[d]}</th>`)}</tr></thead><tbody>
        ${Array.from({ length: a.periods }, (_, i) => i + 1).map((p) => html`<tr><th scope="row" class="nowrap">${PAIR(p)}<div class="tiny muted">${(a.times[p - 1] || []).join("–")}</div></th>
          ${a.days.map((d) => { const c = cells.get(`${d}:${p}`); return html`<td><span class="tt-cell lv-${c ? c.level : "free"}">${c ? LEVEL_SHORT()[c.level] : "—"}</span></td>`; })}</tr>`)}</tbody></table></div>`
        : own ? html`<p class="small muted" style="margin:0">${t("Əvvəlcə məşğulluq vaxtlarınızı qeyd edin: dekanlıq təsdiqlədikdən sonra cədvəl qurulur və sillabusun həftəlik planı dərs tarixlərinə bağlanır.")}
          <a class="in-text" href="#/teacher/availability?term=${mine.term.id}">${t("Məşğulluq vaxtlarım")}</a></p>`
          : html`<p class="small muted" style="margin:0">${t("Müəllimin məşğulluq vaxtları dekanlıq təsdiqlədikdən sonra burada görünür. Təsdiqsiz vaxtlar sillabusun təsdiqinə mane olmur.")}</p>`}
      <p class="small" style="margin:0">${count && !plan.length ? t("Semestrdə bu fənnin {n} dərsi var.", { n: count })
        : count ? t("Semestrdə bu fənnin {n} dərsi var: həftəlik planda hər həftənin dərs tarixləri göstərilir.", { n: count })
        : mine.published ? t("Semestrin cədvəli dərc olunub, amma bu fənnin dərsi yoxdur.") : t("Cədvəl dərc olunduqdan sonra fənnin dərsləri burada və həftəlik planda görünəcək.")}</p>
      ${extra.length ? html`<div class="notice warn">${ic("info", 16)}<div><div class="small">${own ? t("Bu həftələrin dərsləri var, amma həftəlik planda sətri yoxdur: həftə əlavə edin.")
        : t("Bu həftələrin dərsləri var, amma həftəlik planda sətri yoxdur.")}</div>
        ${extra.map((w) => weekLessons(mine, w.week, t("Həftə {n}", { n: w.week })))}</div></div>` : ""}</div></div>`;
}

route("/teacher/syllabus", async (el, p, q) => {
  // the editor is the teachers'; a reviewer reads a course on its read screen (S16)
  if (S.user.role !== "teacher") return go(+q.course ? `/syllabi/course/${+q.course}` : QUEUE_ROLES.includes(S.user.role) ? "/syllabi" : "/syllabi/overview");
  mount(el, loading());
  let cs;
  try { cs = await api.get("/api/courses"); } catch (err) { return mount(el, failed(err.message)); }
  const crumbs = [[t("Əsas"), "/teacher"], [t("Sillabus")]];
  if (!cs.length) return mount(el, html`${pageHead(t("Sillabus"), "", "", crumbs)}
    ${empty("layers", t("Fənn tapılmadı"), t("Sillabus hazırlamaq üçün sizə təyin olunmuş fənn lazımdır."), { label: t("Fənlərim"), go: "/teacher/courses", icon: "book" })}`);
  const co = cs.find((x) => x.id === +q.course) || cs[0];
  let st, s = null, dirty = false, tags = {}, mine = null, notes = { items: [], open: 0, can_resolve: false };
  try {
    [st, tags, mine, notes] = await Promise.all([api.get(`/api/syllabi/${co.id}`), api.get(`/api/syllabi/${co.id}/frameworks`).then((r) => r.outcomes),
      api.get(`/api/timetable/courses/${co.id}/mine`).catch(() => null), api.get(`/api/syllabi/${co.id}/notes`)]);
    s = st.latest ? clone(st.latest.data) : null;
  } catch (err) { return mount(el, failed(err.message)); }
  const holders = new Set(st.placeholders || []);
  let server = st.checks ? st.checks.items : [];       // the saved version's findings: what the page cannot judge alone
  const items = () => (s ? [...localChecks(s, tags, holders, notes.open), ...server.filter((x) => !LOCAL.has(x.id))] : []);
  const sum = () => (s ? s.assessment.reduce((a, x) => a + (+x.weight || 0), 0) : 0);
  const openIn = (section) => notes.items.filter((x) => !x.resolved_at && x.section === section).length;
  const nb = (section) => (openIn(section) ? html`<button type="button" class="badge b-blue syl-nb" data-to-notes aria-label="${t("Açıq şərhlər: {n}", { n: openIn(section) })}">${ic("message", 12)} ${openIn(section)}</button>` : "");

  // the checklist follows the editor as it changes, without redrawing it
  const drawChecks = () => {
    const box = el.querySelector("#syl-checks"), head = el.querySelector("#syl-checks-n");
    if (box && head && s) { const xs = items(); mount(box, checkList(xs, true)); mount(head, checkCount(xs)); }
  };
  let checkTimer = null;
  const laterChecks = () => { clearTimeout(checkTimer); checkTimer = setTimeout(drawChecks, 250); };
  // an outcome's, a topic's or an activity's field grows with its text: two rows cut it off on a phone (F4)
  const fit = (n) => { n.style.height = "auto"; n.style.height = `${n.scrollHeight + n.offsetHeight - n.clientHeight}px`; };
  const draw = () => {
    const total = Math.round(sum() * 100) / 100, imported = st.imported || {};
    const canSubmit = !dirty && st.actions.includes("submit"), blocked = canSubmit && !!(st.checks && st.checks.blocked);
    const back = unanswered(st.versions);
    mount(el, html`${pageHead(t("Sillabus"), t("Strukturlaşdırılmış sillabus: hər saxlama yeni versiyadır, dərc olunmuş versiya dəyişmir."),
        html`<select class="select" id="cs" style="width:auto" aria-label="${t("Fənn")}">${cs.map((x) => html`<option value="${x.id}" ${x.id === co.id ? "selected" : ""}>${x.name}</option>`)}</select>
        ${st.can_edit ? html`<button class="btn" id="copy-from">${ic("copy", 15)} ${t("Başqa sillabusdan köçür")}</button>
          <button class="btn btn-ai" id="gen">${ic("sparkles", 15)} ${s ? t("Layihəni yenidən hazırla") : t("Layihə hazırla")}</button>` : ""}`, crumbs)}
      ${!s ? html`<div class="card">${empty("layers", t("Sillabus hələ yoxdur"), !st.can_edit ? t("Fənnin müəllimi sillabusu hələ saxlamayıb.")
          // Forma №3 is named only for a course whose hours were imported from it (the acceptance re-check of 2026-12-20)
          : co.materials ? (Object.keys(imported).length ? t("«Layihə hazırla» materiallarınızdan və Forma №3-dən ilkin variant qurur.") : t("«Layihə hazırla» materiallarınızdan ilkin variant qurur."))
            : Object.keys(imported).length ? t("Fənnə hələ mühazirə materialı yüklənməyib: köməkçi nəticə uydurmur. Layihə planın həftələrini, qiymətləndirməni və Forma №3-ün saatlarını qurur, ilk nəticəni (N1) siz yazırsınız.")
              : t("Fənnə hələ mühazirə materialı yüklənməyib: köməkçi nəticə uydurmur. Layihə planın həftələrini və qiymətləndirməni qurur, ilk nəticəni (N1) siz yazırsınız."),
          st.can_edit ? { label: t("Layihə hazırla"), id: "gen-empty", icon: "sparkles" } : undefined)}
          ${st.can_edit && !co.materials ? html`<div class="card-b" style="text-align:center;padding-top:0"><a class="btn btn-sm" href="#/teacher/course/${co.id}?tab=materials">${ic("upload", 15)} ${t("Material yüklə")}</a></div>` : ""}</div>` : html`
      ${back ? html`<div class="notice warn mb" id="syl-returned">${ic("alert", 16)}<div>
        <b>${t("Versiya {n} geri qaytarılıb", { n: back.version })}</b>${back.decided_at ? html` <span class="tiny muted">· ${fmtDate(back.decided_at)}</span>` : ""}
        ${back.note ? html`<div class="syl-pre">${back.note}</div>` : ""}
        <div class="tiny muted">${t("Düzəldib yeni versiya kimi saxlayın və yenidən təsdiqə göndərin.")}</div></div></div>` : ""}
      <div class="row between mb wrap" data-tour="actions"><span class="small muted">${st.latest ? html`${t("Versiya {n} · {d}", { n: st.latest.version, d: fmtDate(st.latest.created_at) })} ${badge(st.latest.status)}` : t("Hələ saxlanılmayıb")}
          ${dirty ? html` · <span class="badge b-amber">${t("Yadda saxlanılmamış dəyişikliklər")}</span>` : ""}</span>
        <div class="row wrap">${canSubmit ? html`<button class="btn btn-ai" id="submit"${blocked ? raw(' disabled aria-describedby="submit-why"') : ""}>${ic("send", 15)} ${STEP().submit}</button>` : ""}
          <button class="btn" id="print">${ic("printer", 15)} ${t("Çap et")}</button>
          ${st.can_edit ? html`<button class="btn btn-primary" id="save">${ic("check", 15)} ${t("Yeni versiya kimi saxla")}</button>` : ""}</div></div>
      ${blocked ? html`<p class="small syl-why" id="submit-why">${t("Təsdiqə göndərmək üçün yoxlama siyahısındakı blokları düzəldin.")}</p>` : ""}
      <div class="card mb" id="syl-checks-card"><div class="card-h wrap"><h3>${ic("check", 17)} ${t("Yoxlama siyahısı")}</h3><span class="row" id="syl-checks-n"></span></div>
        <div class="card-b stack sm" id="syl-checks"></div></div>
      <div class="grid g-12"><div class="stack">
        <div class="card" data-where="aim"><div class="card-h"><h3>${ic("target", 17)} ${t("Fənnin məqsədi")}</h3>${nb("aim")}</div><div class="card-b">
          <textarea class="textarea" data-f="aim" maxlength="1000" style="min-height:60px" aria-label="${t("Fənnin məqsədi")}" placeholder="${t("Fənnin tələbəyə nə qazandırdığını bir-iki cümlə ilə yazın")}">${s.aim || ""}</textarea></div></div>
        <div class="card" data-where="description"><div class="card-h"><h3>${ic("book", 17)} ${t("Fənnin təsviri")}</h3>${nb("description")}</div><div class="card-b"><textarea class="textarea" data-f="description" maxlength="4000" aria-label="${t("Fənnin təsviri")}">${s.description}</textarea></div></div>
        <div class="card" data-tour="outcomes" data-where="outcomes"><div class="card-h"><h3>${ic("target", 17)} ${t("Təlim nəticələri")}</h3><span class="row">${nb("outcomes")}<button class="btn btn-sm" id="add-o">${ic("plus", 13)} ${t("Əlavə et")}</button></span></div>
          <div class="card-b syl-rows">${s.outcomes.map((o, i) => html`<div class="syl-row" data-where="outcomes.${i}">
            <div class="syl-row-h"><b>${o.id}</b><select class="select" data-o-bloom="${i}" data-where="outcomes.${i}.bloom" aria-label="${t("Bloom səviyyəsi")}: ${o.id}">${opts(BLOOM(), o.bloom)}</select>
              <span class="grow"></span><button class="btn btn-ghost btn-icon" data-o-del="${i}" aria-label="${t("Sil")}: ${o.id}">${ic("x", 14)}</button></div>
            <textarea class="textarea syl-text" rows="2" data-o-text="${i}" data-where="outcomes.${i}.text" data-focus aria-label="${t("Nəticə")}: ${o.id}">${o.text}</textarea>
            <div class="row wrap">${tagChips(tags[o.id] || [])}${st.latest && st.latest.data.outcomes.some((x) => x.id === o.id)
              ? html`<button class="btn btn-ghost btn-sm" data-o-tags="${o.id}">${ic("plus", 13)} ${t("Bəndlər")}</button>`
              : html`<span class="tiny muted">${t("Çərçivə bəndləri saxlanıldıqdan sonra seçilir")}</span>`}</div></div>`)}
            <div class="tiny muted">${t("Ölçülə bilən fellərdən istifadə edin: «izah edir», «hesablayır», «layihələndirir».")}</div></div></div>
        ${mine && mine.term ? myTimetable(mine, s.plan) : ""}
        <div class="card" data-where="plan"><div class="card-h"><h3>${ic("calendar", 17)} ${t("Həftəlik plan")}</h3><span class="row">${nb("plan")}<button class="btn btn-sm" id="add-w">${ic("plus", 13)} ${t("Həftə əlavə et")}</button></span></div>
          <div class="card-b syl-rows">${s.plan.map((w, i) => html`<div class="syl-row" data-where="plan.${i}">
            <div class="syl-row-h"><label class="small" for="pw-${i}">${t("Həftə")}</label><input class="input" id="pw-${i}" type="number" min="1" max="30" style="width:70px" data-p-week="${i}" data-where="plan.${i}.week" value="${w.week}">
              <span class="row wrap grow" role="group" aria-label="${t("Təlim nəticələri")}" data-where="plan.${i}.outcomes">${s.outcomes.map((o) => html`<label class="small nowrap"><input type="checkbox" data-p-out="${i}" value="${o.id}" ${w.outcomes.includes(o.id) ? "checked" : ""}> ${o.id}</label>`)}</span>
              <button class="btn btn-ghost btn-icon" data-p-del="${i}" aria-label="${t("Sil")}: ${t("Həftə")} ${w.week}">${ic("x", 14)}</button></div>
            ${weekLessons(mine, w.week)}
            <textarea class="textarea syl-text" rows="2" data-p-topic="${i}" data-where="plan.${i}.topic" data-focus aria-label="${t("Mövzu")}: ${t("Həftə")} ${w.week}" placeholder="${t("Mövzu")}">${w.topic}</textarea>
            <textarea class="textarea syl-text" rows="2" data-p-act="${i}" data-where="plan.${i}.activity" aria-label="${t("Fəaliyyət")}: ${t("Həftə")} ${w.week}" placeholder="${t("Fəaliyyət")}">${w.activity}</textarea></div>`)}</div></div>
        <div class="card" data-where="assessment"><div class="card-h"><h3>${ic("chart", 17)} ${t("Qiymətləndirmə")}</h3><span class="row">${nb("assessment")}<span class="badge ${total === 100 ? "b-green" : "b-red"}" id="asum">${t("Cəmi: {n}", { n: total })}</span></span></div>
          <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Qiymətləndirmə")}"><table class="table"><thead><tr><th>${t("Komponent")}</th><th>${t("Növ")}</th><th>${t("Çəki")}</th><th>${t("Təlim nəticələri")}</th><th></th></tr></thead><tbody>
          ${s.assessment.map((a, i) => html`<tr data-where="assessment.${i}"><td><input class="input" data-a-name="${i}" data-where="assessment.${i}.name" data-focus value="${a.name}" aria-label="${t("Komponent")}"></td>
            <td><select class="select" data-a-kind="${i}" data-where="assessment.${i}.kind" aria-label="${t("Növ")}">${opts(KIND(), a.kind)}</select></td>
            <td><input class="input" type="number" min="0.5" max="100" step="0.5" style="width:76px" data-a-weight="${i}" data-where="assessment.${i}.weight" value="${a.weight}" aria-label="${t("Çəki")}"></td>
            <td><span class="row wrap" role="group" aria-label="${t("Qiymətləndirdiyi nəticələr")}" data-where="assessment.${i}.outcomes">${s.outcomes.map((o) => html`<label class="small nowrap"><input type="checkbox" data-a-out="${i}" value="${o.id}" ${(a.outcomes || []).includes(o.id) ? "checked" : ""}> ${o.id}</label>`)}</span></td>
            <td><button class="btn btn-ghost btn-icon" data-a-del="${i}" aria-label="${t("Sil")}">${ic("x", 14)}</button></td></tr>`)}</tbody></table></div>
          <div class="card-b stack sm"><button class="btn btn-sm" id="add-a" style="align-self:flex-start">${ic("plus", 13)} ${t("Komponent əlavə et")}</button>
            <div class="tiny muted">${t("Çəkilərin cəmi 100 olmalıdır; imtahanın çəkisini universitet təyin edir.")}</div></div></div>
        <div class="card" data-where="rules"><div class="card-h"><h3>${ic("shield", 17)} ${t("Qaydalar")}</h3>${nb("rules")}</div><div class="card-b stack sm">
          <div class="field"><label class="label" for="r-lim">${t("Buraxılmış dərslərin həddi, %")}</label><input class="input" id="r-lim" type="number" min="1" max="${st.limit_percent}" step="0.5" data-r="attendance_limit" data-where="rules.attendance_limit" value="${s.rules.attendance_limit}">
            <div class="tiny muted">${t("Universitetin həddi {n}%: sillabus onu yalnız aşağı sala bilər.", { n: st.limit_percent })}</div></div>
          <div class="field"><label class="label" for="r-late">${t("Gecikmiş işlər")}</label><textarea class="textarea" id="r-late" data-r="late_policy" data-where="rules.late_policy" style="min-height:60px">${s.rules.late_policy}</textarea></div>
          <div class="field"><label class="label" for="r-ai">${t("Süni intellektdən istifadə")}</label><select class="select" id="r-ai" data-r="ai_policy" data-where="rules.ai_policy">${opts(AI(), s.rules.ai_policy)}</select>
            <textarea class="textarea mt-sm" data-r="ai_note" data-where="rules.ai_note" style="min-height:50px" aria-label="${t("AI siyasətinin izahı")}">${s.rules.ai_note}</textarea></div></div></div>
      </div><div class="stack">
        ${notesCard(notes)}
        <div class="card" data-where="workload"><div class="card-h"><h3>${ic("clock", 17)} ${t("İş yükü, saat")}</h3>${nb("workload")}</div><div class="card-b stack sm">
          ${WORK().map(([k, l]) => html`<div class="row between wrap"><label class="small" style="flex:1 1 0" for="w-${k}">${l}</label><span class="row" style="margin-left:auto">
            ${imported[k] != null ? html`<span class="tiny ${+imported[k] !== +s.workload[k] ? "badge b-amber" : "muted"}">${t("Forma №3: {n}", { n: imported[k] })}</span>` : ""}
            <input class="input" id="w-${k}" type="number" min="0" step="0.5" style="width:90px" data-w="${k}" data-where="workload.${k}" value="${s.workload[k]}"></span></div>`)}
          ${Object.keys(imported).length ? html`<div class="tiny muted">${t("Forma №3-dən fərqlənən saatlar təsdiq zamanı kafedra müdirinə fərq kimi göstərilir.")}</div>` : html`<div class="tiny muted">${t("Bu fənn üçün Forma №3 idxal olunmayıb.")}</div>`}</div></div>
        <div class="card" data-where="prerequisites"><div class="card-h"><h3>${ic("list", 17)} ${t("Prerekvizitlər")}</h3>${nb("prerequisites")}</div><div class="card-b stack sm" data-pre-box>
          ${s.prerequisites.length ? html`<div class="chips">${s.prerequisites.map((x, i) => html`<span class="badge ${typeof x === "string" ? "b-gray" : "b-navy"}" style="white-space:normal" data-pre-item data-where="prerequisites.${i}">${preText(x)}
            <button class="btn btn-ghost btn-icon btn-sm" style="flex:none" data-pre-del="${i}" aria-label="${t("Sil")}: ${preText(x)}">${ic("x", 12)}</button></span>`)}</div>`
            : html`<span class="small muted">${t("Prerekvizit yoxdur")}</span>`}
          ${s.prerequisites.some((x) => typeof x === "string") ? html`<div class="tiny muted">${t("Boz rəngli prerekvizitlər əvvəlki versiyada mətnlə yazılıb: onları reyestrdən seçilmiş fənlə əvəz edin.")}</div>` : ""}
          <input class="input" id="pre-q" type="search" maxlength="100" placeholder="${t("Fənnin kodunun və ya adının əvvəlini yazın")}" aria-label="${t("Prerekvizit fənni axtar")}">
          <div class="list" id="pre-list" aria-live="polite"></div></div></div>
        <div class="card" data-where="literature"><div class="card-h wrap"><h3>${ic("file", 17)} ${t("Ədəbiyyat")}</h3><span class="row">${nb("literature")}<button class="btn btn-sm" id="add-l">${ic("plus", 13)} ${t("Əlavə et")}</button></span></div><div class="card-b stack sm">
          ${s.literature.map((x, i) => html`<div class="row wrap" data-where="literature.${i}"><input class="input" style="flex:1 1 8rem;min-width:0" data-l-title="${i}" data-where="literature.${i}.title" data-focus value="${x.title}" aria-label="${t("Mənbə")}">
            <span class="row wrap" style="margin-left:auto"><select class="select" data-l-kind="${i}" data-where="literature.${i}.kind" style="width:auto" aria-label="${t("Növ")}">${opts(LIT(), x.kind)}</select>
            <button class="btn btn-ghost btn-icon" style="margin-left:auto" data-l-del="${i}" aria-label="${t("Sil")}">${ic("x", 14)}</button></span></div>`)}</div></div>
        <div class="card"><div class="card-h"><h3>${ic("layers", 17)} ${t("Versiyalar")}</h3></div><div class="card-b list">
          ${st.versions.length ? st.versions.map((v) => html`<div class="list-item syl-li"><div class="grow"><b class="small">${t("Versiya {n}", { n: v.version })}</b>
            <div class="tiny muted">${fmtDate(v.created_at)}${v.author ? SEP + v.author : ""}</div></div>
            <span class="badge ${(STATUS()[v.status] || ["", "b-gray"])[1]}">${(STATUS()[v.status] || [v.status])[0]}</span>
            ${st.versions.find((x) => x.version === v.version - 1) ? html`<button class="btn btn-ghost btn-sm" data-diff="${v.id}" data-prev="${st.versions.find((x) => x.version === v.version - 1).id}">${t("Fərq")}</button>` : ""}
            ${st.can_edit ? html`<button class="btn btn-sm" data-from="${v.id}">${t("Bundan davam et")}</button>` : ""}
            ${v.source ? html`<div class="tiny muted" style="flex-basis:100%" data-source>${t("Köçürülüb: {course}, {term}, versiya {n}", { course: `${v.source.code} · ${v.source.name}`, term: v.source.term || "—", n: v.source.version })}</div>` : ""}</div>`)
            : html`<span class="small muted">${t("Hələ versiya yoxdur")}</span>`}
          ${st.versions_total > st.versions.length ? html`<div class="tiny muted">${t("Son {n} versiya göstərilir, cəmi {total}", { n: st.versions.length, total: st.versions_total })}</div>` : ""}</div></div>
      </div></div>`}`);
    drawChecks();
    el.querySelectorAll(".syl-text").forEach(fit);
  };
  draw();
  if (q.notes && s) jump(el, "notes");              // a reviewer's note: the notification opens the notes

  el.addEventListener("input", (e) => {
    if (!s) return;
    const d = e.target.dataset, v = e.target.value;
    if (e.target.getAttribute("aria-invalid")) clearInvalid(el);
    if (e.target.classList.contains("syl-text")) fit(e.target);
    if (d.f) s[d.f] = v;
    else if (d.oText !== undefined) s.outcomes[+d.oText].text = v;
    else if (d.pWeek !== undefined) s.plan[+d.pWeek].week = +v;
    else if (d.pTopic !== undefined) { s.plan[+d.pTopic].topic = v; laterChecks(); }
    else if (d.pAct !== undefined) s.plan[+d.pAct].activity = v;
    else if (d.aName !== undefined) s.assessment[+d.aName].name = v;
    else if (d.aWeight !== undefined) {
      s.assessment[+d.aWeight].weight = +v;
      const b = el.querySelector("#asum"), sm = Math.round(sum() * 100) / 100;
      if (b) { b.textContent = t("Cəmi: {n}", { n: sm }); b.className = `badge ${sm === 100 ? "b-green" : "b-red"}`; }
    } else if (d.r !== undefined && d.r !== "ai_policy") s.rules[d.r] = d.r === "attendance_limit" ? +v : v;
    else if (d.lTitle !== undefined) s.literature[+d.lTitle].title = v;
    else if (d.w) s.workload[d.w] = +v;
    else return;
    dirty = true;
  });
  el.addEventListener("change", (e) => {
    if (!s) return;
    const d = e.target.dataset, v = e.target.value;
    if (e.target.getAttribute("aria-invalid")) clearInvalid(el);
    if (d.oBloom !== undefined) s.outcomes[+d.oBloom].bloom = v;
    else if (d.aKind !== undefined) s.assessment[+d.aKind].kind = v;
    else if (d.lKind !== undefined) s.literature[+d.lKind].kind = v;
    else if (d.r === "ai_policy") s.rules.ai_policy = v;
    else if (d.pOut !== undefined) {
      const w = s.plan[+d.pOut];
      w.outcomes = e.target.checked ? [...new Set([...w.outcomes, v])] : w.outcomes.filter((x) => x !== v);
    } else if (d.aOut !== undefined) {
      const a = s.assessment[+d.aOut], cur = a.outcomes || [];
      a.outcomes = e.target.checked ? [...new Set([...cur, v])] : cur.filter((x) => x !== v);
    } else return;
    dirty = true;
    drawChecks();
  });
  const edit = (fn) => { fn(); dirty = true; draw(); };
  on(el, "click", "[data-jump]", (e, b) => { if (!jump(el, b.dataset.jump)) toast(t("Bu bəndin sahəsi redaktorda yoxdur"), "err"); });
  on(el, "click", "[data-to-notes]", () => jump(el, "notes"));
  on(el, "click", "[data-resolve]", async (e, b) => {
    b.disabled = true;
    try { notes = await api.post(`/api/syllabi/${co.id}/notes/${b.dataset.resolve}/resolve`); toast(t("Şərh həll olundu"), "ok"); draw(); jump(el, "notes"); }
    catch (err) { toast(err.message, "err"); b.disabled = false; }
  });
  on(el, "click", "#add-o", () => edit(() => s.outcomes.push({ id: nextId(s.outcomes, tags), text: "", bloom: "apply" })));
  on(el, "click", "[data-o-del]", (e, b) => edit(() => {
    const [gone] = s.outcomes.splice(+b.dataset.oDel, 1);
    s.plan.forEach((w) => { w.outcomes = w.outcomes.filter((x) => x !== gone.id); });
    s.assessment.forEach((a) => { a.outcomes = (a.outcomes || []).filter((x) => x !== gone.id); });
  }));
  on(el, "click", "[data-o-tags]", (e, b) => pickTags(co.id, b.dataset.oTags, tags[b.dataset.oTags] || [], (r) => { tags = r.outcomes; draw(); }));
  on(el, "click", "#add-w", () => edit(() => s.plan.push({ week: Math.max(0, ...s.plan.map((w) => w.week)) + 1, topic: "", outcomes: [], activity: "" })));
  on(el, "click", "[data-p-del]", (e, b) => edit(() => s.plan.splice(+b.dataset.pDel, 1)));
  on(el, "click", "#add-a", () => edit(() => s.assessment.splice(Math.max(0, s.assessment.length - 1), 0, { name: "", kind: "component", weight: 5, outcomes: [] })));
  on(el, "click", "[data-a-del]", (e, b) => edit(() => s.assessment.splice(+b.dataset.aDel, 1)));
  // prerequisites from the course registry, kept by code: the editor's own lookup (the start of a code or a name, code and name only)
  let preTimer = null;
  on(el, "input", "#pre-q", (e, n) => {
    clearTimeout(preTimer);
    preTimer = setTimeout(async () => {
      const box = el.querySelector("#pre-list"), q = n.value.trim();
      if (!box) return;
      if (q.length < 2) { mount(box, ""); return; }
      let r;
      try { r = await api.get(`/api/syllabi/${co.id}/prerequisites?q=${encodeURIComponent(q)}`); } catch (err) { toast(err.message, "err"); return; }
      const have = new Set([co.code, ...s.prerequisites.filter((x) => typeof x !== "string").map((x) => x.code)]);
      const found = [...new Map(r.items.filter((x) => !have.has(x.code)).map((x) => [x.code, x])).values()].slice(0, 10);
      mount(box, found.length ? html`${found.map((x) => html`<div class="list-item syl-li"><div class="grow small"><b>${x.code}</b>${SEP}${x.name}</div>
        <button class="btn btn-sm" data-pre-add="${x.code}" data-pre-name="${x.name}">${ic("plus", 13)} ${t("Əlavə et")}</button></div>`)}`
        : html`<span class="small muted">${t("Reyestrdə belə fənn tapılmadı")}</span>`);
    }, 300);
  });
  on(el, "click", "[data-pre-add]", (e, b) => edit(() => s.prerequisites.push({ code: b.dataset.preAdd, name: b.dataset.preName })));
  on(el, "click", "[data-pre-del]", (e, b) => edit(() => s.prerequisites.splice(+b.dataset.preDel, 1)));
  // a text in the editor that is not the saved version's: the saved version's own findings no longer describe it
  const replaced = () => { server = []; dirty = true; };
  // a new draft from another course's published syllabus: the same course in an earlier term, or one the teacher teaches
  on(el, "click", "#copy-from", async () => {
    let list;
    try { list = await api.get(`/api/syllabi/${co.id}/sources`); } catch (err) { toast(err.message, "err"); return; }
    const w = modal({ title: t("Başqa sillabusdan köçür"), size: "lg", body: list.length ? html`<div class="stack sm">
        <p class="small muted" style="margin:0">${t("Nəticələr, plan, qiymətləndirmə, qaydalar, prerekvizitlər, ədəbiyyat və çərçivə bəndləri köçürülür. Saatlar bu fənnin Forma №3 məlumatından götürülür. Köçürmə yeni qaralama versiyası kimi saxlanılır.")}</p>
        <div class="list">${list.map((x) => html`<div class="list-item"><div class="grow"><b class="small">${x.code} · ${x.name}</b>
          <div class="tiny muted">${x.term || "—"} · ${t("Versiya {n}", { n: x.version })}</div></div>
          <button class="btn btn-sm btn-primary" data-copy-from="${x.course_id}">${t("Köçür")}</button></div>`)}</div></div>`
      : empty("layers", t("Köçürmək üçün sillabus yoxdur"), t("Bu fənnin əvvəlki semestrlərində və tədris etdiyiniz fənlərdə dərc olunmuş sillabus yoxdur.")) });
    on(w.el, "click", "[data-copy-from]", async (e, b) => {
      if (dirty && !(await confirmBox(t("Yadda saxlanılmamış dəyişikliklər"), t("Redaktordakı saxlanılmamış dəyişikliklər itəcək. Saxlanılmış versiyalar qalır."), t("Davam et"), true))) return;
      b.disabled = true;
      try {
        st = await api.post(`/api/syllabi/${co.id}/copy`, { from: +b.dataset.copyFrom });
        tags = (await api.get(`/api/syllabi/${co.id}/frameworks`)).outcomes;
        s = clone(st.latest.data); dirty = false; server = st.checks ? st.checks.items : []; w.close(); draw();
        toast(t("Sillabus köçürüldü: versiya {n}", { n: st.latest.version }), "ok");
      } catch (err) { toast(err.message, "err"); b.disabled = false; }
    });
  });
  on(el, "click", "#add-l", () => edit(() => s.literature.push({ title: "", kind: "main" })));
  on(el, "click", "[data-l-del]", (e, b) => edit(() => s.literature.splice(+b.dataset.lDel, 1)));
  on(el, "change", "#cs", async (e, n) => {
    if (dirty && !(await confirmBox(t("Yadda saxlanılmamış dəyişikliklər"), t("Dəyişikliklər saxlanılmayıb. Başqa fənnə keçsəniz, itəcək."), t("Davam et")))) { n.value = String(co.id); return; }
    go(`/teacher/syllabus?course=${n.value}`);
  });
  on(el, "click", "#gen, #gen-empty", async (e, b) => {
    if (s && !(await confirmBox(t("Layihəni yenidən hazırla"), t("Redaktordakı mətn materiallardan və Forma №3-dən qurulan yeni layihə ilə əvəz olunacaq. Saxlanmış versiyalar qalır."), t("Davam et"), true))) return;
    b.disabled = true;
    try {
      s = (await api.post(`/api/syllabi/${co.id}/draft`)).data;
      // no material to build an outcome from: the assistant invents none, the teacher writes the first one (S12)
      const bare = !s.outcomes.length;
      if (bare) s.outcomes.push({ id: "N1", text: "", bloom: "apply" });
      replaced(); draw();
      if (bare) jump(el, "outcomes.0.text");
      toast(bare ? t("Materiallarda nəticə qurmaq üçün mövzu tapılmadı: N1 nəticəsini özünüz yazın.") : t("Layihə hazırdır: nəticələri və planı yoxlayıb saxlayın"), "ok");
    } catch (err) { toast(err.message, "err"); b.disabled = false; }
  });
  // continuing from an older version: the framework items of the outcomes it does not have are dropped on save (S12)
  on(el, "click", "[data-from]", async (e, b) => {
    let v;
    try { v = await api.get(`/api/syllabi/${co.id}/versions/${b.dataset.from}`); } catch (err) { toast(err.message, "err"); return; }
    const keep = new Set(v.data.outcomes.map((o) => o.id));
    const lost = Object.entries(tags).filter(([id, xs]) => xs.length && !keep.has(id));
    if (lost.length && !(await confirmBox(t("Çərçivə bəndləri itəcək"), t("Bu nəticələr seçilmiş versiyada yoxdur: saxladıqda onların çərçivə bəndləri silinəcək ({list}).",
      { list: lost.map(([id, xs]) => t("{id}: {n} bənd", { id, n: xs.length })).join(", ") }), t("Davam et"), true))) return;
    s = clone(v.data); replaced(); draw();
  });
  on(el, "click", "[data-diff]", async (e, b) => {
    try { modal({ title: t("Əvvəlki versiyadan fərq"), size: "lg", body: diffList(await api.get(`/api/syllabi/${co.id}/diff?a=${b.dataset.prev}&b=${b.dataset.diff}`)) }); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#submit", async () => {
    if (!(await confirmBox(STEP().submit, t("Versiya {n} kafedra müdirinə göndəriləcək. Göndərilən versiya dəyişmir.", { n: st.latest.version }), STEP().submit))) return;
    try { st = await api.post(`/api/syllabi/${co.id}/versions/${st.latest.id}/submit`); server = st.checks ? st.checks.items : []; toast(t("Təsdiqə göndərildi"), "ok"); draw(); }
    catch (err) {
      if (err.status === 409 && err.data && Array.isArray(err.data.items)) {   // the gate found a block (C2): what to fix
        server = err.data.items;
        st.checks = { ...(st.checks || {}), items: err.data.items, blocked: true };
        draw();
        jump(el, err.data.items.find((x) => x.level === "block")?.where || "outcomes");
      }
      toast(err.message, "err");
    }
  });
  const save = async () => {
    clearInvalid(el);
    try {
      st = await api.put(`/api/syllabi/${co.id}`, { data: s, base: st.latest ? st.latest.version : 0 });
      s = clone(st.latest.data);
      server = st.checks ? st.checks.items : [];
      dirty = false;
      toast(t("Versiya {n} saxlanıldı", { n: st.latest.version }), "ok");
      return true;
    } catch (err) {
      if (err.status === 400 && err.data && err.data.where) markInvalid(el, err.data.where, err.message);
      toast(err.message, "err");
      return false;
    }
  };
  on(el, "click", "#save", async () => { if (await save()) draw(); });
  on(el, "click", "#print", async () => {
    if (dirty && st.can_edit && !(await save())) return;
    draw();
    openSyllabus(co.id, t("Sillabus: {name}", { name: co.name }));
  });
});

registerTour("teacher.syllabus", { route: "/teacher/syllabus", roles: ["teacher"], title: t("Sillabus"), group: t("Müəllim"), icon: "layers", steps: [
  { sel: '[data-tour="outcomes"]', title: t("Təlim nəticələri"), text: t("Hər nəticənin kodu və Bloom səviyyəsi var; həftəlik plan nəticələrə istinad edir.") },
  { sel: '[data-tour="actions"]', title: t("Versiyalar"), text: t("Hər saxlama yeni versiyadır. Çap görünüşü portalın daxilində açılır.") },
] });

// The coverage report of a programme (Task 24): per NICE work role, how many of its task, knowledge and skill statements
// an outcome of the programme's courses covers; a role's page lists the covering outcomes and the uncovered statements.
const STATEMENT_KINDS = ["task", "knowledge", "skill"];
route("/frameworks/coverage", async (el, p, qs) => {
  mount(el, loading());
  let progs, fws, rep = null;
  try { [progs, fws] = await Promise.all([api.get("/api/frameworks/programmes"), api.get("/api/frameworks")]); } catch (err) { return mount(el, failed(err.message)); }
  const crumbs = [[t("Əsas"), HOME[S.user.role] || "/"], [t("Çərçivə əhatəsi")]];
  const nice = fws.filter((f) => f.counts.work_role);
  const sid = +qs.programme || (progs[0] || {}).id, fid = +qs.framework || (nice[0] || {}).id;
  const head = (actions = "") => pageHead(t("Çərçivə əhatəsi"), t("İxtisasın fənlərindəki təlim nəticələri NICE iş rollarının bəyanatlarını nə qədər örtür."), actions, crumbs);
  if (!progs.length || !nice.length) {
    return mount(el, html`${head()}<div class="card">${empty("target", progs.length ? t("NICE çərçivəsi idxal olunmayıb") : t("Sizə aid ixtisas yoxdur"),
      progs.length ? t("Administrator faylı manage.py import-framework əmri ilə idxal edir.") : "")}</div>`);
  }
  try { rep = await api.get(`/api/frameworks/coverage?programme=${sid}&framework=${fid}${qs.role ? `&role=${encodeURIComponent(qs.role)}` : ""}`); }
  catch (err) { return mount(el, failed(err.message)); }
  const pct = (a, b) => (b ? Math.round((a * 100) / b) : 0);
  const to = (patch) => go(`/frameworks/coverage?${new URLSearchParams({ programme: sid, framework: fid, ...patch })}`);
  const role = rep.role;
  const bad = role ? role.statements.filter((x) => !x.covered_by.length) : [];
  mount(el, html`${head(html`<select class="select" id="cv-p" style="width:auto" aria-label="${t("İxtisas")}">${progs.map((x) => html`<option value="${x.id}" ${x.id === sid ? "selected" : ""}>${x.code} · ${x.name}</option>`)}</select>
      <select class="select" id="cv-f" style="width:auto" aria-label="${t("Çərçivə")}">${nice.map((f) => html`<option value="${f.id}" ${f.id === fid ? "selected" : ""}>${fwName(f)}</option>`)}</select>
      <a class="btn" href="/api/frameworks/coverage?programme=${sid}&framework=${fid}&format=csv&lang=${LANG}" download>${ic("download", 15)} CSV</a>`)}
    <p class="small muted">${t("Fənlər: {c}, nəticələri sizə görünən: {r}. Təlim nəticələri: {o}. Dərc olunmuş sillabus, yoxdursa son versiya oxunur.", { c: rep.courses, r: rep.readable_courses, o: rep.outcomes })}</p>
    ${role ? html`<div class="card mb"><div class="card-h"><h3>${role.code} · ${role.title}</h3><button class="btn btn-sm" id="cv-close">${t("Bağla")}</button></div>
      <div class="card-b stack sm"><p class="small muted" style="margin:0">${role.text}</p>
        <b class="small">${t("Örtülən bəyanatlar")}</b>
        ${role.statements.filter((x) => x.covered_by.length).map((x) => html`<div class="list-item"><div class="grow"><b class="small">${x.code}</b> <span class="badge b-gray">${rep.labels[x.kind]}</span>
          <div class="small">${x.text}</div></div><div class="chips">${x.covered_by.map((b) => html`<span class="badge b-green" title="${b.name}: ${b.text}">${b.course} ${b.outcome}</span>`)}</div></div>`)}
        <b class="small">${t("Örtülməyən bəyanatlar: {n}", { n: bad.length })}</b>
        ${bad.map((x) => html`<div class="list-item"><div class="grow"><b class="small">${x.code}</b> <span class="badge b-gray">${rep.labels[x.kind]}</span><div class="small">${x.text}</div></div></div>`)}</div></div>` : ""}
    <div class="card"><div class="table-wrap"><table class="table"><thead><tr><th>${t("İş rolu")}</th><th>${t("Kateqoriya")}</th>
      ${STATEMENT_KINDS.map((k) => html`<th>${rep.labels[k]}</th>`)}<th>${t("Örtülür")}</th><th></th></tr></thead><tbody>
      ${rep.roles.map((r) => html`<tr><td><b class="small">${r.code}</b> · ${r.title}</td><td class="small muted">${r.category || ""}</td>
        ${STATEMENT_KINDS.map((k) => html`<td class="nowrap">${r.kinds[k].covered}/${r.kinds[k].total}</td>`)}
        <td><span class="badge ${r.covered ? "b-blue" : "b-gray"}">${pct(r.covered, r.total)}%</span></td>
        <td><button class="btn btn-sm" data-role="${r.code}">${t("Bax")}</button></td></tr>`)}</tbody></table></div></div>`);
  on(el, "change", "#cv-p", (e, n) => to({ programme: n.value }));
  on(el, "change", "#cv-f", (e, n) => to({ framework: n.value }));
  on(el, "click", "[data-role]", (e, b) => to({ role: b.dataset.role }));
  on(el, "click", "#cv-close", () => to({}));
});

// The approval queue (Task 25): a department head approves or returns submitted versions of the courses the grant
// covers, the academic office publishes or returns approved ones. Publication configures the course.
// A page at a time (AR-11): the server reads one page's data, whatever the length of the queue.
const pager = (r) => (r.pages > 1 ? html`<div class="row between wrap mt" data-pager><span class="small muted">${t("Səhifə {p} / {n} · cəmi {total}", { p: r.page, n: r.pages, total: r.total })}</span>
  <span class="row"><button class="btn btn-sm" data-page="${r.page - 1}" ${r.page <= 1 ? "disabled" : ""}>${t("Əvvəlki")}</button>
  <button class="btn btn-sm" data-page="${r.page + 1}" ${r.page >= r.pages ? "disabled" : ""}>${t("Növbəti")}</button></span></div>` : "");
const waited = (n) => (n == null ? "—" : t("{n} gün", { n }));

// The decision window (S16): the version as approved, its checklist, the open notes, what changed from the published and from
// the returned version (each value before and after), the department meeting's protocol for an approval, the permission for
// a publication over scores on the first screen. A step asks once more before it is taken; a block (409) lists what to fix.
async function decide(x, done) {
  let v, diff = [], back = [], notes = { items: [] };
  try {
    [v, diff, back, notes] = await Promise.all([api.get(`/api/syllabi/${x.course_id}/versions/${x.id}`),
      x.published_id ? api.get(`/api/syllabi/${x.course_id}/diff?a=${x.published_id}&b=${x.id}`) : [],
      x.returned_id ? api.get(`/api/syllabi/${x.course_id}/diff?a=${x.returned_id}&b=${x.id}`) : [],
      api.get(`/api/syllabi/${x.course_id}/notes`)]);
  } catch (err) { toast(err.message, "err"); return; }
  const open = notes.items.filter((n) => !n.resolved_at);
  // a publication over a published version tells the enrolled students only with a comment (C6): the window says so (SYL-W7)
  const tells = x.actions.includes("publish") && !!x.published_id;
  const DONE = { approve: t("Sillabus təsdiqləndi"), return: t("Sillabus geri qaytarıldı"), publish: t("Sillabus dərc olundu") };
  const ASK = { approve: () => t("Versiya {n} kafedranın adından təsdiqlənsin? Sonra dərc üçün tədris hissəsinə göndərilir.", { n: x.version }),
    publish: () => t("Versiya {n} dərc edilsin? Fənnin qiymətləndirmə sxemi və davamiyyət həddi bu versiyadan götürülür, tələbələr onu görür.", { n: x.version }) };
  const act = async (action, w) => {
    const $w = (sel) => w.querySelector(sel);
    if (ASK[action] && !(await confirmBox(STEP()[action], ASK[action](), STEP()[action]))) return false;
    const body = { note: $w("#sv-note").value };
    if (action === "approve") Object.assign(body, { protocol_no: $w("#sv-pno").value.trim(), protocol_date: $w("#sv-pdate").value });
    if (action === "publish") body.override = $w("#sv-ok").checked;
    try {
      await api.post(`/api/syllabi/${x.course_id}/versions/${x.id}/${action}`, body);
      toast(DONE[action], "ok"); done(); return true;
    } catch (err) {
      // what the refusal is about gets the focus inside the window (LA-2): the gate's list, the permission (SYL-W1), the
      // protocol of an approval, else the comment. After the confirmation's own focus restore (170 ms), which finds its
      // button disabled while the request runs and would leave the focus on the page behind the dialog.
      let to = $w("#sv-note");
      if (err.status === 409 && err.data && Array.isArray(err.data.items)) {
        const gate = $w("#sv-gate");
        gate.hidden = false;                      // shown first: the alert is announced as it is filled
        mount(gate, html`<div class="notice warn">${ic("alert", 16)}<div class="grow stack sm"><b>${err.message}</b>${checkList(err.data.items)}</div></div>`);
        to = gate;
      } else if (err.status === 409 && action === "publish" && !$w("#sv-ok").checked) {
        $w("#sv-override").hidden = false;
        to = $w("#sv-ok");
      } else if (err.status === 400 && action === "approve") to = $w("#sv-pno");
      setTimeout(() => { if (w.isConnected) { to.scrollIntoView({ block: "nearest" }); to.focus(); } }, REDUCED ? 0 : 200);
      toast(err.message, "err"); return false;
    }
  };
  modal({ title: `${x.code} · ${t("Versiya {n}", { n: x.version })}`, size: "lg", body: html`<div class="stack">
      <div id="sv-gate" role="alert" tabindex="-1" hidden></div>
      <div id="sv-override" class="notice warn" ${x.override && x.actions.includes("publish") ? "" : "hidden"}><label class="row small"><input type="checkbox" id="sv-ok"> ${t("Bu fənn üzrə artıq bal qoyulub: dərcə icazə verirəm (səbəb şərhdə göstərilir və audit jurnalında qeydə alınır)")}</label></div>
      ${x.forma3.length ? html`<div class="notice warn">${ic("alert", 16)}<div><b>${t("Forma №3-dən fərq")}</b>: ${x.forma3.map((f) => html`${label(WORK, f.kind)} ${f.imported} → ${f.syllabus}; `)}</div></div>` : ""}
      ${x.returned_id ? html`<div><b class="small">${t("Geri qaytarılmış versiyadan fərq (versiya {n})", { n: x.returned_version })}</b>
        ${x.returned_note ? html`<div class="tiny muted">${t("Geri qaytarma şərhi")}: ${x.returned_note}</div>` : ""}${diffList(back)}</div>` : ""}
      ${x.published_id ? html`<div><b class="small">${t("Dərc olunmuş versiyadan fərq")}</b>${diffList(diff)}</div>`
        : html`<p class="small muted" style="margin:0">${t("İlk dərc: bu fənnin dərc olunmuş sillabusu yoxdur.")}</p>`}
      <div><b class="small">${t("Yoxlama siyahısı")}</b><div class="stack sm mt-sm">${checkList(v.checks.items)}</div></div>
      ${open.length ? html`<div><b class="small">${t("Açıq şərhlər: {n}", { n: open.length })}</b><div class="list">${open.map((n) => html`<div class="list-item"><div class="grow">
          <div class="small"><b>${SECTION()[n.section] || n.section}</b>${n.item ? html`${SEP}${n.item}` : ""}<span class="tiny muted">${SEP}${n.author || "—"}</span></div>
          <div class="small syl-pre">${n.text}</div></div></div>`)}</div></div>` : ""}
      <a class="btn btn-sm" href="/syllabus/${x.course_id}?v=${x.id}&lang=${LANG}" target="_blank" rel="noopener" style="align-self:flex-start">${ic("printer", 15)} ${t("Çap görünüşü")}</a>
      ${readOnly(v.data, v.tags)}
      ${x.actions.includes("approve") ? html`<fieldset class="syl-proto"><legend class="small"><b>${t("Kafedra iclasının protokolu")}</b></legend>
        <div class="row wrap"><div class="field"><label class="label" for="sv-pno">${t("Protokolun nömrəsi")}</label><input class="input" id="sv-pno" maxlength="40" autocomplete="off"></div>
          <div class="field"><label class="label" for="sv-pdate">${t("Protokolun tarixi")}</label><input class="input" id="sv-pdate" type="date" max="${isoDay(new Date())}"></div></div>
        <div class="tiny muted">${t("İstəyə görə yazılır və çap olunmuş sillabusun təsdiq blokunda görünür. Öz sillabusunuzu yalnız protokolla təsdiqləyə bilərsiniz.")}</div></fieldset>` : ""}
      <div class="field"><label class="label" for="sv-note">${t("Şərh")}</label><textarea class="textarea" id="sv-note" style="min-height:60px"${tells ? raw(' aria-describedby="sv-tells"') : ""}></textarea>
        ${tells ? html`<div class="tiny muted" id="sv-tells">${t("Şərh yazılsa, fənnə yazılmış tələbələrə «Fənnin sillabusu yeniləndi» bildirişi göndərilir; şərhin mətni bildirişə daxil edilmir.")}</div>` : ""}</div></div>`,
    actions: [
      ...(x.actions.includes("return") ? [{ label: STEP().return, onClick: (w) => act("return", w) }] : []),
      ...(x.actions.includes("approve") ? [{ label: STEP().approve, cls: "btn-primary", onClick: (w) => act("approve", w) }] : []),
      ...(x.actions.includes("publish") ? [{ label: STEP().publish, cls: "btn-primary", onClick: (w) => act("publish", w) }] : []),
    ],
    // the reviewer reads from the top: the dialog's own focus on its first field would scroll the differences away
    onMount: (w) => setTimeout(() => { w.querySelector(".modal-b").scrollTop = 0; w.querySelector(".modal-h [data-close]").focus({ preventScroll: true }); }, 80) });
}

route("/syllabi", async (el, p, qs) => {
  mount(el, loading());
  let r;
  try { r = await api.get(`/api/syllabi/queue?page=${+qs.page || 1}`); } catch (err) { return mount(el, failed(err.message)); }
  const list = r.items;
  const crumbs = [[t("Əsas"), HOME[S.user.role] || "/"], [t("Sillabus təsdiqi")]];
  mount(el, html`${pageHead(t("Sillabus təsdiqi"), t("Təsdiq gözləyən versiyalar: fərqə baxın, təsdiqləyin və ya şərhlə geri qaytarın."), "", crumbs)}
    <div class="card">${list.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Sillabus təsdiqi")}"><table class="table"><thead><tr><th>${t("Fənn")}</th><th>${t("Versiya")}</th><th>${t("Müəllif")}</th>
      <th>${t("Status")}</th><th>${t("Gözləmə müddəti")}</th><th>${t("Forma №3")}</th><th>${t("Dəyişiklik")}</th><th></th></tr></thead><tbody>
      ${list.map((x) => html`<tr><td><a href="#/syllabi/course/${x.course_id}"><b class="small">${x.code}</b> · ${x.name}</a></td><td>${x.version}</td><td>${x.author || "—"}</td>
        <td>${badge(x.status)}${x.graded ? html`<div class="tiny muted">${t("bal yazılıb")}</div>` : ""}</td><td class="nowrap">${waited(x.waiting_days)}</td>
        <td>${x.forma3.length ? html`<span class="badge b-amber">${t("{n} fərq", { n: x.forma3.length })}</span>` : html`<span class="tiny muted">—</span>`}</td>
        <td>${x.changes == null ? html`<span class="tiny muted">${t("ilk dərc")}</span>` : x.changes}
          ${x.returned_id ? html`<div class="tiny muted">${t("Geri qaytarılmış versiyadan fərq: {c}", { c: x.changes_returned })}</div>` : ""}</td>
        <td><button class="btn btn-sm" data-open="${x.id}">${t("Bax")}</button></td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("check", t("Təsdiq gözləyən sillabus yoxdur"), t("Müəllim versiyanı təqdim etdikdə burada görünür."))}</div>`}</div>
    ${pager(r)}`);
  on(el, "click", "[data-page]", (e, b) => go(`/syllabi?page=${b.dataset.page}`));
  on(el, "click", "[data-open]", (e, b) => decide(list.find((y) => y.id === Number(b.dataset.open)), () => go(`/syllabi?page=${r.page}`)));
});

// The read screen of a course's syllabus (S16, E2): the department head, the dean's office, the academic office within their
// scope and leadership read the text, its tags and checklist, the steps, every version, the head teacher's «Cədvəlim» and the
// section notes; the three scoped roles write a note on a section (C1: a note, never an edit); a role whose step it is opens
// the decision window. A teacher is sent to the editor.
route("/syllabi/course/:id", async (el, p, qs) => {
  const cid = +p.id;
  if (S.user.role === "teacher") return go(`/teacher/syllabus?course=${cid}`);
  mount(el, loading());
  let st, notes, mine = null, v = null;
  try {
    [st, notes, mine] = await Promise.all([api.get(`/api/syllabi/${cid}`), api.get(`/api/syllabi/${cid}/notes`),
      MINE_ROLES.includes(S.user.role) ? api.get(`/api/timetable/courses/${cid}/mine`).catch(() => null) : null]);
    // a reviewer whose step it is opens the version waiting for it, not a newer draft (SYL-W2)
    const vid = +qs.v || (st.pending_actions.length ? st.pending_id : st.latest ? st.latest.id : 0);
    if (vid) v = await api.get(`/api/syllabi/${cid}/versions/${vid}`);
  } catch (err) { return mount(el, failed(err.message)); }
  const co = st.course;
  const crumbs = [[t("Əsas"), HOME[S.user.role] || "/"], ...(OVERVIEW_ROLES.includes(S.user.role) ? [[t("Sillabus icmalı"), "/syllabi/overview"]]
    : QUEUE_ROLES.includes(S.user.role) ? [[t("Sillabus təsdiqi"), "/syllabi"]] : []), [co.code]];
  const decides = v && v.id === st.pending_id && st.pending_actions.length > 0;
  const prev = (x) => st.versions.find((y) => y.version === x.version - 1);
  const draw = () => mount(el, html`${pageHead(`${co.code} · ${co.name}`, t("Sillabusun mətni, yoxlama siyahısı, təsdiq addımları, versiyaları və rəy şərhləri. Mətni yalnız fənnin rəhbər müəllimi dəyişir."),
      html`${st.versions.length ? html`<select class="select" id="rd-v" style="width:auto" aria-label="${t("Versiya")}">${st.versions.map((x) => html`<option value="${x.id}" ${v && x.id === v.id ? "selected" : ""}>${t("Versiya {n}", { n: x.version })} · ${(STATUS()[x.status] || [x.status])[0]}</option>`)}</select>` : ""}
        ${v ? html`<a class="btn" href="/syllabus/${cid}?v=${v.id}&lang=${LANG}" target="_blank" rel="noopener">${ic("printer", 15)} ${t("Çap görünüşü")}</a>` : ""}
        ${decides ? html`<button class="btn btn-primary" id="rd-decide">${ic("check", 15)} ${t("Qərar ver")}</button>` : ""}`, crumbs)}
    ${v ? html`<div class="mb small muted" id="rd-meta"><span class="nowrap">${t("Versiya {n} · {d}", { n: v.version, d: fmtDate(v.created_at) })}</span> ${badge(v.status)}${
        st.published && st.published.id !== v.id ? html`${SEP}${t("Qüvvədə olan versiya: {n}", { n: st.published.version })}` : ""}${
        v.verify_code ? html`${SEP}${t("Doğrulama kodu: {code}", { code: v.verify_code })}` : ""}</div>` : ""}
    <div class="grid g-12"><div class="stack">
      ${v ? html`<div class="card" id="rd-checks"><div class="card-h wrap"><h3>${ic("check", 17)} ${t("Yoxlama siyahısı")}</h3><span class="row">${checkCount(v.checks.items)}</span></div>
          <div class="card-b stack sm">${checkList(v.checks.items)}</div></div>
        <div class="card"><div class="card-h"><h3>${ic("book", 17)} ${t("Sillabusun mətni")}</h3></div><div class="card-b">${readOnly(v.data, v.tags)}</div></div>`
        : html`<div class="card">${empty("layers", t("Sillabus hələ yoxdur"), t("Fənnin müəllimi sillabusu hələ saxlamayıb."))}</div>`}
      ${mine && mine.term ? myTimetable(mine, v ? v.data.plan : [], false) : ""}
    </div><div class="stack">
      ${notesCard(notes, v && notes.can_write && v.status !== "withdrawn" ? noteForm() : "")}
      ${v ? html`<div class="card"><div class="card-h"><h3>${ic("clock", 17)} ${t("Təsdiq addımları")}</h3></div><div class="card-b list">
        ${v.steps.length ? v.steps.map((x) => html`<div class="list-item"><div class="grow"><b class="small">${DONE_STEP()[x.action] || x.action}</b>
            <div class="tiny muted">${x.who || "—"}${SEP}${fmtDateTime(x.at)}</div>
            ${x.action === "approve" && v.protocol_no ? html`<div class="small">${t("Protokol № {no}, {d}", { no: v.protocol_no, d: fmtDate(v.protocol_date) })}</div>` : ""}
            ${x.note && x.action !== "publish" ? html`<div class="small syl-pre">${x.note}</div>` : ""}</div></div>`)
          : html`<span class="small muted">${t("Bu versiya hələ təsdiqə göndərilməyib")}</span>`}</div></div>` : ""}
      <div class="card"><div class="card-h"><h3>${ic("layers", 17)} ${t("Versiyalar")}</h3></div><div class="card-b list">
        ${st.versions.length ? st.versions.map((x) => html`<div class="list-item syl-li"><div class="grow"><a class="small" href="#/syllabi/course/${cid}?v=${x.id}"><b>${t("Versiya {n}", { n: x.version })}</b></a>
            <div class="tiny muted">${fmtDate(x.created_at)}${x.author ? SEP + x.author : ""}</div></div>
          ${badge(x.status)}
          ${prev(x) ? html`<button class="btn btn-ghost btn-sm" data-diff="${x.id}" data-prev="${prev(x).id}">${t("Fərq")}</button>` : ""}</div>`)
          : html`<span class="small muted">${t("Hələ versiya yoxdur")}</span>`}</div></div>
    </div></div>`);
  draw();
  on(el, "change", "#rd-v", (e, n) => go(`/syllabi/course/${cid}?v=${n.value}`));
  on(el, "click", "[data-diff]", async (e, b) => {
    try { modal({ title: t("Əvvəlki versiyadan fərq"), size: "lg", body: diffList(await api.get(`/api/syllabi/${cid}/diff?a=${b.dataset.prev}&b=${b.dataset.diff}`)) }); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#rd-decide", async () => {
    let r;
    try { r = await api.get(`/api/syllabi/queue?course=${cid}`); } catch (err) { toast(err.message, "err"); return; }
    const x = r.items.find((y) => y.id === v.id);
    if (!x) { toast(t("Bu versiya sizin qərarınızı gözləmir"), "err"); return; }
    decide(x, () => go(`/syllabi/course/${cid}`));
  });
  on(el, "submit", "#note-form", async (e, f) => {
    e.preventDefault();
    const b = f.querySelector("button[type=submit]");
    b.disabled = true;
    try {
      notes = await api.post(`/api/syllabi/${cid}/notes`, { version: v.id, section: f.querySelector("#nt-sec").value,
        item: f.querySelector("#nt-item").value.trim(), text: f.querySelector("#nt-text").value.trim() });
      toast(t("Şərh yazıldı: müəllimə bildiriş göndərildi"), "ok");
      draw();
      jump(el, "notes");
    } catch (err) { toast(err.message, "err"); b.disabled = false; }
  });
});

// A term's courses by the state of their syllabus (the audit of 2026-11-23): the academic office, the dean's office and a
// department head within their scope, leadership read only. Counts, filters and a CSV of the filtered courses; a row opens
// the course's read screen, a version waiting for a step says for how many days (C7), a head teacher whose hours the dean's
// office has not approved is shown, never blocked (C14).
const OV_STATE = () => ({ none: [t("Sillabus yoxdur"), "b-red"], content: [t("Məzmun gözlənilir"), "b-amber"], draft: [t("Qaralama"), "b-gray"], submitted: [t("Təqdim olunub"), "b-blue"],
  approved: [t("Kafedra təsdiqləyib"), "b-amber"], published: [t("Dərc olunub"), "b-green"],
  revising: [t("Dərc olunub, yeni versiya hazırlanır"), "b-green"] });
let ovSaid = "";             // a batch's answer, kept on the overview it reloads: a toast is gone before it is read (Q-1)
route("/syllabi/overview", async (el, p, qs) => {
  mount(el, loading());
  const query = (patch = {}) => new URLSearchParams(Object.entries({ term: qs.term || "", state: qs.state || "", department: qs.department || "",
    q: qs.q || "", ...patch }).filter(([, v]) => v !== "" && v != null));
  let r;
  try { r = await api.get(`/api/syllabi/overview?${query({ page: qs.page || "" })}`); } catch (err) { return mount(el, failed(err.message)); }
  const crumbs = [[t("Əsas"), HOME[S.user.role] || "/"], [t("Sillabus icmalı")]];
  const to = (patch) => go(`/syllabi/overview?${query({ term: r.term.id, ...patch })}`);
  const all = Object.values(r.counts).reduce((a, n) => a + n, 0);
  const drafts = ["academic_office", "dept_head"].includes(S.user.role);
  const answer = ovSaid;
  ovSaid = "";
  mount(el, html`${pageHead(t("Sillabus icmalı"), t("Semestrin fənləri sillabusun vəziyyətinə görə: sillabusu olmayan, qaralama, təqdim olunmuş, kafedranın təsdiqlədiyi və dərc olunmuş."),
      html`${drafts && r.drafts_pending ? html`<span class="badge b-blue" id="ov-pending">${t("hazırlanır: {n}", { n: r.drafts_pending })}</span>` : ""}
        ${drafts && r.counts.none ? html`<button class="btn" id="ov-drafts">${ic("wand", 15)} ${t("Layihələri hazırla")}</button>` : ""}
        <a class="btn" href="/api/syllabi/overview?${query({ term: r.term.id, format: "csv", lang: LANG })}" download>${ic("download", 15)} CSV</a>`, crumbs)}
    ${answer ? html`<div class="notice info mb" id="ov-said">${ic("info", 16)}<div class="small">${answer}</div></div>` : ""}
    <div class="row wrap mb">
      <select class="select" id="ov-term" style="width:auto" aria-label="${t("Semestr")}">${r.terms.map((x) => html`<option value="${x.id}" ${x.id === r.term.id ? "selected" : ""}>${x.name}</option>`)}</select>
      <select class="select" id="ov-dep" style="width:auto" aria-label="${t("Kafedra")}"><option value="">${t("Bütün kafedralar")}</option>
        ${r.departments.map((x) => html`<option value="${x.id}" ${x.id === +qs.department ? "selected" : ""}>${x.name}</option>`)}</select>
      <input class="input grow" id="ov-q" style="min-width:min(100%,14rem)" type="search" maxlength="100" value="${qs.q || ""}" placeholder="${t("Fənnin kodu və ya adı")}" aria-label="${t("Axtar")}"></div>
    <div class="row wrap mb" role="group" aria-label="${t("Vəziyyət")}">
      <button class="btn btn-sm ${qs.state ? "" : "btn-primary"}" data-ov-state="" aria-pressed="${!qs.state}">${t("Hamısı")} <span class="badge b-gray">${all}</span></button>
      ${Object.entries(OV_STATE()).map(([k, [l, c]]) => html`<button class="btn btn-sm ${qs.state === k ? "btn-primary" : ""}" data-ov-state="${k}" aria-pressed="${qs.state === k}">${l} <span class="badge ${c}" data-count="${k}">${r.counts[k]}</span></button>`)}</div>
    <div class="card">${r.items.length ? html`<div class="table-wrap" tabindex="0" role="region" aria-label="${t("Sillabus icmalı")}"><table class="table" data-overview><thead><tr><th>${t("Fənn")}</th><th>${t("Kafedra")}</th><th>${t("Müəllim")}</th>
      <th>${t("Vəziyyət")}</th><th>${t("Gözləmə müddəti")}</th><th>${t("Son versiya")}</th><th>${t("Dərc olunmuş versiya")}</th></tr></thead><tbody>
      ${r.items.map((x) => html`<tr data-course="${x.id}"><td><a href="#/syllabi/course/${x.id}"><b class="small">${x.code}</b> · ${x.name}</a></td><td class="small">${x.department || "—"}</td>
        <td class="small">${x.teacher || "—"}${x.teacher && !x.availability_approved ? html`<div><span class="badge b-amber" data-hours>${t("vaxtları təsdiqlənməyib")}</span></div>` : ""}</td>
        <td><span class="badge ${OV_STATE()[x.state][1]}">${OV_STATE()[x.state][0]}</span>${x.status === "returned" ? html` <span class="tiny muted">${t("geri qaytarılıb")}</span>` : ""}</td>
        <td class="nowrap small">${waited(x.waiting_days)}</td><td>${x.latest || "—"}</td><td>${x.published || "—"}</td></tr>`)}</tbody></table></div>`
      : html`<div class="card-b">${empty("layers", t("Fənn tapılmadı"), t("Seçilmiş semestrdə bu filtrə uyğun fənn yoxdur."))}</div>`}</div>
    ${pager(r)}`);
  on(el, "change", "#ov-term", (e, n) => go(`/syllabi/overview?${new URLSearchParams({ term: n.value })}`));
  on(el, "change", "#ov-dep", (e, n) => to({ department: n.value, page: "" }));
  on(el, "change", "#ov-q", (e, n) => to({ q: n.value.trim(), page: "" }));
  on(el, "click", "[data-ov-state]", (e, b) => to({ state: b.dataset.ovState, page: "" }));
  on(el, "click", "[data-page]", (e, b) => to({ page: b.dataset.page }));
  on(el, "click", "#ov-drafts", async (e, b) => {
    b.disabled = true;
    try {
      const x = await api.post("/api/syllabi/drafts", { term: r.term.id });
      // what will happen, never a draft the assistant cannot make (Q-1): a course with nothing to start from gets none
      const parts = [x.drafts ? t("Əvvəlki sillabusdan, materiallardan və ya təsvirdən layihə hazırlanacaq fənlər: {n}.", { n: x.drafts }) : "",
        x.content ? t("Əvvəlki sillabusu, materialı və təsviri olmayan fənlər: {n}. Onlar üçün layihə hazırlanmayacaq: rəhbər müəllimlərindən məzmun istəniləcək.", { n: x.content }) : "",
        x.queued ? t("Hazırlıq başa çatdıqda nəticə sizə bildiriləcək.") : "",
        x.unchanged ? t("Məzmun gözləyən fənlər ({n}) yenidən növbəyə yazılmadı: rəhbər müəllimlərinə bildirilib, yeni məzmun əlavə olunmayıb.", { n: x.unchanged }) : ""].filter(Boolean);
      const msg = parts.join(" ") || t("Sillabussuz fənlərin hamısı artıq növbədədir və ya rəhbər müəllimi yoxdur.");
      toast(msg, "ok");
      if (x.queued) { ovSaid = msg; to({}); return; }
    } catch (err) { toast(err.message, "err"); }
    b.disabled = false;
  });
});
