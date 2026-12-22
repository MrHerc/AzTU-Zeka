"""Integrity alerts and the grade ledger's anchors (Task 49, I-10, I-23, I-25; security amendments SA-06, SA-07, SA-13,
SA-27, SA-28, SA-29).

``alert`` records one broken rule of one actor in one course (the rules and their one severity: ``domain.RULES``). The
first one in an hour is a new row and the university-wide academic office is told, in the portal and by e-mail; later
ones that hour only count. A critical alert, one whose actor is the academic office itself, or one with nobody in the
office to tell also goes to leadership and the security contact (``ZEKA_SECURITY_CONTACT``): the administrator is never
the one told, it may be the one who acted. The message names the rule and the course's code only, never a score, a
student or a reason (e-mail and push leave the system, SA-28). A person gets at most ten alert e-mails an hour; the
rest of that hour arrives as one summary afterwards, a critical alert always on its own (SA-29). A high alert nobody
acknowledged within three days goes to leadership (``escalate``).

``observe`` reads the grade ledger's events as ``journal.service`` writes them (the same transaction) and raises the
rules decided by ``domain.event_alerts``: an administrator as the actor, a writer outside the course, many published
changes, a change at night, a final grade turned from fail to pass.

``anchor`` writes a root of the ledger (its last event's sequence number and MAC): to ``integrity_roots``, as one more
line of ``roots.jsonl`` in ``ZEKA_INTEGRITY_SINK`` (a file only ever appended to, each line carrying the SHA-256 of the
line before it), and by e-mail to the academic office and the security contact. ``daily_root`` is the job that writes
the day's root at 00:10, also on a day nothing changed: a root that did not arrive is the recipients' signal (SA-13). A
root that could not be e-mailed or written outside is audited and stays in the ops check until it is.
"""
from __future__ import annotations

import csv
import hashlib
import io
import ipaddress
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

from ...core import reqctx
from ...core.i18n import Lit, T3
from ...legacy.store import audit, iso, notify, now
from ..comms import service as comms
from . import domain, repo

SEVERITIES = domain.SEVERITIES
RULES = domain.TEXT
WRITES = domain.SCORE_WRITES | domain.MARK_WRITES          # the kinds whose writer must teach or cover the course
LINK = "/academic/integrity"
SINK_ENV = "ZEKA_INTEGRITY_SINK"
SINK_FILE = "roots.jsonl"
PAGE = 50


def alert(c, rule: str, severity: str | None = None, *, actor_id: int | None = None, course_id: int | None = None,
          subject_id: int | None = None, detail: str = "") -> int | None:
    """Record the alert in the caller's transaction; the new row's id, or None when it only counted one more. A rule has
    one severity (``domain.RULES``); a caller that names one names that one."""
    if rule not in domain.RULES or (severity is not None and severity != domain.severity(rule)):
        raise ValueError("unknown integrity rule or severity: " + rule + " " + str(severity))
    severity = domain.severity(rule)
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


def office_count(c) -> int:
    """The university-wide academic office accounts that hear of every alert (``manage.py status``, SA-27)."""
    return len(repo.holders(c, "academic_office"))


def _tell(c, rule: str, severity: str, actor_id: int | None, course_id: int | None):
    who, wide = recipients(c, severity, actor_id)
    code = repo.course_code(c, course_id) if course_id else None
    title = T3(RULES[rule])
    body = T3("Fənn: {code}", code=Lit(code)) if code else ""
    if who:
        notify(c, who, "integrity", title, body, LINK, email=False)
        hour = now().strftime("%Y-%m-%dT%H")
        mailed = [u for u in who if repo.mail_slot(c, u, hour, severity == "critical", domain.MAIL_PER_HOUR)]
        if mailed:
            comms.notify_email(c, mailed, "integrity", title, body, LINK)
    address = contact()
    if wide and address and repo.mail_slot(c, 0, now().strftime("%Y-%m-%dT%H"), severity == "critical", domain.MAIL_PER_HOUR):
        comms.queue_to(c, address, "integrity", "notification", {"title": title, "body": body, "link": LINK})


