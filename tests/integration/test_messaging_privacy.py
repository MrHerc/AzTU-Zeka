"""Messaging (Task 52, MSG-15, MSG-16): retention, the person's export and erasure, the university's settings.

MSA-33  the administrator sees the university's totals only: numbers, no person, pair, course or group;
MSA-35  the export holds a person's direct conversations whole and their own messages of a class conversation, never a
        deleted or hidden text of another, the text before an edit, a report's copy or its review;
MSA-36  an erasure keeps a direct conversation's messages (the author becomes «#id») and blanks the class conversation's;
        read marks, mutes and restrictions go; an open report's copy stays;
MSA-37  the purge leaves no copy of an old message's text anywhere (every text column of the database), its file and
        blob go unless another row names the blob; it works in batches;
MSG-16  the switches change through the administrator's route, audited with the old and the new value; switched off,
        every message write is 503 at once and reading goes on.
"""
import json
from datetime import timedelta

import pytest

from zeka.legacy import store
from zeka.modules.identity import privacy
from zeka.modules.messaging import service as messaging

from .classfix import enrol
from .msgfix import API, build_class, channel, conv, q, run, send, sent, student, uid, upload, view, without_demo

MARK = "Vrexmolt"


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    k = build_class(app_db, "MSG-801")
    enrol(k["course"], "s007", group=k["groups"][0])
    k["s7"] = student(app_db, "s007")
    k["chat"] = channel(k["ta"], k["course"], (k["groups"][0], None))
    return k


def job(fn, *args):
    c = store.connect()
    try:
        out = fn(c, *args)
        c.commit()
        return out
    finally:
        c.close()


def test_the_administrator_sees_the_university_s_totals_only(app_db, k):
    r = app_db.client("admin").get("/api/admin/messaging")
    assert r.status == 200
    assert set(r.json) == {"direct", "channels", "messages_30d", "open_reports", "restrictions", "stored_bytes"}
    assert all(type(v) is int for v in r.json.values())
    for role in ("student", "teacher", "leader", "office"):
        assert app_db.client(role).get("/api/admin/messaging").status == 403


def test_the_switches_are_the_administrator_s_and_audited_with_both_values(app_db, k):
    admin, s7 = app_db.client("admin"), k["s7"]
    cid = conv(s7, k["ta"].user["id"])
    sent(k["ta"], cid, "Salam")
    value = {"enabled": False, "student_dm": True, "read_receipts": True, "edit_minutes": 15}
    for bad in ({**value, "enabled": "no"}, {**value, "edit_minutes": 61}, {**value, "extra": 1}):
        assert admin.put("/api/admin/settings/messaging", {"value": bad}).status == 400
    assert app_db.client("teacher").put("/api/admin/settings/messaging", {"value": value}).status == 403
    assert admin.put("/api/admin/settings/messaging", {"value": value}).status == 200
    row = q("SELECT detail FROM audit WHERE action='settings_change' ORDER BY id DESC LIMIT 1")[0]["detail"]
    assert row.startswith("messaging · ") and '"enabled": true' in row and '"enabled": false' in row
    w = send(s7, cid, "Yazıram")
    assert w.status == 503 and "dayandırılıb" in w.json["error"]
    assert k["ta"].put(f"{API}/messages/{q('SELECT MAX(id) m FROM conversation_messages')[0]['m']}", {"text": "x"}).status == 503
    assert view(s7, cid).status == 200 and s7.get(f"{API}/conversations").status == 200
    assert admin.put("/api/admin/settings/messaging", {"value": {**value, "enabled": True}}).status == 200
    assert send(s7, cid, "Yenə yazıram").status == 201


# ---------------------------------------------------------------- the export (MSA-35)
def test_the_export_holds_the_whole_direct_conversation_and_one_s_own_class_messages(k):
    s1, lead, ta, s7 = k["s1"], k["lead"], k["ta"], k["s7"]
    cid = conv(s1, lead.user["id"])
    mine = sent(s1, cid, "Mənim sualım")
    theirs = sent(lead, cid, f"{MARK} müəllimin cavabı")
    gone = sent(lead, cid, f"{MARK} silinəcək")
    assert lead.delete(f"{API}/messages/{gone['id']}").status == 200
    edited = sent(s1, cid, "Əvvəlki")
    assert s1.put(f"{API}/messages/{edited['id']}", {"text": "Sonrakı"}).status == 200
    other_class = sent(s7, k["chat"], f"{MARK} sinif yoldaşı")
    own_class = sent(s1, k["chat"], "Sinifdə mənim mesajım")
    hidden = sent(s1, k["chat"], "Gizlənəcək")
    assert ta.post(f"{API}/messages/{hidden['id']}/hide", {}).status == 200
    assert s1.post(f"{API}/messages/{theirs['id']}/report", {"reason": "other", "note": "Qeydim"}).status == 201
    out = s1.get("/api/me/export").json["tables"]
    rows_ = {m["id"]: m for m in out["conversation_messages"]}
    assert {mine["id"], theirs["id"], gone["id"], edited["id"], own_class["id"], hidden["id"]} <= set(rows_)
    assert other_class["id"] not in rows_
    assert rows_[theirs["id"]]["text"] == f"{MARK} müəllimin cavabı" and rows_[gone["id"]]["text"] is None
    assert rows_[edited["id"]]["text"] == "Sonrakı" and rows_[hidden["id"]]["text"] == "Gizlənəcək"
    assert not [m for m in rows_.values() if {"first_text", "hidden_by", "client_key"} & set(m)]
    reports = out["message_reports"]
    assert len(reports) == 1 and reports[0]["note"] == "Qeydim"
    assert not {"snapshot", "open_reason", "decision_note", "opened_by", "decided_by", "parties", "faculties"} & set(reports[0])
    # SEC-MSG-4 (decision 22): «baxıldı» only, never the outcome, a sanction or an incident hold
    assert not {"outcome", "restrict_days", "hold_until", "decided_at", "opened_at", "author_student"} & set(reports[0])
    theirs_export = json.dumps(lead.get("/api/me/export").json["tables"].get("message_reports", []))
    assert theirs_export == "[]"                                                    # MSA-19: never in the author's export
    k["report"] = reports[0]["id"]


