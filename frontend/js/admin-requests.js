// Requests one administrator opens and another approves (Task 49, I-17; SA-01, SA-02, SA-03, SA-24): a staff account's
// password, second factor, role, address, department, reactivation, a role grant, a provider identity and the single
// sign-on settings. The approver is neither the requester nor the account's owner and gives the second factor's code;
// the list shows where a password link would go and who set that address this week.
import { api, html, mount, on, toast, modal, route, pageHead, loading, failed, empty, askCode, confirmBox, fmtDateTime, $, t, S } from "./core.js";
import { HOME, ROLE_LABEL, scopeName } from "./shell.js";

const STATUSES = () => [["pending", t("Təsdiq gözləyir")], ["approved", t("Təsdiqlənib")], ["rejected", t("Rədd edilib")],
  ["cancelled", t("Ləğv edilib")], ["expired", t("Vaxtı keçib")], ["", t("Hamısı")]];
const BADGE = { pending: "b-amber", approved: "b-green", rejected: "b-red", cancelled: "b-gray", expired: "b-gray" };

function payloadText(x) {
  const p = x.payload || {};
  if (x.kind === "role_change") return `${t("Yeni rol")}: ${ROLE_LABEL[p.role] || p.role}`;
  if (x.kind === "email_change") return `${t("Yeni e-poçt")}: ${p.email || "—"}`;
  if (x.kind === "dept_change") return `${t("Yeni kafedra")}: #${p.department_id ?? "—"}`;
  if (x.kind === "role_grant") return `${ROLE_LABEL[p.role] || p.role}${p.scope_type ? ` · ${scopeName(p.scope_type, p.scope_id, p.scope_name)}` : ""}`;
  if (x.kind === "sso_link") return `sub: ${p.sub}`;
  if (x.kind === "sso_settings") return `${p.value && p.value.enabled ? t("Açıq") : t("Bağlı")} · ${(p.value && p.value.issuer) || "—"}`;
  return "";
}

function delivery(x) {
  const d = x.delivery;
  if (!d) return "";
  if (d.link) return html`<span class="small">${t("Link e-poçtla gedəcək: {address}", { address: d.email })}</span>`;
  return html`<span class="small">${t("Link getməyəcək: parol təsdiqləyən administratora bir dəfə göstəriləcək")}</span>
    ${d.changed_at ? html`<br><span class="badge b-amber">${t("E-poçt {date} tarixində dəyişib: {name}", { date: fmtDateTime(d.changed_at), name: d.changed_by || "—" })}</span>` : ""}`;
}

