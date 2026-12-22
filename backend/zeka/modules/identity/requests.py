"""Requests one administrator opens and a second approves (Task 49, I-17; security amendments SA-01, SA-02, SA-03, SA-24).

In prod an administrator's act on a staff account that gives a way into it or changes what it may do is never one
person's: a temporary password, a second-factor reset, a provider identity bound to it, a role, its e-mail address, its
department, its reactivation, a role granted to it, and a change of the single sign-on settings (they decide who every
provider account is). The direct route answers 409 ``second_admin_required`` naming the request to open; another
active administrator approves it with the second factor's code in the same request, within a day.

The requester, the approver and the account are three people. The account's state (role, address, status, department,
grants) is frozen when the request is asked: an approval after a change of it is refused. Two approvals at once: the
write lock is taken before the state is read, and only one conditional update moves the request on. A refusal and an
expiry are audited and alerted like an approval. The account's owner is told when a request is opened and when it is
carried out; all its sessions end with a new password, a reset second factor or a new role.

A temporary password is not shown to anyone when the account has an e-mail address that has been its address for a week
and e-mail is configured: the owner gets a one-time link (24 hours) to set a new password, and the old one stops working.
Otherwise the approving administrator sees the password once, and the alert is high.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from ...core import jobs, mail
from ...core.i18n import E, T3
from ...core.web import HTTPError
from ...legacy.store import audit, iso, notify, now
from ..integrity import service as integrity
from . import domain, repo, service, sso

PAGE = 50


def _mail_on() -> bool:
    try:
        return bool(mail.settings())
    except mail.MailConfigError:
        return False


def deliverable(u, t: datetime | None = None) -> bool:
    """Whether a link can go to the account's address: one it has had for a week, with e-mail configured (SA-03)."""
    t = t or now()
    changed = datetime.fromisoformat(u["email_changed_at"]) if u["email_changed_at"] else None
    return bool(u["email"]) and _mail_on() and domain.settled(changed, t, domain.EMAIL_SETTLE)


def _alert(c, admin, u, rule: str, severity: str, detail: str = "", roles=()):
    """The act's alert; on an account that is told of alerts (the academic office, leadership, an administrator) the
    critical ``oversight_account`` instead, so leadership and the security contact hear of it too (SA-27). One rule keeps
    one severity: alerts of an hour are counted per rule and actor (``integrity.alert``)."""
    held = {u["role"], *repo.granted_roles(c, u["id"]), *roles} if u else set(roles)
    if held & set(domain.OVERSIGHT_ROLES):
        rule, severity, detail = "oversight_account", "critical", f"{rule} · {detail}".strip(" ·")
    integrity.alert(c, rule, severity, actor_id=admin["id"], subject_id=u["id"] if u else None, detail=detail)


def account_alert(c, admin, u, detail: str, roles=()) -> None:
    """A staff account's change made by one administrator alone (a role taken away, SEC-INT-7): ``staff_account``, or on an
    account that is told of alerts the critical ``oversight_account`` (SA-27)."""
    _alert(c, admin, u, "staff_account", "info", detail, roles)


# ---------------------------------------------------------------- asking
def _payload_problem(c, kind: str, target, payload: dict) -> tuple[dict | None, dict]:
    """(problem, the payload as stored) for a request of ``kind`` about ``target``: each kind's own checks, the same as the
    direct route's."""
    from ..directory import service as directory              # here: the directory imports this module's service
    if kind in ("temp_password", "mfa_reset", "reactivate"):
        if kind == "reactivate" and target["status"] == "active":
            return E("Hesab artıq aktivdir"), {}
        if kind == "mfa_reset" and not target["totp_enabled_at"] and not target["totp_secret"]:
            return E("Bu hesabda ikinci addım qoşulmayıb"), {}
        return None, {}
    if kind == "sso_link":
        cfg = sso.settings(c)
        sub = payload.get("sub")
        if not cfg:
            return E("Vahid giriş qoşulmayıb"), {}
        if not isinstance(sub, str) or not sub.strip() or len(sub) > 255:
            return E("Provayderdəki istifadəçi identifikatorunu (sub) yazın"), {}
        return None, {"iss": cfg["issuer"], "sub": sub.strip()}
    if kind == "sso_settings":
        from ..tenant import service as tenant
        value = payload.get("value")
        return tenant.problem("sso", value), {"value": value}
    if kind in ("role_change", "email_change", "dept_change"):
        field = next(k for k, v in domain.FIELD_KIND.items() if v == kind)
        if set(payload) != {field}:
            return E("Ayarın quruluşu düzgün deyil"), {}
        status, out = directory.check(c, "users", target["id"], {field: payload[field]})
        if status == "taken":
            return E("Bu kod artıq istifadə olunur"), {}
        if status != "ok":
            return out or E("Ayarın quruluşu düzgün deyil"), {}
        if field not in out:
            return E("Dəyişiklik yoxdur"), {}
        if field == "role" and service.role_mix(c, target["id"], primary=out["role"]):
            return E("Administrator rolu akademik rolla (müəllim, kafedra, dekanlıq, tədris hissəsi) bir hesabda olmur"), {}
        return None, {field: out[field]}
    # role_grant: the grant route's checks
    from ...core import perms
    role, scope_type, scope_id = payload.get("role"), payload.get("scope_type"), payload.get("scope_id")
    if role not in perms.ROLES:
        return E("Naməlum rol"), {}
    if (scope_type is not None and scope_type not in perms.SCOPE_TYPES) or (scope_type is None) != (scope_id is None) or \
            (scope_id is not None and (type(scope_id) is not int or scope_id < 1)):
        return E("Əhatənin növü və identifikatoru birlikdə verilməlidir"), {}
    if role in domain.SCOPED_ROLES and scope_type is None:
        return E("Kafedra müdiri və dekanlıq rolu əhatə ilə verilir: fakültəni, kafedranı və ya fənni seçin"), {}
    if role == target["role"] and scope_type is None:
        return E("Bu, istifadəçinin əsas roludur"), {}
    if service.role_mix(c, target["id"], grant=role):
        return E("Administrator rolu akademik rolla (müəllim, kafedra, dekanlıq, tədris hissəsi) bir hesabda olmur"), {}
    return None, {"role": role, "scope_type": scope_type, "scope_id": scope_id}


