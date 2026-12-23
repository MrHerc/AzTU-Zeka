"""Threat model R1 and R2: what the database alone shows and lets one forge.

R1: a second-factor secret is encrypted with the key kept outside the database. R2: an issued document and a published
syllabus are signed with it, so a row changed together with its hash, a revocation taken back or a row nobody signed
confirms nothing."""
import hashlib
import json
import time

import pytest

from zeka.core import ledger
from zeka.legacy import store
from zeka.modules.identity import domain, service
from zeka.modules.integrity import check
from zeka.modules.syllabus import service as syllabus

from ..integration.staff_accounts import q, run

BAD = "Sənəd dəyişdirilib"


@pytest.fixture
def doc(app_db):
    c = store.connect()
    try:
        holder = store.row(c, "SELECT id FROM users WHERE role='student' ORDER BY id LIMIT 1")["id"]
        d = store.issue_document(c, "request", holder, "Arayış", {"type": "free_application"}, None, "MHR")
        c.commit()
    finally:
        c.close()
    yield d
    run("DELETE FROM documents WHERE id=?", (d["id"],))


def shown(app_db, d):
    return app_db.client().get(f"/verify/{d['verify_code']}").text


def amend(did, **change):
    c = store.connect()
    try:
        store.amend_document(c, did, **change)
        c.commit()
    finally:
        c.close()


def test_seal_opens_only_in_its_place_and_unchanged(app_db):
    s = ledger.seal("JBSWY3DPEHPK3PXP", "totp:1")
    assert "JBSWY3DPEHPK3PXP" not in s and s != ledger.seal("JBSWY3DPEHPK3PXP", "totp:1")
    assert ledger.unseal(s, "totp:1") == "JBSWY3DPEHPK3PXP"
    flipped = s[:-1] + ("0" if s[-1] != "0" else "1")
    for value, place in ((s, "totp:2"), (flipped, "totp:1"), ("zz:" + s.split(":")[1], "totp:1"), ("JBSWY3DPEHPK3PXP", "totp:1"),
                         ("d1:ə", "totp:1"), ("d1:", "totp:1"), ("", "totp:1"), (None, "totp:1"), (b"\xff\xfe", "totp:1"), (1.5, "totp:1")):
        assert ledger.unseal(value, place) is None, value


