"""Shared set-up of the messaging tests (Task 52): the classwork tests' course (classfix.build_class: rauf's lecture for
İT-25-1, İT-25-2 and KM-25-1, leyla's seminar for İT-25-1, elçin's for İT-25-2; aysel, s002 and s003 enrolled) and the
helpers that start a conversation, send, and change the university's messaging settings."""
from __future__ import annotations

import urllib.parse

from zeka.legacy import store

from .classfix import build_class, q, run, student, teacher, uid  # noqa: F401  (re-exported for the tests)

API = "/api/messaging"


DEMO = ("conversations", "conversation_members", "conversation_targets", "channel_reads", "conversation_messages", "message_terms")


def without_demo():
    """The demo's seeded conversations dropped (content/messaging.json, SC-03): these tests start from no conversation."""
    for t in DEMO:
        run(f"DELETE FROM {t}")  # nosec B608 - constant names


def start(client, other: int):
    return client.post(f"{API}/conversations", {"user_id": other})


def conv(client, other: int) -> int:
    r = start(client, other)
    assert r.status in (200, 201), r.text
    return r.json["id"]


def send(client, cid: int, text: str = "Salam", **kw):
    return client.post(f"{API}/conversations/{cid}/messages", {"text": text, **kw})


def sent(client, cid: int, text: str = "Salam", **kw) -> dict:
    r = send(client, cid, text, **kw)
    assert r.status == 201, r.text
    return r.json


def view(client, cid: int, **query):
    qs = ("?" + urllib.parse.urlencode(query)) if query else ""
    return client.get(f"{API}/conversations/{cid}{qs}")


def upload(client, name: str, data: bytes):
    return client.request("POST", f"{API}/files?name=" + urllib.parse.quote(name), raw=data,
                          headers={"Content-Type": "application/octet-stream"})


def messaging_settings(**values):
    """The university's ``messaging`` section with these values (the rest as stored)."""
    c = store.connect()
    try:
        t = store.setting(c, "tenant") or {}
        store.set_setting(c, "tenant", {**t, "messaging": {**(t.get("messaging") or {}), **values}})
        c.commit()
    finally:
        c.close()


def channel(client, course: int, *targets) -> int:
    r = client.post(f"{API}/channels", {"course_id": course, "targets": [{"group_id": g, "subgroup": s} for g, s in targets]})
    assert r.status == 201, r.text
    return r.json["id"]
