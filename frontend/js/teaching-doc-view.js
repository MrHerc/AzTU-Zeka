// Teaching documents (Task 53, C-30..C-32): what the three screens draw alike: labels, a block as it is read, its marks and
// source, the comparison, the checklist, the review notes. Only the html template writes a value, and raw takes the output
// of tex alone (mdLite's is markup already): SA-C22. No I/O here, so tests/unit/test_teaching_doc_view.py runs it in Node.
import { html, raw, ic, t, mdLite, fmtDateTime, num } from "./core.js";
import { tex } from "./math.js";

export const SEP = "\u00a0· ";
export const KIND = () => ({ lab_work: t("Laboratoriya işi"), lecture_notes: t("Mühazirə konspekti"), guide: t("Metodik vəsait") });
const STATUS = () => ({ saved: [t("Qaralama"), "b-gray"], submitted: [t("Təsdiq gözləyir"), "b-blue"], approved: [t("Təsdiqlənib"), "b-amber"],
  published: [t("Dərc olunub"), "b-green"], returned: [t("Geri qaytarılıb"), "b-red"], withdrawn: [t("Müəllim geri götürüb"), "b-gray"],
  retracted: [t("Dərcdən çıxarılıb"), "b-red"], replaced: [t("Əvəzlənib"), "b-gray"] });
export const statusBadge = (s) => { const [l, c] = STATUS()[s || "saved"] || [s, "b-gray"]; return html`<span class="badge ${c}">${l}</span>`; };
// a published version a newer one took the place of keeps its status: the live one tells them apart
export const versionBadge = (v, live) => statusBadge(v.status === "published" && live && v.id !== live ? "replaced" : v.status);
export const REASON = () => ({ auto: t("avtomatik"), manual: t("əl ilə saxlanılıb"), generate: t("qaralamadan əvvəl"), restore: t("qayıdışdan əvvəl"),
  submit: t("təsdiq üçün") });
export const BLOCK = () => ({ text: t("Mətn"), table: t("Məlumat cədvəli"), formula: t("Düstur"), figure: t("Şəkil"), questions: t("Nəzarət sualları"),
  rubric: t("Rubrika"), gap: t("Boşluq"), outcomes: t("Təlim nəticələri") });
export const RIGHTS = () => ({ own: t("Özüm hazırlamışam"), course: t("Fənnin materialıdır"), third: t("Üçüncü şəxsindir") });
const ORIGIN = () => ({ material: [t("Materialdan"), "b-blue"], ai: [t("AI"), "b-violet"], template: [t("Şablon"), "b-gray"] });

// D-11: a block the teacher did not write stays marked until it is confirmed or edited (the server decides; this only shows it)
export const marked = (b) => !!ORIGIN()[b.origin] && !b.checked && !b.edited && !["gap", "outcomes"].includes(b.type);
export function marks(b) {
  const o = ORIGIN()[b.origin];
  if (b.type === "gap") return html`<span class="badge b-red">${t("Doldurulmalıdır")}</span>`;
  if (!o) return "";
  const state = b.edited ? t("Redaktə olunub") : b.checked ? t("Müəllim təsdiqləyib") : b.type === "outcomes" ? "" : t("Yoxlanmayıb");
  return html`<span class="badge ${o[1]}">${o[0]}</span>${state ? html` <span class="badge ${marked(b) ? "b-amber" : "b-green"}">${state}</span>` : ""}`;
}
// «{material} › {section} · Slide 3»: a deck's page is a slide; a section's path that begins with the material's own title says it once
export function citeLine(c) {
  if (!c || !c.material) return "";
  const page = c.page ? (/(^|[^\p{L}])(Slayd|Slide|Слайд)\s*\d/iu.test(String(c.section || "")) ? t("Slayd {n}", { n: c.page }) : t("Səh. {n}", { n: c.page })) : "";
  return html`<div class="tiny muted td-cite">${ic("book", 13)} <span>${[...new Set([c.material, ...String(c.section || "").split(" › ")])].filter(Boolean).join(" › ")}${page ? `${SEP}${page}` : ""}</span></div>`;
}
export const formula = (src) => {
  const m = tex(src, true);
  return m ? html`<div class="td-math">${raw(m)}</div>` : html`<code class="td-math">${src}</code>`;
};
export const rubricSum = (b) => (b.criteria || []).reduce((s, c) => s + Math.max(0, ...(c.levels || []).map((l) => Number(l.points) || 0)), 0);