def test_the_database_never_holds_a_second_factor_secret_in_clear(app_db):
    student = app_db.client("student")
    uid = student.user["id"]
    c = store.connect()
    try:
        u = store.row(c, "SELECT * FROM users WHERE id=?", (uid,))
        secret = service.start_enrollment(c, u)["secret"]
        assert secret not in json.dumps([dict(r) for r in c.execute("SELECT * FROM users WHERE id=?", (uid,))])
        t = time.time()

        def accepted():
            row = store.row(c, "SELECT * FROM users WHERE id=?", (uid,))
            return service.second_factor_ok(c, row, domain.hotp(domain.totp_key(secret), int(t) // 30), t)[0]

        c.execute("UPDATE users SET totp_secret=? WHERE id=?", (secret, uid))       # as 0120 kept it
        assert not accepted(), "a clear secret is not read"
        store.seal_registry(c)
        assert not accepted(), "one written in clear after the upgrade is not adopted by a restart"
        assert service.seal_secrets(c) == 1 and service.seal_secrets(c) == 0
        assert secret not in store.row(c, "SELECT totp_secret FROM users WHERE id=?", (uid,))["totp_secret"] and accepted()
    finally:
        c.rollback()
        c.close()


def test_a_document_rewritten_with_its_hash_confirms_nothing(app_db, doc):
    assert "Sənəd etibarlıdır" in shown(app_db, doc)
    p = json.loads(doc["payload"])
    p["holder"]["full_name"] = "Başqa Adam"
    text = store.canonical(p)
    run("UPDATE documents SET payload=?, hash=? WHERE id=?", (text, hashlib.sha256(text.encode()).hexdigest(), doc["id"]))
    page = shown(app_db, doc)
    assert BAD in page and "Sənəd etibarlıdır" not in page
    amend(doc["id"], status="revoked", revoked_reason="x", revoked_at=store.iso(store.now()))
    assert BAD in shown(app_db, doc), "revoking a changed document does not sign it"


@pytest.mark.parametrize("change", ["holder_id=holder_id+1", "issued_by=1", "verify_code=verify_code", "seal=NULL", "seal='d1:ə'",
                                    "payload=NULL", "payload=''", "reg_no=NULL",
                                    "issued_by=1.5", "title=X'00'"])
def test_any_other_change_of_the_row_is_seen(app_db, doc, change):
    run(f"UPDATE documents SET {change} WHERE id=?", (doc["id"],))
    assert (BAD in shown(app_db, doc)) is (change != "verify_code=verify_code")


def test_a_revocation_cannot_be_taken_back_in_the_database(app_db, doc):
    amend(doc["id"], status="revoked", revoked_reason="Səhv", revoked_at=store.iso(store.now()))
    assert "Sənəd ləğv edilib" in shown(app_db, doc)
    run("UPDATE documents SET status='valid', revoked_reason=NULL, revoked_at=NULL WHERE id=?", (doc["id"],))
    page = shown(app_db, doc)
    assert BAD in page and "Sənəd etibarlıdır" not in page


def test_a_replaced_document_stays_replaced_without_the_new_row(app_db, doc):
    c = store.connect()
    try:
        new = store.issue_document(c, "request", doc["holder_id"], "Arayış", {"type": "free_application"}, None, "MHR")
        store.amend_document(c, doc["id"], superseded_doc=new["id"], superseded_at=store.iso(store.now()))
        c.commit()
        assert new["reg_no"] in shown(app_db, doc)
        found = {}
        for step in ("UPDATE documents SET reg_no='SAXTA-1' WHERE id=?", "DELETE FROM documents WHERE id=?"):
            c.execute(step, (new["id"],))
            c.commit()
            page = shown(app_db, doc)
            assert "Sənəd əvəz olunub" in page and "Sənəd etibarlıdır" not in page and "SAXTA-1" not in page
            found = {(f["problem"], f["document_id"]) for f in check.run(c)["checks"]["documents"]["findings"]}
        assert ("replacement_missing", doc["id"]) in found
    finally:
        c.close()


def test_a_document_from_before_its_content_was_kept_is_signed_too(app_db, doc):
    c = store.connect()
    try:
        c.execute("DELETE FROM settings WHERE key='registry_sealed'")
        c.execute("UPDATE documents SET seal=NULL")
        c.execute("UPDATE documents SET payload=NULL WHERE id=?", (doc["id"],))
        store.seal_registry(c)
        state = store.payload_state(store.row(c, "SELECT * FROM documents WHERE id=?", (doc["id"],)))
        assert state == "none", "cannot be verified, but its row is known"
    finally:
        c.rollback()
        c.close()


@pytest.mark.parametrize("change", ["holder_id=2.5", "title=X'FFFE'"])
def test_a_damaged_old_row_does_not_stop_the_first_start(app_db, doc, change):
    c = store.connect()
    try:
        c.execute("DELETE FROM settings WHERE key='registry_sealed'")
        c.execute("UPDATE documents SET seal=NULL")
        c.execute(f"UPDATE documents SET {change} WHERE id=?", (doc["id"],))
        store.seal_registry(c)
        states = {d["id"]: store.payload_state(d) for d in store.rows(c, "SELECT * FROM documents")}
        assert states.pop(doc["id"]) == "changed" and "changed" not in states.values()
    finally:
        c.rollback()
        c.close()


def test_old_documents_are_signed_once_and_a_later_unsigned_one_never(app_db, doc):
    c = store.connect()
    try:
        c.execute("DELETE FROM settings WHERE key='registry_sealed'")
        c.execute("UPDATE documents SET seal=NULL")
        c.execute("UPDATE documents SET hash='0' WHERE id=?", (doc["id"],))       # changed before the upgrade: left out
        store.seal_registry(c)
        states = {d["id"]: store.payload_state(d) for d in store.rows(c, "SELECT * FROM documents WHERE payload IS NOT NULL")}
        assert states.pop(doc["id"]) == "changed" and set(states.values()) == {"ok"}
        assert store.row(c, "SELECT 1 FROM audit WHERE action='registry_sealed'")
        store.seal_registry(c)
        c.execute("DELETE FROM settings WHERE key='registry_sealed'")             # the mark alone removed: still refused
        c.execute("UPDATE documents SET hash=? WHERE id=?", (doc["hash"], doc["id"]))
        store.seal_registry(c)
        assert store.payload_state(store.row(c, "SELECT * FROM documents WHERE id=?", (doc["id"],))) == "changed"
    finally:
        c.rollback()
        c.close()


def test_a_syllabus_rewritten_with_its_digest_is_not_intact(app_db):
    v = q("SELECT v.*, co.code FROM syllabus_versions v JOIN courses co ON co.id=v.course_id WHERE v.status='published' LIMIT 1")[0]
    c = store.connect()
    try:
        assert syllabus.intact(c, v, v)
        data = json.loads(v["data"]) | {"description": "dəyişdi"}
        forged = {**v, "data": json.dumps(data, ensure_ascii=False)}
        forged["digest"] = syllabus.digest(c, forged)
        assert forged["digest"] != v["digest"] and not syllabus.intact(c, v, forged)
        assert not syllabus.intact(c, v, {**v, "verify_code": "0123456789AB"})
    finally:
        c.rollback()
        c.close()
