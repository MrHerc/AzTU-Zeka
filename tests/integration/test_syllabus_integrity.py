"""A published syllabus cannot change without a trace (the syllabus program, batch 2: SA-4). The database refuses a change
of a saved version's text, of a submitted version's tags, of a published version's code, digest or status, of an
approval's protocol, the deletion of any version but a draft, and any change of a chain step (0251, 0252). The digest a
publication seals (the version, its text and tags, the protocol and the submission's and approval's steps) is written to
the version, the publish step and the audit row; the printed page and the public check recompute it: a version changed
under them confirms nothing, prints no QR and is audited for the operators once a day."""
import sqlite3

import pytest

from tests.integration.test_syllabus_print import actors, course, publish, save  # noqa: F401 (actors: a fixture)
from tests.sylhelp import tamper
from zeka.legacy import store
from zeka.modules.syllabus import service


def digest(v):
    c = store.connect()
    try:
        return service.digest(c, v)
    finally:
        c.close()


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture(scope="module")
def sealed(actors):  # noqa: F811
    cid = course(actors, "IN-101")
    v = publish(actors, cid, save(actors, cid))
    draft = save(actors, cid, lambda d: d.update(description="Sonrakı qaralama"))
    return {"course": cid, "v": v, "draft": draft}


@pytest.mark.parametrize("sql", [
    "UPDATE syllabus_versions SET data=json_set(data, '$.description', 'dəyişdi') WHERE id=:v",
    "UPDATE syllabus_versions SET tags='{\"N1\": [1]}' WHERE id=:v",
    "UPDATE syllabus_versions SET digest='0' WHERE id=:v",
    "UPDATE syllabus_versions SET verify_code='ABCDEFGHJKMN' WHERE id=:v",
    "UPDATE syllabus_versions SET status='draft' WHERE id=:v",
    "UPDATE syllabus_versions SET protocol_no='99' WHERE id=:v",
    "UPDATE syllabus_versions SET course_id=course_id+1 WHERE id=:v",
    "UPDATE syllabus_versions SET decided_at='2020-01-01T00:00:00' WHERE id=:v",     # SEC-SYL-1: the decision (0253)
    "UPDATE syllabus_versions SET decided_by=1 WHERE id=:v",
    "UPDATE syllabus_versions SET note='x' WHERE id=:v",
    "DELETE FROM syllabus_versions WHERE id=:v",
    "UPDATE syllabus_versions SET data='{}' WHERE id=:draft",
    "UPDATE syllabus_steps SET note='x' WHERE version_id=:v",
    "DELETE FROM syllabus_steps WHERE version_id=:v"])
def test_the_database_refuses_a_change_of_what_was_saved_and_decided(sealed, sql):
    c = store.connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(sql, {"v": sealed["v"]["id"], "draft": sealed["draft"]})
    finally:
        c.rollback()
        c.close()


def test_the_digest_is_in_three_places_and_the_page_and_the_check_show_its_start(actors, sealed, anon):  # noqa: F811
    v = sealed["v"]
    assert v["digest"] == digest(v)
    step = q("SELECT note FROM syllabus_steps WHERE version_id=? AND action='publish'", (v["id"],))[0]["note"]
    audit = q("SELECT detail FROM audit WHERE action='syllabus_publish' AND detail LIKE 'IN-101 · v1%'")[0]["detail"]
    assert step == f"sha256:{v['digest']}" and audit.endswith(f"sha256 {v['digest']}")
    page = actors["teacher"].get(f"/syllabus/{sealed['course']}?v={v['id']}").text
    check = anon.get(f"/verify/syllabus/{v['verify_code']}").text
    assert f"SHA-256: {v['digest'][:16]}…" in page and f"<code>{v['digest'][:16]}</code>" in check and "<svg" in page


def test_a_version_changed_under_the_application_confirms_nothing(actors, sealed, anon):  # noqa: F811
    cid, v = sealed["course"], sealed["v"]
    tamper("UPDATE syllabus_versions SET data=json_set(data, '$.rules.attendance_limit', 26) WHERE id=?", (v["id"],))
    try:
        for _ in range(2):
            check = anon.get(f"/verify/syllabus/{v['verify_code']}")
            page = actors["teacher"].get(f"/syllabus/{cid}?v={v['id']}").text
            assert check.status == 200 and "Bütövlük yoxlaması keçmədi" in check.text and "qüvvədədir" not in check.text
            assert v["digest"][:16] not in check.text
            assert "<svg" not in page and "Bütövlük yoxlaması keçmədi" in page and v["verify_code"] not in page
        assert len(q("SELECT 1 FROM audit WHERE action='syllabus_integrity' AND detail='IN-101 · v1'")) == 1, "once a day"
    finally:
        tamper("UPDATE syllabus_versions SET data=json_set(data, '$.rules.attendance_limit', ?) WHERE id=?",
               (q("SELECT json_extract(data, '$.rules.attendance_limit') n FROM syllabus_versions WHERE id=?", (sealed["draft"],))[0]["n"], v["id"]))
    assert "Sillabus qüvvədədir" in anon.get(f"/verify/syllabus/{v['verify_code']}").text, "restored: it holds again"


