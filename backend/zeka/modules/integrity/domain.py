"""The integrity alert rules (Task 49, I-23; security amendments SA-27, SA-28, SA-29). No I/O.

``RULES`` is every alert the system raises: its one severity and the text the academic office reads (never a score, a
student's name or a reason: an alert leaves the system by e-mail, SA-28). The rules that look at the grade ledger's
events as they are written are decided here from facts the service gathers (``event_alerts``); the others are raised
where their act happens (a closed statement's correction, an import, an administrators' request, a limit).

Severity: ``critical`` also tells leadership and the security contact at once; ``high`` goes to leadership when nobody
in the academic office acknowledged it within ``ESCALATE_DAYS``; ``info`` is a record the office reads.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from ...core.i18n import S_

INFO, HIGH, CRITICAL = "info", "high", "critical"
SEVERITIES = (INFO, HIGH, CRITICAL)

# rule -> (severity, what the academic office reads)
RULES: dict[str, tuple[str, str]] = {
    # the grade ledger's own events (event_alerts)
    "admin_actor": (CRITICAL, S_("Administrator akademik qeydə toxundu")),
    "out_of_scope": (HIGH, S_("Fənni və ya dərsi əhatəsinə daxil olmayan şəxs bal və ya davamiyyət yazdı")),
    "bulk": (HIGH, S_("Qısa müddətdə çox sayda dərc olunmuş bal dəyişdi")),
    "off_hours": (HIGH, S_("Dərc olunmuş bal gecə saatlarında (23:00–06:00) dəyişdi")),
    "f_to_pass": (HIGH, S_("Yekun qiymət «kəsr»dən keçid qiymətinə dəyişdi")),
    # closed statements, corrections, schemes and imports (journal, integration)
    "after_close": (HIGH, S_("Bağlanmış cədvələ və ya müddəti keçmiş cədvələ aid əməl")),
    "order_reuse": (HIGH, S_("Bir əmr çox sayda düzəlişin əsası olub")),
    "scheme_change": (HIGH, S_("Qiymətləndirmə sxemi dəyişdi")),
    "import_write": (INFO, S_("İdxal qiymət jurnalına yazdı")),
    "import_overwrite": (HIGH, S_("İdxal dərc olunmuş balın üzərinə yazdı")),
    "teacher_reassigned": (HIGH, S_("Semestr başlayandan sonra fənnin və ya tədris vahidinin müəllimi dəyişdi")),
    "unit_scope_changed": (HIGH, S_("Semestr başlayandan sonra tədris vahidinin qrupları, növü və ya fəallığı dəyişdi")),
    # accounts, limits and sessions (identity, directory, journal)
    "temp_password": (INFO, S_("Hesaba parol bərpası linki göndərildi")),
    "temp_password_shown": (HIGH, S_("Hesabın müvəqqəti parolu administratora göstərildi")),
    "oversight_account": (CRITICAL, S_("Tədris hissəsi, rəhbərlik və ya administrator hesabına giriş vasitəsi verildi və ya o dəyişdi")),
    "mfa_reset": (INFO, S_("Hesabın ikinci addımı sıfırlandı")),
    "sso_link": (HIGH, S_("Hesaba universitet hesabı (SSO) bağlandı")),
    "sso_settings": (CRITICAL, S_("Vahid giriş (SSO) ayarları dəyişdi")),
    "staff_account": (INFO, S_("İşçi hesabı yaradıldı və ya onun rolu, e-poçtu, kafedrası, statusu dəyişdi")),
    "student_accounts": (HIGH, S_("Bir saatda çox sayda tələbə hesabına giriş vasitəsi verildi")),
    "admin_request_refused": (INFO, S_("Administrator sorğusu rədd edildi və ya vaxtı keçdi")),
    "rate_limited": (HIGH, S_("Qiymət və ya davamiyyət yazılarının həddi aşıldı")),
    "session_anomaly_action": (HIGH, S_("Şəbəkəsi və ya brauzeri dəyişmiş sessiyada həssas əməliyyat")),
    "new_factor_action": (HIGH, S_("Yeni qoşulmuş ikinci addımla təsdiqlənmiş əməl")),
    "step_up_locked": (HIGH, S_("Təsdiq kodu dəfələrlə yanlış yazıldı: sessiya bitirildi")),
    "reset_flood": (HIGH, S_("Parol bərpası sorğularının ümumi həddi aşıldı")),
    "reset_burned": (HIGH, S_("Parol bərpası linki yanlış kodlarla etibarsız oldu")),
    # the ledger and the nightly check (check.py): never told to an administrator
    "ledger_missing": (CRITICAL, S_("Qiymət dəftəri yoxa çıxıb: qiymət yazıları dayandırılıb")),
    "check_chain": (CRITICAL, S_("Qiymət dəftərinin zənciri və ya qoruyucu triggerləri pozulub")),
    "check_roots": (CRITICAL, S_("Qiymət dəftəri göndərilmiş köklərlə uyğun gəlmir")),
    "check_state": (CRITICAL, S_("Bal, davamiyyət və ya yekun dəftərdə qeydi olmadan dəyişib")),
    "check_finals": (HIGH, S_("Yekun qiymət yenidən hesablananla və ya bağlanmış cədvəllə uyğun gəlmir")),
    "check_exams": (HIGH, S_("Jurnaldakı imtahan balı imtahanın öz jurnalı ilə uyğun gəlmir")),
    "check_documents": (HIGH, S_("QR-lı cədvəl və ya transkript indiki dəyərlərlə uyğun gəlmir")),
    "check_backup": (CRITICAL, S_("Ən son ehtiyat nüsxə canlı dəftərlə və ya bağlanmış cədvəllərlə uyğun gəlmir")),
    "check_failed": (HIGH, S_("Gecə bütövlük yoxlaması başa çatmadı")),
    "restore": (HIGH, S_("Baza ehtiyat nüsxədən bərpa olunub: dəftərin bir hissəsi itib")),
}
TEXT = {k: v[1] for k, v in RULES.items()}
CHECK_RULES = frozenset(k for k in RULES if k.startswith("check_") or k in ("ledger_missing", "restore"))

ESCALATE_DAYS = 3
MAIL_PER_HOUR = 10                     # SA-29: alert e-mails per recipient and hour; the rest go as one summary
BULK_REQUEST, BULK_HOUR = 20, 50       # decision 17: published scores changed in one request, or by one person in an hour
NIGHT_FROM, NIGHT_TO = 23, 6           # decision 17: the night, by the university's clock

# the ledger's kinds that change a published value (bulk, off_hours)
PUBLISHED_CHANGE = frozenset({"change", "regrade", "correct"})
# the kinds a person writes a cell with: who wrote it must teach or cover the course (out_of_scope)
SCORE_WRITES = frozenset({"draft", "publish", "change", "exam", "regrade"})
MARK_WRITES = frozenset({"attendance", "opening"})
# the kinds a recomputation writes after another act (a setting, a lesson, a syllabus)
RECOMPUTED = frozenset({"final", "final_drop"})
# the kinds no person writes (the ledger's start)
SYSTEM_KINDS = frozenset({"genesis", "baseline"})
# every kind of the ledger (journal.service writes them; the screen filters by them)
LEDGER_KINDS = ("genesis", "baseline", "draft", "publish", "change", "exam", "regrade", "import", "attendance", "excuse", "opening",
                "final", "final_drop", "scheme", "submit", "return", "close", "retake", "unlock", "lock", "correct", "term_close",
                "statement", "restore", "work")


def severity(rule: str) -> str:
    return RULES[rule][0]


def off_hours(hour: int) -> bool:
    return hour >= NIGHT_FROM or hour < NIGHT_TO


def bulk(in_request: int, in_hour: int) -> bool:
    return in_request >= BULK_REQUEST or in_hour >= BULK_HOUR


def passed(final: str | None) -> bool | None:
    """Whether a final grade as the ledger holds it (canonical JSON) passed; None when there is none."""
    if not final:
        return None
    try:
        return bool(json.loads(final).get("passed"))
    except (ValueError, AttributeError):
        return None


def f_to_pass(old: str | None, new: str | None) -> bool:
    return passed(old) is False and passed(new) is True


def teacher_reassigned(term_started: bool, old_teacher, new_teacher) -> bool:
    """A course's or a unit's teacher changed once its term's teaching began (N6: another account then writes the scores)."""
    return term_started and old_teacher != new_teacher


