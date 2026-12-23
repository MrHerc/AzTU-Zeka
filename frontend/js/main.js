import { S, api, html, raw, mount, on, ic, toast, modal, matchRoute, currentPath, go, route, pageHead, fmtDateTime, openDoc, $, $$, t, tl, LANG,
  loading, empty, failed, infoTip, routeProgress, initMotion, REDUCED, ago, TOURS } from "./core.js";
import { shell, setActiveNav, ROLES, HOME, ROLE_LABEL, refreshBadges, switchLang, setCollapsed, notifIcon, passwordModal, mfaVerifyModal, mfaEnrollModal, closeNav, actAs, serviceOpen } from "./shell.js";
import { LANGS } from "./i18n.js";
import { startTour, tourDone, startPageTour, maybeHint, clearHint, tourCatalog } from "./tour.js";
import "./student.js";
import "./work.js";
import "./classes.js";
import "./services.js";
import "./news.js";
import "./teacher.js";
import "./academy.js";
import "./syllabus.js";
import "./teaching-docs.js";
import "./teaching-doc-editor.js";
import "./teaching-docs-review.js";
import "./proctor.js";
import "./staff.js";
import "./guide.js";
import "./support.js";
import "./achievements.js";
import "./radar.js";
import "./admin-directory.js";
import "./admin-requests.js";
import "./admin-kb.js";
import "./qa.js";
import "./office-hours.js";
import "./inbox.js";
import "./community.js";
import "./apps.js";
import "./admin-import.js";
import "./admin-settings.js";
import "./timetable-admin.js";
import "./timetable-prep.js";
import "./timetable-build.js";
import "./journal.js";
import "./records.js";
import "./integrity.js";
import "./week.js";
import { privacyCard } from "./privacy.js";
import { demoButton } from "./demo.js";
import { syncPush } from "./push.js";

document.documentElement.dataset.theme = S.theme;
{ const sk = document.getElementById("skip-link");      // its "#content" would be a route here (Səhifə tapılmadı): focus the page instead
  if (sk) { sk.textContent = t("Əsas məzmuna keç"); sk.addEventListener("click", (e) => { e.preventDefault(); document.querySelector("main")?.focus(); }); } }
const AUDIT = new URLSearchParams(location.search).get("audit") === "1";
window.addEventListener("error", (e) => recordError(e.message));
window.addEventListener("unhandledrejection", (e) => recordError((e.reason && e.reason.message) || String(e.reason)));
function recordError(msg) {
  const box = document.getElementById("__errors");
  if (box) box.textContent += msg + "\n";
  if (msg && !/401|Daxil olmamısınız|Not signed in|Вы не вошли/.test(msg)) toast(msg, "err");
}

async function boot() {
  const b = await api.get("/api/bootstrap");
  S.user = b.user;
  S.app = b.app;
  if (S.user && S.user.prefs && S.user.prefs.lang && !localStorage.getItem("zeka-lang") && S.user.prefs.lang !== LANG) { switchLang(S.user.prefs.lang); return; }
  window.addEventListener("hashchange", render);
  window.addEventListener("zeka:tour", (e) => startTour(e.detail && e.detail.force));
  window.addEventListener("zeka:pagetour", () => { if (!startPageTour()) toast(t("Bu səhifə üçün bələdçi hələ hazırlanmayıb")); });
  initMotion();
  render();
}