def observe(c, events: list[dict], outside: set) -> int:
    """The rules a request's ledger events break (``domain.event_alerts``), raised in the same transaction; the number
    raised. ``outside``: the (actor, course) pairs whose actor neither teaches nor covers the course (``journal``)."""
    people = [e for e in events if e.get("actor_id") is not None and e["kind"] not in domain.SYSTEM_KINDS]
    if not people:
        return 0
    t = now()
    actors = {e["actor_id"] for e in people}
    changers = {e["actor_id"] for e in people if e["kind"] in domain.PUBLISHED_CHANGE}
    first = min(e["seq"] for e in people)
    in_hour = {a: repo.changes_since(c, a, iso(t - timedelta(hours=1)), first, domain.PUBLISHED_CHANGE) for a in changers}
    found = domain.event_alerts(people, admins=repo.admins_among(c, actors), outside=outside, hour=t.hour, in_hour=in_hour)
    for x in found:
        alert(c, x["rule"], actor_id=x["actor_id"], course_id=x["course_id"], subject_id=x["subject_id"], detail=x["detail"])
    return len(found)


# ---------------------------------------------------------------- the academic office's screen (routes.py)
def alerts(c, state: str, page: int, severity: str | None = None, rule: str | None = None) -> dict:
    """The alerts, open ones first by severity (critical, high, info) then newest: ``{items, total, page, pages}``."""
    total = repo.count_alerts(c, state, severity, rule)
    items = repo.alerts(c, state, severity, rule, PAGE, (page - 1) * PAGE)
    for x in items:
        x["text"] = T3(RULES.get(x["rule"], x["rule"]))
        x["detail"] = Lit(x["detail"] or "")
        x["ack_note"] = Lit(x["ack_note"]) if x["ack_note"] else None
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // PAGE))}


def acknowledge(c, user, aid: int, note: str) -> tuple[str, object]:
    """('ok', alert) | ('missing'|'self'|'invalid'|'done', reason). The note is mandatory; nobody acknowledges an alert of
    their own act (SA-27); an alert is acknowledged once."""
    a = repo.alert(c, aid)
    if not a:
        return "missing", None
    if a["actor_id"] == user["id"]:
        return "self", None
    problem = domain.ack_problem(note)
    if problem:
        return "invalid", problem
    if not repo.ack(c, aid, user["id"], " ".join(note.split())[:1000], iso(now())):
        return "done", None
    audit(c, user["id"], "integrity_ack", "integrity_alert", f"#{aid} · {a['rule']}")
    return "ok", repo.alert(c, aid)


def escalate(c) -> str:
    """The job ``integrity.alerts`` (hourly): a high alert unacknowledged for three days goes to leadership, once; the
    alert e-mails held back in an hour go as one summary per person (SA-29)."""
    t = now()
    late = repo.due_escalations(c, iso(t - timedelta(days=domain.ESCALATE_DAYS)))
    leaders = repo.holders(c, "leader", unscoped=False)
    for a in late:
        who = [u for u in leaders if u != a["actor_id"]]
        if who:
            notify(c, who, "integrity", T3("{days} gündür cavabsız qalan xəbərdarlıq: {rule}", days=domain.ESCALATE_DAYS,
                                           rule=RULES.get(a["rule"], a["rule"])), "", LINK)
        repo.set_escalated(c, a["id"], iso(t))
    summaries = 0
    for m in repo.held_mail(c, t.strftime("%Y-%m-%dT%H")):
        title = T3("Bütövlük xəbərdarlıqları: e-poçtla göndərilməyən daha {n} xəbərdarlıq", n=m["held"])
        body = T3("{hour} saatında. Hamısı portaldadır.", hour=Lit(m["hour"].replace("T", " ") + ":00"))
        if m["user_id"]:
            comms.notify_email(c, [m["user_id"]], "integrity", title, body, LINK)
        elif contact():
            comms.queue_to(c, contact(), "integrity", "notification", {"title": title, "body": body, "link": LINK})
        repo.summary_sent(c, m["user_id"], m["hour"], iso(t))
        summaries += 1
    return f"escalated {len(late)} · summaries {summaries}"


def ledger(c, where: dict, page: int, with_context: bool) -> dict:
    """A page of the grade ledger: ``where`` the filters the route resolved and limited to the caller's scope;
    ``with_context`` adds the session, the request id and the client address (from the audit log), for ``integrity.read``
    only (SA-11, SA-18)."""
    total, items = repo.ledger(c, where, PAGE, (page - 1) * PAGE, with_context)
    for x in items:
        for k in ("old", "new"):
            x[k] = json.loads(x[k]) if x[k] and x[k][:1] in "{[" else x[k]
        x["reason"] = Lit(x["reason"]) if x["reason"] else None
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // PAGE))}


def roots(c, limit: int = 60) -> list[dict]:
    return repo.roots(c, limit)


def runs(c, limit: int = 30) -> list[dict]:
    out = repo.checks(c, limit)
    for x in out:
        x["summary"] = json.loads(x["summary"])
    return out