def test_a_changed_step_or_protocol_breaks_the_seal_too(actors, sealed, anon):  # noqa: F811
    v = sealed["v"]
    tamper("UPDATE syllabus_versions SET protocol_no='13' WHERE id=?", (v["id"],))
    try:
        assert "Bütövlük yoxlaması keçmədi" in anon.get(f"/verify/syllabus/{v['verify_code']}").text
    finally:
        tamper("UPDATE syllabus_versions SET protocol_no='12' WHERE id=?", (v["id"],))
    tamper("UPDATE syllabus_steps SET at='2026-01-01T00:00:00' WHERE version_id=? AND action='approve'", (v["id"],))
    assert "Bütövlük yoxlaması keçmədi" in anon.get(f"/verify/syllabus/{v['verify_code']}").text


def test_a_version_published_before_0251_is_sealed_once_at_start(actors, sealed):  # noqa: F811
    cid = course(actors, "IN-102")
    vid = save(actors, cid)
    tamper("UPDATE syllabus_versions SET status='published', verify_code='0123456789AB' WHERE id=?", (vid,))
    c = store.connect()                    # a database from before 0550 too: nothing in it is signed yet
    c.execute("UPDATE documents SET seal=NULL")
    c.execute("UPDATE syllabus_versions SET seal=NULL")
    c.execute("DELETE FROM settings WHERE key='registry_sealed'")
    c.commit()
    c.close()
    store.init()
    row = q("SELECT digest FROM syllabus_versions WHERE id=?", (vid,))[0]
    assert row["digest"] == digest(q("SELECT * FROM syllabus_versions WHERE id=?", (vid,))[0])
    assert q("SELECT 1 FROM audit WHERE action='syllabus_sealed' AND detail LIKE ?", (f"#{cid} · v1 · sha256 %",))
    store.init()
    assert len(q("SELECT 1 FROM audit WHERE action='syllabus_sealed' AND detail LIKE ?", (f"#{cid} · v1%",))) == 1, "once"
    assert "Sillabus qüvvədədir" in actors["app"].client().get("/verify/syllabus/0123456789ab").text


def test_the_public_check_dates_a_publication_by_its_publish_step(actors, anon):  # noqa: F811
    """SEC-SYL-1: the day the public check shows is the append-only publish step's, as the printed page's; a decided_at
    changed past the guard (0253) does not move it."""
    cid = course(actors, "IN-103")
    v = publish(actors, cid, save(actors, cid))
    at = q("SELECT at FROM syllabus_steps WHERE version_id=? AND action='publish'", (v["id"],))[0]["at"]
    day = f"{at[8:10]}.{at[5:7]}.{at[:4]}"
    tamper("UPDATE syllabus_versions SET decided_at='2020-01-01T00:00:00' WHERE id=?", (v["id"],))
    try:
        page = anon.get(f"/verify/syllabus/{v['verify_code']}").text
        assert day in page and "01.01.2020" not in page
    finally:
        tamper("UPDATE syllabus_versions SET decided_at=? WHERE id=?", (v["decided_at"], v["id"]))


def test_a_version_waiting_since_before_the_program_under_a_later_one_is_withdrawn_once_at_start(actors):  # noqa: F811
    """SYL-R3 (S1): before the program a course could hold v1 submitted and v2 submitted or published; v1 waited in the
    queue with no step anyone could take. store.init() withdraws it once, with the step a submission writes; a version
    still waiting alone, or under a newer draft, stays."""
    t = actors["teacher"]
    cid, alone = course(actors, "IN-104"), course(actors, "IN-105")
    v1, v2, v3 = save(actors, cid), save(actors, cid), save(actors, cid)
    w1, w2 = save(actors, alone), save(actors, alone)
    for vid, status in ((v1, "submitted"), (v2, "approved"), (v3, "submitted"), (w1, "submitted")):
        tamper("UPDATE syllabus_versions SET status=?, decided_at='2026-11-10T09:00:00' WHERE id=?", (status, vid))
    head = actors["head"].get("/api/syllabi/queue").json["items"]
    assert {x["id"] for x in head} >= {v1, v3, w1}, "the stale version waits"
    store.init()
    statuses = {r["id"]: r["status"] for r in q("SELECT id, status FROM syllabus_versions WHERE course_id IN (?,?)", (cid, alone))}
    assert statuses == {v1: "withdrawn", v2: "withdrawn", v3: "submitted", w1: "submitted", w2: "draft"}, statuses
    steps = q("SELECT version_id, user_id, at FROM syllabus_steps WHERE action='withdraw' AND version_id IN (?,?)", (v1, v2))
    assert sorted((s["version_id"], s["user_id"], s["at"]) for s in steps) == [(v1, t.user["id"], "2026-11-10T09:00:00"),
                                                                               (v2, t.user["id"], "2026-11-10T09:00:00")]
    assert q("SELECT 1 FROM audit WHERE action='syllabus_withdrawn_superseded' AND detail=?", (f"#{cid} · v3",))
    assert {v1, v2} & {x["id"] for x in actors["head"].get("/api/syllabi/queue").json["items"]} == set()
    store.init()
    assert len(q("SELECT 1 FROM syllabus_steps WHERE action='withdraw' AND version_id IN (?,?)", (v1, v2))) == 2, "once"
