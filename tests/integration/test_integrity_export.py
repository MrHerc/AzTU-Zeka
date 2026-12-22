"""The grade ledger's daily root and the audit log's copy outside the database (Task 49, I-25, I-26; SA-07, SA-13, SA-30):
the root of each day by e-mail and in a hash-chained file, also on a day nothing changed, never silent when it cannot be
delivered; the audit rows and the ledger's head every 30 seconds into a chained JSONL (and syslog), never twice, never
through a link; the audit screen's filters, pages and CSV."""
import hashlib
import os
import json
import socket
from datetime import datetime, timedelta, timezone

import pytest

from zeka.core import clock, jobs
from zeka.legacy import periodic, store  # noqa: F401  periodic registers the jobs
from zeka.modules.comms import service as comms
from zeka.modules.integrity import export
from zeka.modules.integrity import service as integrity


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def job(fn):
    c = store.connect()
    try:
        out = fn(c)
        c.commit()
        return out
    finally:
        c.close()


def chained(path) -> list[dict]:
    """The file's lines, each checked to carry the SHA-256 of the line before it."""
    prev, out = b"", []
    for raw in path.read_bytes().splitlines():
        entry = json.loads(raw)
        assert entry["prev"] == hashlib.sha256(prev).hexdigest(), raw
        prev = raw
        out.append(entry)
    return out


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "outside"
    d.mkdir(mode=0o700)
    return d


@pytest.fixture
def mail(app_db, monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SECURITY_CONTACT", "security@example.org")
    office = q("SELECT id FROM users WHERE username='nigar'")[0]["id"]
    run("UPDATE users SET email='nigar@example.org' WHERE id=?", (office,))
    return office


# ---------------------------------------------------------------- I-25: the daily root
def test_the_daily_root_goes_to_the_table_the_outside_file_and_the_mail_of_the_office_and_the_contact(app_db, mail, folder, monkeypatch):
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(folder))
    day = datetime(2026, 11, 20, 20, 10, tzinfo=timezone.utc)                  # 00:10 of the 21st in Baku
    monkeypatch.setattr(clock, "now", lambda: day)
    head = q("SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1")[0]
    out = job(integrity.daily_root)
    assert out.startswith("2026-11-20 · seq") and "undelivered 0" in out, out
    r = q("SELECT * FROM integrity_roots WHERE kind='daily' AND day='2026-11-20'")[0]
    assert (r["seq"], r["mac"]) == (head["seq"], head["mac"]) and r["sent_at"] and r["sink_at"]
    lines = chained(folder / "roots.jsonl")
    assert any(x["kind"] == "daily" and x["mac"] == head["mac"] for x in lines)
    sent = q("SELECT address, template, params FROM outbox WHERE template='integrity.root' AND created_at>=?", (day.isoformat(timespec="seconds"),))
    assert {x["address"] for x in sent} >= {"nigar@example.org", "security@example.org"}
    daily = [json.loads(x["params"]) for x in sent if json.loads(x["params"])["kind"] == "daily"]
    assert any(json.loads(x["params"])["kind"] == "genesis" for x in sent), "the seed's genesis root, undelivered then, went too"
    subject, text = comms.render("integrity.root", daily[0], "az", "https://zeka.example")
    assert "2026-11-20" in subject and head["mac"] in text and "integrity-check --root" in text
    again = job(integrity.daily_root)
    assert again.startswith("2026-11-20") and len(q("SELECT 1 FROM integrity_roots WHERE kind='daily' AND day='2026-11-20'")) == 1
    monkeypatch.setattr(clock, "now", lambda: day + timedelta(days=1))
    job(integrity.daily_root)                                  # a day with no change: the same head, still a root and a mail
    nxt = q("SELECT * FROM integrity_roots WHERE kind='daily' AND day='2026-11-21'")[0]
    assert nxt["seq"] == head["seq"] and nxt["sent_at"]
    assert jobs.REGISTRY["integrity.root"].at.hour == 0 and jobs.REGISTRY["integrity.root"].at.minute == 10


