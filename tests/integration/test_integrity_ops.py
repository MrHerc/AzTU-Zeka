"""Who can reach the grade ledger's evidence (Task 49, I-27; SA-12, SA-13, SA-34): in prod the ops check reports a key
inside the data directory or readable by others, a database file others may read, a missing or unfit outside folder, no
e-mail, the job runner off, a nightly check or a root older than 36 hours and a root not delivered; each problem once a
day. The reading commands open the database read-only. A restore from a backup is recorded, and the check then lists
the lost range apart instead of failing on it."""
import os
import sqlite3
from datetime import timedelta

import pytest

import manage
from zeka.core import clock, config, ledger, ops
from zeka.legacy import periodic, store
from zeka.modules.integrity import check
from zeka.modules.integrity import service as integrity
from zeka.modules.journal import service as journal

POSIX = pytest.mark.skipif(os.name != "posix", reason="file modes")


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture
def healthy(app_db, tmp_path, monkeypatch):
    """A prod setting with nothing wrong: the key outside the data (0600), both outside folders (0700), e-mail, both
    nightly jobs run an hour ago, every root delivered; the database file 0600."""
    monkeypatch.setattr(config, "MODE", "prod")
    key = tmp_path / "keys" / "integrity.key"
    key.parent.mkdir()
    key.write_text((store.DATA / ledger.DEMO_NAME).read_text().replace(ledger.DEMO_MARK, "# test"))
    key.chmod(0o600)
    for env, name in (("ZEKA_INTEGRITY_SINK", "roots"), ("ZEKA_AUDIT_SINK", "audit")):
        (tmp_path / name).mkdir(mode=0o700)
        monkeypatch.setenv(env, str(tmp_path / name))
    monkeypatch.setenv(ledger.ENV, str(key))
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.delenv("ZEKA_JOBS", raising=False)
    src, path = store.connect(), tmp_path / "ops.db"
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    at = (clock.now() - timedelta(hours=1)).isoformat(timespec="seconds")
    for name in ("integrity.check", "integrity.root"):
        c.execute("INSERT INTO job_runs(name, started_at, finished_at, status) VALUES(?, ?, ?, 'ok')", (name, at, at))
    c.execute("UPDATE integrity_roots SET sent_at=COALESCE(sent_at, at), sink_at=COALESCE(sink_at, at)")
    c.commit()
    store.DB_PATH.chmod(0o600)
    yield c
    c.close()


def integrity_problems(c) -> list[str]:
    return next(x for x in ops.checks(c, store.DATA) if x["key"] == "integrity")["problems"]


def test_a_healthy_prod_setting_has_no_integrity_problem(healthy):
    assert integrity_problems(healthy) == []


@POSIX
def test_the_key_inside_the_data_or_open_to_others_and_an_open_database_file_are_problems(healthy, monkeypatch, tmp_path):
    monkeypatch.setenv(ledger.ENV, str(store.DATA / ledger.DEMO_NAME))
    assert integrity_problems(healthy) == ["key"]
    key = tmp_path / "keys" / "integrity.key"
    monkeypatch.setenv(ledger.ENV, str(key))
    key.chmod(0o644)
    assert integrity_problems(healthy) == ["key"]
    key.chmod(0o600)
    store.DB_PATH.chmod(0o644)
    try:
        assert integrity_problems(healthy) == ["db_mode"]
        store.DB_PATH.chmod(0o640)
        assert integrity_problems(healthy) == [], "0640 lets the backup group read it"
    finally:
        store.DB_PATH.chmod(0o600)


def test_missing_or_unfit_outside_folders_no_mail_and_no_runner_are_problems(healthy, monkeypatch, tmp_path):
    monkeypatch.delenv("ZEKA_INTEGRITY_SINK")
    monkeypatch.setenv("ZEKA_AUDIT_SINK", str(store.DATA))
    monkeypatch.delenv("ZEKA_SMTP_HOST")
    monkeypatch.setenv("ZEKA_JOBS", "0")
    assert integrity_problems(healthy) == ["sink_unset", "audit_sink_inside_data", "smtp", "jobs_off"]
    open_ = tmp_path / "open"
    open_.mkdir(mode=0o755)
    open_.chmod(0o755)
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(open_))
    if os.name == "posix":
        assert "sink_open" in integrity_problems(healthy)


