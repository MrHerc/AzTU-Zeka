"""Task 53, the findings of the program's review (2026-12-22): a submission at the full list of versions and of the text
its page saw (COR-1, COR-3), the title page two people edit (COR-14), what a department head and a notice show of a
renamed document (COR-8, SEC-C-2), the state in every answer (WALK-C-2), what is live after a retraction (COR-7), a
decision's re-checks under the write lock (COR-6), a newer syllabus taken over (COR-11), copies to another week (COR-5),
pruning (COR-10), the confirmations' own limit (WALK-C-5) and an unchanged text submitted again (WALK-C-12)."""
# ruff: noqa: F811  (fixtures of another module, imported under the name they have here)
import copy
import json

import pytest

from tests.integration.contentfix import COURSE, SYLLABUS, keep, publish_syllabus, q, run, titled
from tests.integration.test_content_flow import (  # noqa: F401
    API,
    PROTOCOL,
    aysel,
    component,
    fresh,
    head,
    kafedra,
    last_notice,
    new_doc,
    notices,
    published,
    ready,
    step,
    stranger,
    submitted,
    unit_teacher,
)
from tests.integration.test_races_academic import meanwhile
from zeka.core.security import LIMITS
from zeka.legacy import store
from zeka.modules.content import service


@pytest.fixture(autouse=True)
def rested():
    for name in ("content_save", "content_new", "content_step", "content_note", "content_draft"):
        LIMITS[name].reset()


def write(client, did, text="Yeni cümlə.", key="theory"):
    doc = fresh(client, did)
    next(s for s in doc["sections"] if s["key"] == key)["blocks"].append({"type": "text", "text": text})
    r = client.put(f"{API}/{did}", {"rev": doc["rev"], "sections": doc["sections"]})
    assert r.status == 200, r.text
    return r.json


def rename(client, did, title, **more):
    d = fresh(client, did)["doc"]
    r = titled(client, did, {"title": title, "authors": [a["id"] for a in d["authors"]], "reviewers": d["reviewers"], **more})
    assert r.status == 200, r.text


# ---------------------------------------------------------------- the version submitted
def test_a_full_list_of_versions_never_stops_a_submission(head):
    """COR-1: at 50 versions by hand the page could not save what it submits, and none may be deleted."""
    did = ready(head)["doc"]["id"]
    for i in range(service.MANUAL_MAX):
        run("INSERT INTO content_versions(doc_id, version, status, reason, data, meta, digest, author_id, created_at) "
            "VALUES(?,?, 'saved', 'manual', '{\"sections\":[]}', '{}', ?, 2, ?)", (did, 100 + i, f"m{i}", store.iso(store.now())))
    write(head, did)
    assert keep(head, did).json["code"] == "versions"
    r = keep(head, did, submit=True)
    assert r.status == 201 and r.json["version"]["reason"] == "auto", r.text
    assert keep(head, did).status == 200, "the same text is already kept: nothing to refuse"
    r = step(head, did, r.json["version"]["id"], "submit")
    assert r.status == 200 and r.json["doc"]["status"] == "submitted", r.text


def test_a_version_is_the_text_its_page_saw(head, unit_teacher):
    """COR-3 (SA-C06): another editor's save between the page's last read and its «Versiya saxla» or submission: 409."""
    doc = ready(unit_teacher)
    did = doc["doc"]["id"]
    write(head, did, "Başqa redaktorun cümləsi.")
    before = q("SELECT COUNT(*) n FROM content_versions WHERE doc_id=?", (did,))
    for body in ({"rev": doc["rev"]}, {"rev": doc["rev"], "submit": True}):
        r = unit_teacher.post(f"{API}/{did}/versions", body)
        assert r.status == 409 and r.json["code"] == "stale", r.text
    r = unit_teacher.post(f"{API}/{did}/versions", {})
    assert r.status == 400 and r.json["where"] == "rev"
    assert q("SELECT COUNT(*) n FROM content_versions WHERE doc_id=?", (did,)) == before