def test_the_root_e_mail_says_every_day_what_is_not_kept_outside(app_db, mail, folder, monkeypatch):
    """SA-34: the server starts without an outside folder, but the daily root's e-mail to the office and the security
    contact names what is missing or unfit, until it is fixed."""
    from zeka.core import config
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(folder))
    monkeypatch.delenv("ZEKA_AUDIT_SINK", raising=False)
    monkeypatch.setattr(config, "prod", lambda: True)
    day = datetime(2026, 11, 26, 20, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(clock, "now", lambda: day)
    job(integrity.daily_root)
    sent = [json.loads(x["params"]) for x in q("SELECT params FROM outbox WHERE template='integrity.root' AND address='security@example.org' "
                                                "AND created_at>=?", (day.isoformat(timespec="seconds"),))]
    daily = next(x for x in sent if x["kind"] == "daily" and x["day"] == "2026-11-26")
    assert daily["guards"] == ["audit_sink_unset"], daily
    _, text = comms.render("integrity.root", daily, "az", "https://zeka.example")
    assert "audit_sink_unset" in text and "runbooks/integrity.md" in text
    _, clean = comms.render("integrity.root", {**daily, "guards": []}, "az", "https://zeka.example")
    assert "audit_sink" not in clean


def test_a_root_that_cannot_be_delivered_is_audited_and_tried_again(app_db, folder, monkeypatch):
    monkeypatch.delenv("ZEKA_SMTP_HOST", raising=False)
    monkeypatch.delenv("ZEKA_INTEGRITY_SINK", raising=False)
    day = datetime(2026, 11, 24, 20, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(clock, "now", lambda: day)
    out = job(integrity.daily_root)
    assert "undelivered" in out and not out.endswith("undelivered 0"), out
    a = q("SELECT detail FROM audit WHERE action='integrity_root_undelivered' ORDER BY id DESC LIMIT 1")[0]["detail"]
    assert "2026-11-24" in a and "mail" in a and "sink" in a
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(folder))
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SECURITY_CONTACT", "security@example.org")
    monkeypatch.setattr(clock, "now", lambda: day + timedelta(days=1))
    job(integrity.daily_root)
    r = q("SELECT * FROM integrity_roots WHERE kind='daily' AND day='2026-11-24'")[0]
    assert r["sent_at"] and r["sink_at"], "the next run delivered the earlier root"


@pytest.mark.parametrize("where", ["symlink", "inside_data"])
def test_an_outside_folder_that_is_a_link_or_inside_the_data_is_not_written(app_db, folder, tmp_path, where, monkeypatch):
    if where == "symlink":
        target = tmp_path / "link"
        target.symlink_to(folder, target_is_directory=True)
    else:
        target = store.DATA / "sink-inside"
        target.mkdir(exist_ok=True)
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(target))
    monkeypatch.setenv("ZEKA_AUDIT_SINK", str(target))
    head = q("SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1")[0]
    rid = job(lambda c: integrity.anchor(c, "close", head["seq"], head["mac"]))
    assert q("SELECT sink_at FROM integrity_roots WHERE id=?", (rid,))[0]["sink_at"] is None
    assert job(export.run) == f"refused: the folder is {where}"
    assert not (folder / "roots.jsonl").exists() and not (folder / "audit.jsonl").exists()
    assert integrity.sink_problem(target) == where


# ---------------------------------------------------------------- I-26: the audit export
def test_the_audit_export_appends_new_rows_and_the_head_once_and_never_twice(app_db, folder, monkeypatch, admin):
    monkeypatch.setenv("ZEKA_AUDIT_SINK", str(folder))
    first = job(export.run)
    path = folder / export.FILE
    lines = chained(path)
    n = q("SELECT COUNT(*) n FROM audit")[0]["n"]
    assert first.startswith(f"audit {n} ") and len([x for x in lines if x["t"] == "audit"]) == n
    assert lines[-1]["t"] == "head" and lines[-1]["seq"] == q("SELECT MAX(seq) n FROM grade_events")[0]["n"]
    if os.name == "posix":                      # Windows keeps no mode bits: the folder's own rights hold there
        assert path.stat().st_mode & 0o777 == 0o600
    before = path.read_bytes()
    assert job(export.run) == "nothing new" and path.read_bytes() == before, "a second run writes nothing"
    run("INSERT INTO audit(ts, user_id, action, entity, detail) VALUES(?, NULL, 'probe', 'x', ?)", (store.iso(store.now()), "iki\nsətir"))
    assert job(export.run).startswith("audit 1 ")
    new = chained(path)[len(lines):]
    assert [x["t"] for x in new] == ["audit", "head"] and new[0]["detail"] == "iki\nsətir", "a line break stays inside one JSON line"
    assert len(path.read_bytes().splitlines()) == len(lines) + 2
    assert jobs.REGISTRY["audit.export"].interval == timedelta(seconds=30)


