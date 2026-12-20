"""The writers of the old system's records (tasks/todo.md, Task 38): the import (integration/importer.py) checks a row,
resolves its references and compares it; the module that owns the record writes it, through its service."""
from __future__ import annotations

import sqlite3

from ..directory import service as directory
from ..journal import service as journal


def mark(c, ctx, it, values: dict, user_id: int | None, t: str) -> int:
    """A lesson record up to the cut-over: source ``legacy`` with the export's date."""
    return journal.import_mark(c, values["lesson_id"], values["user_id"], values["status"], it.extra["as_of"], user_id, t,
                               it.extra["course_id"], ctx.reason)


def result(c, ctx, it, values: dict, user_id: int | None, t: str) -> int:
    """A final grade of a term before Zəka (the transcript's history)."""
    return journal.put_history(c, None if it.action == "insert" else it.row_id, values, t, user_id, ctx.reason)


def grade(c, ctx, it, values: dict, user_id: int | None, t: str) -> int:
    """A score of the old system or of another source (Task 21): the journal writes it and its ledger event (Task 49)."""
    return journal.import_grade(c, None if it.action == "insert" else it.row_id, values, user_id, ctx.reason, it.extra.get("as_of"), t)


def opening(c, ctx, it, values: dict, user_id: int | None, t: str) -> int:
    """An opening balance of attendance hours (Task 20): the journal writes it and its ledger event (Task 49)."""
    return journal.import_opening(c, None if it.action == "insert" else it.row_id, values, user_id, ctx.reason, t)


def status_event(c, ctx, it, values: dict, user_id: int | None, t: str) -> int:
    """A status order given in the old system, with the importing account as the one who entered it: written as history;
    its effects come from the student's newest order once the whole file is in (``finish``)."""
    status, event = directory.record_status(c, {"id": user_id}, it.extra["student"], {**values, "note": it.extra["note"]}, history=True)
    if status != "ok":                                 # checked when the row was read; the registry changed meanwhile
        raise sqlite3.IntegrityError(str(event))
    return int(event)                                  # type: ignore[call-overload]  # the event's id


def status_finish(c, items: list) -> None:
    """After the file's orders are written: each student's newest order acts (Checkpoint F, AR-F1)."""
    for sid in sorted({it.extra["student"]["id"] for it in items if it.link == "status_events" and it.action == "insert"}):
        directory.apply_newest(c, sid)


# every link whose table is the journal's (grades, final grades, attendance, opening balances) has its writer here: the
# import never writes those tables itself (tests/unit/test_layers.py, Task 49)
WRITERS = {"attendance": mark, "results": result, "status_events": status_event, "grades": grade, "attendance_opening": opening}
FINISH = (status_finish,)          # run by the import after its rows are written, in the same transaction
