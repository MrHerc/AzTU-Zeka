"""Integrity alerts and the grade ledger's anchors (Task 49, I-10; security amendments SA-06, SA-27, SA-28).

``alert`` records one broken rule of one actor in one course. The first one in an hour is a new row and the
university-wide academic office is told, in the portal and by e-mail; later ones that hour only count. A critical
alert, one whose actor is the academic office itself, or one with nobody in the office to tell also goes to leadership
and the security contact (``ZEKA_SECURITY_CONTACT``): the administrator is never the one told, it may be the one who
acted. The message names the rule and the course's code only, never a score, a student or a reason (e-mail and push
leave the system, SA-28).

``anchor`` writes a root of the ledger (its last event's sequence number and MAC): to ``integrity_roots`` and, when
``ZEKA_INTEGRITY_SINK`` names a folder, as one more line of its ``roots.jsonl``, a file only ever appended to whose
each line carries the SHA-256 of the line before it.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from ...core import reqctx
from ...core.i18n import Lit, S_, T3
from ...legacy.store import iso, notify, now
from ..comms import service as comms
from . import repo

SEVERITIES = ("info", "high", "critical")
RULES = {
    "ledger_missing": S_("Qiymət dəftəri yoxa çıxıb: qiymət yazıları dayandırılıb"),
    "admin_actor": S_("Administrator akademik qeydə toxundu"),
    "new_factor_action": S_("Yeni qoşulmuş ikinci addımla təsdiqlənmiş əməl"),
    "step_up_locked": S_("Təsdiq kodu dəfələrlə yanlış yazıldı: sessiya bitirildi"),
    # Task 49, B2: closed statements, corrections, schemes and imports
    "after_close": S_("Bağlanmış cədvələ və ya müddəti keçmiş cədvələ aid əməl"),
    "order_reuse": S_("Bir əmr çox sayda düzəlişin əsası olub"),
    "scheme_change": S_("Qiymətləndirmə sxemi dəyişdi"),
    "import_write": S_("İdxal qiymət jurnalına yazdı"),
    "import_overwrite": S_("İdxal dərc olunmuş balın üzərinə yazdı"),
    # Task 49, B3: accounts, limits and sessions
    "temp_password": S_("Hesaba parol bərpası linki göndərildi"),
    "temp_password_shown": S_("Hesabın müvəqqəti parolu administratora göstərildi"),
    "oversight_account": S_("Tədris hissəsi, rəhbərlik və ya administrator hesabına giriş vasitəsi verildi və ya o dəyişdi"),
    "mfa_reset": S_("Hesabın ikinci addımı sıfırlandı"),
    "sso_link": S_("Hesaba universitet hesabı (SSO) bağlandı"),
    "sso_settings": S_("Vahid giriş (SSO) ayarları dəyişdi"),
    "staff_account": S_("İşçi hesabı yaradıldı və ya onun rolu, e-poçtu, kafedrası, statusu dəyişdi"),
    "student_accounts": S_("Bir saatda çox sayda tələbə hesabına giriş vasitəsi verildi"),
    "admin_request_refused": S_("Administrator sorğusu rədd edildi və ya vaxtı keçdi"),
    "rate_limited": S_("Qiymət və ya davamiyyət yazılarının həddi aşıldı"),
    "session_anomaly_action": S_("Şəbəkəsi və ya brauzeri dəyişmiş sessiyada həssas əməliyyat"),
    "reset_flood": S_("Parol bərpası sorğularının ümumi həddi aşıldı"),
    "reset_burned": S_("Parol bərpası linki yanlış kodlarla etibarsız oldu"),
}
LINK = "/academic/integrity"
SINK_ENV = "ZEKA_INTEGRITY_SINK"
SINK_FILE = "roots.jsonl"


def alert(c, rule: str, severity: str, *, actor_id: int | None = None, course_id: int | None = None, subject_id: int | None = None,
          detail: str = "") -> int | None:
    """Record the alert in the caller's transaction; the new row's id, or None when it only counted one more."""
    if rule not in RULES or severity not in SEVERITIES:
        raise ValueError("unknown integrity rule or severity: " + rule + " " + severity)
    t = now()
    if repo.bump(c, rule, actor_id, course_id, t.strftime("%Y-%m-%dT%H"), iso(t)):
        return None
    aid = repo.add(c, {"rule": rule, "severity": severity, "actor_id": actor_id, "course_id": course_id, "subject_id": subject_id,
                       "detail": (detail or "")[:500], "hour": t.strftime("%Y-%m-%dT%H"), "at": iso(t),
                       "request_id": reqctx.get()["request_id"]})
    _tell(c, rule, severity, actor_id, course_id)
    return aid


def recipients(c, severity: str, actor_id: int | None) -> tuple[list[int], bool]:
    """(who is told in the portal, whether leadership and the security contact are told too)."""
    office = repo.holders(c, "academic_office")
    who = [u for u in office if u != actor_id]
    wide = severity == "critical" or actor_id in office or not who
    if wide:
        who += [u for u in repo.holders(c, "leader", unscoped=False) if u != actor_id and u not in who]
    return who, wide


def _tell(c, rule: str, severity: str, actor_id: int | None, course_id: int | None):
    who, wide = recipients(c, severity, actor_id)
    code = repo.course_code(c, course_id) if course_id else None
    title = T3(RULES[rule])
    body = T3("Fənn: {code}", code=Lit(code)) if code else ""
    if who:
        notify(c, who, "integrity", title, body, LINK)
    address = contact()
    if wide and address:
        comms.queue_to(c, address, "integrity", "notification", {"title": title, "body": body, "link": LINK})


def contact() -> str:
    """The security contact's e-mail address from ``ZEKA_SECURITY_CONTACT`` (``mailto:`` or a bare address), or ""."""
    v = os.environ.get("ZEKA_SECURITY_CONTACT", "").strip()
    v = v[7:] if v.lower().startswith("mailto:") else v
    return v if "@" in v and not v.startswith(("http:", "https:")) else ""


def sink() -> Path | None:
    v = os.environ.get(SINK_ENV, "").strip()
    return Path(v) if v else None


def sink_has_roots() -> bool:
    """Whether the outside folder already holds a root: a database whose ledger is empty then lost it (SA-06)."""
    folder = sink()
    try:
        return bool(folder) and (folder / SINK_FILE).stat().st_size > 0      # type: ignore[operator]
    except OSError:
        return False


def _sink_line(entry: dict) -> bool:
    """Append one root to the outside file (O_APPEND, never following a link); False when there is no folder or it fails."""
    folder = sink()
    if not folder:
        return False
    path = folder / SINK_FILE
    try:
        last = path.read_bytes().rstrip(b"\n").rsplit(b"\n", 1)[-1] if path.exists() else b""
        line = json.dumps({**entry, "prev": hashlib.sha256(last).hexdigest()}, sort_keys=True, separators=(",", ":")) + "\n"
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(line)
        return True
    except OSError:
        return False


def anchor(c, kind: str, seq: int, mac: str) -> int:
    """A root of the ledger at this event: a row of ``integrity_roots`` and, when set, a line in the outside folder."""
    t = now()
    rid = repo.add_root(c, t.date().isoformat(), kind, seq, mac, iso(t))
    if _sink_line({"day": t.date().isoformat(), "kind": kind, "seq": seq, "mac": mac, "at": iso(t)}):
        repo.root_sunk(c, rid, iso(t))
    return rid