def test_the_title_page_of_two_people_is_never_silently_replaced(head, unit_teacher):
    """COR-14: the second form was opened before the first one's save: 409, and the first one's words stay."""
    doc = new_doc(unit_teacher)
    did, body = doc["doc"]["id"], {"title": "Birinci ad", "authors": [unit_teacher.user["id"]], "reviewers": [], "meta_rev": doc["doc"]["meta_rev"]}
    r = head.put(f"{API}/{did}/meta", body)
    assert r.status == 200 and r.json["doc"]["meta_rev"] != doc["doc"]["meta_rev"], r.text
    r = unit_teacher.put(f"{API}/{did}/meta", body | {"title": "İkinci ad"})
    assert r.status == 409 and r.json["code"] == "stale", r.text
    assert fresh(head, did)["doc"]["title"] == "Birinci ad"
    assert unit_teacher.put(f"{API}/{did}/meta", {k: v for k, v in body.items() if k != "meta_rev"}).status == 409


def test_an_unchanged_published_text_is_not_submitted_again(head, kafedra):
    """WALK-C-12."""
    did, vid = published(head, kafedra)
    view = fresh(head, did)
    assert view["unchanged"] is True
    r = step(head, did, keep(head, did, submit=True).json["version"]["id"], "submit")
    assert r.status == 409 and r.json["code"] == "unchanged", r.text
    write(head, did)
    assert fresh(head, did)["unchanged"] is False
    submitted(head, did)


def test_a_deleted_required_section_is_written_again_and_submitted(head):
    """COR-2."""
    doc = ready(head)
    did, sections = doc["doc"]["id"], doc["sections"]
    r = head.put(f"{API}/{did}", {"rev": doc["rev"], "sections": [s for s in sections if s["key"] != "safety"]})
    assert r.status == 200
    lost = next(x for x in fresh(head, did)["checks"] if x["id"] == "missing")["section"]
    left = r.json["sections"]
    at = next(i for i, s in enumerate(left) if s["id"] == lost["after"]) + 1
    left.insert(at, {"key": lost["key"], "title": lost["title"], "level": lost["level"], "blocks": [{"type": "text", "text": "Dövrəni açıq saxlayın."}]})
    assert head.put(f"{API}/{did}", {"rev": r.json["rev"], "sections": left}).status == 200
    assert [s["key"] for s in fresh(head, did)["sections"]] == [s["key"] for s in sections]
    submitted(head, did)
    first = q("SELECT id, reason FROM content_versions WHERE doc_id=? ORDER BY version LIMIT 1", (did,))[0]
    data = head.get(f"{API}/{did}/versions/{first['id']}").json["data"]
    assert [s["key"] for s in data["sections"]] == [s["key"] for s in sections], "the template is the first version"


# ---------------------------------------------------------------- what a department head, a student and a list see
def test_a_rename_after_a_submission_or_approval_is_shown_to_nobody(head, kafedra, aysel):
    """COR-8, SEC-C-2: the queue, the head's view and list and every notice hold the title that was submitted."""
    did = ready(head, title="Təqdim olunan ad")["doc"]["id"]
    since = last_notice()
    vid = submitted(head, did)
    rename(head, did, "Gizli yeni ad", city="Gəncə", year=2030)

    def seen():
        item = next(x for x in kafedra.get(f"{API}/courses/{COURSE}").json["docs"] if x["id"] == did)
        view = fresh(kafedra, did)
        assert not {"rev", "work_at", "meta_rev"} & (set(item) | set(view["doc"])), "nothing of the working copy"
        assert view["doc"]["authors"] == [{"id": head.user["id"], "full_name": head.user["full_name"]}]
        return {item["title"], view["doc"]["title"], *(x["title"] for x in queue() if x["doc_id"] == did)}

    def queue():
        first = kafedra.get(f"{API}/queue").json
        return [x for p in range(first["pages"]) for x in kafedra.get(f"{API}/queue?page={p + 1}").json["items"]]
    assert any(x["doc_id"] == did for x in queue()) and seen() == {"Təqdim olunan ad"}
    assert "Gizli" not in kafedra.get(f"{API}/{did}").text and "2030" not in json.dumps(fresh(kafedra, did)["doc"])
    assert step(kafedra, did, vid, "approve", PROTOCOL).status == 200
    rename(head, did, "Gizli ikinci ad")
    assert step(head, did, vid, "publish").status == 200
    assert seen() == {"Təqdim olunan ad"} and fresh(head, did)["doc"]["title"] == "Gizli ikinci ad"
    told = q("SELECT title, body FROM notifications WHERE id>? AND kind='content'", (since,))
    assert any("Təqdim olunan ad" in n["title"] for n in notices(aysel.user["id"], since))
    assert step(kafedra, did, vid, "retract", {"note": "Səhv var"}).status == 200
    told += q("SELECT title, body FROM notifications WHERE id>? AND kind='content'", (since,))
    assert told and not [n for n in told if "Gizli" in n["title"] + n["body"]]
    assert not notices(aysel.user["id"], since), "a retracted document's notice leaves the students (DAY-4)"