def run(c, rid: int) -> dict | None:
    x = repo.check(c, rid)
    if x:
        x["summary"], x["findings"] = json.loads(x["summary"]), json.loads(x["findings"])
    return x


def record_check(c, result: dict) -> int:
    """The nightly check's result (check.py): a row of ``integrity_checks`` and one alert per check that found something
    (the critical ones reach the academic office, leadership and the security contact, never an administrator)."""
    rid = repo.add_check(c, result)
    for name, part in result["checks"].items():
        if part["status"] == "findings":
            first = part["findings"][0]
            alert(c, f"check_{name}", detail=f"run #{rid} · {len(part['findings'])} · {first.get('problem', '')}"[:500])
    return rid                 # a recorded restore (result["restore"]) was told when it was recorded (manage.py integrity-restore)


def check_failed(c, ex: BaseException) -> None:
    """The nightly check could not finish (SA-13): one alert for a run of failures, open until someone acknowledges it;
    the job's own failure count and the 36-hour ops check tell the administrator."""
    if not repo.open_alert(c, "check_failed"):
        alert(c, "check_failed", detail=f"{type(ex).__name__}: {ex}"[:300])


# ---------------------------------------------------------------- the audit log's screen (r_admin.py, I-26, SA-30)
AUDIT_PAGE, AUDIT_CSV = 100, 10000
NAME = re.compile(r"^[a-z][a-z0-9_.:-]{0,63}$")
REQUEST_ID = re.compile(r"^[0-9a-f]{32}$|^(job|cli):[a-z0-9_.:-]{1,60}$")


def audit_filters(q: dict) -> dict:
    """The filters of a query string, each checked for its form (ValueError with the message): a person's id, an action
    or an object's name, a day range, a client address, a request id."""
    where: dict = {}
    if q.get("user"):
        if not q["user"].isdigit() or not 0 < int(q["user"]) < 2 ** 63:
            raise ValueError("Filtr düzgün deyil")
        where["user_id"] = int(q["user"])
    for k, col in (("action", "action"), ("object", "entity")):
        if q.get(k):
            if not NAME.match(q[k]):
                raise ValueError("Filtr düzgün deyil")
            where[col] = q[k]
    if q.get("ip"):
        try:
            where["ip"] = str(ipaddress.ip_address(q["ip"].strip()))
        except ValueError:
            raise ValueError("IP ünvanı düzgün deyil") from None
    if q.get("request"):
        if not REQUEST_ID.match(q["request"].strip()):
            raise ValueError("Sorğu ID-si düzgün deyil")
        where["request_id"] = q["request"].strip()
    for k, col in (("from", "since"), ("to", "until")):
        if q.get(k):
            try:
                d = date.fromisoformat(q[k])
            except ValueError:
                raise ValueError("Tarix düzgün deyil (İİİİ-AA-GG)") from None
            where[col] = (d if col == "since" else d + timedelta(days=1)).isoformat()
    return where


def audit_page(c, where: dict, page: int) -> dict:
    total, items = repo.audit_page(c, where, AUDIT_PAGE, (page - 1) * AUDIT_PAGE)
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // AUDIT_PAGE))}


def audit_csv(c, where: dict) -> str:
    from ..integration.domain import csv_cell
    _, items = repo.audit_page(c, where, AUDIT_CSV, 0)
    out = io.StringIO()
    w = csv.writer(out)
    cols = ("id", "ts", "user_id", "full_name", "role", "action", "entity", "detail", "ip", "session", "request_id")
    w.writerow(cols)
    w.writerows([[csv_cell(x.get(k)) for k in cols] for x in items])
    return out.getvalue()


# ---------------------------------------------------------------- the anchors (SA-06, SA-07, SA-13)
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


def sink_problem(folder: Path) -> str | None:
    """Why an outside folder may not take the ledger's roots or the audit copy (``core.ops.sink_problem``), or None. A
    folder others may read is still written to (each file is the owner's only): the ops check reports it."""
    from ...core import ops
    from ...legacy import store
    problem = ops.sink_problem(folder, store.DATA)
    return None if problem == "open" else problem


def last_line(path: Path) -> bytes:
    """The last line of a file (without reading it all), b"" for none."""
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            f.seek(max(0, size - 65536))
            return f.read().rstrip(b"\n").rsplit(b"\n", 1)[-1]
    except FileNotFoundError:
        return b""