def test_the_syslog_copy_is_sent_and_its_failure_is_audited_not_the_job_s(app_db, folder, monkeypatch):
    monkeypatch.setenv("ZEKA_AUDIT_SINK", str(folder))
    job(export.run)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        s.settimeout(5)
        monkeypatch.setenv("ZEKA_AUDIT_SYSLOG", f"127.0.0.1:{s.getsockname()[1]}")
        run("INSERT INTO audit(ts, action, entity, detail) VALUES(?, 'probe_syslog', 'x', 'salam')", (store.iso(store.now()),))
        out = job(export.run)
        msg = s.recv(4096)
    assert "syslog 2" in out and msg.startswith(b"<110>1 ") and b'"probe_syslog"' in msg
    monkeypatch.setenv("ZEKA_AUDIT_SYSLOG", "no-port")
    run("INSERT INTO audit(ts, action, entity, detail) VALUES(?, 'probe_syslog', 'x', 'yenə')", (store.iso(store.now()),))
    assert job(export.run).startswith("audit")
    run("INSERT INTO audit(ts, action, entity, detail) VALUES(?, 'probe_syslog', 'x', 'bir də')", (store.iso(store.now()),))
    job(export.run)
    assert len(q("SELECT 1 FROM audit WHERE action='audit_syslog_failed'")) == 1, "once an hour"


# ---------------------------------------------------------------- I-26: the audit screen
def test_the_audit_screen_filters_in_sql_a_page_at_a_time(app_db, admin, leader, student, office):
    r = admin.get("/api/admin/audit")
    assert r.status == 200 and {"items", "total", "page", "pages"} <= set(r.json) and 0 < len(r.json["items"]) <= 100
    ids = [x["id"] for x in r.json["items"]]
    assert ids == sorted(ids, reverse=True) and {"ip", "session", "role", "request_id", "full_name"} <= set(r.json["items"][0])
    lo, hi = q("SELECT MIN(id) lo, MAX(id) hi FROM audit")[0].values()
    assert r.json["total"] == hi - lo + 1
    mine = admin.get(f"/api/admin/audit?user={office.user['id']}&action=login").json
    assert mine["items"] and {(x["user_id"], x["action"]) for x in mine["items"]} == {(office.user["id"], "login")}
    rid = mine["items"][0]["request_id"]
    assert [x["id"] for x in admin.get(f"/api/admin/audit?request={rid}").json["items"]] == [mine["items"][0]["id"]]
    ip = mine["items"][0]["ip"]
    assert ip and all(x["ip"] == ip for x in admin.get(f"/api/admin/audit?ip={ip}").json["items"])
    assert all(x["entity"] == "user" for x in admin.get("/api/admin/audit?object=user").json["items"])
    today = store.now().date().isoformat()
    assert all(x["ts"].startswith(today) for x in admin.get(f"/api/admin/audit?from={today}&to={today}").json["items"])
    assert admin.get("/api/admin/audit?from=2001-01-01&to=2001-01-02").json["total"] == 0
    for bad in ("ip=1.2.3", "request=abc", "from=2026-13-01", "user=x", "action=DROP%20TABLE", "page=0"):
        assert admin.get(f"/api/admin/audit?{bad}").status == 400, bad
    page2 = admin.get("/api/admin/audit?page=2").json
    assert page2["page"] == 2 and (not page2["items"] or page2["items"][0]["id"] < ids[-1])
    assert leader.get("/api/admin/audit").status == 200 and student.get("/api/admin/audit").status == 403


def test_the_audit_csv_makes_every_cell_safe_and_a_read_of_a_person_s_rows_is_audited(app_db, admin, office):
    run("INSERT INTO audit(ts, user_id, action, entity, detail) VALUES(?, ?, 'probe_csv', 'x', '=1+1')", (store.iso(store.now()), office.user["id"]))
    r = admin.get(f"/api/admin/audit?user={office.user['id']}&action=probe_csv&format=csv")
    assert r.status == 200 and r.headers["Content-Type"].startswith("text/csv") and "'=1+1" in r.text and ",=1+1" not in r.text
    assert q("SELECT COUNT(*) n FROM audit WHERE action='read_audit' AND user_id=?", (admin.user["id"],))[0]["n"] >= 1
