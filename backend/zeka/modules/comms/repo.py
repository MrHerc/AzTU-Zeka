"""SQL of the e-mail outbox (tasks/todo.md, Task 36, slice 2)."""
from __future__ import annotations

import json

from ...legacy.store import row, rows


def recipients(c, uids: list[int]) -> list[dict]:
    if not uids:
        return []
    return rows(c, f"SELECT id, email, prefs, status FROM users WHERE id IN ({','.join('?' * len(uids))})", tuple(uids))  # nosec B608


def user(c, uid: int):
    return row(c, "SELECT id, email, prefs, status FROM users WHERE id=?", (uid,))


def set_prefs(c, uid: int, prefs: dict):
    c.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps(prefs, ensure_ascii=False), uid))


def enqueue(c, user_id: int | None, address: str, kind: str, template: str, params: dict, lang: str, at: str):
    c.execute("INSERT INTO outbox(user_id,address,kind,template,params,lang,next_at,created_at) VALUES(?,?,?,?,?,?,?,?)",
              (user_id, address, kind, template, json.dumps(params, ensure_ascii=False), lang, at, at))


def due(c, at: str, limit: int) -> list[dict]:
    return rows(c, "SELECT * FROM outbox WHERE status='pending' AND next_at<=? ORDER BY next_at, id LIMIT ?", (at, limit))


def mark_sent(c, oid: int, at: str):
    c.execute("UPDATE outbox SET status='sent', sent_at=?, attempts=attempts+1, last_error=NULL WHERE id=?", (at, oid))


def mark_retry(c, oid: int, attempts: int, next_at: str, error: str):
    c.execute("UPDATE outbox SET attempts=?, next_at=?, last_error=? WHERE id=?", (attempts, next_at, error[:500], oid))


def mark_final(c, oid: int, status: str, attempts: int, error: str):
    c.execute("UPDATE outbox SET status=?, attempts=?, last_error=? WHERE id=?", (status, attempts, error[:500], oid))


# ---------------------------------------------------------------- push subscriptions (Task 50, CW-02)
def subscription_by_endpoint(c, endpoint: str):
    return row(c, "SELECT id, user_id, session_id, p256dh, auth FROM push_subscriptions WHERE endpoint=?", (endpoint,))