// a block as it is printed: the read screen, the comparison's added and removed blocks
export function readBlock(b) {
  if (b.type === "text") return html`<div class="td-text">${mdLite(b.text)}</div>`;
  if (b.type === "gap") return html`<div class="notice warn">${ic("alert", 15)}<div>${b.text || t("Materialda bu bölmə üçün mətn tapılmadı")}</div></div>`;
  if (b.type === "outcomes") return html`<ul class="td-out">${(b.items || []).map((o) => html`<li><b>${o.id}</b> — ${o.text}</li>`)}</ul>`;
  if (b.type === "formula") return html`${formula(b.tex)}${b.caption ? html`<div class="tiny muted">${b.caption}</div>` : ""}`;
  if (b.type === "figure") return html`<figure class="td-fig">${b.file_id ? html`<img src="/api/teaching-docs/files/${Number(b.file_id)}" alt="${b.alt || ""}" loading="lazy">` : html`<div class="muted small">${t("Şəkil yüklənməyib")}</div>`}
    <figcaption class="small">${b.caption || "—"}${b.rights === "third" ? html`<div class="tiny muted">${[b.credit, b.source, b.licence].filter(Boolean).join(SEP)}</div>` : ""}</figcaption></figure>`;
  if (b.type === "questions") return html`<ol class="td-q">${(b.items || []).map((x) => html`<li>${x.text}${x.answer ? html`<div class="tiny muted">${t("Cavab nümunəsi")}: ${x.answer}</div>` : ""}</li>`)}</ol>`;
  if (b.type === "table") {
    const rows = b.rows || [], head = b.header ? rows[0] || [] : [];
    return html`${b.caption ? html`<div class="small"><b>${b.caption}</b></div>` : ""}<div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${b.caption || t("Məlumat cədvəli")}">
      <table class="table td-table">${b.header ? html`<thead><tr>${head.map((h) => html`<th scope="col">${h}</th>`)}</tr></thead>` : ""}<tbody>${rows.slice(b.header ? 1 : 0).map((r) => html`<tr>${r.map((x) => html`<td>${x}</td>`)}</tr>`)}</tbody></table></div>`;
  }
  if (b.type === "rubric") return html`<div class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${t("Rubrika")}"><table class="table rub-table"><thead><tr><th scope="col">${t("Meyar")}</th><th scope="col">${t("Səviyyələr")}</th></tr></thead>
    <tbody>${(b.criteria || []).map((c) => html`<tr><th scope="row">${c.title}${c.text ? html`<div class="tiny muted">${c.text}</div>` : ""}</th><td><ul class="rub-levels">${(c.levels || []).map((l) =>
      html`<li><b>${l.title}</b>${SEP}${t("{n} bal", { n: num(l.points, 2) })}${l.text ? html`<div class="tiny muted">${l.text}</div>` : ""}</li>`)}</ul></td></tr>`)}</tbody></table></div>
    <div class="tiny muted">${t("Maksimum bal")}: ${num(b.max_score, 2)}</div>`;
  return "";
}
// a whole version in print order; tail(section): what a screen adds under a section («Qeyd yaz», its notes)
export const readDoc = (sections, tail = () => "") => html`<div class="td-doc stack">${sections.map((s) => html`<section class="card" data-sec="${s.id}" aria-labelledby="rs-${s.id}">
    <div class="card-h wrap"><h2 class="${s.level === 2 ? "td-sub" : ""}" id="rs-${s.id}" tabindex="-1">${s.title}</h2></div>
    <div class="card-b stack">${s.blocks.length ? s.blocks.map((b) => html`<div class="td-read ${marked(b) ? "td-marked" : ""}" data-b="${b.id}">
      ${marks(b) ? html`<div class="row wrap">${marks(b)}</div>` : ""}${readBlock(b)}${citeLine(b.cite)}</div>`) : html`<p class="small muted" style="margin:0">${t("Bölmə boşdur")}</p>`}
      ${tail(s)}</div></section>`)}</div>`;

// ---------------------------------------------------------------- the comparison (each changed piece named, not by colour alone)
const CHANGE = () => ({ added: [t("əlavə olunub"), "b-green"], removed: [t("çıxarılıb"), "b-red"], changed: [t("dəyişib"), "b-amber"], moved: [t("yeri dəyişib"), "b-blue"] });
const changeBadge = (s) => { const c = CHANGE()[s]; return c ? html`<span class="badge ${c[1]}">${c[0]}</span>` : ""; };
export function compareView(d) {
  const list = d.sections.map((s) => ({ ...s, blocks: s.blocks.filter((b) => b.status !== "same") })).filter((s) => s.status !== "same" || s.blocks.length);
  if (!list.length) return html`<p class="small muted" style="margin:0" data-same>${t("Fərq yoxdur")}</p>`;
  return html`<div class="stack" data-diff>${list.map((s) => html`<section class="syl-diff"><h3>${s.title} ${changeBadge(s.status)}</h3>
    ${s.before ? html`<div class="tiny muted">${t("Əvvəlki başlıq")}: ${s.before}</div>` : ""}
    ${s.blocks.map((b) => html`<div class="td-change"><div class="row wrap"><b class="small">${BLOCK()[b.type] || b.type}</b>${changeBadge(b.status)}</div>
      ${b.parts ? html`<p class="syl-pre td-parts">${b.parts.map((p) => (p.op === "del" ? html`<del>${p.text}</del> ` : p.op === "add" ? html`<ins>${p.text}</ins> ` : html`${p.text} `))}</p>` : ""}</div>`)}</section>`)}</div>`;
}