def test_a_document_says_its_state_as_its_list_does(head, kafedra):
    """WALK-C-2: the document's own page had no state at all."""
    did = ready(head)["doc"]["id"]

    def state():
        one = {fresh(head, did)["doc"]["status"], next(d for d in head.get(f"{API}/courses/{COURSE}").json["docs"] if d["id"] == did)["status"]}
        assert len(one) == 1
        return one.pop()
    assert state() is None
    vid = submitted(head, did)
    assert state() == "submitted"
    assert step(kafedra, did, vid, "return", {"note": "Düzəldin"}).status == 200
    assert state() == "returned"
    vid = submitted(head, did)
    assert step(kafedra, did, vid, "approve", PROTOCOL).status == 200
    assert state() == "approved" and fresh(kafedra, did)["doc"]["status"] == "approved"
    assert step(head, did, vid, "publish").status == 200
    assert state() == "published"


def test_a_retracted_second_edition_leaves_nothing_live(app_db, head, kafedra):
    """COR-7: the first edition's own status stays «published»: the counts and a copy read it as live."""
    did, _ = published(head, kafedra, text="Birinci nəşrin mətni.")
    count = lambda c: next(x for x in c.get(f"{API}/courses").json["items"] if x["id"] == COURSE)["published"]      # noqa: E731
    before = count(head), count(kafedra)
    write(head, did, "İkinci nəşrin cümləsi.")
    vid = submitted(head, did)
    assert step(kafedra, did, vid, "approve", PROTOCOL).status == 200 and step(head, did, vid, "publish").status == 200
    assert (count(head), count(kafedra)) == before
    assert step(head, did, vid, "retract", {"note": "Səhv var"}).status == 200
    assert (count(head), count(kafedra)) == (before[0] - 1, before[1] - 1)
    write(head, did, "İşçi nüsxənin cümləsi.")
    new = another_offering(app_db, head)
    r = head.post(f"{API}/courses/{new}/copy", {"from": did})
    assert r.status == 201 and "İşçi nüsxənin cümləsi." in r.text, r.text


# ---------------------------------------------------------------- a decision reads again under the write lock
def test_a_note_is_not_written_on_a_version_withdrawn_meanwhile(head, kafedra):
    """COR-6."""
    doc = ready(head)
    did, vid = doc["doc"]["id"], submitted(head, doc["doc"]["id"])
    with meanwhile(service, "_limit", lambda: run("UPDATE content_versions SET status='withdrawn' WHERE id=?", (vid,)), before_lock=True):
        r = kafedra.post(f"{API}/{did}/notes", {"version": vid, "section": doc["sections"][0]["id"], "text": "Gec qeyd."})
    assert r.status == 409 and not q("SELECT 1 FROM content_notes WHERE doc_id=?", (did,)), r.text


