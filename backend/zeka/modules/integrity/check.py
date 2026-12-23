"""The integrity check (Task 49, I-24; security amendments SA-07, SA-09, SA-10, SA-12, SA-35): seven checks of the
grade ledger against itself, its anchors outside the database, the records it describes, the exams' own chains, the QR
documents and the latest backup. The job ``integrity.check`` runs it at 03:00 (not while an exam is open) and records
the result; ``manage.py integrity-check`` runs it on a read-only connection and records nothing.

1. ``chain``: every event in order, no gap, each linked to the one before and its MAC valid under a known key; every
   guarding trigger and protected table exactly as the migrations made it (its text's SHA-256, never just its name),
   and no other trigger on a ledger table.
2. ``roots``: every anchor (``integrity_roots``, the outside ``roots.jsonl``, the chain heads in the audit export, and
   ``--root``) is an event of the chain with the same MAC; an anchor beyond the head is a cut tail. A range lost to a
   recorded restore (``manage.py integrity-restore``) is listed apart, never as clean.
3. ``state``: the ledger replayed (scores, final grades, attendance marks, opening balances and the classwork scores a
   component's cell is computed from, MRG-SEC-1) equals the tables; a row
   changed, added or removed without its event is named with its key, its last writer and time; each statement's state,
   each later sheet's students, each closed term and every lock equal what the ledger's own events made them (a
   statement set back to open or a lock removed behind the triggers is found even when the triggers are made again).
4. ``finals``: an open final grade equals the one computed now from the published scores and attendance; a closed one
   equals the frozen row of the student's latest statement that gave a result (an absence from a retake leaves the
   earlier result in force).
5. ``exams``: an online exam's score in the journal equals what the exam's own chain released, regraded or corrected.
6. ``documents``: each issued document is the row the application signed (``store.payload_state``), revoked and replaced
   ones too; a statement still in force shows its statement's rows, a transcript in force its student's final grades (a
   correction replaces the transcripts it outdates; one outdated before that rule is listed, not failed).
7. ``backup``: the latest backup set, decrypted into a private temporary folder outside the data directory and opened
   read-only, holds a prefix of the live chain and the same closed statement rows; the folder is removed whatever happens.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from ...core import backup as backups
from ...core import clock, ledger
from ...legacy import store
from ..exam import service as exam
from ..journal import service as journal
from . import repo, service

CHECKS = ("chain", "roots", "state", "finals", "exams", "documents", "backup")
GENESIS = "0" * 64
KEEP = 200                                  # findings kept per check (all are counted)
AUDIT_SINK_ENV, AUDIT_FILE = "ZEKA_AUDIT_SINK", "audit.jsonl"
CELL_KINDS = frozenset({"baseline", "draft", "publish", "change", "exam", "regrade", "import", "correct"})
FINAL_KINDS = frozenset({"baseline", "final", "final_drop", "import"})
OPENING_KINDS = frozenset({"baseline", "opening", "import"})
NOT_CELLS = ("final", "attendance", "opening")
STATEMENT_KINDS = {"submit": "submitted", "return": "open", "close": "closed", "retake": "open"}
LOCK_KINDS = frozenset({"close", "unlock", "lock"})

# SA-09: the SHA-256 of each guarding trigger's and each protected table's text in sqlite_master, as the migrations made
# them. A new migration that adds or changes one updates this map in the same change (tests/unit/test_integrity_check.py
# compares it with a fresh database).
TRIGGERS: dict[str, str] = {
    "academic_orders_no_delete": "934bab660ed0c5a6a577e644f107bd07d03b30d29fdc88ca3a7d9086e90e7364",
    "academic_orders_used": "7c5c02061774efb87e4b11c952769770d2deb2a1a9153463c05c9014ae00fe9b",
    "academic_terms_closed": "90a225e59c6a6cf1a713f581007e688c96ae8765b54084c862e663fa1368b513",
    "admin_requests_no_delete": "2862a26d32758d683629f0dbb391ad6d8f3bcee62d18c39d5e719fd1bac980c3",
    "admin_requests_once": "a9e203b56e892fea50eaf1944c4c970350cb2ddf69b2b30e406080008db3938f",
    "attendance_locked_delete": "f67f0399fc14876a0ec5be0f6a275ee3714dc125de1a54df2553badc87437159",
    "attendance_locked_insert": "5d7134c0a0c356ab990a94cf4c76ea1ab82395c2694a003c257b424a8fc7b4ed",
    "attendance_locked_update": "0d4007ee60bb5581d9dc9d52cb08ed36c6cb09206bb9b96f1a81e1567e226895",
    "attendance_opening_locked_delete": "d585167a13dd8a56d181c7df6ad74d9f3366afb6fc064d57c4a0bf18b592af15",
    "attendance_opening_locked_insert": "42e410f80acc66e18ece33dec7a0c70d7eed76c6f1d574da87cfd89c01b0c4d7",
    "attendance_opening_locked_update": "7e6069cd19e8a02c179b3a98dc38aa8c41d11c9d010a701cbe1069b86008f26d",
    "audit_no_early_delete": "42d656a01eee2ac56d0db05a0e6453c7f312439959b81c36d2978a1063032cb7",
    "audit_no_update": "d09dfc7614bc37afa0dfb2044cd0b6e480b09712831209210f4b1b8c3cf0961b",
    "documents_superseded_once": "9f9746373367ae3ee39867f84d858612b046bf3401bfd9398356e9f3369ad4a3",
    "exam_events_no_delete": "96adadd6a890972d7172a2aa95156f539ebb2f689ad4c03cd4c0d0dc42e5d7c4",
    "exam_events_no_update": "f73d2bc4e23a7554f60905c611bd9268c7613854385525013f3fe88018bc2056",
    "final_grades_locked_delete": "331b544d32eaee03b12e2f1047b0c206ac8f8cfe72cf791a15566c5faf7011f0",
    "final_grades_locked_insert": "e97f25d820811dd98199c1918d252e1b7ab12b4b6ae62809cb17d38ab6a9655b",
    "final_grades_locked_update": "51eb391162c0c5a4843b9cbe13a3ef65658c7ff87aba16b553906c9ccc045a50",
    "grade_changes_no_delete": "abfb4be696ac9ae242e0c37cb0d9658ef46b393b655d791a54ec334586e3eb18",
    "grade_changes_no_update": "fe41912b461bfba917607581c0774fa3e4c6ecc51f709334bffc4935ff23d364",
    "grade_corrections_flow": "cdc15ba7be981f7da4cc6db5c6d7e6be45a6708fb47d3355d901ef4386fe460b",
    "grade_corrections_no_delete": "dc23add5835aa55c0799ef24857d614de680e63b044fa6fe692b7bdeb1fcecea",
    "grade_events_no_delete": "04970799b6f89866cf568c85a7297c16af10ef76c8f6daa7671a384915925b11",
    "grade_events_no_update": "4e4a607df469244f419c2793f257da5ff788a417bc8e90970275264fc5c5c43b",
    "grade_locks_no_delete": "5884e6f0bb9b6f6777e251044db9f7d3b59bb79d3ba6a35a116681bb15a57fe7",
    "grade_locks_no_update": "35fef696cb605c9f39452b1ec20cd92eb2217d2a27b124f1b0e56f67eabdaa62",
    "grade_statement_rows_no_delete": "b5c49a405b869493d9345cafcd8971ebbb0355cfe73830f56728778ff6326d4d",
    "grade_statement_rows_no_update": "5de1fa08c487299b0ba2c10d2d21ba70c6ac741ed1f4929a20cca8a88ac3dd11",
    "grade_statement_students_no_delete": "ff7e83714ec0cbabc32f9dceae5776cc5b188db4ace6fbf159f17def205bdcf7",
    "grade_statement_students_no_update": "43c060fc40dd033152e5f91480766132bb05e53fc87ab7f46c22bb90aa7eb059",
    "grade_statements_closed": "81657b8044f77a51037e71b918fbb96f841506245badc01fc43fac763e10102f",
    "grade_statements_key": "d62d2356dbe69c377633faae2f3b5ea44ba7c4bdd1b97a71aa52d46c86e1ba69",
    "grade_statements_no_delete": "33d78c8a65e4721493801023589724bd9dfe32d433aafcbe65a8e0501ec60bdd",
    "grades_locked_delete": "8a3f071394b71916bc2a6c9849df091917da314792a634550e2e157a9918df54",
    "grades_locked_insert": "cecf9a8337b9caf4ade16d44eace9105ad69c75e2fe3b1eda7b1f2676574d34b",
    "grades_locked_update": "005e5762ee31acad6801280883c9baff988d212e25124c45364d09e611623aae",
    "grading_snapshots_frozen": "53cc5c27dd637a0b6e6e7734ae310ee86804563de77ce8f4defcf4cd2e2e3fbf",
    "grading_snapshots_no_delete": "489570b8c3bb7517968ed6cfc1fb2f57f113037d27d8193525ec7eacb64a43b8",
    "integrity_alerts_escalated_once": "90ea612822c8717a6103232394fc82e4e07ad36983e877e6cd89aa2af6a6d80f",
    "integrity_alerts_no_delete": "31fe55133214e7b208a57e600020dd0338a33b68dc899798df8350c65996cca8",
    "integrity_alerts_no_rewrite": "b606dea885ad3be3868dd72a62cff095b93a7970cf3dd9b8fd717adb76559e30",
    "integrity_checks_no_delete": "9619cd3d31c2f764eea1872a73b4161380daa4f360ae869d1b4b5461d0dc837c",
    "integrity_checks_no_update": "974e1b38c41dad94b9baa94e8bd5c2bad1004bfd8c46000ab827f4753427cc06",
    "integrity_roots_no_delete": "d7c2c4de9fe2aa901d06b66ad9ffc2c2004d1faefd92e36a74d9aa9828d1ffdf",
    "integrity_roots_no_update": "e8e1314022a8fc4eb42c002b9c16911e229b59b7b37332d2e1cd31feb4214f5e",
    "role_grants_no_admin_mix": "77ad570aa8f76cdb3077aea3d914f36191a334ea7783259442b843450e56609c",
    "role_grants_no_admin_mix_update": "828ab22579cfbe2d18e033ac263f71999d884a1a4e0b52c77a6cb210fc650a9c",
    "role_grants_scope_insert": "d3587c7ccb21e8a568b03e1f23d8bc1e547de54ed3c2c6cc729abbbfece51c01",
    "role_grants_scope_update": "d316b7e96def2a765eba5b34860ca1cc9ac04ca256bb98e38a929cad792039b1",
    "scheme_proposals_decided": "e366b15b04f62a872bccb0e1d112480d3ef67cb336fb385b87d6fc2b5cd0e326",
    "scheme_proposals_no_delete": "9ff6808b330a97f09ac2ca4fd60d9fcf3601c7a5619743d25e6015e2f0dfc6f7",
    "status_events_no_delete": "7de3353990900935829d446178247e1f0c152e81b61ebbb305d09d155e893911",
    "status_events_no_update": "caa412602fd1b2868ffdf2b8a34553917ae9765946d493ee906dee7800ccd120",
    "users_no_admin_mix": "8f8b121a44d28a562bccdbcfff4ce37dc35c88504cdae2fd4da662d633da962a",
}
TABLES: dict[str, str] = {
    "academic_orders": "57f9ecb60164c6abe32c673d0f905cf5ff789f058df032c640f5b45788bae635",
    "audit": "8cbe8cbef93e12c4c951432b74a225798b21ce7763e8b663d30d49ef73452a42",
    "exam_events": "5c5b6ae6b15712115aa96daa304a2b6322efe4fa5d38ec6f6efb1f780d9a7293",
    "grade_changes": "e468b47c2969286787bc720840d91455d009c86c70ab34c49dd16d381dd22dcc",
    "grade_corrections": "7aa17cfb7b85f8557b881751f90437e49af459f66f5ad3d290775448b88500aa",
    "grade_events": "9cdac7c311c6c5ca5819590d5c8c54579db1914cd40599ad05e7bbe7b02a45a4",
    "grade_locks": "8446d8d72cc2bb5b9c9a51ca4529f9e4b0c17f1c502e7c68737d13a003130c56",
    "grade_statement_rows": "7516c021439f5dd2fb9d18604530fab9b780b80d098d83cbfb0d6c9e6709b0a8",
    "grade_statement_students": "f94d6c15a14b81ff1f2235699cdd9a2a0bab835d4f8d5ff82a7455b51c888636",
    "grade_statements": "4bb25c73383a4c575b04dd990331fdcdaddfb53390dbaa564de703e278359505",
    "grading_snapshots": "f5711fcb60a24449225f65752320d8eac755f6ee97d2de609243ee30a947fd0a",
    "integrity_alerts": "6f1c0e71e0f863e78b0b74f9da9fcc2c8aaf958429869d205cdb395307a09f97",
    "integrity_checks": "48a47f7b7d2f98af3fdc2941630bcf45ba0d6ee606e2bae36ad68a9b367d2fa9",
    "integrity_roots": "8294a70ca956bbcb1fc8099aff1f68f126fbde19d312382049f0e1c639772038",
}
# the tables no trigger may be added to without this map knowing it (any other trigger there could rewrite a record)
LEDGER_TABLES = ("grade_events", "grades", "final_grades", "attendance", "attendance_opening", "grade_changes", "grade_locks",
                 "grade_statement_rows", "grade_statements", "grade_corrections", "academic_orders", "integrity_roots",
                 "integrity_alerts", "integrity_checks", "grading_snapshots", "exam_events")


def digest(sql: str | None) -> str:
    """The SHA-256 of a schema object's text with its runs of white space made one: a trigger re-created with another
    condition (``WHEN 0``) changes it, a SQLite version that lays the text out differently does not."""
    return hashlib.sha256(" ".join((sql or "").split()).encode()).hexdigest()


def schema_digest(c) -> tuple[dict[str, str], dict[str, str]]:
    """({trigger: sha256}, {protected table: sha256}) of the database as it is."""
    triggers, tables = {}, {}
    for r in repo.schema(c):
        digest_ = digest(r["sql"])
        if r["type"] == "trigger" and (r["name"] in TRIGGERS or r["tbl_name"] in LEDGER_TABLES):
            triggers[r["name"]] = digest_
        elif r["type"] == "table" and r["name"] in TABLES:
            tables[r["name"]] = digest_
    return triggers, tables


def _part() -> dict:
    return {"status": "ok", "findings": [], "count": 0, "note": None}


def _add(part: dict, finding: dict) -> None:
    part["count"] += 1
    if len(part["findings"]) < KEEP:
        part["findings"].append(finding)


def run(c, *, root: str | None = None, backup_set: Path | None = None, backup_key: str | None = None) -> dict:
    """Every check on one consistent reading of the database (one read transaction); nothing is written. ``root``: a
    root from an e-mail; ``backup_set``: a ``zeka-*.enc`` (default: the newest in the backup folder) and its key file."""
    if not ledger.loaded():
        ledger.load(store.DATA, False)
    started = clock.now().isoformat(timespec="seconds")
    parts = {name: _part() for name in CHECKS}
    restore: list[dict] = []
    own = not c.in_transaction                 # inside the caller's transaction the reads are one reading already
    if own:
        c.execute("BEGIN")
    try:
        head, replay = _chain(c, parts["chain"])
        for name, fn in (("roots", lambda p: restore.extend(_roots(c, p, head, root))), ("state", lambda p: _state(c, p, replay)),
                         ("finals", lambda p: _finals(c, p)), ("exams", lambda p: _exams(c, p)), ("documents", lambda p: _documents(c, p)),
                         ("backup", lambda p: _backup(c, p, backup_set, backup_key))):
            try:
                fn(parts[name])
            except Exception as ex:                 # noqa: BLE001  one check that cannot finish is a finding, the others still run
                _add(parts[name], {"problem": "check_error", "detail": f"{type(ex).__name__}: {ex}"[:300]})
    finally:
        if own:
            c.rollback()
    for p in parts.values():
        if p["status"] != "skipped":
            p["status"] = "findings" if p["count"] else "ok"
        p["findings_total"] = p.pop("count")
    status = "findings" if any(p["status"] == "findings" for p in parts.values()) else "clean"
    return {"started_at": started, "finished_at": clock.now().isoformat(timespec="seconds"), "status": status,
            "head_seq": head["seq"] if head else None, "checks": parts, "restore": restore}


# ---------------------------------------------------------------- 1. the chain and its guards
def _chain(c, part: dict) -> tuple[dict | None, dict]:
    expect, prev, last = 1, GENESIS, None
    replay: dict = {"cells": {}, "finals": {}, "history": {}, "openings": {}, "statements": {}, "members": {}, "terms": {}, "locks": [],
                    "works": {}}
    for r in repo.events(c):
        r = dict(r)
        if r["seq"] != expect:
            _add(part, {"problem": "gap" if r["seq"] > expect else "order", "seq": expect, "found": r["seq"]})
        if r["prev"] != prev:
            _add(part, {"problem": "link", "seq": r["seq"]})
        if not ledger.known(r["kid"]):
            _add(part, {"problem": "unknown_key", "seq": r["seq"], "kid": r["kid"]})
        elif not ledger.verify(r["kid"], {k: r[k] for k in journal.EVENT_COLS}, r["mac"]):
            _add(part, {"problem": "mac", "seq": r["seq"]})
        expect, prev, last = r["seq"] + 1, r["mac"], r
        _replay(replay, r)
    triggers, tables = schema_digest(c)
    for name, digest in TRIGGERS.items():
        if name not in triggers:
            _add(part, {"problem": "trigger_missing", "name": name})
        elif triggers[name] != digest:
            _add(part, {"problem": "trigger_changed", "name": name})
    for name in sorted(set(triggers) - set(TRIGGERS)):
        _add(part, {"problem": "trigger_extra", "name": name})
    for name, digest in TABLES.items():
        if tables.get(name) != digest:
            _add(part, {"problem": "table_changed" if name in tables else "table_missing", "name": name})
    return ({"seq": last["seq"], "mac": last["mac"]} if last else None), replay


def _replay(state: dict, e: dict) -> None:
    """One event into the replayed records (``_state`` compares them with the tables)."""
    kind, comp, mark = e["kind"], e["component"], (e["new"], e["seq"], e["at"], e["actor_id"])
    ref = e["ref"] or ""
    if kind in STATEMENT_KINDS and ref.startswith("statement#"):
        sid = int(ref.split("#")[1])
        state["statements"][sid] = (STATEMENT_KINDS[kind], e["seq"], e["at"], e["actor_id"])
        if kind == "retake":
            state["members"][sid] = (sorted(json.loads(e["new"] or "{}").get("students") or []), e["seq"], e["at"], e["actor_id"])
    if kind in LOCK_KINDS and e["course_id"] is not None:
        state["locks"].append({k: e[k] for k in ("kind", "course_id", "user_id", "new", "ref", "seq", "at", "actor_id")})
    if kind == "term_close" and ref.startswith("term#"):
        state["terms"][int(ref.split("#")[1])] = mark
    if kind == "work" and ref.startswith("submission#"):
        state["works"][int(ref.split("#")[1])] = (*mark, e["user_id"], e["course_id"], e["component"])   # whose, where (SEC-MRG-D)
    if comp == "final" and kind in FINAL_KINDS:
        if e["course_id"] is not None:
            state["finals"][(e["user_id"], e["course_id"])] = mark
        elif (e["ref"] or "").startswith("final_grades#"):
            state["history"][int(e["ref"].split("#")[1])] = mark
    elif comp == "opening" and kind in OPENING_KINDS and (e["ref"] or "").startswith("attendance_opening#"):
        state["openings"][int(e["ref"].split("#")[1])] = mark
    elif comp not in NOT_CELLS and comp and kind in CELL_KINDS and e["user_id"] is not None and e["course_id"] is not None:
        state["cells"][(e["user_id"], e["course_id"], comp)] = mark


# ---------------------------------------------------------------- 2. the anchors
def _sink_lines(path: Path, part: dict, source: str) -> list[dict]:
    """The lines of a hash-chained JSONL file; a broken line chain is a finding (a line removed, changed or inserted)."""
    out, prev = [], b""
    try:
        with open(path, "rb") as f:
            for n, raw in enumerate(f, start=1):
                line = raw.rstrip(b"\n")
                try:
                    entry = json.loads(line)
                except ValueError:
                    _add(part, {"problem": "sink_unreadable", "source": source, "line": n})
                    prev = line
                    continue
                if entry.get("prev") != hashlib.sha256(prev).hexdigest():
                    _add(part, {"problem": "sink_link", "source": source, "line": n})
                prev = line
                out.append({**entry, "_line": n})
    except FileNotFoundError:
        return []
    return out


def _anchors(c, part: dict, root: str | None) -> list[dict]:
    out = [{"seq": r["seq"], "mac": r["mac"], "at": r["at"], "source": f"integrity_roots#{r['id']}"} for r in repo.all_roots(c)]
    folder = service.sink()
    if folder:
        lines = _sink_lines(folder / service.SINK_FILE, part, "roots.jsonl")
        if not lines and repo.any_sunk(c):                  # the file the roots were written to is gone or emptied
            _add(part, {"problem": "sink_missing", "source": "roots.jsonl"})
        out += [{"seq": x.get("seq"), "mac": x.get("mac"), "at": x.get("at"), "source": f"roots.jsonl:{x['_line']}"} for x in lines]
    audit_dir = os.environ.get(AUDIT_SINK_ENV, "").strip()
    if audit_dir:
        heads = [x for x in _sink_lines(Path(audit_dir) / AUDIT_FILE, part, "audit.jsonl") if x.get("t") == "head"]
        out += [{"seq": x.get("seq"), "mac": x.get("mac"), "at": x.get("at"), "source": f"audit.jsonl:{x['_line']}"} for x in heads]
    if root:
        out.append({"seq": None, "mac": root.strip().lower(), "at": None, "source": "--root"})
    return out


def _restores(c) -> list[dict]:
    out = []
    for r in repo.restores(c):
        try:
            data = json.loads(r["new"] or "{}")
        except ValueError:
            data = {}
        out.append({"seq": r["seq"], "at": r["at"], "by": r["actor_id"], "from_seq": int(data.get("from_seq") or 0), "lost": 0})
    return out


def _covered(a: dict, restores: list[dict]) -> dict | None:
    """The recorded restore whose lost range holds this anchor: written before the restore, beyond the event it went back to."""
    return next((r for r in restores if a["at"] and a["at"] <= r["at"] and a["seq"] > r["from_seq"]), None)


def _roots(c, part: dict, head: dict | None, root: str | None) -> list[dict]:
    restores = _restores(c)
    for a in _anchors(c, part, root):
        if a["seq"] is None:                                 # --root: any event of the chain
            if not repo.event_by_mac(c, a["mac"]):
                _add(part, {"problem": "root_not_in_chain", "source": a["source"]})
            continue
        ev = repo.event_at(c, a["seq"]) if isinstance(a["seq"], int) else None
        if ev and ev["mac"] == a["mac"]:
            continue
        lost = _covered(a, restores)
        if lost:                                             # SA-12: the range a recorded restore lost, shown apart
            lost["lost"] += 1
            continue
        _add(part, {"problem": "beyond_head" if not ev else "anchor_differs", "seq": a["seq"], "source": a["source"],
                    "head": head["seq"] if head else 0})
    return [r for r in restores if r["lost"]]


def lost_anchors(c) -> tuple[int, list[dict], list[dict]]:
    """For ``manage.py integrity-restore``: (the chain's head, the outside anchors beyond it, those at or below it whose
    MAC differs). A restore from a backup of this database leaves only the first kind (SA-12)."""
    h = repo.head(c)
    head = h["seq"] if h else 0
    beyond, differ = [], []
    recorded = _restores(c)
    for a in _anchors(c, _part(), None):
        if not a["source"].startswith(("roots.jsonl", "audit.jsonl")) or not isinstance(a["seq"], int):
            continue
        if _covered(a, recorded):                           # a range lost to a restore recorded already
            continue
        if a["seq"] > head:
            beyond.append(a)
        elif (repo.event_at(c, a["seq"]) or {}).get("mac") != a["mac"]:
            differ.append(a)
    return head, beyond, differ


# ---------------------------------------------------------------- 3. the records against the replayed ledger
def _finding(problem: str, key: dict, mark, live_by=None, live_at=None) -> dict:
    out = {"problem": problem, **key}
    if mark:
        out |= {"event_seq": mark[1], "event_at": mark[2], "event_actor": mark[3]}
    if live_by is not None or live_at is not None:
        out |= {"row_by": live_by, "row_at": live_at}
    return out


def _state(c, part: dict, replay: dict) -> None:
    cells = dict(replay["cells"])
    for r in repo.grades(c):
        r = dict(r)
        key = (r["user_id"], r["course_id"], r["component"])
        mark = cells.pop(key, None)
        if not mark or mark[0] != journal.cell_text(r):
            _add(part, _finding("no_event" if not mark else "differs",
                                {"table": "grades", "user_id": key[0], "course_id": key[1], "component": key[2]}, mark, r["entered_by"],
                                r["updated_at"]))
    for (uid, cid, comp), mark in cells.items():
        if mark[0] is not None:
            _add(part, _finding("row_missing", {"table": "grades", "user_id": uid, "course_id": cid, "component": comp}, mark))
    finals, history = dict(replay["finals"]), dict(replay["history"])
    for r in repo.finals(c):
        r = dict(r)
        mark = finals.pop((r["user_id"], r["course_id"]), None) if r["course_id"] is not None else history.pop(r["id"], None)
        if not mark or mark[0] != journal.final_text(r):
            _add(part, _finding("no_event" if not mark else "differs", {"table": "final_grades", "user_id": r["user_id"],
                                                                       "course_id": r["course_id"], "id": r["id"]}, mark))
    for key, mark in [*finals.items(), *history.items()]:
        if mark[0] is not None:
            _add(part, _finding("row_missing", {"table": "final_grades", **({"user_id": key[0], "course_id": key[1]} if isinstance(key, tuple)
                                                                            else {"id": key})}, mark))
    openings = dict(replay["openings"])
    for r in repo.openings(c):
        r = dict(r)
        mark = openings.pop(r["id"], None)
        if not mark or mark[0] != journal.opening_text(r):
            _add(part, _finding("no_event" if not mark else "differs", {"table": "attendance_opening", "id": r["id"],
                                                                       "user_id": r["student_id"], "course_id": r["course_id"]}, mark))
    for oid, mark in openings.items():
        _add(part, _finding("row_missing", {"table": "attendance_opening", "id": oid}, mark))
    works = dict(replay["works"])
    for r in repo.works(c):
        r = dict(r)
        mark = works.pop(r["id"], None)
        if not mark or mark[0] != journal.work_text(r) or mark[4:] != (r["student_id"], r["course_id"], r["component"]):
            _add(part, _finding("no_event" if not mark else "differs", {"table": "submissions", "submission_id": r["id"],
                                                                       "user_id": r["student_id"]}, mark, r["graded_by"], r["graded_at"]))
    for sid, mark in works.items():                 # a score the ledger holds that the work no longer has
        if mark[0] is not None:
            _add(part, _finding("differs", {"table": "submissions", "submission_id": sid}, mark))
    _marks(c, part)
    _statements(c, part, replay)
    _locks(c, part, replay)


def _marks(c, part: dict) -> None:
    """Attendance lesson by lesson: the ledger's marks of a lesson (its baseline map, then each change merged) against the
    lesson's rows, both read in lesson order (the university's millions of marks are never all in memory)."""
    events = iter(repo.mark_events(c))
    rows_ = iter(repo.marks(c))
    ev, rw = next(events, None), next(rows_, None)
    while ev is not None or rw is not None:
        lesson = min(x["lesson_id"] for x in (ev, rw) if x is not None)
        expect: dict[str, tuple] = {}
        while ev is not None and ev["lesson_id"] == lesson:
            for uid, status in json.loads(ev["new"] or "{}").items():
                expect[uid] = (status, ev["seq"], ev["at"], ev["actor_id"])
            ev = next(events, None)
        live: dict[str, str] = {}
        while rw is not None and rw["lesson_id"] == lesson:
            live[str(rw["user_id"])] = rw["status"]
            rw = next(rows_, None)
        for uid in sorted(set(expect) | set(live), key=int):
            mark = expect.get(uid)
            if live.get(uid) != (mark[0] if mark else None):
                problem = "no_event" if not mark else "row_missing" if uid not in live else "differs"
                _add(part, _finding(problem, {"table": "attendance", "lesson_id": lesson, "user_id": int(uid)}, mark))


def _statements(c, part: dict, replay: dict) -> None:
    """SA-09, SA-10 (SEC-INT-1): each statement's state, each later sheet's students and each closed term as the ledger's
    submit, return, close, retake and term_close events made them."""
    seen = dict(replay["statements"])
    for st in repo.statement_states(c):
        mark = seen.pop(st["id"], None)
        if not mark:
            _add(part, {"problem": "sheet_unknown", "table": "grade_statements", "statement_id": st["id"], "status": st["status"]})
        elif mark[0] != st["status"]:
            _add(part, _finding("statement_reopened" if mark[0] == "closed" else "statement_differs",
                                {"table": "grade_statements", "statement_id": st["id"], "status": st["status"], "ledger": mark[0]}, mark))
    for sid, mark in seen.items():
        _add(part, _finding("statement_missing", {"table": "grade_statements", "statement_id": sid}, mark))
    members = repo.later_sheet_students(c)
    for sid, mark in replay["members"].items():
        if members.pop(sid, []) != mark[0]:
            _add(part, _finding("sheet_members_differ", {"table": "grade_statement_students", "statement_id": sid}, mark))
    for sid in members:
        _add(part, {"problem": "sheet_unknown", "table": "grade_statement_students", "statement_id": sid})
    closed = repo.closed_terms(c)
    for tid, mark in replay["terms"].items():
        if tid not in closed:
            _add(part, _finding("term_reopened", {"table": "academic_terms", "term_id": tid}, mark))
    for tid in sorted(closed - set(replay["terms"])):
        _add(part, {"problem": "term_close_unknown", "table": "academic_terms", "term_id": tid})


def _locks(c, part: dict, replay: dict) -> None:
    """SA-10 (SEC-INT-1): the locks replayed from the ledger (a close locks its students' components, a retake or a
    correction lifts some, a correction locks them back) against ``grade_locks``: one missing or one with no event."""
    expect: dict[int, dict[int, dict[str, int | None]]] = {}
    lifted: dict[tuple[int, int, str], int | None] = {}       # what a correction lifts it locks back to the same statement
    for op in replay["locks"]:
        cid = op["course_id"]
        course = expect.setdefault(cid, {})
        data = json.loads(op["new"] or "{}")
        if op["kind"] == "close":
            sid = int(op["ref"].split("#")[1]) if (op["ref"] or "").startswith("statement#") else None
            every = data.get("components") or [*_course_keys(c, cid), "final", "attendance"]
            if "retake" in data:
                retaken = set(data["retake"])
            else:                                    # a close recorded before its components were: a retake's are its locked students
                retaken = {u for u, held in course.items() if held} if data.get("attempt", 1) > 1 else set()
            partial = data.get("retake_components") or [_exam_component(c, op["ref"]), "final"]
            for uid in data.get("students") or []:
                held = course.setdefault(uid, {})
                for k in partial if uid in retaken else every:
                    held.setdefault(k, sid)           # one already locked keeps the statement that locked it (repo.lock)
        elif op["user_id"] is not None:
            uid, held = op["user_id"], course.setdefault(op["user_id"], {})
            for k in data.get("components") or []:
                if op["kind"] == "unlock":
                    if k in held:
                        lifted[(cid, uid, k)] = held.pop(k)
                else:
                    held.setdefault(k, lifted.pop((cid, uid, k), None))
    have = repo.lock_rows(c)
    for cid, users in expect.items():
        for uid, held in users.items():
            for k, sid in sorted(held.items()):
                if have.pop((uid, cid, k), None) is None:
                    _add(part, {"problem": "lock_missing", "user_id": uid, "course_id": cid, "component": k, "statement_id": sid})
    for (uid, cid, k), sid in sorted(have.items()):
        _add(part, {"problem": "lock_unknown", "user_id": uid, "course_id": cid, "component": k, "statement_id": sid})


def _course_keys(c, course_id: int) -> list[str]:
    co = repo.course(c, course_id)
    return [x["key"] for x in journal.columns(c, co) if x["kind"] != "attendance"] if co else []


def _exam_component(c, ref: str | None) -> str | None:
    st = repo.statement_row(c, int(ref.split("#")[1])) if ref and ref.startswith("statement#") else None
    return st["exam_component"] if st else None


# ---------------------------------------------------------------- 4. the final grades
def _final_of_row(r) -> str | None:
    return None if r["total"] is None else journal.final_text({"score": r["total"], "letter": r["letter"], "passed": r["passed"] or 0})


def _finals(c, part: dict) -> None:
    frozen: dict[tuple[int, int], dict] = {}
    rank = lambda r: (r["total"] is not None, r["attempt_no"], r["statement_id"])    # noqa: E731  the latest that gave a result
    for r in repo.closed_rows(c):
        key = (r["user_id"], r["course_id"])
        if key not in frozen or rank(r) > rank(frozen[key]):
            frozen[key] = r
    have = repo.locks(c)
    live: dict[int, dict[int, str | None]] = {}
    for r in repo.finals(c):
        if r["course_id"] is not None:
            live.setdefault(r["course_id"], {})[r["user_id"]] = journal.final_text(dict(r))
    for cid in repo.courses_with_finals_or_scores(c):
        students = set(live.get(cid, {})) | repo.scored_students(c, cid)
        closed = {u for u in students if (u, cid, "final") in have}
        for uid in sorted(closed):
            row_ = frozen.get((uid, cid))
            if row_ and live.get(cid, {}).get(uid) != _final_of_row(row_):
                _add(part, {"problem": "closed_differs", "user_id": uid, "course_id": cid, "statement_id": row_["statement_id"]})
        for uid, want in journal.expected_finals(c, cid, students - closed).items():
            if live.get(cid, {}).get(uid) != want:
                _add(part, {"problem": "missing" if uid not in live.get(cid, {}) else "extra" if want is None else "differs",
                            "user_id": uid, "course_id": cid})


# ---------------------------------------------------------------- 5. the exams' own chains
def _exams(c, part: dict) -> None:
    for eid in repo.exams_in_journal(c):
        for p in exam.journal_problems(c, eid):
            _add(part, {"problem": p["problem"], "exam_id": eid, "user_id": p["student_id"], "journal": p["journal"], "exam": p["exam"]})


# ---------------------------------------------------------------- 6. the QR documents
def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return round(float(a), 2) == round(float(b), 2)
    return a == b


def _documents(c, part: dict) -> None:
    outdated = 0
    for d in repo.documents(c):
        state = store.payload_state(d)
        if state == "changed":
            _add(part, {"problem": "payload_changed", "document_id": d["id"], "reg_no": d["reg_no"]})
            continue
        if d["superseded_doc"] and not repo.document_exists(c, d["superseded_doc"]):
            _add(part, {"problem": "replacement_missing", "document_id": d["id"], "reg_no": d["reg_no"]})
        if state != "ok" or d["status"] != "valid" or d["superseded_doc"]:
            continue
        p = json.loads(d["payload"])
        data = p.get("data") or {}
        if d["kind"] == "exam_statement" and data.get("statement_id"):
            now_rows = {r["student_no"]: r for r in repo.statement_rows_of(c, data["statement_id"])}
            for x in data.get("rows") or []:
                r = now_rows.get(x.get("student_no"))
                want = r and {"semester": r["semester"], "points": r["exam"], "total": r["total"], "letter": r["letter"], "status": r["result"]}
                if not want or not all(_same(x.get(k), v) for k, v in want.items()):
                    _add(part, {"problem": "statement_differs", "document_id": d["id"], "reg_no": d["reg_no"],
                                "statement_id": data["statement_id"], "student_no": x.get("student_no")})
        elif d["kind"] == "request" and p.get("transcript"):
            finals = repo.finals_by_name(c, d["holder_id"])
            corrected = repo.corrected_after(c, d["holder_id"], d["issued_at"])
            for term in p["transcript"]:
                for x in term.get("courses") or []:
                    f = finals.get((term.get("name"), x.get("name")))
                    if f and _same(f["score"], x.get("score")) and f["letter"] == x.get("letter") and bool(f["passed"]) == bool(x.get("passed")):
                        continue
                    if f and f["course_id"] in corrected:
                        outdated += 1                    # a correction after the issue: the old paper is outdated, not forged
                        continue
                    _add(part, {"problem": "transcript_differs" if f else "transcript_line_missing", "document_id": d["id"],
                                "reg_no": d["reg_no"], "user_id": d["holder_id"], "term": term.get("name"), "course": x.get("name")})
    if outdated:
        part["note"] = f"transcripts outdated by a later correction: {outdated} line(s)"


# ---------------------------------------------------------------- 7. the latest backup
def _backup(c, part: dict, set_path: Path | None, key_file: str | None) -> None:
    from ...core import ops
    key_file = key_file or os.environ.get("BACKUP_KEY_FILE", "")
    if set_path is None:
        try:
            found = backups.sets(ops.backup_dir()) if ops.backup_dir().is_dir() else {}
        except OSError:
            found = {}
        set_path = ops.backup_dir() / f"{found[max(found)]}.enc" if found else None
    if set_path is None or not key_file or not os.access(key_file, os.R_OK):
        # the web container never holds the backup key (infra/compose.yml): there the set is compared where the key is
        part["status"], part["note"] = "skipped", ("no backup set" if set_path is None else "no BACKUP_KEY_FILE" if not key_file
                                                   else "BACKUP_KEY_FILE is not readable here")
        return
    data = store.DATA.resolve()
    tmp = Path(tempfile.mkdtemp(prefix="zeka-check-"))         # 0700 (SA-35), never inside the data directory
    try:
        if tmp.resolve() == data or data in tmp.resolve().parents:
            raise backups.BackupError("the temporary folder is inside the data directory: set TMPDIR elsewhere")
        db = backups.decrypt_db(set_path, tmp, key_file)
        b = store.connect_ro(db, immutable=True)
        try:
            _compare_backup(c, b, part)
        finally:
            b.close()
        part["note"] = set_path.name
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def backup_part(c, set_path: Path | None, key_file: str) -> dict:
    """Check 7 alone, where the backup key is (the backup container, before it makes the next set: Task 49 review): the
    newest set against the live database in one reading; no ledger key is needed (the MACs are compared, not computed)."""
    part = _part()
    own = not c.in_transaction
    if own:
        c.execute("BEGIN")
    try:
        _backup(c, part, set_path, key_file)
    except Exception as ex:                     # noqa: BLE001  a set that cannot be read is a finding, as in run()
        _add(part, {"problem": "check_error", "detail": f"{type(ex).__name__}: {ex}"[:300]})
    finally:
        if own:
            c.rollback()
    if part["status"] != "skipped":
        part["status"] = "findings" if part["count"] else "ok"
    return part


def _compare_backup(c, b, part: dict) -> None:
    live = iter(repo.events(c))
    for old in repo.events(b):
        now_ = next(live, None)
        if now_ is None:
            _add(part, {"problem": "backup_ahead", "seq": old["seq"]})
            break
        if now_["seq"] != old["seq"] or now_["mac"] != old["mac"]:
            _add(part, {"problem": "backup_differs", "seq": old["seq"]})
            break
    live_rows = repo.statements_closed(c)
    for sid, rows_ in repo.statements_closed(b).items():
        have = {(r["user_id"], r["rev"]): r for r in live_rows.get(sid, [])}
        for r in rows_:
            if have.get((r["user_id"], r["rev"])) != r:
                _add(part, {"problem": "statement_row_differs", "statement_id": sid, "user_id": r["user_id"], "rev": r["rev"]})