// ---------------------------------------------------------------- the checklist and the review notes
export const blocking = (checks) => checks.filter((x) => x.level === "block").length;
export const checkCount = (checks) => {
  const b = blocking(checks), w = checks.length - b;
  return html`${b ? html`<span class="badge b-red" data-blocks="${b}">${t("{n} problem", { n: b })}</span>` : ""}${w ? html`<span class="badge b-amber">${t("{n} xəbərdarlıq", { n: w })}</span>` : ""}`;
};
export function checkList(items, jumps = false) {
  if (!items.length) return html`<p class="small muted" style="margin:0" data-clean>${ic("check", 14)} ${t("Yoxlama problem tapmadı")}</p>`;
  const sorted = [...items].sort((a, b) => (a.level === "block" ? 0 : 1) - (b.level === "block" ? 0 : 1));
  return html`<ul class="syl-checks">${sorted.map((x, i) => html`<li data-check="${x.id}"><span class="badge ${x.level === "block" ? "b-red" : "b-amber"}">${x.level === "block" ? t("Problem") : t("Xəbərdarlıq")}</span>
      ${jumps && x.where ? html`<button type="button" class="syl-jump" id="cj-${i}" data-jump="${x.where}">${x.text}</button>` : html`<span>${x.text}</span>`}
      ${jumps && x.section ? html`<button type="button" class="btn btn-sm" id="cb-${x.section.key}" data-back="${x.section.key}">${t("Bölməni qaytar")}</button>` : ""}
      ${jumps && x.id === "syllabus" ? html`<button type="button" class="btn btn-sm" id="td-adopt" data-adopt>${t("Yeni sillabusa uyğunlaşdır")}</button>` : ""}</li>`)}</ul>
    <div class="tiny muted">${blocking(items) ? t("Bu problemlər düzəlməyincə sənəd təsdiqə göndərilmir və dərc olunmur.") : t("Xəbərdarlıqlar saxlamağa və təsdiqə mane olmur.")}</div>`;
}
export const noteItem = (n, resolve, jump = false) => html`<div class="list-item syl-li" data-note="${n.id}"><div class="grow">
    <div class="small">${jump ? html`<button type="button" class="syl-jump" data-jump="sections.${n.section}">${n.section_title || t("Bölmə silinib")}</button>` : html`<b>${n.section_title || t("Bölmə silinib")}</b>`}<span class="tiny muted">${SEP}${t("Versiya {n}", { n: n.version })}</span>
      ${n.resolved_at ? html` <span class="badge b-green">${t("Həll olunub")}</span>` : ""}</div>
    <div class="small syl-pre">${n.text}</div>
    <div class="tiny muted">${n.author || "—"}${SEP}${fmtDateTime(n.created_at)}${n.resolved_at ? html`${SEP}${t("həll edən: {who}, {d}", { who: n.resolver || "—", d: fmtDateTime(n.resolved_at) })}` : ""}</div></div>
    ${resolve && !n.resolved_at ? html`<button type="button" class="btn btn-sm" id="nr-${n.id}" data-resolve="${n.id}">${ic("check", 13)} ${t("Həll olundu")}</button>` : ""}</div>`;
export const notesList = (n, jump = false) => (n.items.length ? html`<div class="list">${n.items.map((x) => noteItem(x, n.can_resolve, jump))}</div>` : html`<p class="small muted" style="margin:0">${t("Rəy qeydi yoxdur")}</p>`);

// a document's name with its kind, weeks and number, as every list writes it
export const about = (d) => [KIND()[d.kind], d.lab_no ? t("№ {n}", { n: d.lab_no }) : "", weeksText(d.weeks)].filter(Boolean).join(SEP);
export const weeksText = (w) => (!w || !w.length ? "" : w.length === 1 ? t("Həftə {n}", { n: w[0] }) : t("Həftələr: {list}", { list: ranges(w) }));
export function ranges(list) {                       // 1, 2, 3, 5 -> «1–3, 5»
  const out = [];
  for (const w of [...list].sort((a, b) => a - b)) {
    const last = out[out.length - 1];
    if (last && w === last[1] + 1) last[1] = w; else out.push([w, w]);
  }
  return out.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", ");
}
export const pager = (r) => (r.pages > 1 ? html`<div class="row between wrap mt" data-pager><span class="small muted">${t("Səhifə {p} / {n} · cəmi {total}", { p: r.page, n: r.pages, total: r.total })}</span>
  <span class="row"><button class="btn btn-sm" data-page="${r.page - 1}" ${r.page <= 1 ? "disabled" : ""}>${t("Əvvəlki")}</button>
  <button class="btn btn-sm" data-page="${r.page + 1}" ${r.page >= r.pages ? "disabled" : ""}>${t("Növbəti")}</button></span></div>` : "");
export const reload = () => window.dispatchEvent(new HashChangeEvent("hashchange"));