def test_only_the_course_s_present_head_resolves_a_note(head, unit_teacher, kafedra):
    """COR-6: the course passed to another teacher while the request waited."""
    doc = ready(head)
    did, vid = doc["doc"]["id"], submitted(head, doc["doc"]["id"])
    r = kafedra.post(f"{API}/{did}/notes", {"version": vid, "section": doc["sections"][0]["id"], "text": "Qeyd."})
    nid = r.json["items"][0]["id"]
    run("UPDATE teaching_units SET teacher_id=? WHERE course_id=? AND kind='seminar'", (head.user["id"], COURSE))        # still reads it
    try:
        with meanwhile(service, "_limit", lambda: run("UPDATE courses SET teacher_id=? WHERE id=?", (unit_teacher.user["id"], COURSE)), before_lock=True):
            r = head.post(f"{API}/{did}/notes/{nid}/resolve")
        assert r.status == 403 and q("SELECT resolved_at FROM content_notes WHERE id=?", (nid,))[0]["resolved_at"] is None, r.text
    finally:
        run("UPDATE courses SET teacher_id=? WHERE id=?", (head.user["id"], COURSE))


def test_the_protocol_rule_is_read_again_before_an_approval(head, kafedra):
    """COR-6 (SA-C07): the approver became the course's head after the first check: no approval without the protocol."""
    did = ready(head)["doc"]["id"]
    vid = submitted(head, did)
    try:
        with meanwhile(service, "_limit", lambda: run("UPDATE courses SET teacher_id=? WHERE id=?", (kafedra.user["id"], COURSE)), before_lock=True):
            r = step(kafedra, did, vid, "approve")
        assert r.status == 400 and r.json["where"] == "protocol_no", r.text
        assert q("SELECT status FROM content_versions WHERE id=?", (vid,))[0]["status"] == "submitted"
    finally:
        run("UPDATE courses SET teacher_id=? WHERE id=?", (head.user["id"], COURSE))


def test_an_assignment_is_never_linked_to_a_version_retracted_meanwhile(head, kafedra):
    """COR-6: the live version and the assignment are read under the lock the link is written with."""
    did, vid = published(head, kafedra)
    key, most = component()
    body = {"due_at": "2026-11-30T18:00", "component": key, "max_score": most}
    from zeka.modules.content import links
    with meanwhile(links, "_rubric", lambda: step(head, did, vid, "retract", {"note": "Səhv var"})) as other:
        r = head.post(f"{API}/{did}/assignment", body)
    assert r.status == 201, r.text
    assert other[0].status == 200 and other[0].json["assignments"] == 1, "the retraction waited and counts the link"


# ---------------------------------------------------------------- a newer syllabus, a copy
def test_a_document_goes_over_to_a_newer_syllabus(head):
    """COR-11: the warning asked for something no button did."""
    doc = ready(head)
    did = doc["doc"]["id"]
    assert head.post(f"{API}/{did}/syllabus", {"rev": doc["rev"]}).status == 409                    # already on it
    newer = copy.deepcopy(SYLLABUS)
    newer["outcomes"][0]["text"] = "Om qanununu mürəkkəb dövrələrə tətbiq edir"
    svid = publish_syllabus(COURSE, newer)
    try:
        assert "syllabus" in {x["id"] for x in fresh(head, did)["checks"]}
        assert head.post(f"{API}/{did}/syllabus", {"rev": doc["rev"] - 1}).status == 409
        kept = q("SELECT COUNT(*) n FROM content_versions WHERE doc_id=?", (did,))[0]["n"]
        r = head.post(f"{API}/{did}/syllabus", {"rev": doc["rev"]})
        assert r.status == 200, r.text
        assert "syllabus" not in {x["id"] for x in r.json["checks"]} and r.json["rev"] == doc["rev"] + 1
        items = next(b for s in r.json["sections"] for b in s["blocks"] if b["type"] == "outcomes")["items"]
        assert items == [{"id": "N1", "text": newer["outcomes"][0]["text"]}]
        assert q("SELECT COUNT(*) n FROM content_versions WHERE doc_id=?", (did,))[0]["n"] == kept + 1, "the text before it is kept"
        assert q("SELECT syllabus_version_id v FROM content_docs WHERE id=?", (did,))[0]["v"] == svid
        newer["plan"] = newer["plan"][1:]
        publish_syllabus(COURSE, newer)
        r = head.post(f"{API}/{did}/syllabus", {"rev": r.json["rev"]})
        assert r.status == 409 and r.json["code"] == "week", r.text
    finally:
        publish_syllabus(COURSE)