def add_subscription(c, uid: int, session_id: int | None, endpoint: str, host: str, p256dh: str, auth: str, agent: str, at: str) -> int:
    return c.execute("INSERT INTO push_subscriptions(user_id,session_id,endpoint,host,p256dh,auth,agent,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (uid, session_id, endpoint, host, p256dh, auth, agent, at)).lastrowid


def move_subscription(c, sid: int, uid: int, session_id: int | None, p256dh: str, auth: str, agent: str, at: str):
    """The endpoint now belongs to ``uid`` (another person signed in on that browser): nothing queued for the old owner goes."""
    c.execute("DELETE FROM push_outbox WHERE subscription_id=?", (sid,))
    c.execute("UPDATE push_subscriptions SET user_id=?, session_id=?, p256dh=?, auth=?, agent=?, created_at=?, last_ok_at=NULL WHERE id=?",
              (uid, session_id, p256dh, auth, agent, at, sid))


def refresh_subscription(c, sid: int, session_id: int | None, p256dh: str, auth: str, agent: str):
    c.execute("UPDATE push_subscriptions SET session_id=?, p256dh=?, auth=?, agent=? WHERE id=?", (session_id, p256dh, auth, agent, sid))


def subscriptions_of(c, uid: int) -> list[dict]:
    return rows(c, "SELECT id, session_id, host, agent, created_at, last_ok_at FROM push_subscriptions WHERE user_id=? "
                   "ORDER BY created_at DESC, id DESC", (uid,))


def delete_subscriptions(c, ids: list[int]) -> int:
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    c.execute(f"DELETE FROM push_outbox WHERE subscription_id IN ({marks})", tuple(ids))  # nosec B608 (placeholders only)
    return c.execute(f"DELETE FROM push_subscriptions WHERE id IN ({marks})", tuple(ids)).rowcount  # nosec B608


def subscription_ids(c, *, user_id: int | None = None, session_id: int | None = None) -> list[int]:
    if user_id is not None:
        return [r["id"] for r in rows(c, "SELECT id FROM push_subscriptions WHERE user_id=?", (user_id,))]
    return [r["id"] for r in rows(c, "SELECT id FROM push_subscriptions WHERE session_id=?", (session_id,))]


def delete_all_subscriptions(c) -> int:
    c.execute("DELETE FROM push_outbox WHERE status='pending'")
    return c.execute("DELETE FROM push_subscriptions").rowcount


def count_subscriptions(c) -> int:
    return row(c, "SELECT COUNT(*) n FROM push_subscriptions")["n"]


# ---------------------------------------------------------------- the push outbox (Task 50, CW-03 and CW-04)
def push_targets(c, uids: list[int]) -> list[dict]:
    """Each subscription of these people, with the person's settings and state."""
    return rows(c, "SELECT s.id, s.user_id, u.prefs, u.status FROM push_subscriptions s JOIN users u ON u.id=s.user_id "
                   f"WHERE s.user_id IN ({','.join('?' * len(uids))})", tuple(uids))  # nosec B608 (placeholders only)


def enqueue_push(c, items: list[tuple]):
    """(subscription, user, kind, payload, urgency, topic, next_at, expires_at, created_at) each."""
    c.executemany("INSERT INTO push_outbox(subscription_id,user_id,kind,payload,urgency,topic,next_at,expires_at,created_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?)", items)


def push_due(c, at: str, limit: int) -> list[dict]:
    return rows(c, "SELECT o.id, o.subscription_id, o.user_id, o.kind, o.payload, o.urgency, o.topic, o.attempts, o.expires_at, "
                   "s.endpoint, s.host, s.p256dh, s.auth, u.prefs, u.status AS user_status FROM push_outbox o "
                   "JOIN push_subscriptions s ON s.id=o.subscription_id JOIN users u ON u.id=o.user_id "
                   "WHERE o.status='pending' AND o.next_at<=? ORDER BY o.next_at, o.id LIMIT ?", (at, limit))


def push_wait(c, oid: int, next_at: str):
    c.execute("UPDATE push_outbox SET next_at=? WHERE id=? AND status='pending'", (next_at, oid))


def push_retry(c, oid: int, attempts: int, next_at: str, status: int | None, error: str):
    c.execute("UPDATE push_outbox SET attempts=?, next_at=?, last_status=?, last_error=? WHERE id=?", (attempts, next_at, status, error[:300], oid))


def push_end(c, oid: int, status: str, attempts: int, code: int | None, error: str | None, at: str | None = None):
    """The row's last state; its payload goes (SA-38)."""
    c.execute("UPDATE push_outbox SET status=?, attempts=?, last_status=?, last_error=?, sent_at=?, payload=NULL WHERE id=?",
              (status, attempts, code, error[:300] if error else None, at, oid))


def subscription_ok(c, sid: int, at: str):
    c.execute("UPDATE push_subscriptions SET last_ok_at=? WHERE id=?", (at, sid))


def push_counts(c, since: str) -> dict:
    """The outbox since ``since``: rows per status, and those a push service refused as wrong (an ops warning)."""
    got = {r["status"]: r["n"] for r in rows(c, "SELECT status, COUNT(*) n FROM push_outbox WHERE created_at>=? GROUP BY status", (since,))}
    return {"pending": got.get("pending", 0), "sent": got.get("sent", 0), "failed": got.get("failed", 0), "expired": got.get("expired", 0),
            "dropped": got.get("dropped", 0)}


# ---------------------------------------------------------------- the notification fan-out (Task 50, SA-40)
def fanout_add(c, kind: str, title: str, body: str, link: str, recipients: list[int], email: bool, push: bool, at: str) -> int:
    return c.execute("INSERT INTO notify_fanout(kind,title,body,link,recipients,email,push,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (kind, title, body, link, json.dumps(recipients), int(email), int(push), at)).lastrowid


def fanout_next(c):
    return row(c, "SELECT * FROM notify_fanout ORDER BY id LIMIT 1")


def fanout_sent(c, fid: int, sent: int):
    c.execute("UPDATE notify_fanout SET sent=? WHERE id=?", (sent, fid))


def fanout_done(c, fid: int):
    c.execute("DELETE FROM notify_fanout WHERE id=?", (fid,))


def withdraw(c, link: str, uids: list[int], topics: list[str]) -> int:
    """The users' notifications linked to ``link``, their pushes about it not sent yet (by topic: kind and link), their
    e-mail copies of them not sent yet, and a fan-out of it still under way; the notifications removed."""
    n = 0
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        marks = ",".join("?" * len(part))
        n += c.execute(f"DELETE FROM notifications WHERE user_id IN ({marks}) AND link = ?", (*part, link)).rowcount  # nosec B608
        if topics:
            c.execute(f"DELETE FROM push_outbox WHERE user_id IN ({marks}) AND status = 'pending' "  # nosec B608
                      f"AND topic IN ({','.join('?' * len(topics))})", (*part, *topics))
        mails = [r["id"] for r in rows(c, f"SELECT id, params FROM outbox WHERE user_id IN ({marks}) AND status = 'pending' "  # nosec B608
                                          "AND template = 'notification'", tuple(part)) if (json.loads(r["params"]) or {}).get("link") == link]
        if mails:
            c.execute(f"DELETE FROM outbox WHERE id IN ({','.join('?' * len(mails))})", tuple(mails))  # nosec B608
    c.execute("DELETE FROM notify_fanout WHERE link = ?", (link,))
    return n


def withdraw_own(c, link: str, uid: int, topics: list[str]) -> int:
    """One person's notifications linked to ``link``, their pending pushes of these topics and their pending e-mail
    copies of them (Task 52, MSA-21: the fan-out of the others is left alone)."""
    n = c.execute("DELETE FROM notifications WHERE user_id = ? AND link = ?", (uid, link)).rowcount
    if topics:
        c.execute(f"DELETE FROM push_outbox WHERE user_id = ? AND status = 'pending' AND topic IN ({','.join('?' * len(topics))})",  # nosec B608
                  (uid, *topics))
    mails = [r["id"] for r in rows(c, "SELECT id, params FROM outbox WHERE user_id = ? AND status = 'pending' AND template = 'notification'",
                                   (uid,)) if (json.loads(r["params"]) or {}).get("link") == link]
    if mails:
        c.execute(f"DELETE FROM outbox WHERE id IN ({','.join('?' * len(mails))})", tuple(mails))  # nosec B608
    return n