# ---------------------------------------------------------------- erasure (MSA-36)
def test_an_erasure_keeps_a_direct_conversation_and_blanks_one_s_class_messages(app_db, k, registrar):
    s7, ta = k["s7"], k["ta"]
    cid = conv(s7, ta.user["id"])
    direct = sent(s7, cid, "Şəxsi yazışmada qalan")
    fid = upload(s7, "mənim.pdf", b"%PDF-1.4\n" + b"7" * 200).json["id"]
    in_class = sent(s7, k["chat"], f"{MARK} sinifdə silinəcək", file_ids=[fid])
    reported = sent(s7, k["chat"], f"{MARK} şikayət olunan")
    assert k["s1"].post(f"{API}/messages/{reported['id']}/report", {"reason": "abuse"}).status == 201
    assert ta.post(f"{API}/conversations/{k['chat']}/silence", {"user_id": s7.user["id"], "days": 7}).status == 200
    s7.put(f"{API}/conversations/{cid}/mute", {"muted": True})
    run("INSERT INTO messaging_restrictions(user_id, until, set_by, created_at) VALUES(?, ?, ?, ?)",
        (s7.user["id"], store.iso(store.now() + timedelta(days=3)), uid("tedris"), store.iso(store.now())))
    me = s7.user["id"]
    rid = s7.post("/api/me/erase", {"reason": "Məzun oldum"}).json["id"]
    r = registrar.post(f"/api/privacy/requests/{rid}/decide", {"approve": True, "note": "Qanuna uyğun"})
    assert r.status == 200, r.text
    assert q("SELECT text FROM conversation_messages WHERE id=?", (direct["id"],))[0]["text"] == "Şəxsi yazışmada qalan"
    page = view(ta, cid).json
    assert page["other"]["full_name"] == f"#{me}" and page["can_write"] is False
    assert [m["author"] for m in page["messages"] if m["id"] == direct["id"]] == [f"#{me}"]
    gone = q("SELECT text, first_text, mentions, deleted_at FROM conversation_messages WHERE id=?", (in_class["id"],))[0]
    assert gone["text"] == "" and gone["deleted_at"] and not q("SELECT 1 FROM message_files WHERE message_id=?", (in_class["id"],))
    assert not q("SELECT 1 FROM message_terms WHERE message_id=?", (in_class["id"],))
    assert q("SELECT text FROM conversation_messages WHERE id=?", (reported["id"],))[0]["text"]      # under review: kept
    shown = {m["id"]: m for m in view(ta, k["chat"]).json["messages"]}
    assert shown[reported["id"]]["deleted"] and shown[reported["id"]]["text"] is None              # MSG-R3: «silinib» to the class
    assert MARK not in json.dumps(view(k["s1"], k["chat"]).json, ensure_ascii=False)
    assert MARK in q("SELECT snapshot FROM message_reports WHERE message_id=?", (reported["id"],))[0]["snapshot"]
    for table in ("conversation_members", "channel_reads", "messaging_restrictions"):
        assert q(f"SELECT COUNT(*) n FROM {table} WHERE user_id=?", (me,))[0]["n"] == 0, table  # nosec B608
    run("UPDATE files SET created_at=? WHERE id=?", (store.iso(store.now() - timedelta(days=2)), fid))
    job(messaging.clean_files)
    assert not q("SELECT 1 FROM files WHERE id=?", (fid,))
    for status in ("reviewing", "closed"):                                  # the report closes: the purge blanks the message
        run("UPDATE message_reports SET status=? WHERE message_id=?", (status, reported["id"]))
    run("UPDATE conversation_messages SET deleted_at=? WHERE id=?", (store.iso(store.now() - timedelta(days=31)), reported["id"]))
    job(messaging.purge, 730)
    assert q("SELECT text, blanked_at FROM conversation_messages WHERE id=?", (reported["id"],))[0]["text"] == ""