def another_offering(app_db, head) -> int:
    r = app_db.client("admin").post("/api/directory/courses", {"code": "ELM-2105", "name": "Elektrik dövrələrinin nəzəriyyəsi", "credits": 6,
                                                               "teacher_id": head.user["id"]})
    assert r.status in (200, 201), r.text
    publish_syllabus(r.json["id"])
    return r.json["id"]


def test_a_copy_for_another_week_is_submitted(app_db, head):
    """COR-5: its sections kept the old week's keys: the required one was always missing."""
    new = another_offering(app_db, head)
    did = ready(head, kind="lecture_notes", weeks=(1,))["doc"]["id"]
    r = head.post(f"{API}/courses/{new}/copy", {"from": did, "weeks": [1, 2]})
    assert r.status == 400 and r.json["where"] == "weeks", r.text
    r = head.post(f"{API}/courses/{new}/copy", {"from": did, "weeks": [3]})
    assert r.status == 201, r.text
    doc = r.json
    assert [s["key"] for s in doc["sections"]] == ["w3", "w3.text", "w3.concepts", "w3.selfcheck"]
    assert doc["sections"][0]["title"] == "Mövzu 3. RC dövrələri və keçid prosesləri" and doc["doc"]["title"].endswith("RC dövrələri və keçid prosesləri")
    assert not [x for x in doc["checks"] if x["level"] == "block"], doc["checks"]
    submitted(head, doc["doc"]["id"])


# ---------------------------------------------------------------- limits and pruning
def test_versions_a_restore_or_a_draft_keeps_are_pruned_too(head):
    """COR-10, SEC-C-1: 40 restores left 40 whole copies of the text, without an end."""
    did = ready(head)["doc"]["id"]
    vid = keep(head, did).json["version"]["id"]
    for i in range(40):
        LIMITS["content_save"].reset()
        rev = write(head, did, f"Cümlə {i}.")["rev"]
        assert head.post(f"{API}/{did}/versions/{vid}/restore", {"rev": rev}).status == 200
    made = q("SELECT reason, COUNT(*) n FROM content_versions WHERE doc_id=? AND status='saved' GROUP BY reason", (did,))
    assert sum(x["n"] for x in made if x["reason"] != "manual") == service.AUTO_KEEP, made
    assert q("SELECT 1 FROM content_versions WHERE id=?", (vid,)), "one saved by hand never goes"


def test_confirming_a_draft_never_stops_the_autosave(rate_limits, head):
    """WALK-C-5: 30 confirmations in a minute used up the autosave's allowance and the text was refused."""
    assert LIMITS["content_confirm"].limit == 120
    doc = new_doc(head)
    did, rev = doc["doc"]["id"], doc["rev"]
    marked = [b["id"] for s in doc["sections"] for b in s["blocks"] if b["origin"] == "template"]
    rate_limits["content_save"].reset()
    rate_limits["content_save"].limit = 1
    for bid in marked:
        r = head.post(f"{API}/{did}/blocks/{bid}/confirm", {"rev": rev})
        assert r.status == 200, r.text
        rev = r.json["rev"]
    assert len(marked) >= 3 and head.put(f"{API}/{did}", {"rev": rev, "sections": r.json["sections"]}).status == 200
    rate_limits["content_confirm"].reset()
    rate_limits["content_confirm"].limit = 0
    assert head.post(f"{API}/{did}/blocks/{marked[0]}/confirm", {"rev": rev + 1}).status == 429


def test_another_course_s_teacher_still_reaches_nothing_new(stranger, head):
    did = new_doc(head)["doc"]["id"]
    assert stranger.post(f"{API}/{did}/syllabus", {"rev": 1}).json == stranger.post(f"{API}/{10 ** 8}/syllabus", {"rev": 1}).json
    assert stranger.post(f"{API}/{did}/syllabus", {"rev": 1}).status == 404
