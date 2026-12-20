"""A browser's push subscription and a push service, for the push channel's tests (Task 50).

``Browser`` holds a subscription's keys as a browser does (it can open what was sent to it); ``PushService`` stands in for
``comms.service._post`` (the network is never reached and the host allow-list is never widened): it records each request,
opens its body with the subscriber's keys and answers with the status the test chose.
"""
from __future__ import annotations

import json
import secrets

from zeka.core import webpush
from zeka.legacy import store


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


class Browser:
    def __init__(self, host: str = "fcm.googleapis.com"):
        self.d = webpush.generate_key()
        self.public = webpush.public_key(self.d)
        self.auth = secrets.token_bytes(16)
        self.endpoint = f"https://{host}/fcm/send/{secrets.token_urlsafe(24)}"

    @property
    def path(self) -> str:
        return self.endpoint.split(".com", 1)[1]

    def json(self) -> dict:
        return {"endpoint": self.endpoint, "expirationTime": None,
                "keys": {"p256dh": webpush.b64u(self.public), "auth": webpush.b64u(self.auth)}}

    def open(self, body: bytes) -> dict:
        return json.loads(webpush.decrypt(body, self.d, self.public, self.auth))


class PushService:
    """The fake ``_post(host, path, headers, body, conns)``: answers ``status`` (or ``status(request)``), records everything."""

    def __init__(self, *browsers: Browser, status=201, retry_after=None, check=None):
        self.browsers = {b.path: b for b in browsers}
        self.status, self.retry_after, self.check = status, retry_after, check
        self.seen: list[dict] = []

    def add(self, b: Browser):
        self.browsers[b.path] = b

    def __call__(self, host, path, headers, body, conns):
        got = {"host": host, "path": path, "headers": dict(headers), "body": body}
        b = self.browsers.get(path)
        got["message"] = b.open(body) if b else None
        self.seen.append(got)
        if self.check:
            self.check(got)
        status = self.status(got) if callable(self.status) else self.status
        return status, self.retry_after
