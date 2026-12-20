"""Who acts, from where, in which session and role, under which request id (Task 49, I-08; SA-26).

The dispatcher (core/web.py) starts a context for every request with a server-made request id and the client's address,
``legacy/common.before()`` adds the signed-in user, and the dispatcher clears it when the answer is sent: a keep-alive
connection's next request runs on the same thread and must never inherit it. Outside a request (a CLI command, a job)
the role is ``system``. The audit log and the grade ledger read it.
"""
from __future__ import annotations

import secrets
from contextvars import ContextVar

SYSTEM = {"actor_id": None, "role": "system", "ip": None, "session": None, "request_id": None}
_CTX: ContextVar[dict | None] = ContextVar("zeka_request", default=None)


def new_id() -> str:
    """128 random bits as hex: a request id is never taken from the client (it would carry text into the logs)."""
    return secrets.token_hex(16)


def start(**values):
    """A new context; returns the token ``reset`` takes to put the one before it back."""
    return _CTX.set({**SYSTEM, **values})


def reset(token) -> None:
    _CTX.reset(token)


def update(**values) -> None:
    cur = _CTX.get()
    if cur is None:
        start(**values)
    else:
        cur.update(values)


def clear() -> None:
    _CTX.set(None)


def get() -> dict:
    return _CTX.get() or SYSTEM