def ask(c, admin, kind: str, uid: int | None, payload, reason: str) -> tuple[str, object]:
    """('ok', request) | ('invalid'|'own'|'missing'|'conflict', reason). Fewer than two active administrators: nobody could
    approve it (409)."""
    if kind not in domain.REQUEST_KINDS:
        return "invalid", E("Naməlum sorğu növü")
    if not isinstance(payload, dict):
        return "invalid", E("Ayarın quruluşu düzgün deyil")
    problem = domain.request_reason_problem(reason)
    if problem:
        return "invalid", problem
    repo.begin(c)                                     # the checks, the frozen state and the row are one step
    if len(repo.active_admins(c)) < 2:
        return "conflict", E("İkinci aktiv administrator yoxdur: sorğunu təsdiqləyəcək kimsə yoxdur. Əvvəlcə ikinci administrator hesabı yaradın.")
    target = None
    if kind != "sso_settings":
        target = repo.user(c, uid) if isinstance(uid, int) and not isinstance(uid, bool) else None
        if not target or target["status"] == "erased":
            return "missing", E("İstifadəçi tapılmadı")
        if target["id"] == admin["id"]:
            return "own", E("Öz hesabınız üçün sorğunu başqa administrator açır")
    problem, stored = _payload_problem(c, kind, target, payload)
    if problem:
        return "invalid", problem
    if repo.pending_like(c, kind, target["id"] if target else None):
        return "conflict", E("Bu hesab üçün belə bir sorğu artıq təsdiq gözləyir")
    if target:
        stored["_state"] = domain.frozen(target, repo.grants_of(c, target["id"]))
    else:
        stored["_state"] = {"sso": sso.settings(c) or {}}
    t = now()
    rid = repo.add_admin_request(c, kind, target["id"] if target else None, json.dumps(stored, ensure_ascii=False, sort_keys=True),
                                 reason, admin["id"], iso(t), iso(t + timedelta(seconds=domain.REQUEST_TTL)))
    audit(c, admin["id"], "admin_request", "admin_request", f"#{rid} · {kind} · {target['username'] if target else '-'}")
    others = [x for x in repo.active_admins(c) if x != admin["id"] and (not target or x != target["id"])]
    notify(c, others, "security", T3("Təsdiq gözləyən administrator sorğusu: {what}", what=T3(domain.REQUEST_KINDS[kind])),
           T3("Sorğunu başqa administrator açıb; onu siz təsdiqləyə və ya rədd edə bilərsiniz."), "/admin/requests")
    if target:
        service.tell_owner(c, target["id"], kind, done=False)
    return "ok", view(c, repo.admin_request_view(c, rid))