def test_a_check_or_root_older_than_36_hours_and_an_undelivered_root_are_problems(healthy, monkeypatch):
    later = clock.now() + timedelta(hours=36)
    monkeypatch.setattr(clock, "now", lambda: later)
    assert integrity_problems(healthy) == ["check_old", "root_old"]
    monkeypatch.setattr(clock, "now", lambda: later - timedelta(hours=34))
    healthy.execute("INSERT INTO integrity_roots(day, kind, seq, mac, at) VALUES('2026-11-18', 'close', 1, 'x', ?)",
                    (store.iso(store.now() - timedelta(hours=3)),))
    healthy.commit()
    assert integrity_problems(healthy) == ["undelivered"], "never silent: a root not e-mailed or not outside"


def test_each_problem_is_told_to_the_administrators_once_a_day(healthy, monkeypatch):
    monkeypatch.delenv("ZEKA_SMTP_HOST")
    monkeypatch.setattr(ops, "_backup", lambda now: {"key": "backup", "ok": True})
    monkeypatch.setattr(ops, "_disk", lambda data: {"key": "disk", "ok": True})
    monkeypatch.setattr(ops, "_runner", lambda c, now: {"key": "runner", "ok": True})
    assert periodic.ops_check(healthy).startswith("problems 1 · told 1 · integrity")
    assert periodic.ops_check(healthy).startswith("problems 1 · told 0"), "once a day"
    title = healthy.execute("SELECT title FROM notifications WHERE kind='ops' ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert "smtp" in title and str(store.DATA) not in title


def test_status_reports_the_ledger_s_guards_reading_only(app_db, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(store, "init", lambda *a, **k: pytest.fail("status must not run store.init()"))
    assert manage.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "grade ledger: ok" in out and "pending: -" in out
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "none.db")
    assert manage.main(["status"]) == 0 and not (tmp_path / "none.db").exists(), "a missing database is reported, never made"
    assert "applied: -" in capsys.readouterr().out
    assert manage.main(["jobs", "status"]) == 2 and not (tmp_path / "none.db").exists()


def test_status_in_prod_names_the_missing_guards_and_the_alert_recipients(healthy, monkeypatch, capsys):
    """SA-34: a prod server without its outside folders starts, but its status says so; SA-27: who hears of the alerts."""
    monkeypatch.delenv("ZEKA_INTEGRITY_SINK")
    monkeypatch.delenv("ZEKA_AUDIT_SINK")
    assert manage.main(["status"]) == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if x.startswith("grade ledger: "))
    assert "WARNING" in line and "sink_unset" in line and "audit_sink_unset" in line, line
    assert "alert recipients (university-wide academic office): " in out and "recipients (university-wide academic office): 0" not in out