# ---------------------------------------------------------------- retention (MSA-37)
def text_columns() -> list[tuple[str, str]]:
    out = []
    for t in q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        for col in q(f'PRAGMA table_info("{t["name"]}")'):  # nosec B608
            if (col["type"] or "").upper() in ("TEXT", ""):
                out.append((t["name"], col["name"]))
    return out


def anywhere(word: str) -> list[str]:
    like = f"%{word}%"
    found = []
    for t, col in text_columns():
        try:
            if q(f'SELECT 1 FROM "{t}" WHERE CAST("{col}" AS TEXT) LIKE ? LIMIT 1', (like,)):  # nosec B608
                found.append(f"{t}.{col}")
        except Exception:                                                   # a virtual table's own columns
            continue
    return found


def test_the_purge_leaves_no_copy_of_an_old_message_and_works_in_batches(app_db, k, monkeypatch):
    s1, lead = k["s1"], k["lead"]
    word = "Plinkorvat"
    cid = conv(s1, lead.user["id"])
    shared = upload(s1, "ortaq.pdf", b"%PDF-1.4\n" + b"9" * 400).json["id"]
    msgs = [sent(lead, cid, f"{word} köhnə {i}") for i in range(5)]
    with_file = sent(s1, cid, f"{word} faylla", file_ids=[shared])
    assert lead.put(f"{API}/messages/{msgs[0]['id']}", {"text": f"{word} redaktə"}).status == 200
    path = q("SELECT path FROM files WHERE id=?", (shared,))[0]["path"]
    keeper = run("INSERT INTO files(owner_id, filename, path, size, mime, purpose, created_at) SELECT owner_id, filename, path, size, mime, "
                 "'submission', created_at FROM files WHERE id=?", (shared,))       # another row names the same blob
    old = store.iso(store.now() - timedelta(days=800))
    ids = [m["id"] for m in msgs] + [with_file["id"]]
    run(f"UPDATE conversation_messages SET created_at=?, edited_at=? WHERE id IN ({','.join('?' * len(ids))})", (old, old, *ids))  # nosec B608
    run("UPDATE files SET created_at=? WHERE id=?", (old, shared))
    fresh = sent(s1, cid, f"{word} təzə")
    monkeypatch.setattr(messaging, "PURGE_BATCH", 2)
    out = job(lambda c: messaging.purge(c, privacy.retention(c)["messaging_days"]))
    assert "messages 6" in out, out
    assert not q(f"SELECT 1 FROM conversation_messages WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))  # nosec B608
    assert [x for x in anywhere(word) if x != "conversation_messages.text"] == []          # only the fresh one is left
    assert q("SELECT text FROM conversation_messages WHERE id=?", (fresh["id"],))[0]["text"] == f"{word} təzə"
    assert not q("SELECT 1 FROM files WHERE id=?", (shared,)) and q("SELECT 1 FROM files WHERE id=?", (keeper,))
    assert (store.UPLOADS / path).is_file()                                                 # the other row's blob stays
    run("DELETE FROM files WHERE id=?", (keeper,))


def test_a_deleted_text_and_an_earlier_text_go_after_thirty_days_and_a_closed_copy_after_its_decision(app_db, k):
    s1, lead = k["s1"], k["lead"]
    word = "Grodwemp"
    cid = conv(s1, lead.user["id"])
    gone = sent(lead, cid, f"{word} silinmiş")
    lead.delete(f"{API}/messages/{gone['id']}")
    ed = sent(lead, cid, f"{word} əvvəl")
    lead.put(f"{API}/messages/{ed['id']}", {"text": "sonra"})
    days31 = store.iso(store.now() - timedelta(days=31))
    run("UPDATE conversation_messages SET deleted_at=? WHERE id=?", (days31, gone["id"]))
    run("UPDATE conversation_messages SET edited_at=? WHERE id=?", (days31, ed["id"]))
    fid = upload(lead, "yalnız.pdf", b"%PDF-1.4\n" + b"5" * 100).json["id"]
    only_file = sent(lead, cid, "", file_ids=[fid])
    lead.delete(f"{API}/messages/{only_file['id']}")
    run("UPDATE conversation_messages SET deleted_at=? WHERE id=?", (days31, only_file["id"]))
    run("UPDATE files SET created_at=? WHERE id=?", (days31, fid))
    job(messaging.purge, 730)
    assert q("SELECT text FROM conversation_messages WHERE id=?", (gone["id"],))[0]["text"] == ""
    assert not q("SELECT 1 FROM message_files WHERE message_id=?", (only_file["id"],))      # SEC-MSG-3: a file only goes too
    assert not q("SELECT 1 FROM files WHERE id=?", (fid,))
    assert q("SELECT blanked_at FROM conversation_messages WHERE id=?", (only_file["id"],))[0]["blanked_at"]
    assert q("SELECT first_text FROM conversation_messages WHERE id=?", (ed["id"],))[0]["first_text"] is None
    assert anywhere(word) == []