// ---------------------------------------------------------------- login
function langSwitch(cls = "") {
  return html`<div class="seg lang-seg ${cls}" role="group" aria-label="${t("Dil seçimi")}">${LANGS.map((l) =>
    html`<button class="${l.code === LANG ? "active" : ""}" data-setlang="${l.code}" lang="${l.code}" title="${l.label}" aria-pressed="${l.code === LANG}">${l.short}</button>`)}</div>`;
}
// Answers of the single sign-on callback (/api/auth/sso/callback redirects to #/login?sso=… or #/profile?sso=…).
function ssoMessage(code) {
  return ({ not_found: t("Bu universitet hesabı ilə əlaqələndirilmiş portal hesabı tapılmadı. Dekanlığa və ya İT xidmətinə müraciət edin."),
    failed: t("Vahid girişi tamamlamaq mümkün olmadı. Bir azdan yenidən cəhd edin."),
    expired: t("Giriş müddəti bitib və ya giriş başqa pəncərədə başlanıb. Yenidən cəhd edin."),
    cancelled: t("Vahid giriş ləğv olundu."), off: t("Vahid giriş qoşulmayıb."),
    taken: t("Bu universitet hesabı artıq başqa portal hesabı ilə əlaqələndirilib, ya da bu portal hesabı başqa universitet hesabı ilə əlaqələndirilib."),
    linked: t("Universitet hesabı əlaqələndirildi: növbəti dəfə onunla daxil ola bilərsiniz.") })[code] || "";
}
function ssoNotice() {
  const { path, query } = currentPath();
  if (!query.sso) return;
  const msg = ssoMessage(query.sso);
  history.replaceState(null, "", "#" + path);
  if (msg) toast(msg, query.sso === "linked" ? "ok" : "err");
}
function ssoButton() {
  const sso = S.app.sso || {};
  if (!sso.enabled) return "";
  return html`<a class="btn btn-block" href="/api/auth/sso/start">${ic("lock", 16)} ${sso.label ? t("{x} ilə daxil ol", { x: sso.label }) : t("Universitet hesabı ilə daxil ol (SSO)")}</a>`;
}
function passwordLogin() {
  return html`<h2>${t("Xoş gəlmisiniz")}</h2><p class="muted" style="margin:6px 0 18px">${t("Universitet hesabınızla daxil olun.")}</p>
    ${S.app.sso && S.app.sso.enabled ? html`${ssoButton()}<div class="or">${t("və ya parolla")}</div>` : ""}
    <form class="stack" id="login-form">
      <div class="field"><label class="label" for="login-name">${t("İstifadəçi adı və ya e-poçt")}</label>
        <input class="input" id="login-name" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" required></div>
      <div class="field"><label class="label" for="login-pass">${t("Parol")}</label>
        <input class="input" id="login-pass" name="password" type="password" autocomplete="current-password" required></div>
      <button class="btn btn-primary btn-block" type="submit">${ic("lock", 16)} ${t("Daxil ol")}</button>
      <button class="btn btn-ghost btn-sm" type="button" id="forgot-open" style="align-self:flex-start">${t("Parolu unutmuşam")}</button>
      <p class="small muted" style="margin:0">${t("Hesabınızda e-poçt ünvanı yoxdursa, dekanlığa və ya İT xidmətinə müraciət edin.")}</p>
      <button class="btn btn-ghost btn-sm" type="button" id="activate-open" style="align-self:flex-start">${ic("lock", 15)} ${t("Tələbə hesabını aktivləşdir")}</button>
      <button class="btn btn-ghost btn-sm" type="button" id="signin-help" style="align-self:flex-start">${ic("help", 15)} ${t("Giriş üçün kömək")}</button>
    </form>`;
}
// Task 49 (I-18): a one-time link by e-mail; the answer is the same whether the account exists or not
function forgotModal() {
  modal({ title: t("Parolun bərpası"), size: "sm", body: html`<div class="stack">
      <p class="small muted" style="margin:0">${t("İstifadəçi adınızı və ya e-poçtunuzu yazın: hesabın e-poçt ünvanına 30 dəqiqə etibarlı birdəfəlik link göndəriləcək.")}</p>
      <div class="field"><label class="label" for="forgot-login">${t("İstifadəçi adı və ya e-poçt")}</label>
        <input class="input" id="forgot-login" autocomplete="username" autocapitalize="none" spellcheck="false"></div></div>`,
    actions: [{ label: t("Link göndər"), cls: "btn-primary", onClick: async (w) => {
      try { toast((await api.post("/api/auth/forgot", { login: w.querySelector("#forgot-login").value })).message, "ok"); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] });
}
// The link's page (#/reset/<token>): the token never reaches the server in a URL, only in this form's request body
async function resetPage(root, token) {
  history.replaceState(null, "", "#/reset");               // out of the address bar and the history at once
  mount(root, html`<main class="login" id="content" tabindex="-1"><div class="login-side"><div class="login-card">
    <h1>${t("Yeni parol")}</h1>
    ${token ? html`<form class="stack" id="reset-form">
      <div class="field"><label class="label" for="reset-pass">${t("Yeni parol (ən azı 15 simvol)")}</label><input class="input" id="reset-pass" type="password" autocomplete="new-password" required></div>
      <div class="field"><label class="label" for="reset-pass2">${t("Parolu təkrarlayın")}</label><input class="input" id="reset-pass2" type="password" autocomplete="new-password" required></div>
      <div class="field"><label class="label" for="reset-code">${t("İkinci addımın kodu (yalnız işçi hesabı üçün)")}</label>
        <input class="input" id="reset-code" inputmode="numeric" autocomplete="one-time-code" maxlength="20" spellcheck="false"></div>
      <button class="btn btn-primary btn-block" type="submit">${t("Parolu dəyiş")}</button></form>`
      : html`<p class="muted">${t("Link etibarsızdır və ya vaxtı keçib: parolun bərpasını yenidən istəyin.")}</p>`}
    <a class="btn btn-ghost btn-sm mt" href="#/login">${t("Girişə qayıt")}</a></div></div></main>`);
  const page = root.firstElementChild;
  on(page, "submit", "#reset-form", async (e, f) => {
    e.preventDefault();
    const pass = $("#reset-pass", f).value;
    if (pass !== $("#reset-pass2", f).value) { toast(t("Parollar eyni deyil"), "err"); return; }
    try {
      await api.post("/api/auth/reset", { token, password: pass, code: $("#reset-code", f).value });
      toast(t("Parol dəyişdi: yeni parolla daxil olun"), "ok");
      go("/login");
    } catch (err) { toast(err.message, "err"); }
  });
}
function activateModal() {
  modal({ title: t("Hesabın aktivləşdirilməsi"), size: "sm", body: html`<div class="stack">
      <p class="small muted" style="margin:0">${t("Dekanlığın verdiyi birdəfəlik kodu və tələbə bileti nömrənizi yazın, sonra parol təyin edin.")}</p>
      <div class="field"><label class="label" for="act-no">${t("Tələbə bileti №")}</label><input class="input" id="act-no" autocomplete="username" spellcheck="false"></div>
      <div class="field"><label class="label" for="act-code">${t("Aktivləşdirmə kodu")}</label><input class="input" id="act-code" autocomplete="one-time-code" spellcheck="false" placeholder="XXXX-XXXX-XXXX"></div>
      <div class="field"><label class="label" for="act-pass">${t("Yeni parol (ən azı 15 simvol)")}</label><input class="input" id="act-pass" type="password" autocomplete="new-password"></div>
      <div class="field"><label class="label" for="act-pass2">${t("Parolu təkrarlayın")}</label><input class="input" id="act-pass2" type="password" autocomplete="new-password"></div></div>`,
    actions: [{ label: t("Aktivləşdir"), cls: "btn-primary", onClick: async (w) => {
      const pass = w.querySelector("#act-pass").value;
      if (pass !== w.querySelector("#act-pass2").value) { toast(t("Parollar eyni deyil"), "err"); return false; }
      try {
        const r = await api.post("/api/auth/activate", { student_no: w.querySelector("#act-no").value, code: w.querySelector("#act-code").value, password: pass });
        S.user = r.user; toast(t("Hesab aktivləşdirildi"), "ok"); go(r.home);
      } catch (err) { toast(err.message, "err"); return false; }
    } }] });
}
// the guide centre opens after a sign-in: its article about the first sign-in is read here too
async function signInHelp() {
  try {
    const a = await api.get("/api/guide/sign-in");
    modal({ title: a.title, size: "lg", body: html`<p class="muted" style="margin-top:0">${a.summary}</p><ol class="how">${a.steps.map((s) => html`<li><div>${s}</div></li>`)}</ol>` });
  } catch (err) { toast(err.message, "err"); }
}
async function loginPage(root) {
  const uni = S.app.university;
  mount(root, html`<main class="login" id="content" tabindex="-1">
    <div class="login-hero">
      <div class="row between"><div class="login-logo"><img src="/static/img/brand/icon.png" alt="${t("AzTU loqosu")}"><div><div class="ll-name">${t("Azərbaycan Texniki Universiteti")}</div>
        <div class="ll-sub">${t("Rəqəmsal Kampus")} · ${uni.platform}</div></div></div>${langSwitch("on-dark")}</div>
      <h1>${t("Universitetin")} <span>${t("süni intellektlə")}</span> ${t("işləyən rəqəmsal kampusu")}</h1>
      <p class="lead">${t("Tədris, qiymətləndirmə, e-xidmətlər və müəllim inkişafı — vahid platformada.")}</p>
      <div class="feats">${[["sparkles", t("Fənn materiallarına əsaslanan AI tutor"), t("Sokratik metod və hər cavabda mənbə")],
         ...(S.app.services.length ? [["grid", t("E-xidmətlər onlayn"), t("Açıq xidmətlər: {n}", { n: S.app.services.length })]] : []),
         ["calcheck", t("Davamiyyət və qiymətlər"), t("Qayıbların həkim arayışı ilə üzrlü hesab edilməsi")],
         ["cap", t("Müəllimlər üçün AI Akademiya"), t("İngilis dilində tədris, sillabus və rəqəmsal alətlər")]].map(([i, ti, s]) =>
        html`<div class="feat"><span class="fi">${ic(i, 20)}</span><div><b>${ti}</b><span>${s}</span></div></div>`)}</div>
      <div class="login-ach" id="login-ach" aria-live="polite"></div>
      <div class="foot">${S.app.mode === "prod" ? html`v${S.app.version || "0.3"}` : html`${t("Demo versiya")} v${S.app.version || "0.3"} · ${t("məlumatlar sintetikdir")}`} · ${(S.app.contact && S.app.contact.address) || uni.address} · <a href="#" data-privacy-notice>${t("Məxfilik bildirişi")}</a> · <b>by Safarov Industries</b></div>
    </div>
    <div class="login-side"><div class="login-card">
      ${S.app.mode === "prod" ? passwordLogin() : html`<h2>${t("Xoş gəlmisiniz")}</h2><p class="muted" style="margin:6px 0 18px">${t("Demo üçün rol seçin.")} ${infoTip(t("Pilot mərhələsində giriş universitet hesabı (SSO) ilə həyata keçiriləcək. Demo girişi parolsuzdur və yalnız bu kompüterdə işləyir."))}</p>
      ${S.app.sso && S.app.sso.enabled ? ssoButton() : html`<button class="btn btn-block" disabled title="${t("Pilot mərhələsində aktiv olacaq")}">${ic("lock", 16)} ${t("AzTU hesabı ilə daxil ol (SSO)")}<span class="badge b-gray" style="margin-left:6px">${t("Pilotda")}</span></button>`}
      <div class="or">${t("demo rolları")}</div>
      ${S.app.access_required ? html`<div class="field mb"><label class="label" for="access-code">${t("Demo giriş kodu")}</label>
        <input class="input" id="access-code" type="password" autocomplete="off" spellcheck="false" placeholder="${t("Təşkilatçının verdiyi kodu daxil edin")}"></div>` : ""}
      ${demoButton()}
      <div class="or">${t("və ya rol seçin")}</div>
      <div class="role-grid">${ROLES.map(([k, l, s, i, c], idx) => html`<button class="role-card ${idx === ROLES.length - 1 && ROLES.length % 2 ? "wide" : ""}" data-role="${k}"><span class="ri ${c}">${ic(i, 20)}</span><div><b>${l}</b><span>${s.split(" · ").map((part, j) => html`${j ? " · " : ""}<span class="nw">${part}</span>`)}</span></div>${ic("arrow", 16)}</button>`)}</div>
      <p class="small muted mt">${ic("shield", 13)} ${S.app.access_required ? t("Demo yalnız giriş kodu ilə açılır.") : t("Server yalnız bu kompüterdə (127.0.0.1) işləyir.")}</p>`}
    </div></div></main>`);
  ssoNotice();
  // The page's own element, not #root: #root outlives the login, and a [data-role] button of a later page (the coverage
  // report's "Bax") must not sign in again (acceptance walk D2).
  const page = root.firstElementChild;
  on(page, "click", "#activate-open", activateModal);
  on(page, "click", "#forgot-open", forgotModal);
  on(page, "click", "#signin-help", signInHelp);
  on(page, "submit", "#login-form", async (e, f) => {
    e.preventDefault();
    const btn = $("button[type=submit]", f);
    btn.classList.add("loading");
    try {
      const r = await api.post("/api/auth/login", { login: $("#login-name", f).value, password: $("#login-pass", f).value });
      S.user = r.user;
      go(r.home);
    } catch (err) { btn.classList.remove("loading"); toast(err.message, "err"); $("#login-pass", f).select(); }
  });
  on(page, "click", "[data-role]", async (e, b) => {
    b.classList.add("loading");
    try {
      const code = $("#access-code", page);
      const r = await api.post("/api/auth/demo", { role: b.dataset.role, code: code ? code.value : "" });
      S.user = r.user;
      go(r.home);
    } catch (err) { b.classList.remove("loading"); toast(err.message, "err"); }
  });
  try {
    const a = await api.get("/api/achievements");
    const box = $("#login-ach", root);
    if (!box) return;
    const top = a.items.filter((x) => x.featured).slice(0, 3);
    mount(box, html`<div class="la-h">${ic("trophy", 15)} ${t("AzTU-nun son nailiyyətləri")}</div>
      <div class="la-list">${top.map((x) => html`<a class="la-item" href="${x.sources[0].url}" target="_blank" rel="noopener noreferrer"><b>${x.highlight}</b><span>${x.title}</span>${ic("external", 13)}</a>`)}</div>`);
  } catch { /* the strip is optional */ }
}
document.addEventListener("click", (e) => { const b = e.target.closest("[data-setlang]"); if (b) { e.preventDefault(); switchLang(b.dataset.setlang); } });

// ---------------------------------------------------------------- router outlet with transitions
let renderSeq = 0;
async function render() {
  const root = document.getElementById("root");
  const { path, query } = currentPath();
  if (!S.user) { try { const b = await api.get("/api/bootstrap"); S.user = b.user; S.app = b.app; } catch { S.user = null; } }
  if (path === "/reset" || path.startsWith("/reset/")) { root.dataset.shell = ""; return resetPage(root, path.slice(7)); }
  if (!S.user) { root.dataset.shell = ""; return loginPage(root); }
  if (S.user.must_change) { root.dataset.shell = ""; mount(root, html`<div class="login"></div>`); return passwordModal(true); }
  if (S.user.scope === "mfa") { root.dataset.shell = ""; mount(root, html`<div class="login"></div>`); return mfaVerifyModal(); }
  if (S.user.scope === "mfa_enroll") { root.dataset.shell = ""; mount(root, html`<div class="login"></div>`); return mfaEnrollModal(true); }
  if (path === "/" || path === "/login") return go(HOME[S.user.role]);
  if (root.dataset.shell !== `${S.user.role}:${S.user.id}:${LANG}`) { shell(root); syncPush(S.user); }
  const r = matchRoute(path);
  const content = $("#content", root);
  const seq = ++renderSeq;
  if (S.curPath !== path) { S.prevPath = S.curPath || ""; S.curPath = path; }
  const el = document.createElement("main");
  el.className = "page enter";
  el.id = "page";
  el.tabIndex = -1;
  const swap = () => { content.replaceChildren(el); mount(el, loading()); };
  if (document.startViewTransition && !REDUCED && content.firstElementChild) {
    const vt = document.startViewTransition(swap);
    vt.ready.catch(() => {}); vt.finished.catch(() => {});      // a newer navigation skips this one: not an error to show
    try { await vt.updateCallbackDone; } catch { swap(); }
  } else swap();
  $$(".modal-back, .palette-back").forEach((m) => m.remove());
  closeNav();
  clearHint();
  const label = setActiveNav(path);
  document.title = `${label ? label + " · " : ""}${t("AzTU Rəqəmsal Kampus")}`;
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
  if (!r) { mount(el, empty("compass", t("Səhifə tapılmadı"), t("Keçid köhnəlmiş ola bilər."), { label: t("Əsas səhifəyə qayıt"), go: HOME[S.user.role], icon: "home" })); return; }
  routeProgress.start();
  try { await r.handler(el, r.params, query); } catch (e) {
    if (seq !== renderSeq) return;
    if (e.data && e.data.code === "other_role") mount(el, failed(e.message));
    else if (e.status === 403) mount(el, empty("lock", t("Bu səhifəyə giriş icazəniz yoxdur"), e.message, { label: t("Əsas səhifə"), go: HOME[S.user.role], icon: "home" }));
    else if (e.status === 404) mount(el, empty("compass", t("Tapılmadı"), e.message, { label: t("Əsas səhifə"), go: HOME[S.user.role], icon: "home" }));
    else if (e.status !== 401) { mount(el, failed(e.message)); }
  } finally { if (seq === renderSeq) routeProgress.done(); }
  setTimeout(() => el.classList.remove("enter"), 900);
  if (AUDIT) setTimeout(reportOverflow, 1200);
  if (!S.user || seq !== renderSeq || AUDIT) return;
  const pend = sessionStorage.getItem("zeka-start-tour");
  if (pend) { sessionStorage.removeItem("zeka-start-tour"); setTimeout(() => { if (!startPageTour(pend)) toast(t("Bu səhifə üçün bələdçi hələ hazırlanmayıb")); }, 450); return; }
  // Task 40: no portal-wide consent dialog; the AI pages ask for theirs (privacy.aiConsent, chat.js)
  if (!tourDone(S.user.role) && path === HOME[S.user.role]) setTimeout(() => startTour(false), 500);
  else setTimeout(maybeHint, 1200);
}

// ---------------------------------------------------------------- profile & settings
route("/profile", async (el) => {
  const me = await api.get("/api/me");
  const rows_ = [[t("Ad, soyad"), `${me.full_name} ${me.patronymic || ""}`], [t("Rol"), ROLE_LABEL[me.role]], [t("Vəzifə / ixtisas"), me.title]];
  if (me.role === "student") rows_.push([t("Qrup"), me.group], [t("Tələbə bileti №"), me.student_no], [t("Qəbul ili"), me.admission_year], [t("Təhsilin əsası"), me.funding], [t("Fakültə"), me.faculty?.name]);
  if (me.dept) rows_.push([t("Kafedra"), me.dept]);
  const tours = tourCatalog(me.role);
  const done = tours.filter((x) => x.done).length;
  const collapsed = document.getElementById("app")?.classList.contains("sb-collapsed");
  mount(el, html`${pageHead(t("Profil və tənzimləmələr"), t("Şəxsi məlumatlar, görünüş və məxfilik."), "", [[t("Əsas"), HOME[me.role]], [t("Profil")]])}
    <div class="grid g-2">
      <div class="stack">
        <div class="card"><div class="card-h"><h2>${ic("user", 17)} ${t("Şəxsi məlumatlar")}</h2><span class="badge b-gray">${t("Universitet reyestrindən")}</span></div>
          <div class="card-b"><div class="review-grid">${rows_.map(([k, v]) => html`<div>${k}</div><div>${v || "—"}</div>`)}</div>
          <p class="small muted mt">${t("Məlumatlarda səhv varsa, dekanlığa sərbəst ərizə ilə müraciət edin.")} ${me.role === "student" && serviceOpen("/student/services?new=free_application") ? html`<a class="in-text" href="#/student/services?new=free_application">${t("Ərizə yaz")}</a>` : ""}</p></div></div>
        <div class="card"><div class="card-h"><h2>${ic("shield", 17)} ${t("Məxfilik")}</h2></div><div class="card-b stack" id="privacy-box"><span class="small muted">…</span></div></div>
      </div>
      <div class="stack">
        <div class="card"><div class="card-h"><h2>${ic("sliders", 17)} ${t("Görünüş və dil")}</h2></div><div class="card-b stack">
          <div class="set-row"><div><b>${t("İnterfeys dili")}</b><div class="small muted">${t("Fənn materialları tədris dilində qalır.")}</div></div>${langSwitch()}</div>
          <div class="set-row"><div><b>${t("Tema")}</b><div class="small muted">${t("Açıq və ya tünd görünüş")}</div></div>
            <div class="seg" role="group"><button class="${S.theme !== "dark" ? "active" : ""}" data-theme-set="light">${ic("sun", 14)} ${t("Açıq tema")}</button><button class="${S.theme === "dark" ? "active" : ""}" data-theme-set="dark">${ic("moon", 14)} ${t("Tünd tema")}</button></div></div>
          <div class="set-row"><div><b>${t("Sol panel")}</b><div class="small muted">${t("Yığılmış rejimdə yalnız ikonlar görünür. Qısayol: [")}</div></div>
            <div class="seg" role="group"><button class="${!collapsed ? "active" : ""}" data-sb="open">${t("Açıq")}</button><button class="${collapsed ? "active" : ""}" data-sb="collapsed">${t("Yığılmış")}</button></div></div>
        </div></div>
        <div class="card"><div class="card-h"><h2>${ic("shield", 17)} ${t("İki addımlı giriş")}</h2><span class="badge ${S.user.mfa_enabled ? "b-green" : "b-gray"}">${S.user.mfa_enabled ? t("Aktiv") : t("Qoşulmayıb")}</span></div><div class="card-b stack">
          <p class="small muted" style="margin:0">${S.user.mfa_enabled ? t("Girişdə parolla yanaşı telefonunuzdakı kod soruşulur.") : t("Parolunuz oğurlansa belə, telefonunuz olmadan hesabınıza daxil olmaq mümkün olmayacaq.")}</p>
          ${!S.user.mfa_enabled ? html`<button class="btn btn-sm" id="mfa-on" style="align-self:flex-start">${t("Qoş")}</button>`
            : me.role === "student" ? html`<button class="btn btn-sm btn-ghost" id="mfa-off" style="align-self:flex-start">${t("Söndür")}</button>`
            : html`<p class="small muted" style="margin:0">${t("İşçi hesabında məcburidir. Telefonu itirsəniz, administrator sıfırlayır.")}</p>`}</div></div>
        ${S.app.sso && S.app.sso.enabled ? html`<div class="card"><div class="card-h"><h2>${ic("link", 17)} ${t("Universitet hesabı (SSO)")}</h2></div><div class="card-b stack" id="sso-box"><span class="small muted">…</span></div></div>` : ""}
        ${["student", "teacher", "dept_head"].includes(me.role) ? html`<div class="card"><div class="card-h"><h2>${ic("calendar", 17)} ${t("Təqvim lenti")}</h2></div>
          <div class="card-b stack" id="cal-box"><span class="small muted">…</span></div></div>` : ""}
        <div class="card"><div class="card-h"><h2>${ic("lock", 17)} ${t("Sessiyalarım")}</h2></div><div class="card-b stack" id="sessions-box"><span class="small muted">…</span></div></div>
        <div class="card"><div class="card-h"><h2>${ic("bell", 17)} ${t("Bildirişlər")}</h2></div><div class="card-b stack">
          <p class="small muted" style="margin:0">${t("Bu cihazda push bildirişləri, e-poçt, sakit saatlar və bildiriş alan cihazlar.")}</p>
          <button class="btn btn-sm" data-go="/profile/notifications" style="align-self:flex-start">${ic("sliders", 15)} ${t("Bildiriş ayarları")}</button></div></div>
        <div class="card"><div class="card-h"><h2>${ic("compass", 17)} ${t("Bələdçilər")}</h2><span class="badge b-blue">${done} / ${tours.length}</span></div><div class="card-b stack">
          <div class="small muted">${t("Səhifə bələdçilərinin neçəsini keçdiyinizi göstərir.")}</div>
          <div class="progress"><span style="width:${tours.length ? Math.round((100 * done) / tours.length) : 0}%"></span></div>
          <div class="row wrap"><button class="btn btn-sm" id="tour">${ic("play", 15)} ${t("Tanışlıq turunu yenidən başlat")}</button>
            <button class="btn btn-sm" data-go="/guide">${ic("buoy", 15)} ${t("Bələdçi mərkəzi")}</button>
            <button class="btn btn-sm btn-ghost" id="reset-tours">${ic("refresh", 15)} ${t("Bələdçiləri sıfırla")}</button></div></div></div>
      </div></div>`);
  const drawSessions = async () => {
    const box = $("#sessions-box", el);
    if (!box) return;
    const list = await api.get("/api/me/sessions");
    mount(box, html`${list.map((s) => html`<div class="set-row"><div><b>${agentLabel(s.agent)}</b>${s.current ? html` <span class="badge b-green">${t("Bu cihaz")}</span>` : ""}
        ${s.anomaly_at ? html` <span class="badge b-amber" title="${fmtDateTime(s.anomaly_at)}">${t("Şəbəkə və ya brauzer dəyişib")}</span>` : ""}
        <div class="small muted">${t("Son fəaliyyət")}: ${fmtDateTime(s.last_seen)} · ${t("Daxil olub")}: ${fmtDateTime(s.created_at)}${s.ip ? ` · ${s.ip}` : ""}</div></div>
        <button class="btn btn-sm ${s.current ? "btn-ghost" : ""}" data-end-session="${s.id}">${s.current ? t("Çıxış") : t("Sonlandır")}</button></div>`)}
      ${list.length > 1 ? html`<button class="btn btn-sm btn-danger" id="end-others" style="align-self:flex-start">${t("Digər bütün sessiyaları sonlandır")}</button>` : ""}
      <p class="small muted" style="margin:0">${t("Tanımadığınız sessiya görsəniz, onu sonlandırın və parolunuzu dəyişin.")}</p>`);
  };
  on(el, "click", "[data-end-session]", async (e, b) => {
    const r = await api.del(`/api/me/sessions/${b.dataset.endSession}`);
    if (r.current) { window.dispatchEvent(new Event("zeka:logout")); S.user = null; go("/login"); return; }
    toast(t("Sessiya sonlandırıldı"), "ok");
    drawSessions();
  });
  on(el, "click", "#end-others", async () => {
    const r = await api.post("/api/me/sessions/end-others");
    toast(t("{n} sessiya sonlandırıldı", { n: r.ended }), "ok");
    drawSessions();
  });
  drawSessions();
  const drawSso = async () => {
    const box = $("#sso-box", el);
    if (!box) return;
    const list = await api.get("/api/me/sso");
    mount(box, list.length ? html`${list.map((x) => html`<div class="set-row"><div><b>${x.email || x.iss}</b>
        <div class="small muted">${t("Bağlantı tarixi")}: ${fmtDateTime(x.linked_at)}${x.last_login ? html` · ${t("Son giriş")}: ${fmtDateTime(x.last_login)}` : ""}</div></div>
        <span class="badge b-green">${t("Əlaqələndirilib")}</span></div>`)}`
      : html`<p class="small muted" style="margin:0">${t("Universitet hesabınızı əlaqələndirsəniz, parol yazmadan onunla daxil ola bilərsiniz.")}</p>
        <button class="btn btn-sm" id="sso-link" style="align-self:flex-start">${ic("link", 15)} ${t("Hesabı əlaqələndir")}</button>`);
  };
  drawSso();
  ssoNotice();
  // Task 19: a secret calendar address (iCal) for Google Calendar, Outlook or a phone; shown once, replaced or revoked here
  const drawCal = async (url) => {
    const box = $("#cal-box", el);
    if (!box) return;
    const active = url ? true : (await api.get("/api/me/calendar")).active;
    mount(box, html`<p class="small muted" style="margin:0">${t("Dərslərinizi Google Calendar, Outlook və ya telefonun təqviminə əlavə edin. Ləğv və köçürmələr orada da görünür.")}</p>
      ${url ? html`<input class="input" id="cal-url" readonly value="${url}" aria-label="${t("Təqvim ünvanı")}">
        <p class="small muted" style="margin:0">${t("Ünvanı indi kopyalayın: o bir dəfə göstərilir və şəxsidir, heç kimə verməyin.")}</p>
        <button class="btn btn-sm" id="cal-copy" style="align-self:flex-start">${ic("copy", 15)} ${t("Kopyala")}</button>` : ""}
      <div class="row wrap"><button class="btn btn-sm" id="cal-new">${active ? t("Yeni ünvan (köhnəsi işləməz)") : t("Ünvan yarat")}</button>
        ${active ? html`<button class="btn btn-sm btn-ghost" id="cal-off">${t("Lenti söndür")}</button>` : ""}</div>`);
  };
  drawCal();
  on(el, "click", "#cal-new", async () => {
    try { drawCal((await api.post("/api/me/calendar")).url); } catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#cal-off", async () => {
    try { await api.del("/api/me/calendar"); toast(t("Təqvim lenti söndürüldü"), "ok"); drawCal(); } catch (err) { toast(err.message, "err"); }
  });
  on(el, "click", "#cal-copy", async () => {
    try { await navigator.clipboard.writeText($("#cal-url", el).value); toast(t("Kopyalandı"), "ok"); }
    catch { $("#cal-url", el).select(); }
  });
  on(el, "click", "#sso-link", async (e, b) => {
    b.classList.add("loading");
    try { location.href = (await api.post("/api/auth/sso/link")).url; }
    catch (err) { b.classList.remove("loading"); toast(err.message, "err"); }
  });
  on(el, "click", "#mfa-on", () => mfaEnrollModal(false));
  on(el, "click", "#mfa-off", () => modal({ title: t("İkinci addımı söndür"), size: "sm",
    body: html`<div class="field"><label class="label" for="mfa-off-code">${t("Tətbiqdəki 6 rəqəmli kod")}</label><input class="input" id="mfa-off-code" inputmode="numeric" autocomplete="one-time-code"></div>`,
    actions: [{ label: t("Söndür"), cls: "btn-danger", onClick: async (w) => {
      try { await api.post("/api/auth/mfa/disable", { code: w.querySelector("#mfa-off-code").value }); S.user.mfa_enabled = false; toast(t("İkinci addım söndürüldü"), "ok"); go("/profile"); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] }));
  on(el, "click", "#tour", () => { go(HOME[me.role]); setTimeout(() => startTour(true), 700); });
  on(el, "click", "[data-theme-set]", (e, b) => { if ((S.theme === "dark") !== (b.dataset.themeSet === "dark")) document.getElementById("theme")?.click(); $$("[data-theme-set]", el).forEach((x) => x.classList.toggle("active", x === b)); });
  on(el, "click", "[data-sb]", (e, b) => { setCollapsed(null, b.dataset.sb === "collapsed"); $$("[data-sb]", el).forEach((x) => x.classList.toggle("active", x === b)); });
  on(el, "click", "#reset-tours", async () => {
    Object.keys(localStorage).filter((k) => k.startsWith("zeka-tour-") || k.startsWith("zeka-hint-")).forEach((k) => localStorage.removeItem(k));
    S.user.prefs = { ...(S.user.prefs || {}), tours: [] };
    await api.put("/api/me/prefs", { tours: [] });
    toast(t("Bələdçilər sıfırlandı. Səhifələrə daxil olduqda yenidən təklif olunacaq."), "ok");
  });
  privacyCard($("#privacy-box", el));      // Task 40: consents, export, deletion request
});

function agentLabel(ua = "") {
  const b = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome"
    : /Safari\//.test(ua) ? "Safari" : t("Brauzer");
  const o = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS X/.test(ua) ? "macOS"
    : /Linux/.test(ua) ? "Linux" : "";
  return o ? `${b} · ${o}` : b;
}

// ---------------------------------------------------------------- notifications
route("/notifications", async (el, p, q) => {
  const draw = async () => {
    const r = await api.get("/api/notifications");
    const only = q.filter === "unread";
    const items = only ? r.items.filter((n) => !n.read_at) : r.items;
    mount(el, html`${pageHead(t("Bildirişlər"), t("Müraciətlər, testlər, elanlar və dəstək cavabları."), html`<button class="btn btn-ghost" data-go="/profile/notifications">${ic("sliders", 15)} ${t("Ayarlar")}</button> <button class="btn" id="all-read" ${r.unread ? "" : "disabled"}>${ic("check", 15)} ${t("Hamısını oxunmuş kimi qeyd et")}</button>`, [[t("Əsas"), HOME[S.user.role]], [t("Bildirişlər")]])}
      <div class="tabs"><button class="tab ${only ? "" : "active"}" data-go="/notifications">${t("Hamısı")} <span class="count-pill">${r.items.length}</span></button>
        <button class="tab ${only ? "active" : ""}" data-go="/notifications?filter=unread">${t("Oxunmamış")} <span class="count-pill">${r.unread}</span></button></div>
      <div class="card"><div class="card-b list">${items.length ? items.map((n) => { const [i, c] = notifIcon(n.kind);
        return html`<a class="list-item click notif-row ${n.read_at ? "" : "unread"}" href="#${n.link || "/"}" data-nid="${n.id}"><span class="stat-ic ${c}" style="width:36px;height:36px">${ic(i, 17)}</span>
          <div class="grow"><b>${n.title}</b>${n.body ? html`<div class="small muted">${n.body}</div>` : ""}</div><span class="tiny muted nowrap">${ago(n.created_at)}</span>${n.read_at ? "" : raw('<span class="nd" aria-hidden="true"></span>')}</a>`; })
        : empty("bell", only ? t("Oxunmamış bildiriş yoxdur") : t("Bildiriş yoxdur"), t("Yeni hadisələr olduqda burada görünəcək."))}</div></div>`);
  };
  await draw();
  on(el, "click", "#all-read", async () => { await api.post("/api/notifications/read", { all: true }); refreshBadges(); toast(t("Bütün bildirişlər oxunmuş kimi qeyd edildi"), "ok"); draw(); });
  on(el, "click", "[data-nid]", (e, a) => { api.post("/api/notifications/read", { ids: [+a.dataset.nid] }).then(refreshBadges); });
});

// ---------------------------------------------------------------- audit helpers (automated checks only, ?audit=1)
function reportOverflow() {
  const W = document.documentElement.clientWidth;
  document.documentElement.dataset.vw = String(W);
  const box = document.getElementById("__errors");
  if (!box) return;
  const SCROLLS = ".table-wrap, .tabs, .seg, .chips, pre, .viewer-body";   // these scroll on purpose: their content may be wider
  const edge = (x) => {   // right edge of the box, or of text spilling out of a shrunken box
    const r = x.getBoundingClientRect();
    if (!(x instanceof HTMLElement)) return r.width ? r.right : -Infinity;   // SVG: the box is exact, scrollWidth is not
    if (!r.width && !x.scrollWidth) return -Infinity;
    return Math.max(r.right, getComputedStyle(x).overflowX === "visible" ? r.left + x.scrollWidth : r.right);
  };
  const inScroller = (x) => !!(x.parentElement && x.parentElement.closest(SCROLLS));
  const past = (x, limit) => !inScroller(x) && edge(x) > limit + 1;
  const leaves = (els, limit) => els.filter((x) => past(x, limit) && ![...x.children].some((ch) => past(ch, limit)));   // deepest culprits only
  const label = (x, limit) => `${x.tagName.toLowerCase()}.${[...x.classList].join(".")}(+${Math.round(edge(x) - limit)}px "${(x.textContent || "").trim().replace(/\s+/g, " ").slice(0, 30)}")`;
  if (document.documentElement.scrollWidth > W + 1) {
    const off = leaves($$("body *"), W).slice(0, 6).map((x) => label(x, W));
    box.textContent += `OVERFLOW ${document.documentElement.scrollWidth}px > ${W}px: ${off.join(" ")}\n`;
  }
  const CARDS = ".card, .tool, [class*='-card']";
  const spill = $$(CARDS, document.getElementById("root") || document).flatMap((card) => {
    if (getComputedStyle(card).overflowX !== "visible") return [];
    const right = card.getBoundingClientRect().right;
    return leaves($$("*", card).filter((x) => x.closest(CARDS) === card), right).map((x) => label(x, right));
  }).slice(0, 6);
  if (spill.length) box.textContent += `CARD SPILL: ${spill.join(" ")}\n`;   // content wider than its card overlaps the neighbour
}

// ---------------------------------------------------------------- global handlers
document.addEventListener("click", (e) => {
  const tg = e.target.closest("[data-go]");
  if (tg && !e.defaultPrevented) { e.preventDefault(); go(tg.dataset.go); }
});
document.addEventListener("click", (e) => {
  const a = e.target.closest('a[href^="/doc/"]');
  if (!a || e.defaultPrevented) return;
  e.preventDefault();
  openDoc(a.getAttribute("href").split("/")[2], a.textContent.trim() || t("Sənəd"));
});
document.addEventListener("click", (e) => {
  if (e.target.closest("#retry-page")) { e.preventDefault(); render(); }
  const as = e.target.closest("[data-act-as]");            // a page of the person's other role (STAFF-7): act in it, open the page again
  if (as) { e.preventDefault(); actAs(as.dataset.actAs).then(render).catch((err) => toast(err.message, "err")); }
  if (e.target.closest("#back-page")) { e.preventDefault(); if (history.length > 1) history.back(); else go(HOME[S.user.role]); }
  if (e.target.closest("[data-page-tour]")) { e.preventDefault(); if (!startPageTour()) toast(t("Bu səhifə üçün bələdçi hələ hazırlanmayıb")); }
});
window.addEventListener("zeka:badges", refreshBadges);
export const _tours = TOURS;
boot().catch((e) => { document.getElementById("root").innerHTML = `<div class="empty"><b>${t("Server ilə əlaqə qurulmadı")}</b><div class="small">${String(e.message).replace(/[<>&]/g, "")}</div><a class="btn mt" href="/">${t("Yenidən cəhd et")}</a></div>`; });
