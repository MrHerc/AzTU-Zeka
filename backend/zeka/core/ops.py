"""The single server's warning signs (docs/runbooks/backup.md, "Xəbərdarlıqlar"): the newest backup older than its
allowed age, too little free disk, a periodic job that failed again and again, a job runner whose lease ran out, a
published syllabus whose seal failed (SA-4: its print or public check audits it as ``syllabus_integrity``), and the
push channel (Task 50, docs/runbooks/push.md): a VAPID key that cannot be read, or push services refusing our requests.

``checks`` only reads: the hourly job ``ops.check`` (legacy/periodic.py) tells the administrators of each problem, the
admin's status page shows the list, and ``manage.py jobs check`` runs it from the host's cron, so a dead runner (which
also stops the e-mail outbox) is still reported there. Limits are environment settings with defaults:

    ZEKA_ALERT_BACKUP_HOURS   26   the newest backup set may be this old (2 with hourly backups)
    ZEKA_ALERT_DISK_PCT       20   free space of the data and backup disks below this percentage
    ZEKA_ALERT_JOB_FAILS      3    a job's failures in a row since its last success
    ZEKA_ALERT_LEASE_MINUTES  10   minutes since the runner's lease ran out (it renews it every 30 s)

No path, file name or host name leaves this module: the admin's page must not reveal the host's layout.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from . import backup, clock, config, jobs

ROOT = Path(__file__).resolve().parents[3]          # backend/zeka/core/ -> repo


def limit(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "") or default)
    except ValueError:
        return default
    return v if v > 0 else default


def backup_dir() -> Path:
    return Path(os.environ.get("BACKUP_DIR") or ROOT / "backups")          # the default of manage.py backup --dest


def _backup(now_local: datetime) -> dict:
    hours = limit("ZEKA_ALERT_BACKUP_HOURS", 26)
    try:
        found = backup.sets(backup_dir()) if backup_dir().is_dir() else {}
    except OSError:                                  # an unreadable folder counts as no backup, never as a failed page
        found = {}
    if not found:                                    # a demo without backups has nothing to warn about; prod must have one
        return {"key": "backup", "ok": False if config.prod() else None, "newest": None, "age_h": None, "limit": hours}
    newest = max(found)
    age = round((now_local - newest).total_seconds() / 3600, 1)
    return {"key": "backup", "ok": age <= hours, "newest": newest.isoformat(timespec="minutes"), "age_h": age, "limit": hours}


def _disk(data: Path) -> dict:
    pct = limit("ZEKA_ALERT_DISK_PCT", 20)
    seen, worst = set(), None
    for p in (data, backup_dir()):
        try:
            dev = p.stat().st_dev
            if dev in seen:
                continue
            seen.add(dev)
            u = shutil.disk_usage(p)
        except OSError:
            continue
        free = {"free_pct": round(100 * u.free / u.total, 1), "free_gb": round(u.free / 2**30, 1)}
        if worst is None or free["free_pct"] < worst["free_pct"]:
            worst = free
    if worst is None:
        return {"key": "disk", "ok": None, "free_pct": None, "free_gb": None, "limit": pct}
    return {"key": "disk", "ok": worst["free_pct"] >= pct, **worst, "limit": pct}


def _jobs(c: sqlite3.Connection) -> dict:
    n = int(limit("ZEKA_ALERT_JOB_FAILS", 3))
    failing = []
    for name in sorted(jobs.REGISTRY):
        last_ok = c.execute("SELECT MAX(started_at) FROM job_runs WHERE name=? AND status='ok'", (name,)).fetchone()[0]
        fails = c.execute("SELECT COUNT(*) FROM job_runs WHERE name=? AND status='error' AND started_at>?", (name, last_ok or "")).fetchone()[0]
        if fails >= n:
            failing.append({"name": name, "fails": fails})
    return {"key": "jobs", "ok": not failing, "failing": failing, "limit": n}


def _runner(c: sqlite3.Connection, now: datetime) -> dict:
    minutes = limit("ZEKA_ALERT_LEASE_MINUTES", 10)
    if os.environ.get("ZEKA_JOBS") == "0":          # the runner is turned off on purpose (tests, a cron-only setup)
        return {"key": "runner", "ok": None, "expired_min": None, "limit": minutes}
    r = c.execute("SELECT expires_at FROM job_lease WHERE name=?", (jobs.LEASE,)).fetchone()
    if r is None:
        return {"key": "runner", "ok": False, "expired_min": None, "limit": minutes}
    late = (now - datetime.fromisoformat(r[0])).total_seconds() / 60
    return {"key": "runner", "ok": late <= minutes, "expired_min": max(0, round(late)), "limit": minutes}


SEAL_SHOWN = 20


def _seal(c: sqlite3.Connection, now_local: datetime) -> dict:
    """The published syllabi whose recomputed digest did not match in the last day (SYL-R5): the page that found it
    audits it once a day per version, this tells the operators. ``versions``: their course code and version, no text."""
    since = (now_local - timedelta(days=1)).isoformat(timespec="seconds")
    found = [r[0] for r in c.execute("SELECT DISTINCT detail FROM audit WHERE ts>=? AND action='syllabus_integrity' ORDER BY detail LIMIT ?",
                                     (since, SEAL_SHOWN))]
    return {"key": "seal", "ok": not found, "versions": found}


def sink_problem(folder: Path, data: Path) -> str | None:
    """Why a folder outside the database may not take the ledger's roots or the audit copy (Task 49, SA-30, SA-34), or
    None: a real folder (a symbolic link could lead the lines into another file), outside the data directory (whose
    backups and disk it would share), not readable by other users."""
    try:
        if folder.is_symlink():
            return "symlink"
        if not folder.is_dir():
            return "missing"
        real, d = folder.resolve(), data.resolve()
        if real == d or d in real.parents:
            return "inside_data"
        if os.name == "posix" and folder.stat().st_mode & 0o077:
            return "open"
    except OSError:
        return "missing"
    return None


def sink_problems(data: Path, prod: bool) -> list[str]:
    """The outside folders' problems (``sink_unset``, ``audit_sink_symlink``...): unset counts in prod only. The ops check
    and the daily root's e-mail to the security contact name them (SA-34)."""
    found = []
    for env, name in (("ZEKA_INTEGRITY_SINK", "sink"), ("ZEKA_AUDIT_SINK", "audit_sink")):
        folder = os.environ.get(env, "").strip()
        problem = sink_problem(Path(folder), data) if folder else ("unset" if prod else None)
        if problem:
            found.append(f"{name}_{problem}")
    return found