# ---------------------------------------------------------------- reading
def view(c, r: dict, t: datetime | None = None) -> dict:
    """One request for the list: the account, who asked and why, where a link would go and who set that address lately
    (SA-03), whether it expired; the payload without its frozen state."""
    t = t or now()
    payload = json.loads(r["payload"] or "{}")
    payload.pop("_state", None)
    if r["kind"] == "sso_settings":
        payload = {"value": {k: v for k, v in (payload.get("value") or {}).items() if k in ("enabled", "issuer", "client_id", "label")}}
    if r["kind"] == "role_grant":
        payload["scope_name"] = repo.scope_name(c, payload.get("scope_type"), payload.get("scope_id"))
    target = {"id": r["user_id"], "name": r.get("target_name"), "username": r.get("target_username"), "role": r.get("target_role")} \
        if r["user_id"] else None
    recent = r.get("email_changed_at") and not domain.settled(datetime.fromisoformat(r["email_changed_at"]), t, domain.EMAIL_SETTLE)
    out = {k: r[k] for k in ("id", "kind", "status", "reason", "requested_by", "requested_at", "expires_at", "decided_by", "decided_at",
                             "note", "result")}
    return {**out, "label": T3(domain.REQUEST_KINDS[r["kind"]]), "payload": payload, "target": target,
            "requested_by_name": r.get("requested_by_name"), "decided_by_name": r.get("decided_by_name"),
            "expired": r["status"] == "pending" and r["expires_at"] < iso(t),
            "delivery": ({"email": r.get("target_email"), "link": bool(r.get("target_email")) and _mail_on() and not recent,
                          "changed_at": r.get("email_changed_at") if recent else None,
                          "changed_by": r.get("email_changed_by_name") if recent else None}
                         if r["kind"] == "temp_password" else None)}