def event_alerts(events: list[dict], *, admins: set, outside: set, hour: int, in_hour: dict) -> list[dict]:
    """The alerts a batch of ledger events of one request raises: ``admins`` the actors holding the administrator's role,
    ``outside`` the (actor, course) pairs whose actor neither teaches nor covers the course, ``hour`` the local hour,
    ``in_hour`` each actor's published changes in the hour before this request. One alert per rule, actor and course."""
    out: dict[tuple, dict] = {}

    def add(rule: str, ev: dict, detail: str):
        key = (rule, ev.get("actor_id"), ev.get("course_id"))
        if key in out:
            out[key]["n"] += 1
        else:
            out[key] = {"rule": rule, "actor_id": ev.get("actor_id"), "course_id": ev.get("course_id"), "subject_id": ev.get("user_id"),
                        "detail": detail, "n": 1}

    changed: dict = {}
    for ev in events:
        actor, kind = ev.get("actor_id"), ev["kind"]
        if kind in SYSTEM_KINDS:
            continue
        if actor in admins:
            if kind in RECOMPUTED and ("admin_actor", actor, ev.get("course_id")) not in out:
                # final grades an administrator's act moved (a setting, a cancelled lesson): one alert an hour across the
                # courses, its count the courses, not one critical e-mail per course (Task 49 review)
                add("admin_actor", {**ev, "course_id": None}, kind)
            else:
                add("admin_actor", ev, kind)
        elif actor is not None and kind in (SCORE_WRITES | MARK_WRITES) and (actor, ev.get("course_id")) in outside:
            add("out_of_scope", ev, kind)
        if kind in PUBLISHED_CHANGE:
            changed.setdefault(actor, []).append(ev)
            if off_hours(hour):
                add("off_hours", ev, f"{kind} · {hour:02d}:00")
        if kind == "final" and f_to_pass(ev.get("old"), ev.get("new")):
            add("f_to_pass", ev, "final")
    for actor, evs in changed.items():
        if actor is not None and bulk(len(evs), in_hour.get(actor, 0) + len(evs)):
            add("bulk", evs[0], f"{len(evs)} · {in_hour.get(actor, 0) + len(evs)}/h")
    return [{**v, "detail": f"{v['detail']} · ×{v['n']}" if v["n"] > 1 else v["detail"]} for v in out.values()]


def due_escalation(first_at: str, now: datetime) -> bool:
    return datetime.fromisoformat(first_at) <= now - timedelta(days=ESCALATE_DAYS)


def ack_problem(note: str):
    """None when the acknowledgement's note says something (a note is mandatory: what was found and done)."""
    return None if len(" ".join((note or "").split())) >= 10 else S_("Qeyd yazın: nə yoxlandı və nə edildi (ən azı 10 simvol)")