def test_jobs_status_and_export_read_only(app_db, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(store, "init", lambda *a, **k: pytest.fail("jobs status must not run store.init()"))
    writes = []
    real = store.connect_ro

    def ro(path=None, immutable=False):
        c = real(path, immutable)
        writes.append(c)
        return c
    monkeypatch.setattr(store, "connect_ro", ro)
    assert manage.main(["jobs", "status"]) == 0 and writes
    before = q("SELECT COUNT(*) n FROM audit WHERE action='export'")[0]["n"]
    assert manage.main(["export", "--kind", "grades", "--out", str(tmp_path / "g.csv")]) == 0
    assert q("SELECT COUNT(*) n FROM audit WHERE action='export'")[0]["n"] == before + 1, "the export's own audit row is written"
    assert len(writes) == 2


# ---------------------------------------------------------------- SA-12: a restore from a backup
@pytest.fixture
def restored(app_db, tmp_path, monkeypatch):
    """A copy of the database that got three more events and their root outside, then was put back to the moment before
    them (as a restore of the earlier backup would): its roots table is the backup's, the outside file is not."""
    sink = tmp_path / "roots"
    sink.mkdir(mode=0o700)
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(sink))
    src, path = store.connect(), tmp_path / "restored.db"
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    head = c.execute("SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1").fetchone()
    integrity.anchor(c, "daily", head["seq"], head["mac"])
    roots_before = c.execute("SELECT MAX(id) FROM integrity_roots").fetchone()[0]
    teacher = q("SELECT id FROM users WHERE username='teacher'")
    tid = teacher[0]["id"] if teacher else q("SELECT id FROM users WHERE role='teacher' ORDER BY id LIMIT 1")[0]["id"]
    for n in range(3):
        journal._events(c, [{"kind": "scheme", "component": "probe", "by": tid, "new": f'{{"n":{n}}}'}])
    h = c.execute("SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1").fetchone()
    integrity.anchor(c, "close", h["seq"], h["mac"])
    c.commit()
    integrity.sink_roots(c)                         # the committed roots outside (the request's after() does it in the app)
    guards = [dict(r) for r in c.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name IN ('grade_events','integrity_roots')")]
    for g in guards:
        c.execute(f'DROP TRIGGER "{g["name"]}"')
    c.execute("DELETE FROM grade_events WHERE seq>?", (head["seq"],))
    c.execute("DELETE FROM integrity_roots WHERE id>?", (roots_before,))
    for g in guards:
        c.execute(g["sql"])
    c.commit()
    c.close()
    monkeypatch.setattr(store, "DB_PATH", path)
    return {"head": head["seq"], "lost_to": h["seq"], "sink": sink, "path": path}


def test_a_cut_chain_fails_until_the_restore_is_recorded_then_shows_the_lost_range_apart(restored, capsys):
    assert manage.main(["integrity-check"]) == 1
    assert "beyond_head" in capsys.readouterr().out
    assert manage.main(["integrity-restore", "--by", "tedris", "--reason", "qısa"]) == 2
    assert manage.main(["integrity-restore", "--by", "tedris", "--reason", "Disk xarab oldu: dünənki ehtiyat nüsxədən bərpa"]) == 0
    assert f"continues from seq {restored['head']}" in capsys.readouterr().out
    c = store.connect()
    try:
        ev = store.row(c, "SELECT * FROM grade_events ORDER BY seq DESC LIMIT 1")
        alert = store.row(c, "SELECT * FROM integrity_alerts WHERE rule='restore' ORDER BY id DESC LIMIT 1")
    finally:
        c.close()
    assert ev["kind"] == "restore" and ev["reason"].startswith("Disk xarab") and ev["ref"].startswith("restore:")
    assert alert and alert["severity"] == "high" and f"lost to seq {restored['lost_to']}" in alert["detail"]
    assert manage.main(["integrity-check"]) == 0
    out = capsys.readouterr().out
    assert "CLEAN" in out and f"RESTORE recorded at seq {ev['seq']}" in out
    c = store.connect()
    try:
        r = check.run(c)
    finally:
        c.close()
    assert r["restore"] and r["restore"][0]["from_seq"] == restored["head"] and r["restore"][0]["lost"] >= 1
    assert manage.main(["integrity-restore", "--by", "tedris", "--reason", "İkinci dəfə yazmağa cəhd"]) == 0
    assert "nothing to record" in capsys.readouterr().out


def test_a_root_below_the_head_that_differs_is_no_restore_and_is_refused(restored, capsys):
    lines = (restored["sink"] / "roots.jsonl").read_text().splitlines()
    integrity.append_lines(restored["sink"] / "roots.jsonl", [{"day": "2026-11-19", "kind": "daily", "seq": 1, "mac": "a" * 64,
                                                               "at": "2026-11-19T00:10:00"}])
    assert len((restored["sink"] / "roots.jsonl").read_text().splitlines()) == len(lines) + 1
    assert manage.main(["integrity-restore", "--by", "tedris", "--reason", "Ehtiyat nüsxədən bərpa edildi"]) == 1
    assert "refused" in capsys.readouterr().err