def listing(c, status: str | None, page: int) -> dict:
    total = repo.count_admin_requests(c, status)
    items = repo.admin_requests(c, status, PAGE, (page - 1) * PAGE)
    t = now()
    return {"items": [view(c, x, t) for x in items], "total": total, "page": page, "pages": max(1, -(-total // PAGE)),
            "admins": len(repo.active_admins(c))}


# ---------------------------------------------------------------- deciding
def _refused(c, r: dict, admin_id: int | None, status: str):
    audit(c, admin_id, f"admin_request_{status}", "admin_request", f"#{r['id']} · {r['kind']}")
    integrity.alert(c, "admin_request_refused", "info", actor_id=r["requested_by"], subject_id=r["user_id"], detail=f"{r['kind']} · {status}")
    notify(c, r["requested_by"], "security", T3("Administrator sorğunuz bağlandı: {what}", what=T3(domain.REQUEST_KINDS[r["kind"]])),
           {"rejected": T3("Rədd edildi."), "expired": T3("Bir gün ərzində təsdiqlənmədi."), "cancelled": T3("Ləğv edildi.")}[status],
           "/admin/requests")


def decide(c, admin, rid: int, approve: bool, note: str) -> tuple[str, object]:
    """('ok', {result, ...}) | ('missing'|'own'|'decided'|'expired'|'stale'|'invalid', reason). Approving carries the act
    out in the same transaction; an error in it leaves the request pending (it rolls back with the decision)."""
    asked = repo.admin_request(c, rid) if approve else None
    made = service.new_temporary() if asked and asked["kind"] == "temp_password" else None      # scrypt before the write lock
    repo.begin(c)                                     # the state is read under the write lock (SA-03: two approvals at once)
    r = repo.admin_request(c, rid)
    if not r:
        return "missing", E("Sorğu tapılmadı")
    if r["status"] != "pending":
        return "decided", E("Sorğu artıq bağlanıb")
    t = now()
    if r["expires_at"] < iso(t):
        repo.decide_admin_request(c, rid, "expired", None, iso(t), None)
        _refused(c, r, None, "expired")
        return "expired", E("Sorğunun vaxtı keçib: yenisini açın")
    if admin["id"] in (r["requested_by"], r["user_id"]):
        return "own", E("Sorğunu onu açan administrator və ya hesabın sahibi təsdiqləyə bilməz: bunu üçüncü şəxs edir")
    if not approve:
        if not note or len(note.strip()) < 3:
            return "invalid", E("Rəddin səbəbini yazın")
        repo.decide_admin_request(c, rid, "rejected", admin["id"], iso(t), note.strip())
        _refused(c, r, admin["id"], "rejected")
        return "ok", {"status": "rejected"}
    if r["requested_by"] not in repo.active_admins(c):
        return "stale", E("Sorğunu açan administrator artıq aktiv deyil: sorğu təsdiqlənmir")
    payload = json.loads(r["payload"])
    target = repo.user(c, r["user_id"]) if r["user_id"] else None
    if r["user_id"] and (not target or domain.frozen(target, repo.grants_of(c, target["id"])) != payload.get("_state")):
        return "stale", E("Sorğu açılandan sonra hesab dəyişib: sorğunu yenidən açın")
    if r["kind"] == "sso_settings" and (sso.settings(c) or {}) != payload["_state"].get("sso"):
        return "stale", E("Sorğu açılandan sonra vahid giriş ayarları dəyişib: sorğunu yenidən açın")
    result = ("link" if deliverable(target, t) else "shown") if r["kind"] == "temp_password" else "done"
    if not repo.decide_admin_request(c, rid, "approved", admin["id"], iso(t), (note or "").strip() or None, result):
        return "decided", E("Sorğu artıq bağlanıb")
    out = _carry_out(c, admin, r, target, payload, result, made)
    audit(c, admin["id"], "admin_request_approved", "admin_request", f"#{rid} · {r['kind']} · {result}")
    # the owner hears once: the directory tells the owner and the old address of a new address; the act itself tells of a
    # second factor reset, a shown temporary password and a provider identity (WALK-INT-4)
    told = r["kind"] in ("email_change", "mfa_reset", "sso_link") or (r["kind"] == "temp_password" and result == "shown")
    if target and not told:
        service.tell_owner(c, target["id"], r["kind"])
    return "ok", {"status": "approved", "result": result, **out}


def _carry_out(c, admin, r: dict, target, payload: dict, result: str, made: tuple[str, str] | None) -> dict:
    """The approved act, by the same code as the direct route of the demo; raises HTTPError when it can no longer be done."""
    from ..directory import service as directory              # here: the directory imports this module's service
    kind = r["kind"]
    if kind == "temp_password":
        if result == "link":
            repo.clear_password(c, target["id"])                # the old password stops working; the owner sets a new one
            repo.unlock(c, target)
            service.end_sessions(c, target["id"], "temp_password")   # with the push subscriptions (Task 50, SA-30)
            t = now()
            repo.queue_reset(c, target["id"], "admin", r["id"], iso(t), iso(t + timedelta(seconds=domain.RESET_TTL["admin"])), None)
            audit(c, admin["id"], "temp_password", "user", f"{target['username']} · link")
            _alert(c, admin, target, "temp_password", "info", "link")
            return {}
        password = service.issue_temporary(c, admin, target, made)
        _alert(c, admin, target, "temp_password_shown", "high")
        return {"username": target["username"], "password": password, "min_length": domain.MIN_ALONE}
    if kind == "mfa_reset":
        service.reset_second_factor(c, admin, target, r["reason"])
        _alert(c, admin, target, "mfa_reset", "info")
        return {}
    if kind == "sso_link":
        if not service.link_identity(c, admin, target, payload["iss"], payload["sub"], None, "admin"):
            raise HTTPError(409, "Bu identifikator və ya hesab artıq əlaqələndirilib")
        _alert(c, admin, target, "sso_link", "high")
        return {}
    if kind == "sso_settings":
        from ..tenant import service as tenant
        tenant.save(c, admin, "sso", payload["value"])
        integrity.alert(c, "sso_settings", "critical", actor_id=admin["id"], detail=str(payload["value"].get("issuer") or "")[:200])
        return {}
    if kind == "role_grant":
        try:
            repo.grant_role(c, target["id"], payload["role"], payload["scope_type"], payload["scope_id"], admin["id"])
        except sqlite3.IntegrityError:                         # granted in between
            raise HTTPError(409, "Bu rol artıq verilib") from None
        audit(c, admin["id"], "role_granted", "user",
              f"{target['username']} · {payload['role']} · {payload['scope_type'] or '-'}:{payload['scope_id'] or '-'}")
        _alert(c, admin, target, "staff_account", "info", f"role_grant · {payload['role']}", (payload["role"],))
        return {}
    if kind == "reactivate":
        status = directory.set_active(c, admin, "users", target["id"], True, approved=True)
    else:
        status, _ = directory.update(c, admin, "users", target["id"], {k: v for k, v in payload.items() if k != "_state"}, approved=True)
    if status != "ok":
        raise HTTPError(409, "Sorğu açılandan sonra hesab dəyişib: sorğunu yenidən açın")
    return {}


def cancel(c, admin, rid: int) -> tuple[str, object]:
    repo.begin(c)
    r = repo.admin_request(c, rid)
    if not r:
        return "missing", E("Sorğu tapılmadı")
    if r["requested_by"] != admin["id"]:
        return "own", E("Sorğunu yalnız onu açan administrator ləğv edir")
    if not repo.decide_admin_request(c, rid, "cancelled", admin["id"], iso(now()), None):
        return "decided", E("Sorğu artıq bağlanıb")
    audit(c, admin["id"], "admin_request_cancelled", "admin_request", f"#{rid} · {r['kind']}")
    return "ok", {"status": "cancelled"}


def expire(c) -> str:
    """The job ``admin_requests.expire``, hourly: a request nobody approved within a day expires; audited and alerted."""
    t = iso(now())
    n = 0
    for r in repo.stale_admin_requests(c, t):
        if repo.decide_admin_request(c, r["id"], "expired", None, t, None):
            _refused(c, r, None, "expired")
            n += 1
    return f"expired {n}"


def problems(c) -> dict[str, int]:
    """For ``manage.py status``: fewer than two active administrators leaves every staff request without an approver."""
    return {"active_admins": len(repo.active_admins(c))}


jobs.periodic("admin_requests.expire", timedelta(hours=1), expire)