def append_lines(path: Path, entries: list[dict]) -> bool:
    """More lines of a hash-chained JSONL file outside the database: opened for appending only, never through a link,
    owner-only; each line carries the SHA-256 of the line before it, so a line removed, changed or inserted shows. False
    when the folder is not fit (``sink_problem``) or the write fails."""
    if not entries:
        return True
    if sink_problem(path.parent) or path.is_symlink():
        return False
    try:
        prev, out = last_line(path), []
        for e in entries:
            line = json.dumps({**e, "prev": hashlib.sha256(prev).hexdigest()}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            out.append(line)
            prev = line.encode()
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as f:      # Windows too: a "\r" would break the next line's hash
            f.write("\n".join(out) + "\n")
        return True
    except OSError:
        return False


def _sink_line(entry: dict) -> bool:
    folder = sink()
    return bool(folder) and append_lines(folder / SINK_FILE, [entry])        # type: ignore[operator]


def _mail_root(c, r: dict) -> bool:
    """The root by e-mail to the university-wide academic office and the security contact; False when nobody got it."""
    from ...core import config, ops
    from ...legacy import store
    params = {"day": r["day"], "kind": r["kind"], "seq": r["seq"], "root": r["mac"],
              "guards": ops.sink_problems(store.DATA, config.prod())}     # SA-34: what is not kept outside, said every day
    sent = False
    for u in repo.emails(c, repo.holders(c, "academic_office")):
        sent = comms.queue_to(c, u["email"], "integrity", "integrity.root", params, user_id=u["id"]) or sent
    if contact():
        sent = comms.queue_to(c, contact(), "integrity", "integrity.root", params) or sent
    return sent


def anchor(c, kind: str, seq: int, mac: str) -> int:
    """A root of the ledger at this event: a row of ``integrity_roots`` and the e-mail (an outbox row), both in the act's
    own transaction. The line in the outside folder cannot be rolled back, so it is written only once that transaction
    committed (``sink_roots``: the request's ``after()``, the command, the start, else ``audit.export`` within 30 s)."""
    t = now()
    rid = repo.add_root(c, t.date().isoformat(), kind, seq, mac, iso(t))
    if _mail_root(c, {"day": t.date().isoformat(), "kind": kind, "seq": seq, "mac": mac}):
        repo.root_sent(c, rid, iso(t))
    x = reqctx.get()
    if x is not reqctx.SYSTEM:
        x.setdefault("roots", []).append(rid)
    return rid


def sink_roots(c, ids: list[int] | None = None) -> int:
    """The committed roots (these ``ids``, else every one) not yet in the outside folder, appended there. Each is claimed
    and written under the database's write lock, as ``anchor`` once did: a request, the job runner and another worker
    never append the same root twice nor chain two lines to one previous line."""
    if not sink():
        return 0
    n, own = 0, not c.in_transaction            # inside a caller's write the claim rides on its transaction
    for r in repo.unsunk(c, ids):
        if own:
            c.execute("BEGIN IMMEDIATE")
        try:
            done = repo.claim_sink(c, r["id"], iso(now())) and _sink_line({k: r[k] for k in ("day", "kind", "seq", "mac", "at")})
            if own:
                c.commit() if done else c.rollback()
            n += bool(done)
        except BaseException:
            if own:
                c.rollback()
            raise
    return n


def daily_root(c) -> str:
    """The job ``integrity.root`` (00:10): yesterday's root, the ledger's head now (also on a day nothing changed), and
    another try of every earlier root not yet e-mailed or written outside. Never silent: what is not delivered is
    audited, and the ops check reports it until it is (SA-13)."""
    head = repo.head(c)
    if head is None:
        return "no ledger"
    t = now()
    day = (t.date() - timedelta(days=1)).isoformat()
    made = repo.daily_root(c, day)
    if not made:
        made = repo.root(c, repo.add_root(c, day, "daily", head["seq"], head["mac"], iso(t)))
    failed = []
    for r in repo.undelivered(c):
        if not r["sink_at"] and _sink_line({k: r[k] for k in ("day", "kind", "seq", "mac", "at")}):
            repo.root_sunk(c, r["id"], iso(t))
        if not r["sent_at"] and _mail_root(c, r):
            repo.root_sent(c, r["id"], iso(t))
        again = repo.root(c, r["id"])
        if not (again["sent_at"] and again["sink_at"]):
            failed.append(f"#{r['id']} {r['kind']} {r['day']}: " + ", ".join(w for w, v in (("mail", again["sent_at"]), ("sink", again["sink_at"])) if not v))
    if failed:
        audit(c, None, "integrity_root_undelivered", "integrity_roots", "; ".join(failed)[:900])
    return f"{day} · seq {made['seq']} · undelivered {len(failed)}"
