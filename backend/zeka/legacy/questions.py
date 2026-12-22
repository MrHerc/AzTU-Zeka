"""The question bank's writer of generated questions (Task 53, F13): the Test studio's «Yarat» and a teaching document's
«Test studiyasına göndər» both make draft questions this way (``status='draft'``, ``origin='ai'``); the teacher approves
them in the studio. A question close to an approved one is flagged ``similar``."""
from __future__ import annotations

import json
import random

from . import engine, store
from .store import iso, now, row, rows
from ..core.web import HTTPError

NONE_MADE = "Materialdan sual yaratmaq mümkün olmadı. Materialda «Termin — tərif» formatında anlayışlar olmalıdır."


def add_generated(c, user, co: dict, chunks: list[dict], glossary: list[tuple[str, str]], count: int, types: list[str]) -> list[dict]:
    """Draft questions of ``co`` from ``chunks`` ([{id, heading, text}]), ``glossary`` the course's terms (the distractors):
    the stored rows, each indexed for every worker. 422 when the material gives none (no «Termin — tərif» lines)."""
    gen = engine.generate_questions(chunks, glossary, count, types, seed=random.randint(1, 10 ** 6))  # nosec B311 (variety, not a secret)
    if not gen:
        raise HTTPError(422, NONE_MADE, code="no_questions")
    existing = rows(c, "SELECT text FROM questions WHERE course_id=? AND status='approved'", (co["id"],))
    out = []
    for g in gen:
        flags = ["source_ok"] + (["similar"] if any(engine.similarity(g["text"], x["text"]) > 0.55 for x in existing) else [])
        qid = c.execute("INSERT INTO questions(course_id,chunk_id,qtype,text,options,answer,unit,explanation,bloom,difficulty,topic,status,origin,flags,created_by,created_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?,?,'draft','ai',?,?,?)",
                        (co["id"], g["chunk_id"], g["qtype"], g["text"], json.dumps(g["options"], ensure_ascii=False), json.dumps(g["answer"]),
                         g.get("unit", ""), g["explanation"], g["bloom"], g["difficulty"], g["topic"], json.dumps(flags), user["id"], iso(now()))).lastrowid
        q = row(c, "SELECT * FROM questions WHERE id=?", (qid,))
        store.index_question(q)
        store.log_index(c, "questions", [qid])
        out.append(q)
    return out
