"""Messaging (Task 52, MSG-07, MSA-51): the search reads the caller's own conversations only, by stem («imtahan» finds
«imtahanda»), follows edits, deletions and hiding, forgets a class conversation its student left, and is bounded."""
import urllib.parse

import pytest

from zeka.legacy import store

from .msgfix import API, build_class, channel, conv, run, sent, without_demo


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    return build_class(app_db, "MSG-401")


def find(client, text: str):
    return client.get(f"{API}/search?q=" + urllib.parse.quote(text))


def ids(client, text: str) -> list[int]:
    r = find(client, text)
    assert r.status == 200, r.text
    return [x["id"] for x in r.json["items"]]


def test_a_word_of_someone_else_s_conversation_is_never_found(k):
    s1, s2, lead = k["s1"], k["s2"], k["lead"]
    m = sent(s2, conv(s2, lead.user["id"]), "Kəhrəbanın xassələri haqqında sualım var")
    assert m["id"] in ids(s2, "kəhrəba") and m["id"] in ids(lead, "kəhrəbanın")
    assert ids(s1, "kəhrəba") == []


def test_a_stem_finds_its_forms(k):
    s1, lead = k["s1"], k["lead"]
    m = sent(s1, conv(s1, lead.user["id"]), "İmtahanda düsturlar vərəqi olacaq?")
    assert m["id"] in ids(s1, "imtahan") and m["id"] in ids(s1, "İMTAHAN düstur")
    assert m["id"] not in ids(s1, "imtahan zəlzələ")                 # every term must be there
    hit = find(s1, "imtahan").json["items"][0]
    assert hit["conversation_id"] and hit["text"]


def test_an_edit_a_deletion_and_a_hidden_message_follow(k):
    s1, lead = k["s1"], k["lead"]
    cid = conv(s1, lead.user["id"])
    m = sent(lead, cid, "Kollokvium çərşənbə günüdür")
    assert m["id"] in ids(s1, "kollokvium")
    lead.put(f"{API}/messages/{m['id']}", {"text": "Seminar çərşənbə günüdür"})
    assert m["id"] not in ids(s1, "kollokvium") and m["id"] in ids(s1, "seminar")
    lead.delete(f"{API}/messages/{m['id']}")
    assert m["id"] not in ids(s1, "seminar")
    h = sent(lead, cid, "Zənglərin cədvəli dəyişib")
    run("UPDATE conversation_messages SET hidden_at=? WHERE id=?", (store.iso(store.now()), h["id"]))
    assert h["id"] not in ids(s1, "zənglərin")


def test_a_student_who_left_a_class_finds_nothing_of_it(k):
    s1, ta = k["s1"], k["ta"]
    cid = channel(ta, k["course"], (k["groups"][0], None))
    m = sent(ta, cid, "Laboratoriyanın protokolu hazırdır")
    assert m["id"] in ids(s1, "protokol")
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (store.now().date().isoformat(), s1.user["id"], k["course"]))
    try:
        assert m["id"] not in ids(s1, "protokol")
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (s1.user["id"], k["course"]))


@pytest.mark.parametrize("q", ["", "a", "x" * 101])
def test_the_query_is_bounded(k, q):
    assert find(k["s1"], q).status == 400


def test_the_answer_holds_at_most_thirty(k):
    s1, lead = k["s1"], k["lead"]
    cid = conv(s1, lead.user["id"])
    for i in range(32):
        sent(lead, cid, f"Mövzu nömrə {i}: termodinamika")
    assert len(ids(s1, "termodinamika")) == 30
