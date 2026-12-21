// Web Push on this device and the notification settings (Task 50, CW-06; security amendments SA-30, SA-34, SA-39).
// The service worker is /sw.js (scope: the portal). The browser asks for permission only after a click on «Bu cihazda
// bildirişləri aç»; a person who turned push on here gets the subscription back at the next start without being asked
// (after signing out, a key change or a lost subscription); signing out unsubscribes this browser. The page
// #/profile/notifications: this device, the person's devices, quiet hours, and push and e-mail per kind.
import { S, api, html, mount, on, ic, toast, route, pageHead, fmtDateTime, $, t } from "./core.js";
import { HOME } from "./shell.js";

const MINE = "zeka-push";          // the accounts that turned push on in this browser (a shared computer has several)
const mine = () => { try { const v = JSON.parse(localStorage.getItem(MINE) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
const keep = (ids) => { try { localStorage.setItem(MINE, JSON.stringify(ids)); } catch { /* private mode: asked again next time */ } };
const optIn = (uid) => keep([...new Set([...mine(), uid])]);
const optOut = (uid) => keep(mine().filter((x) => x !== uid));

export const pushSupported = () => window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const apple = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const installed = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

const bytes = (b64u) => {
  const s = b64u.replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(s + "=".repeat((4 - (s.length % 4)) % 4)), (c) => c.charCodeAt(0));
};
const sameKey = (buf, b64u) => {
  if (!buf) return false;
  const a = new Uint8Array(buf), b = bytes(b64u);
  return a.length === b.length && a.every((x, i) => x === b[i]);
};

const register = () => navigator.serviceWorker.register("/sw.js", { scope: "/" });
const current = async () => { const reg = await navigator.serviceWorker.getRegistration("/"); return reg ? reg.pushManager.getSubscription() : null; };

// This browser's subscription for the server's key (a subscription made with an older key is replaced), told to the server.
async function subscribe(key) {
  await register();
  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (sub && !sameKey(sub.options && sub.options.applicationServerKey, key)) { await sub.unsubscribe().catch(() => {}); sub = null; }
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
  return api.post("/api/push/subscribe", sub.toJSON());
}

// Each signed-in start (main.js): the worker is registered (the portal can be installed), and a person who turned push on
// in this browser is subscribed again when needed. Push is an extra: nothing here may stop the portal.
export async function syncPush(user) {
  if (!pushSupported() || !user) return;
  try {
    await register();
    if (Notification.permission !== "granted" || !mine().includes(user.id)) return;
    const st = await api.get("/api/me/push");
    if (st.available && st.key) await subscribe(st.key);
  } catch { /* the settings page shows the state */ }
}

// Signing out (shell.js): this browser stops receiving the account's pushes; the server drops the session's row too.
window.addEventListener("zeka:logout", () => {
  if (pushSupported()) current().then((sub) => sub && sub.unsubscribe()).catch(() => {});
});

// ---------------------------------------------------------------- the settings page
route("/profile/notifications", async (el) => {
  mount(el, html`${pageHead(t("Bildiriş ayarları"), t("Bildirişlər portalda həmişə görünür. Burada onların bu cihaza push ilə və e-poçtla da gəlməsini seçirsiniz."), "",
      [[t("Əsas"), HOME[S.user.role]], [t("Profil"), "/profile"], [t("Bildiriş ayarları")]])}
    <div class="grid g-2 push-page">
      <div class="stack">
        <div class="card"><div class="card-h"><h3>${ic("bell", 17)} ${t("Bu cihazda push bildirişləri")}</h3></div>
          <div class="card-b stack" id="push-device"><span class="small muted">…</span></div></div>
        <div class="card"><div class="card-h"><h3>${ic("lock", 17)} ${t("Bildiriş alan cihazlar")}</h3></div>
          <div class="card-b stack" id="push-devices"><span class="small muted">…</span></div></div>
        <div class="card"><div class="card-h"><h3>${ic("moon", 17)} ${t("Sakit saatlar")}</h3></div>
          <div class="card-b stack" id="push-quiet"><span class="small muted">…</span></div></div>
      </div>
      <div class="card"><div class="card-h"><h3>${ic("sliders", 17)} ${t("Bildiriş növləri")}</h3></div>
        <div class="card-b stack" id="push-kinds"><span class="small muted">…</span></div></div>
    </div>`);
  let m, st;
  const load = async () => { [m, st] = await Promise.all([api.get("/api/me/notifications"), api.get("/api/me/push")]); };

  const drawDevice = async () => {
    const box = $("#push-device", el);
    if (!box) return;
    const note = (text) => html`<p class="small muted" style="margin:0">${text}</p>`;
    const shared = st.demo && !st.open_demo ? note(t("Demo hesabları ortaqdır: bu rolla daxil olan başqa adamın cihazı da bu hesabın bildirişlərini ala bilər.")) : "";
    if (!pushSupported()) return mount(box, note(t("Bu brauzer push bildirişlərini dəstəkləmir. Bildirişlər portalda və e-poçtla gəlir.")));
    if (apple() && !installed()) {
      return mount(box, html`${note(t("iPhone və iPad-də push bildirişləri yalnız portal ana ekrana əlavə olunduqda işləyir (iOS 16.4 və sonra):"))}
        <ol class="small push-steps"><li>${t("Portalı Safari-də açın.")}</li><li>${t("«Paylaş» düyməsini, sonra «Ana ekrana əlavə et»-i seçin.")}</li>
          <li>${t("Portalı ana ekrandakı ikondan açın və bu səhifədə bildirişləri yandırın.")}</li></ol>`);
    }
    if (st.open_demo) return mount(box, note(t("Açıq demoda push bildirişləri bağlıdır: demo hesabı hamı üçün ortaqdır")));
    if (!st.available) return mount(box, note(t("Push bildirişləri hazırda işləmir")));
    if (Notification.permission === "denied") {
      return mount(box, note(t("Bu brauzerdə portalın bildirişləri bloklanıb. Brauzerin sayt ayarlarında bildirişlərə icazə verin və səhifəni yeniləyin.")));
    }
    const sub = await current().catch(() => null);
    const here = !!sub && Notification.permission === "granted" && mine().includes(S.user.id) && st.devices.some((d) => d.current);
    mount(box, here
      ? html`<div class="set-row"><div><span class="badge b-green">${t("Aktiv")}</span>
          <div class="small muted">${t("Yeni tapşırıqlar, son tarixlər, qiymətlər və digər seçdiyiniz bildirişlər bu cihaza gəlir.")}</div></div>
          <button class="btn btn-sm btn-ghost" id="push-off">${t("Bu cihazda söndür")}</button></div>${shared}`
      : html`<p class="small muted" style="margin:0">${t("Brauzer icazə istəyəcək. Bildirişdə yalnız başlıq olur: bal, rəy və şərhlər yalnız portalda görünür.")}</p>
          <button class="btn btn-primary btn-sm" id="push-on" style="align-self:flex-start">${ic("bell", 15)} ${t("Bu cihazda bildirişləri aç")}</button>${shared}`);
  };

  const drawDevices = () => {
    const box = $("#push-devices", el);
    if (!box) return;
    mount(box, st.devices.length ? html`${st.devices.map((d) => html`<div class="set-row"><div><b>${d.device}</b> <span class="muted small">· ${d.service}</span>${d.current ? html` <span class="badge b-green">${t("Bu cihaz")}</span>` : ""}
        <div class="small muted">${t("Qoşulub")}: ${fmtDateTime(d.created_at)} · ${d.last_ok_at ? html`${t("Son çatdırılma")}: ${fmtDateTime(d.last_ok_at)}` : t("Hələ bildiriş çatdırılmayıb")}</div></div>
        <button class="btn btn-sm" data-del-device="${d.id}" aria-label="${t("{device} cihazını sil", { device: d.device })}">${t("Sil")}</button></div>`)}
      <p class="small muted" style="margin:0">${t("Tanımadığınız cihaz görsəniz, onu silin və parolunuzu dəyişin: parol dəyişdirildikdə bütün cihazlar silinir.")}</p>`
      : html`<p class="small muted" style="margin:0">${t("Hələ heç bir cihaz push bildirişi almır.")}</p>`);
  };

  const drawQuiet = () => {
    const box = $("#push-quiet", el);
    if (!box) return;
    const q = m.quiet || { from: "22:00", to: "08:00" };
    mount(box, html`<p class="small muted" style="margin:0">${t("Bu saatlarda push bildirişləri və xatırlatmalar gəlmir: gecikən bildiriş sakit saatlar bitdikdən sonra göndərilir, xatırlatma isə daha tez göndərilir. Portalda hər şey görünür.")}</p>
      <form class="stack" id="quiet-form">
        <label class="check"><input type="checkbox" id="quiet-on" ${m.quiet ? "checked" : ""}> ${t("Sakit saatları işlət")}</label>
        <div class="row wrap push-times">
          <div class="field"><label class="label" for="quiet-from">${t("Başlama vaxtı")}</label><input class="input" type="time" id="quiet-from" value="${q.from}" required ${m.quiet ? "" : "disabled"}></div>
          <div class="field"><label class="label" for="quiet-to">${t("Bitmə vaxtı")}</label><input class="input" type="time" id="quiet-to" value="${q.to}" required ${m.quiet ? "" : "disabled"}></div>
        </div>
        <button class="btn btn-sm" type="submit" style="align-self:flex-start">${t("Saxla")}</button>
      </form>`);
  };

  const drawKinds = () => {
    const box = $("#push-kinds", el);
    if (!box) return;
    mount(box, html`<p class="small muted" style="margin:0">${m.address ? t("E-poçt ünvanı: {address}.", { address: m.address }) : t("Hesabınızda e-poçt ünvanı yoxdur: e-poçt sütunu işləmir.")}${m.relay ? "" : html` ${t("Universitet e-poçt göndərişini hələ qoşmayıb.")}`}</p>
      <div class="table-wrap" tabindex="0" role="region" aria-label="${t("Bildiriş növləri")}"><table class="table push-kinds">
        <thead><tr><th scope="col">${t("Növ")}</th><th scope="col">${t("Push")}</th><th scope="col">${t("E-poçt")}</th></tr></thead>
        <tbody>${m.kinds.map((k) => html`<tr><th scope="row">${k.label}</th>
          <td><input type="checkbox" data-kind="${k.kind}" data-channel="push" aria-label="${t("{kind}: push", { kind: k.label })}" ${k.push ? "checked" : ""}></td>
          <td><input type="checkbox" data-kind="${k.kind}" data-channel="email" aria-label="${t("{kind}: e-poçt", { kind: k.label })}" ${k.email ? "checked" : ""}></td></tr>`)}</tbody>
      </table></div>`);
  };

  const draw = async () => { await load(); drawDevices(); drawQuiet(); drawKinds(); await drawDevice(); };

  on(el, "click", "#push-on", async (e, b) => {
    b.classList.add("loading");
    try {
      if (await Notification.requestPermission() !== "granted") { toast(t("Brauzer bildirişlərə icazə vermədi."), "warn"); return; }
      await subscribe(st.key);
      optIn(S.user.id);
      toast(t("Bu cihazda bildirişlər açıldı"), "ok");
    } catch (err) {
      toast(err.status ? err.message : t("Bu cihazda bildirişləri açmaq alınmadı. Bir az sonra yenidən cəhd edin."), "err");
    } finally { await draw(); }
  });
  on(el, "click", "#push-off", async () => {
    optOut(S.user.id);
    const sub = await current().catch(() => null);
    if (sub) await sub.unsubscribe().catch(() => {});
    const here = st.devices.find((d) => d.current);
    try { if (here) await api.del(`/api/push/subscriptions/${here.id}`); toast(t("Bu cihazda bildirişlər söndürüldü"), "ok"); }
    catch (err) { toast(err.message, "err"); }
    await draw();
  });
  on(el, "click", "[data-del-device]", async (e, b) => {
    const id = +b.dataset.delDevice;
    const wasHere = st.devices.some((d) => d.id === id && d.current);
    try {
      await api.del(`/api/push/subscriptions/${id}`);
      if (wasHere) { optOut(S.user.id); const sub = await current().catch(() => null); if (sub) await sub.unsubscribe().catch(() => {}); }
      toast(t("Cihaz silindi"), "ok");
    } catch (err) { toast(err.message, "err"); }
    await draw();
  });
  on(el, "change", "#quiet-on", (e, b) => { $("#quiet-from", el).disabled = $("#quiet-to", el).disabled = !b.checked; });
  on(el, "submit", "#quiet-form", async (e) => {
    e.preventDefault();
    const quiet = $("#quiet-on", el).checked ? { from: $("#quiet-from", el).value, to: $("#quiet-to", el).value } : null;
    try { m = await api.put("/api/me/notifications", { quiet }); toast(t("Saxlanıldı"), "ok"); drawQuiet(); $("#quiet-form button", el)?.focus(); }
    catch (err) { toast(err.message, "err"); }
  });
  on(el, "change", "[data-kind]", async (e, b) => {
    try { m = await api.put("/api/me/notifications", { [b.dataset.channel]: { [b.dataset.kind]: b.checked } }); toast(t("Saxlanıldı"), "ok"); }
    catch (err) { b.checked = !b.checked; toast(err.message, "err"); }
  });
  await draw();
});