route("/admin/requests", async (el, p, q) => {
  let status = STATUSES().some(([k]) => k === q.status) ? q.status : "pending", page = 1;
  const me = S.user.id;
  const draw = async () => {
    let r;
    try { r = await api.get(`/api/admin/requests?page=${page}${status ? `&status=${status}` : ""}`); }
    catch (err) { mount(el, failed(err.message)); return; }
    mount(el, html`${pageHead(t("Administrator sorğuları"), t("İşçi hesabına giriş vasitəsi və onun səlahiyyətləri iki administratorla dəyişir: biri sorğu açır, başqası 24 saat ərzində kodla təsdiqləyir."), "",
        [[t("Əsas"), HOME[S.user.role]], [t("Administrator sorğuları")]])}
      ${r.admins < 2 ? html`<div class="card mb"><div class="card-b"><b>${t("Aktiv administrator yalnız birdir: sorğunu təsdiqləyəcək kimsə yoxdur.")}</b></div></div>` : ""}
      <div class="seg mb wrap" role="tablist">${STATUSES().map(([k, l]) => html`<button role="tab" aria-selected="${k === status}" class="${k === status ? "active" : ""}" data-status="${k}">${l}</button>`)}</div>
      <div class="card"><div class="table-wrap" tabindex="0" role="region" aria-label="${t("Administrator sorğuları")}"><table class="table">
        <thead><tr><th>${t("Sorğu")}</th><th>${t("Hesab")}</th><th>${t("Səbəb")}</th><th>${t("Açan")}</th><th>${t("Vəziyyət")}</th><th></th></tr></thead><tbody>
        ${r.items.map((x) => html`<tr><td><b>${x.label}</b><div class="small muted">${payloadText(x)}</div>${delivery(x)}</td>
          <td>${x.target ? html`${x.target.name || "—"}<div class="small muted">${x.target.username || ""} · ${ROLE_LABEL[x.target.role] || x.target.role || ""}</div>` : "—"}</td>
          <td class="small">${x.reason}</td>
          <td class="small">${x.requested_by_name || "—"}<div class="muted">${fmtDateTime(x.requested_at)}</div></td>
          <td><span class="badge ${x.expired ? "b-gray" : BADGE[x.status] || "b-gray"}">${x.expired ? t("Vaxtı keçib") : (STATUSES().find(([k]) => k === x.status) || [, x.status])[1]}</span>
            ${x.decided_by_name ? html`<div class="small muted">${x.decided_by_name} · ${fmtDateTime(x.decided_at)}</div>` : ""}
            ${x.note ? html`<div class="small muted">${x.note}</div>` : ""}</td>
          <td class="nowrap">${x.status === "pending" && !x.expired ? (x.requested_by === me
            ? html`<button class="btn btn-ghost btn-sm" data-cancel="${x.id}">${t("Ləğv et")}</button>`
            : x.target && x.target.id === me ? html`<span class="small muted">${t("Sizin hesabınız")}</span>`
              : html`<button class="btn btn-primary btn-sm" data-approve="${x.id}">${t("Təsdiqlə")}</button><button class="btn btn-ghost btn-sm" data-reject="${x.id}">${t("Rədd et")}</button>`) : ""}</td></tr>`)}
      </tbody></table></div>
      ${r.items.length ? "" : html`<div class="card-b">${empty("check", t("Sorğu yoxdur"), "")}</div>`}
      <div class="card-b row between"><span class="small muted">${t("Cəmi: {n}", { n: r.total })}</span>
        <div class="row"><button class="btn btn-sm" data-page="${page - 1}" aria-label="${t("Əvvəlki səhifə")}" ${page <= 1 ? "disabled" : ""}>←</button>
          <span class="small">${page} / ${r.pages}</span><button class="btn btn-sm" data-page="${page + 1}" aria-label="${t("Növbəti səhifə")}" ${page >= r.pages ? "disabled" : ""}>→</button></div></div></div>`);
  };
  on(el, "click", "[data-status]", (ev, b) => { status = b.dataset.status; page = 1; draw(); });
  on(el, "click", "[data-page]", (ev, b) => { page = Number(b.dataset.page); draw(); });
  on(el, "click", "[data-approve]", async (ev, b) => {
    const code = await askCode(t("Sorğunun təsdiqi"));
    if (code === null) return;
    let r;
    try { r = await api.post(`/api/admin/requests/${b.dataset.approve}/approve`, { code }); }
    catch (err) { toast(err.message, "err"); draw(); return; }
    if (r.result === "shown") {
      modal({ title: t("Müvəqqəti parol"), size: "sm", body: html`<div class="stack"><p class="muted" style="margin:0">${t("Hesabın təsdiqlənmiş e-poçt ünvanı yoxdur: parol yalnız indi, bir dəfə göstərilir. Onu sahibinə şəxsən verin; girişdə yenisini seçəcək.")}</p>
        <div class="field"><label class="label" for="shown-pass">${r.username}</label><input class="input" id="shown-pass" readonly value="${r.password}"></div></div>` });
    } else toast(r.result === "link" ? t("Təsdiqləndi: hesab sahibinə birdəfəlik link göndəriləcək") : t("Təsdiqləndi"), "ok");
    draw();
  });
  on(el, "click", "[data-reject]", (ev, b) => modal({ title: t("Sorğunu rədd et"), size: "sm",
    body: html`<div class="field"><label class="label" for="rej-note">${t("Səbəb")}</label><textarea class="input" id="rej-note" rows="3" maxlength="500"></textarea></div>`,
    actions: [{ label: t("Ləğv et"), cls: "btn-ghost" }, { label: t("Rədd et"), cls: "btn-danger", onClick: async (w) => {
      try { await api.post(`/api/admin/requests/${b.dataset.reject}/reject`, { note: $("#rej-note", w).value }); toast(t("Rədd edildi"), "ok"); draw(); }
      catch (err) { toast(err.message, "err"); return false; }
    } }] }));
  on(el, "click", "[data-cancel]", async (ev, b) => {
    if (!(await confirmBox(t("Sorğunu ləğv et"), t("Sorğu bağlanacaq və təsdiqlənə bilməyəcək.")))) return;
    try { await api.post(`/api/admin/requests/${b.dataset.cancel}/cancel`); toast(t("Ləğv edildi"), "ok"); draw(); }
    catch (err) { toast(err.message, "err"); }
  });
  mount(el, loading());
  draw();
});