STALE_INTEGRITY = 36 * 3600            # SA-13: the check and the root run daily; a day and a half without one is a problem


def _since_ok(c: sqlite3.Connection, name: str, now: datetime) -> float | None:
    last = c.execute("SELECT MAX(started_at) FROM job_runs WHERE name=? AND status='ok'", (name,)).fetchone()[0]
    return None if last is None else (now - datetime.fromisoformat(last)).total_seconds()


def _integrity(c: sqlite3.Connection, data: Path, now: datetime) -> dict:
    """Task 49 (I-27; SA-13, SA-34): what keeps the grade ledger's evidence outside the reach of one person. Prod: the key
    (owner-only, outside the data directory), the database file (0600 or 0640), both outside folders and e-mail set, the
    job runner on, the nightly check and the daily root run within 36 hours, every root e-mailed and written outside
    within two hours. Either mode: an outside folder that is set must be fit to write to."""
    from . import ledger, mail
    found: list[str] = []
    prod = config.prod()
    key = os.environ.get(ledger.ENV, "").strip()
    if prod and (not key or ledger.problems(Path(key), data)):
        found.append("key")
    db = data / "campus.db"
    if prod and os.name == "posix" and db.exists() and db.stat().st_mode & 0o137:
        found.append("db_mode")
    found += sink_problems(data, prod)
    try:
        relay = mail.settings()
    except mail.MailConfigError:
        relay = None
    if prod and not relay:
        found.append("smtp")
    if prod and os.environ.get("ZEKA_JOBS") == "0":
        found.append("jobs_off")
    for job, name in (("integrity.check", "check_old"), ("integrity.root", "root_old")):
        age = _since_ok(c, job, now)
        if (age is None and prod) or (age is not None and age > STALE_INTEGRITY):
            found.append(name)
    if prod and c.execute("SELECT COUNT(*) FROM integrity_roots WHERE (sent_at IS NULL OR sink_at IS NULL) AND at<?",
                          ((now.astimezone(clock.zone()) - timedelta(hours=2)).replace(tzinfo=None).isoformat(timespec="seconds"),)).fetchone()[0]:
        found.append("undelivered")
    return {"key": "integrity", "ok": not found, "problems": found}


def _push(c: sqlite3.Connection, now: datetime) -> dict:
    """The key's state as the last start recorded it (comms.ensure_key), and the pushes a push service refused in the last
    day as malformed or unauthorised (400, 401, 403, 413): our request is wrong, a retry will not help."""
    try:
        r = c.execute("SELECT value FROM settings WHERE key='push_key'").fetchone()
        state = json.loads(r[0]) if r else {}
        rejected = c.execute("SELECT COUNT(*) FROM push_outbox WHERE status='failed' AND last_status IN (400, 401, 403, 413) AND created_at>=?",
                             ((now - timedelta(days=1)).isoformat(timespec="seconds"),)).fetchone()[0]
    except (sqlite3.OperationalError, ValueError):        # a database older than the push channel: nothing to check
        return {"key": "push", "ok": None, "key_ok": None, "rejected": None}
    key_ok = state.get("ok") if isinstance(state, dict) else None
    if key_ok is None and not rejected:
        return {"key": "push", "ok": None, "key_ok": None, "rejected": 0}
    return {"key": "push", "ok": key_ok is not False and not rejected, "key_ok": key_ok, "rejected": rejected}


def checks(c: sqlite3.Connection, data: Path) -> list[dict]:
    """Each check: ``ok`` True (fine), False (a problem) or None (nothing to check here), its measured value and limit."""
    local = clock.local()
    return [_backup(local), _disk(data), _jobs(c), _runner(c, clock.now()), _seal(c, local), _integrity(c, data, clock.now()),
            _push(c, clock.now())]


def problems(c: sqlite3.Connection, data: Path) -> list[dict]:
    return [x for x in checks(c, data) if x["ok"] is False]
