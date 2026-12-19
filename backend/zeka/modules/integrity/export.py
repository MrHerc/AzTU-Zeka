"""The audit log's copy outside the database (Task 49, I-26; security amendments SA-07, SA-30).

The job ``audit.export`` (every 30 seconds) appends the audit rows written since its last run to ``audit.jsonl`` in
``ZEKA_AUDIT_SINK``, a folder outside the data directory, and ends each run that wrote something with the grade ledger's
head (``"t": "head"``): someone who cuts the ledger's tail between two daily roots is caught within half a minute (the
check compares every head with the chain). The file is only appended to, never through a link, each line carrying the
SHA-256 of the line before it, and every line names the audit id it reached (``cursor``): the next run starts after the
last line's, so nothing is lost when a run fails and nothing is written twice. ``ZEKA_AUDIT_SYSLOG=host:port`` also sends
each line as a syslog message over UDP; a syslog failure is audited (once an hour), never the job's failure.
"""
from __future__ import annotations

import json
import os
import socket
from pathlib import Path

from ...core import clock
from ...legacy.store import audit, iso, now
from . import repo, service

ENV, SYSLOG_ENV, FILE = "ZEKA_AUDIT_SINK", "ZEKA_AUDIT_SYSLOG", "audit.jsonl"
BATCH = 5000
SYSLOG_MAX = 2048                       # bytes of one datagram; a longer line is cut (its JSON then says so)


def sink() -> Path | None:
    v = os.environ.get(ENV, "").strip()
    return Path(v) if v else None


def _cursor(path: Path) -> tuple[int, dict | None]:
    """(the last audit id written, the last head written) from the file's last line."""
    raw = service.last_line(path)
    if not raw:
        return 0, None
    last = json.loads(raw)
    return int(last.get("cursor") or 0), ({"seq": last["seq"], "mac": last["mac"]} if last.get("t") == "head" else None)


def run(c) -> str:
    folder = sink()
    if not folder:
        return "no sink"
    problem = service.sink_problem(folder)
    if problem:
        return f"refused: the folder is {problem}"          # the ops check reports it (ops.check, manage.py status)
    path = folder / FILE
    cursor, written_head = _cursor(path)
    new = repo.audit_after(c, cursor, BATCH)
    head = repo.head(c)
    lines = [{"t": "audit", "cursor": r["id"], **r} for r in new]
    reached = new[-1]["id"] if new else cursor
    if head and (lines or written_head != {"seq": head["seq"], "mac": head["mac"]}):
        lines.append({"t": "head", "cursor": reached, "seq": head["seq"], "mac": head["mac"], "at": iso(now())})
    if not lines:
        return "nothing new"
    if not service.append_lines(path, lines):
        raise OSError(f"{FILE} cannot be written")             # the job fails, the ops check counts it; nothing is lost
    sent = _syslog(c, lines)
    return f"audit {len(new)} · up to #{reached}" + (f" · syslog {sent}" if sent is not None else "")


def _syslog(c, lines: list[dict]) -> int | None:
    """Each line as an RFC 5424 message over UDP to ``ZEKA_AUDIT_SYSLOG``; the number sent, None without one."""
    target = os.environ.get(SYSLOG_ENV, "").strip()
    if not target:
        return None
    host, _, port = target.rpartition(":")
    sent = 0
    try:
        if not host or not port.isdigit():
            raise OSError("ZEKA_AUDIT_SYSLOG must be host:port")
        addr = socket.getaddrinfo(host, int(port), type=socket.SOCK_DGRAM)[0]
        with socket.socket(addr[0], socket.SOCK_DGRAM) as s:
            s.settimeout(2)
            for x in lines:
                msg = f"<110>1 {clock.now().isoformat(timespec='seconds')} zeka zeka - audit - ".encode() + \
                    json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
                s.sendto(msg[:SYSLOG_MAX], addr[4])
                sent += 1
    except OSError as ex:
        hour = now().strftime("%Y-%m-%dT%H")
        if not repo.audited(c, "audit_syslog_failed", hour):
            audit(c, None, "audit_syslog_failed", "audit", f"{type(ex).__name__}: {ex}"[:300])
    return sent
