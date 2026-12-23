"""SQLite storage, seeding and index building for the Zəka demo."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import random
import re
import secrets
import sqlite3
import textwrap
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import engine
from ..core import clock, config, ledger, migrate, reqctx, security, tenant
from ..core.i18n import T3, Lit, lit3, tr3

ROOT = Path(__file__).resolve().parents[3]  # backend/zeka/legacy/ -> repo
DATA = Path(os.environ.get("ZEKA_DATA") or ROOT / "data")   # database and uploads; a volume in Docker
UPLOADS = DATA / "uploads"
DB_PATH = DATA / "campus.db"
CONTENT = ROOT / "content"

def now() -> datetime:
    return clock.local().replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


# Demo data is generated relative to "now", so a plain "N hours ago" lands at night when the database is prepared in the morning
# (requests filed at 01:35, news published at 04:35). These keep synthetic office activity within 09:00–17:59.
def office_hours(dt: datetime, not_after: datetime | None = None) -> datetime:
    """Same day, same minutes, hour folded into 09–17; moved back a day if that would be later than not_after."""
    out = dt if 9 <= dt.hour < 18 else dt.replace(hour=9 + dt.hour % 9)
    return out - timedelta(days=1) if not_after and out > not_after else out


def next_office_time(dt: datetime) -> datetime:
    """The same moment if it is within office hours, otherwise the next opening (09:xx) — never earlier than dt."""
    if dt.hour < 9:
        return dt.replace(hour=9)
    if dt.hour >= 18:
        return (dt + timedelta(days=1)).replace(hour=9)
    return dt


def connect(factory: type[sqlite3.Connection] = sqlite3.Connection) -> sqlite3.Connection:
    DATA.mkdir(exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False, factory=factory)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


# A request's connection is kept for the next request (Task 49, I-31): SQLite reads the whole schema on a connection's
# first statement, and the grade ledger's triggers made that the largest part of a short read (docs/perf/integrity.md).
# Kept per database file (path, device, inode): a file made anew (``init(reset=True)``, a test) is never read through an
# old connection. A forked child (``--workers``) starts with none and never closes its parent's.
_POOL: list[tuple[tuple | None, sqlite3.Connection]] = []
_POOL_LOCK = threading.Lock()
_INHERITED: list = []
POOL_SIZE = 8


def _file_key() -> tuple | None:
    try:
        st = os.stat(DB_PATH)
    except OSError:
        return None
    return (str(DB_PATH), st.st_dev, st.st_ino)


def take() -> sqlite3.Connection:
    """A connection for one request: a kept one of the same database file, else a new one."""
    key, stale = _file_key(), []
    with _POOL_LOCK:
        while _POOL:
            k, c = _POOL.pop()
            if k == key and key is not None:
                break
            stale.append(c)
        else:
            c = None
    for x in stale:
        x.close()
    return c or connect()


def give(c: sqlite3.Connection) -> None:
    """The request is done with ``c`` (committed or rolled back): kept for the next one, or closed when enough are kept."""
    if c.in_transaction:
        c.rollback()
    c.set_trace_callback(None)
    key = _file_key()
    with _POOL_LOCK:
        if key is not None and len(_POOL) < POOL_SIZE:
            _POOL.append((key, c))
            return
    c.close()


def drain() -> None:
    """Close every kept connection, the rate limiters' too (before the database file is replaced)."""
    security.drain()
    with _POOL_LOCK:
        kept = [c for _, c in _POOL]
        _POOL.clear()
    for c in kept:
        c.close()


def _forked() -> None:
    _INHERITED.extend(_POOL)            # never closed in the child: a close could checkpoint the parent's WAL
    _POOL.clear()


if hasattr(os, "register_at_fork"):                # Unix only; Windows has no fork (its CI job imports this module)
    os.register_at_fork(after_in_child=_forked)


def connect_ro(path: Path | None = None, immutable: bool = False) -> sqlite3.Connection:
    """A connection that only reads (Task 49, I-27): the database opened ``mode=ro`` and ``query_only``, so a reading
    command cannot change it by mistake; ``immutable`` for a copy nothing else writes (a backup opened for the check)."""
    uri = Path(path or DB_PATH).resolve().as_uri() + "?mode=ro" + ("&immutable=1" if immutable else "")
    c = sqlite3.connect(uri, uri=True, timeout=15, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=1")
    return c


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def begin(c):
    """The write lock before a request reads what its write depends on: of two at once, the second sees what the first
    wrote. sqlite3 opens a transaction only at the first write. A rate limiter called after this takes ``conn=c``."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def row(c, sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


# a course of no term or of a term that has begun (one parameter: today): what the learning views read; the demo's next
# term has courses that are only planned yet (the timetable builder)
BEGUN = "(term_id IS NULL OR term_id IN (SELECT id FROM academic_terms WHERE teaching_start<=?))"


def J(v, default=None):
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def audit(c, user_id, action, entity="", detail=""):
    """One audit row, with the request's address, session, role and id (Task 49, I-08; ``role='system'`` outside one)."""
    x = reqctx.get()
    c.execute("INSERT INTO audit(ts,user_id,action,entity,detail,ip,session,role,request_id) VALUES(?,?,?,?,?,?,?,?,?)",
              (iso(now()), user_id, action, entity, detail, x["ip"], x["session"], x["role"], x["request_id"]))


def setting(c, key, default=None):
    r = row(c, "SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(r["value"]) if r else default


def set_setting(c, key, value):
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False)))


def _txt(v):
    """Store i18n dicts ({az,en,ru}) as JSON text; the response layer localizes them."""
    return json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else (v or "")


def internal_link(link: object) -> bool:
    """A path inside the portal: «/…», never «//host», «/\\host» or a control character (SA-33)."""
    return isinstance(link, str) and link.startswith("/") and not link.startswith(("//", "/\\")) \
        and len(link) <= 512 and not any(ord(ch) < 32 or ch == "\x7f" for ch in link)


def notify(c, user_ids, kind, title, body="", link="", when=None, read=False, email=True, push=True, push_until=None):
    """An in-app notification, and its e-mail and push copies in the same transaction (Task 36; Task 50). ``email`` /
    ``push`` False: that channel is not used for this one (the person's own choice per kind still applies when True).
    ``push_until`` (the wall clock, like now()): a push not delivered by then is dropped. The link is a path inside the
    portal: one to another site is left out (SA-33). A bare ``Lit`` title or body (a course name, a post's text) is kept
    as written in every language: stored, e-mailed or pushed, it is never looked up in the catalogue (CR-ACC-1)."""
    title, body = (lit3(v) if isinstance(v, Lit) else v for v in (title, body))
    if link and not internal_link(link):
        link = ""
    t = iso(office_hours(when, now()) if when else now())       # explicit times come from the demo seed only
    ids = [user_ids] if isinstance(user_ids, int) else list(user_ids)
    for uid in ids:
        c.execute("INSERT INTO notifications(user_id,kind,title,body,link,created_at,read_at) VALUES(?,?,?,?,?,?,?)",
                  (uid, kind, _txt(title), _txt(body), link, t, t if read else None))
    if not when:                                                # a seeded (demo) notification is never e-mailed or pushed; the
        # integrity alerts send their own e-mail copies (email=False: at most ten an hour a person, SA-29)
        from ..modules.comms import service as comms               # Task 36: the e-mail copy, in the same transaction
        if email:
            comms.notify_email(c, ids, kind, title, body, link)
        if push:
            until = push_until.replace(tzinfo=clock.zone()) if push_until is not None and push_until.tzinfo is None else push_until
            comms.notify_push(c, ids, kind, title, body, link, until)


# ---------------------------------------------------------------- files
ALLOWED = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
           "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
# Task 22: a lecture material's original file (also a presentation or a text file)
MATERIAL = {**{k: ALLOWED[k] for k in ("pdf", "docx")}, "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "md": "text/markdown; charset=utf-8", "txt": "text/plain; charset=utf-8"}
MAX_FILE = 10 * 1024 * 1024


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"PK\x03\x04"):
        return "docx"
    return None


def clean_name(filename: str) -> str:
    """A file name as it is stored and shown (SA-16; every upload path): its last part after / or \\, letters, digits and
    ``.()-_`` and spaces only (a control, a direction mark or a line break becomes "_"), no dot or space at its end, at
    most 120 characters with the extension kept. '' when nothing is left."""
    base = re.split(r"[\\/]", str(filename))[-1]
    safe = re.sub(r"[^\wəıöüşçğƏİÖÜŞÇĞ .()-]", "_", base).rstrip(". ").lstrip()
    if len(safe) > 120:
        stem, dot, ext = safe.rpartition(".")
        safe = (stem[:119 - len(ext)].rstrip(". ") + "." + ext) if dot and stem and len(ext) <= 10 else safe[:120].rstrip(". ")
    return safe


def save_file(c, owner_id, filename, data: bytes, accept="doc", when=None) -> dict:
    """Validate (type by magic bytes, size) and store a file; returns its row."""
    if not data:
        raise ValueError("Fayl boşdur")
    if len(data) > MAX_FILE:
        raise ValueError("Fayl 10 MB-dan böyükdür")
    kind = sniff(data)
    ext = Path(filename).suffix.lower().lstrip(".")
    if accept == "material":
        if ext in ("md", "txt") and b"\x00" not in data:
            try:
                data.decode("utf-8")
                kind = ext
            except UnicodeDecodeError:
                kind = None
        elif kind == "docx" and ext in ("docx", "pptx"):
            kind = ext                                      # both are ZIP packages: the name says which
        elif kind != "pdf" or ext != "pdf":
            kind = None
        if kind is None:
            raise ValueError("Material faylı DOCX, PPTX, PDF, MD və ya TXT olmalıdır")
    elif kind is None or (ext and ALLOWED.get(ext) != ALLOWED[kind]):
        raise ValueError("Yalnız PDF, JPG, PNG və DOCX faylları qəbul olunur")
    if accept == "image" and kind not in ("png", "jpg"):
        raise ValueError("Bu sahə üçün yalnız şəkil (JPG, PNG) qəbul olunur")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    path = UPLOADS / f"{digest}.bin"
    if not path.exists():
        path.write_bytes(data)
    safe = clean_name(filename) or f"fayl.{kind}"
    fid = c.execute("INSERT INTO files(owner_id,request_id,filename,mime,size,sha256,path,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (owner_id, None, safe, (MATERIAL if accept == "material" else ALLOWED)[kind], len(data), digest, path.name,
                     iso(when or now()))).lastrowid
    return row(c, "SELECT * FROM files WHERE id=?", (fid,))


def demo_pdf(lines: list[str]) -> bytes:
    """Tiny valid one-page PDF (ASCII text) used for synthetic attachments."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = "BT /F1 13 Tf 64 770 Td " + " ".join(f"({esc(line)}) Tj 0 -22 Td" for line in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


# ---------------------------------------------------------------- materials
def add_material(c, course_id, title, filename, text, user_id, created_at=None, file_id=None, replaces_id=None, doc_id=None) -> dict:
    """``doc_id``: the teaching document a publication made this material of (Task 53, F6); its sections carry the flag
    the tutor searches second (F7)."""
    parts = engine.chunk_doc(text)
    if not parts:
        raise ValueError("Materialda mətn tapılmadı")
    terms = engine.glossary(text)
    cur = c.execute("INSERT INTO materials(course_id,title,filename,text,chunk_count,term_count,uploaded_by,created_at,file_id,replaces_id,doc_id)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (course_id, title, filename, text, len(parts), len(terms), user_id, created_at or iso(now()), file_id, replaces_id, doc_id))
    if replaces_id:
        drop_chunks(c, replaces_id)                     # the tutor and search see the current version only (Task 22)
    mid = cur.lastrowid
    _add_chunks(c, mid, course_id, title, parts, doc_id)
    return {"id": mid, "chunks": len(parts), "terms": len(terms), "chars": len(text),
            "headings": [p["heading"] for p in parts], "glossary": [t for t, _ in terms][:12]}


def _add_chunks(c, mid, course_id, title, parts, doc_id=None):
    """``parts``: engine.chunk_doc's sections, with their page, section path and anchor (Task 51, T-10)."""
    for seq, p in enumerate(parts):
        cid = c.execute("INSERT INTO chunks(material_id,course_id,seq,heading,text,page,section,anchor) VALUES(?,?,?,?,?,?,?,?)",
                        (mid, course_id, seq, p["heading"], p["text"], p["page"], p["section"], p["anchor"])).lastrowid
        engine.INDEX["chunks"].add(*_chunk_entry({"id": cid, "course_id": course_id, "material_id": mid, "material": title, "doc_id": doc_id, **p}))
        log_index(c, "chunks", [cid])


def fill_chunk_locs(c):
    """The page, section path and anchor of the sections written before Task 51 (0510), in place: an id never changes, so
    a chat's citation, a question's source and a FAQ topic still point at the same row (T-10, F2). Once per row."""
    todo = rows(c, "SELECT ch.id, ch.material_id, ch.heading, m.title FROM chunks ch JOIN materials m ON m.id=ch.material_id "
                   "WHERE ch.anchor IS NULL ORDER BY ch.material_id, ch.seq, ch.id")
    taken: dict[int, set] = {}
    for ch in todo:
        if ch["material_id"] not in taken:
            taken[ch["material_id"]] = {r["anchor"] for r in rows(c, "SELECT anchor FROM chunks WHERE material_id=? AND anchor IS NOT NULL",
                                                                  (ch["material_id"],))}
        loc = engine.locate(ch["title"], ch["heading"], None, taken[ch["material_id"]])
        c.execute("UPDATE chunks SET page=?, section=?, anchor=? WHERE id=?", (loc["page"], loc["section"], loc["anchor"], ch["id"]))


def drop_chunks(c, material_id):
    """Take a material's sections out of the search index (its text stays)."""
    ids = [r["id"] for r in rows(c, "SELECT id FROM chunks WHERE material_id=?", (material_id,))]
    for i in ids:
        engine.INDEX["chunks"].remove(i)
    log_index(c, "chunks", ids, "delete")
    # a forum topic whose FAQ section goes with the material is no longer in the FAQ (Checkpoint E, CR-E6)
    c.execute("UPDATE teacher_questions SET faq_chunk_id=NULL WHERE faq_chunk_id IN (SELECT id FROM chunks WHERE material_id=?)", (material_id,))
    c.execute("DELETE FROM chunks WHERE material_id=?", (material_id,))


def delete_material(c, material_id):
    m = row(c, "SELECT replaces_id FROM materials WHERE id=?", (material_id,))
    drop_chunks(c, material_id)
    c.execute("DELETE FROM materials WHERE id=?", (material_id,))
    # a later version now replaces the deleted one's predecessor, so the chain stays whole (Checkpoint C, S2)
    c.execute("UPDATE materials SET replaces_id=? WHERE replaces_id=?", (m["replaces_id"] if m else None, material_id))
    prev = row(c, "SELECT * FROM materials WHERE id=?", (m["replaces_id"],)) if m and m["replaces_id"] else None
    if prev and not row(c, "SELECT 1 FROM materials WHERE replaces_id=?", (prev["id"],)):
        _add_chunks(c, prev["id"], prev["course_id"], prev["title"], engine.chunk_doc(prev["text"]), prev["doc_id"])   # current again (Checkpoint C, L1)


def _chunk_entry(ch) -> tuple:
    """``doc``: a section of a published teaching document's material (Task 53, F7: the tutor searches it second)."""
    return (ch["id"], ch["text"], {"course_id": ch["course_id"], "material_id": ch["material_id"], "heading": ch["heading"],
                                   "material": ch["material"], "text": ch["text"], "page": ch.get("page"),
                                   "section": ch.get("section"), "anchor": ch.get("anchor"), "doc": bool(ch.get("doc_id"))}, ch["heading"])


def _terms_entry(co) -> tuple:
    return (co["id"], co["tutor_terms"] or "", {}, "")


def _kb_entry(kb) -> tuple:
    return (kb["id"], kb["text"], {"heading": kb["heading"], "text": kb["text"], "request": kb["request"],
                                   "action_label": kb["action_label"], "material": kb["source"]}, kb["heading"])


def _question_entry(q) -> tuple:
    return (q["id"], f"{q['text']} {q.get('topic') or ''}", {"course_id": q["course_id"], "status": q["status"]}, "")


_ENTRY_SQL = {
    "chunks": ("SELECT ch.*, m.title AS material, m.doc_id FROM chunks ch JOIN materials m ON m.id=ch.material_id WHERE ch.id=?", _chunk_entry),
    "campus": ("SELECT * FROM campus_kb WHERE id=? AND status='published'", _kb_entry),        # a draft is never searched (Task 32)
    "questions": ("SELECT id, course_id, text, topic, status FROM questions WHERE id=? AND purpose='practice'", _question_entry),   # never an exam's (Task 26)
    "tutor_terms": ("SELECT id, tutor_terms FROM courses WHERE id=?", _terms_entry),     # a course head's synonyms (Task 51, T-12)
}


def index_question(q: dict):
    """The tutor's and Radar's question index holds practice questions only: an exam question reaches a student only in
    that student's own attempt (Task 26)."""
    if (q.get("purpose") or "practice") == "exam":
        engine.INDEX["questions"].remove(q["id"])
    else:
        engine.INDEX["questions"].add(*_question_entry(q))


def log_index(c, name: str, ids, op: str = "upsert"):
    """Record search index changes; the other worker processes apply them in sync_indexes() (migration 0070)."""
    c.executemany("INSERT INTO index_changes(name,doc_id,op) VALUES(?,?,?)", [(name, i, op) for i in ids])


def sync_indexes(c):
    """Apply index changes that other processes logged since this one last looked; a no-op costs one indexed MAX()."""
    last = c.execute("SELECT MAX(seq) FROM index_changes").fetchone()[0] or 0
    if last == engine.INDEX_SEQ[0]:
        return
    with engine.INDEX_SYNC:
        # read again under the lock: another thread may have applied up to a newer seq since the read above
        last = c.execute("SELECT MAX(seq) FROM index_changes").fetchone()[0] or 0
        if last == engine.INDEX_SEQ[0]:
            return
        if last < engine.INDEX_SEQ[0]:              # the demo was reset: the log started again
            build_indexes(c)
            return
        for ch in rows(c, "SELECT seq, name, doc_id, op FROM index_changes WHERE seq>? ORDER BY seq", (engine.INDEX_SEQ[0],)):
            sql, entry = _ENTRY_SQL[ch["name"]]
            doc = row(c, sql, (ch["doc_id"],)) if ch["op"] == "upsert" else None
            if doc:
                engine.INDEX[ch["name"]].add(*entry(doc))
            else:
                engine.INDEX[ch["name"]].remove(ch["doc_id"])
            engine.INDEX_SEQ[0] = ch["seq"]


def build_indexes(c):
    """Full build at process start (or after a demo reset); later changes arrive through sync_indexes()."""
    seq = c.execute("SELECT MAX(seq) FROM index_changes").fetchone()[0] or 0   # changes after this are applied again: harmless
    fresh = {k: type(v)() for k, v in engine.INDEX.items()}
    for ch in rows(c, "SELECT ch.*, m.title AS material, m.doc_id FROM chunks ch JOIN materials m ON m.id=ch.material_id"):
        fresh["chunks"].add(*_chunk_entry(ch))
    for kb in rows(c, "SELECT * FROM campus_kb WHERE status='published'"):
        fresh["campus"].add(*_kb_entry(kb))
    for q in rows(c, "SELECT id, course_id, text, topic, status FROM questions WHERE purpose='practice'"):
        fresh["questions"].add(*_question_entry(q))
    for co in rows(c, "SELECT id, tutor_terms FROM courses WHERE tutor_terms IS NOT NULL AND tutor_terms != ''"):
        fresh["tutor_terms"].add(*_terms_entry(co))
    engine.INDEX.update(fresh)
    engine.INDEX_SEQ[0] = seq


# ---------------------------------------------------------------- documents
_CODE_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


HOLDER_FIELDS = ("full_name", "patronymic", "student_no", "admission_year", "funding", "study_form", "title", "group", "year", "term")


def canonical(obj) -> str:
    """The one text a payload is stored and hashed as."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


LEVELS = {"bachelor": ("Bakalavriat", "Bachelor's degree"), "master": ("Magistratura", "Master's degree"),
          "phd": ("Doktorantura", "Doctoral degree")}


def holder(c, uid: int, at: datetime | None = None) -> dict:
    """A person as the registry and an official document name them (STAFF-1): the group's own faculty and specialty (None
    when the registry has none: never a default), the year of study counted from the group's admission year (an older
    demo's groups hold the year of study itself), the admission year, the group's when the account has none, and the dates
    of the running term they study in (None between terms), never the profile's display text. ``at``: the moment a document
    speaks of (default now)."""
    h = row(c, "SELECT u.*, g.name grp, g.year gyear, g.study_form, f.name f_name, f.name_en f_en, f.code f_code, sp.name sp_name, sp.name_en sp_en, "
               "sp.degree sp_degree, sp.years sp_years, sp.years_extramural sp_ext FROM users u LEFT JOIN study_groups g ON g.id=u.group_id "
               "LEFT JOIN specialties sp ON sp.id=g.specialty_id LEFT JOIN departments d ON d.id=u.department_id "
               "LEFT JOIN faculties f ON f.id=COALESCE(g.faculty_id, sp.faculty_id, d.faculty_id) WHERE u.id=?", (uid,))
    if not h:
        return {}
    h["group"], admitted, today = h["grp"], h["gyear"], at or now()
    if admitted and admitted >= 1990:
        h["admission_year"] = h["admission_year"] or admitted
        h["year"] = max(1, today.year - (today.month < 9) - admitted + 1)
    else:
        h["year"] = admitted
    from ..modules.directory import service as directory        # here: the directory imports this module
    term = directory.student_term(c, uid, today.date().isoformat())
    h["term"] = (" – ".join(datetime.fromisoformat(term[k]).strftime("%d.%m.%Y") for k in ("teaching_start", "exam_end"))
                 if term else None)
    h["faculty"] = {"name": h["f_name"], "name_en": h["f_en"], "short": h["f_code"]} if h["f_name"] else None
    level = LEVELS.get(h["sp_degree"] or "", (None, None))
    h["specialty"] = {"name": h["sp_name"], "name_en": h["sp_en"], "level": level[0], "level_en": level[1], "years": h["sp_years"],
                      "years_extramural": h["sp_ext"]} if h["sp_name"] else None
    return h


def _snapshot(c, holder_id, issued_by, data, at: datetime) -> dict:
    """Everything a document is shown with, gathered once at issue (Task 45): /doc and /verify read only this."""
    h = holder(c, holder_id, at)
    issuer = row(c, "SELECT full_name FROM users WHERE id=?", (issued_by,)) if issued_by else None
    transcript = None
    if (data or {}).get("type") == "transcript":
        from ..modules.journal import service as journal        # here: the journal imports this module
        transcript = journal.transcript(c, holder_id)
    return {"holder": {k: h.get(k) for k in HOLDER_FIELDS}, "issuer": {"full_name": issuer["full_name"] if issuer else "—"},
            "ctx": {"university": setting(c, "university"), "faculty": h.get("faculty"), "specialty": h.get("specialty"),
                    "grading": tenant.load(c)["grading"]}, "transcript": transcript}


def issue_document(c, kind, holder_id, title, data, issued_by, prefix, request_id=None, issued_at=None) -> dict:
    when = issued_at or now()
    year = when.year
    key = f"{tenant.load(c)['registry']['prefix']}-{prefix}"
    seq = c.execute("INSERT INTO doc_sequences(prefix, year, last_no) VALUES(?,?,1) ON CONFLICT(prefix, year) "
                    "DO UPDATE SET last_no=last_no+1 RETURNING last_no", (key, year)).fetchone()[0]     # in the issuing transaction
    reg_no = f"{key}-{year}-{seq:06d}"
    while True:
        code = "".join(secrets.choice(_CODE_ALPHA) for _ in range(8))
        code = f"{code[:4]}-{code[4:]}"
        if not row(c, "SELECT 1 FROM documents WHERE verify_code=?", (code,)):
            break
    payload = canonical({"v": 3, "kind": kind, "title": title, "reg_no": reg_no, "verify_code": code, "issued_at": iso(when),
                         "data": data, **_snapshot(c, holder_id, issued_by, data, when)})
    digest = hashlib.sha256(payload.encode()).hexdigest()
    did = c.execute("INSERT INTO documents(kind,request_id,holder_id,title,reg_no,verify_code,data,hash,issued_by,issued_at,status,payload)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,'valid',?)",
                    (kind, request_id, holder_id, title, reg_no, code, json.dumps(data, ensure_ascii=False), digest,
                     issued_by, iso(when), payload)).lastrowid
    seal_document(c, did)
    return row(c, "SELECT * FROM documents WHERE id=?", (did,))


def payload_state(doc: dict) -> str:
    """'ok' (the whole row is the one the application signed), 'changed', or 'none' (signed, but issued before Task 45 and so
    without its content)."""
    if not ledger.signed(_sealed(doc), doc["seal"]):
        return "changed"
    return "ok" if doc["payload"] else "none"


# fixed: a column a later migration adds must not break the seals already given
SEALED_COLS = ("id", "kind", "request_id", "holder_id", "title", "reg_no", "verify_code", "data", "hash", "issued_by", "issued_at",
               "status", "revoked_reason", "revoked_at", "payload", "superseded_doc", "superseded_at")


def _sealed(doc: dict) -> dict:
    return {k: doc[k] for k in SEALED_COLS}


def seal_document(c, did: int):
    """Sign the document's row as it is now, its status and replacement included (R2: the key is not in the database)."""
    c.execute("UPDATE documents SET seal=? WHERE id=?", (ledger.sign(_sealed(row(c, "SELECT * FROM documents WHERE id=?", (did,)))), did))


def amend_document(c, did: int, **change):
    """The registry's later word on an issued document (revoked, replaced). Only an intact row is signed again: a document
    changed behind the application must not become valid by being revoked."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")
    intact = payload_state(row(c, "SELECT * FROM documents WHERE id=?", (did,))) != "changed"
    c.execute(f"UPDATE documents SET {', '.join(f'{k}=?' for k in change)} WHERE id=?", (*change.values(), did))  # nosec B608 (the callers' own column names)
    if intact:
        seal_document(c, did)


def seal_registry(c):
    """Once in a database's life: sign the documents and syllabuses issued before 0550 and encrypt the second-factor secrets
    kept in clear until then (R1; one written in clear later is never read). Never when any row is signed already,
    so an unsigned row written behind the application stays unverified; audited, as the audit export leaves the host."""
    if setting(c, "registry_sealed") or row(c, "SELECT 1 FROM documents WHERE seal IS NOT NULL LIMIT 1"):
        return
    from ..modules.identity import service as identity
    from ..modules.syllabus import service as syllabus
    identity.seal_secrets(c)
    n = 0
    for (did,) in c.execute("SELECT id FROM documents").fetchall():
        d = row(c, "SELECT payload, hash FROM documents WHERE id=?", (did,))
        if d["payload"] is None or hashlib.sha256(str(d["payload"]).encode()).hexdigest() == d["hash"]:
            try:
                seal_document(c, did)
            except TypeError:                       # a value the application never writes: left unsigned, so "changed"; the server starts
                continue
            n += 1
    n += syllabus.sign_published(c)
    set_setting(c, "registry_sealed", iso(now()))
    if n:
        audit(c, None, "registry_sealed", "document", str(n))


# ---------------------------------------------------------------- seeding
F_NAMES = "Aysel Leyla Günel Nərmin Sevinc Aytən Lalə Fidan Nigar Zəhra Aynur Səbinə Gülnar Kəmalə Ülviyyə Röya Nərgiz Aidə Mələk Fərqanə".split()
M_NAMES = "Murad Elvin Tural Orxan Kamran Nihad Fərid Elnur Ramil Ruslan Vüsal Səbuhi Anar Cavid Emil Kənan Toğrul Ayxan Nicat Rəşad".split()
SURN = ("Məmmədov Əliyev Həsənov Quliyev Hüseynov Abbasov Rzayev İsmayılov Babayev Süleymanov Cəfərov Nəsirov Kərimov "
        "Mustafayev Rəhimov Orucov Səfərov Bayramov Musayev Əhmədov").split()
COLORS = ["#1a2355", "#2b5aa8", "#5a9bd3", "#0e9f6e", "#d97706", "#ee7c7e", "#7c3aed", "#0891b2", "#db2777"]

SYNTH_Q = {
    "ELM-2105": [("Om qanunu nədir?", "Om qanunu"), ("Güc necə hesablanır?", "Elektrik gücü və enerji"),
                 ("Paralel birləşmədə müqavimət necə tapılır?", "Paralel birləşmə"),
                 ("Kirxhofun ikinci qanununda işarələr necə seçilir?", "Kirxhofun ikinci qanunu"),
                 ("Düyündə cərəyanların cəmi niyə sıfırdır?", "Kirxhofun birinci qanunu"), ("Zaman sabiti nəyi göstərir?", "Zaman sabiti"),
                 ("Effektiv qiymət nədir?", "Effektiv qiymət"), ("İnduktiv müqavimət necə hesablanır?", "Reaktiv müqavimətlər"),
                 ("mA-nı A-ə necə çevirim?", "Tipik səhvlər"), ("Transformatorun FİK-i necə hesablanır?", None)],
    "KOMP-1102": [("range(1, 5) niyə 5-i daxil etmir?", "for və while dövrləri"), ("Funksiya necə yazılır?", "Funksiyalar"),
                  ("Lüğətdə get() nə üçündür?", "Lüğətlər"), ("Siyahıya element necə əlavə olunur?", "Siyahılar"),
                  ("Faylı utf-8 ilə necə açım?", "Fayllarla iş"), ("Rekursiya nədir?", None)],
    "RİY-1101": [("Törəmənin həndəsi mənası nədir?", "Törəmənin həndəsi mənası"), ("Hasilin törəməsi necə tapılır?", "Əsas diferensiallama qaydaları"),
                 ("Nyuton–Leybnis düsturu nədir?", "Nyuton–Leybnis düsturu"), ("Mürəkkəb funksiyanın törəməsi nədir?", "Mürəkkəb funksiyanın törəməsi"),
                 ("Furye sırası nədir?", None)],
    "FİZ-1103": [("Bərabərtəcilli hərəkətin düsturları hansılardır?", "Bərabərtəcilli hərəkət"), ("Nyutonun ikinci qanunu nədir?", "Nyutonun ikinci qanunu"),
                 ("Sürtünmə qüvvəsi necə hesablanır?", "Sürtünmə qüvvəsi"), ("km/saat-ı m/s-ə necə çevirim?", "Tipik səhvlər"),
                 ("İmpulsun saxlanması qanunu nədir?", None)],
    "QRF-1104": [("Üst görünüş harada yerləşdirilir?", "Görünüşlərin yerləşdirilməsi"), ("Ştrix xətt nə vaxt istifadə olunur?", "Xətt növləri"),
                 ("Miqyas necə hesablanır?", "Miqyas"), ("Ölçü rəqəmi harada yazılır?", "Ölçülərin qoyulması qaydaları"), ("Aksonometriya nədir?", None)],
    "İNG-1105": [("«used to» və «used for» fərqi nədir?", "Describing function (Funksiyanı təsvir etmək)"),
                 ("3.5 kΩ necə oxunur?", "Saying numbers and units (Ədədlərin və vahidlərin oxunuşu)"),
                 ("How do I describe tolerances?", "Tolerances (Buraxılışlar)"), ("«consists of» necə işlədilir?", "Describing structure (Quruluşu təsvir etmək)")],
}


def _parse_kb(md: str):
    entries = []
    for block in re.split(r"^## ", md, flags=re.M)[1:]:
        lines = block.strip().splitlines()
        heading = lines[0].strip()
        meta = {}
        m = re.search(r"<!--(.*?)-->", block, flags=re.S)
        if m:
            for part in m.group(1).split("|"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    meta[k.strip()] = v.strip()
        text = re.sub(r"<!--.*?-->", "", "\n".join(lines[1:]), flags=re.S).strip()
        entries.append((heading, text, meta.get("request"), meta.get("label"), meta.get("source", "Tələbə bələdçisi (demo)")))
    return entries


def demo_term_start(today: date) -> date:
    """The first teaching day of the demo's current term: mid-September or mid-February, at least three weeks back."""
    cands = [date(today.year, 9, 15), date(today.year, 2, 15), date(today.year - 1, 9, 15)]
    start = max(d for d in cands if d <= today)
    if (today - start).days < 14:
        start = today - timedelta(days=21)
    return start


def _load(name):
    return json.loads((CONTENT / name).read_text(encoding="utf-8"))


def unpublish_samples(c):
    """RB-3: a real database made before 2026-12-22 published the demo's sample rules and kept its faculty and specialty as
    settings. An article once saved on the screen has its date and version rows: the university's own, never touched."""
    c.execute("UPDATE campus_kb SET status='draft' WHERE status='published' AND source LIKE '%(demo)%' AND updated_at IS NULL "
              "AND updated_by IS NULL AND NOT EXISTS (SELECT 1 FROM campus_kb_versions v WHERE v.kb_id=campus_kb.id)")
    s = _load("seed.json")
    for k in ("faculty", "specialty"):
        if setting(c, k) == s[k]:
            c.execute("DELETE FROM settings WHERE key=?", (k,))


def seed_catalog(c, s: dict | None = None):
    """Product content every installation needs, in prod and demo alike: university profile and limits, the campus
    knowledge base, the e-service catalogue, AI Academy, the tool catalogue and news kinds. No people, no activity."""
    s = s or _load("seed.json")
    set_setting(c, "university", s["university"])
    set_setting(c, "limits", {"daily_messages": 50, "pii_masking": True, "retention_days": 180, "socratic_default": True})
    if s.get("tenant"):
        set_setting(c, "tenant", s["tenant"])
    for heading, text, req, label, source in _parse_kb((CONTENT / "campus_kb.md").read_text(encoding="utf-8")):
        # the demo's rules are a sample: a real university's assistant answers from an article once its office published it (STAFF-4)
        c.execute("INSERT INTO campus_kb(heading,text,request,action_label,source,status) VALUES(?,?,?,?,?,?)",
                  (heading, text, req, label, source, "draft" if config.prod() else "published"))

    for i, cat in enumerate(s["service_categories"]):
        c.execute("INSERT INTO service_categories(key,seq,name,icon,color,text) VALUES(?,?,?,?,?,?)",
                  (cat["key"], i, cat["name"], cat["icon"], cat["color"], cat["text"]))
    for i, rt in enumerate(s["request_types"]):         # 0461 put them in a fresh database already: the same content (Task 46)
        c.execute("INSERT INTO request_types(code,seq,category,name,icon,sla_hours,document,document_en,prefix,description,needs,outcome,"
                  "privacy,fields,attachments,steps,answer,popular,step_roles,effect) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(code) DO UPDATE SET seq=excluded.seq, category=excluded.category, name=excluded.name, icon=excluded.icon, "
                  "sla_hours=excluded.sla_hours, document=excluded.document, document_en=excluded.document_en, prefix=excluded.prefix, "
                  "description=excluded.description, needs=excluded.needs, outcome=excluded.outcome, privacy=excluded.privacy, "
                  "fields=excluded.fields, attachments=excluded.attachments, steps=excluded.steps, answer=excluded.answer, "
                  "popular=excluded.popular, step_roles=excluded.step_roles, effect=excluded.effect",
                  (rt["code"], i, rt["category"], rt["name"], rt["icon"], rt["sla_hours"], rt.get("document"), rt.get("document_en"),
                   rt["prefix"], rt["description"], json.dumps(rt.get("needs", []), ensure_ascii=False), rt.get("outcome", ""),
                   rt.get("privacy", ""), json.dumps(rt["fields"], ensure_ascii=False), json.dumps(rt.get("attachments"), ensure_ascii=False),
                   json.dumps(rt["steps"], ensure_ascii=False), rt.get("answer", ""), 1 if rt.get("popular") else 0,
                   json.dumps(rt["step_roles"]), rt["effect"]))
    ac = _load("academy.json")
    set_setting(c, "self_assessment", ac["self_assessment"])
    for ti, tr in enumerate(ac["tracks"]):
        c.execute("INSERT INTO academy_tracks(key,seq,title,icon,color,level,audience,summary,outcomes) VALUES(?,?,?,?,?,?,?,?,?)",
                  (tr["key"], ti, tr["title"], tr["icon"], tr["color"], tr["level"], tr["audience"], tr["summary"], json.dumps(tr["outcomes"], ensure_ascii=False)))
        for mi, m in enumerate(tr["modules"], 1):
            c.execute(
                "INSERT INTO academy_modules(track_key,seq,title,minutes,paragraphs,key_points,phrases,task,link,quiz) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (tr["key"], mi, m["title"], m["minutes"], json.dumps(m["paragraphs"], ensure_ascii=False), json.dumps(m.get("key_points", []), ensure_ascii=False),
                 json.dumps(m.get("phrases", []), ensure_ascii=False), m["task"], m.get("link", ""), json.dumps(m["quiz"], ensure_ascii=False)))
    tl = _load("tools.json")
    set_setting(c, "tool_areas", tl["areas"])
    set_setting(c, "dept_areas", tl["dept_areas"])
    for i, t in enumerate(tl["tools"]):
        c.execute("INSERT INTO tools(key,seq,name,areas,type,pricing,platform,url,summary,use_cases,steps,lesson_idea) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (t["key"], i, t["name"], json.dumps(t["areas"]), t["type"], t["pricing"], t["platform"], t["url"], t["summary"],
                   json.dumps(t["use_cases"], ensure_ascii=False), json.dumps(t["steps"], ensure_ascii=False), t["lesson_idea"]))
    set_setting(c, "news_kinds", _load("news.json")["kinds"])


def _seed_history(c, students: list[int], demo: int, sems: list[dict], sem0: date, stamp: str):
    """Final grades of the demo's two terms before Zəka (Task 21: a transcript is built from final grades only), as an
    import of the old system would write them; the demo students' history counts as reconciled."""
    grading = tenant.load(c)["grading"]
    rows_ = []
    for uid in students:
        rng = random.Random(uid * 7919)
        for i, sem in enumerate(sems):
            start = (sem0 - timedelta(days=183 * (len(sems) - i))).isoformat()
            for az, en, cr in sem["courses"]:
                score = rng.randint(78, 98) if uid == demo else rng.randint(64, 98)
                rows_.append((uid, sem["name"], sem["name_en"], start, az, en, cr, score, tenant.letter(score, grading["scale"]),
                              int(score >= grading["pass_mark"]), stamp))
    c.executemany("INSERT INTO final_grades(user_id,term_name,term_name_en,term_start,course_name,course_name_en,credits,score,letter,passed,"
                  "source,published_at) VALUES(?,?,?,?,?,?,?,?,?,?,'legacy',?)", rows_)
    c.executemany("UPDATE users SET history_reconciled_at=? WHERE id=?", [(stamp, x) for x in students])


UNIT_OF_LABEL = {"Mühazirə": "lecture", "Məşğələ": "seminar", "Laboratoriya": "lab"}


def _seed_future_lessons(c, term_id: int):
    """The rest of the demo term's lessons, made as Task 19 makes them (the past ones above carry topics and attendance)."""
    from ..modules.timetable import service as timetable     # here: that module imports this one
    timetable.make_lessons(c, timetable.term_rows(c, term_id), row(c, "SELECT * FROM academic_terms WHERE id=?", (term_id,)))


def _seed_rooms(c, f: dict, stamp: str):
    """The demo's buildings and rooms (Task 18), then the timetable rows linked to them by their text."""
    from ..modules.facilities import service as facilities      # here, not at the top: that module imports this one
    ids = {}
    for b in f["buildings"]:
        ids[b["code"]] = c.execute("INSERT INTO buildings(code,name,address,created_at,updated_at) VALUES(?,?,?,?,?)",
                                   (b["code"], b["name"], b["address"], stamp, stamp)).lastrowid
    c.executemany("INSERT INTO rooms(building_id,code,number,name,floor,kind,capacity,accessible,created_at,updated_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)", [(ids[r["building"]], r["code"], r["number"], r["name"], r["floor"], r["kind"],
                                                   r["capacity"], r["accessible"], stamp, stamp) for r in f["rooms"]])
    facilities.link_timetable(c, None)
    for b in f["buildings"]:                                     # the synthetic route graphs (Task 31): content/routes/
        nodes, edges = CONTENT / "routes" / f"{b['code']}.nodes.csv", CONTENT / "routes" / f"{b['code']}.edges.csv"
        if nodes.exists() and edges.exists():
            r = facilities.import_graph(c, b["code"], list(csv.DictReader(io.StringIO(nodes.read_text(encoding="utf-8"), newline=""))),
                                        list(csv.DictReader(io.StringIO(edges.read_text(encoding="utf-8"), newline=""))))
            if not r["ok"]:
                raise RuntimeError(nodes, r["problems"])    # demo content is broken: a developer error


def _seed_next_term(c, nt: dict, sem0: date, today: date, uid: dict, gids: dict, stamp: str):
    """The term after the demo's current one, for the timetable builder (the owner, 2026-12-04): its courses and teaching
    units with hours and room needs, the groups' shifts and five teachers' availability approved by the dean's office.
    No timetable row and no lesson: «Hesabla» places every unit itself. The demo teacher's grid is left for the live demo."""
    start = date(sem0.year + 1, 2, 15) if sem0.month >= 8 else date(sem0.year, 9, 15)   # as demo_term_start: never begun yet
    end, letter = start + timedelta(weeks=15) - timedelta(days=1), "P" if start.month >= 8 else "Y"
    tid = c.execute("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,1,?,?)", (f"{start.year}-{letter}", nt["names"][letter], start.isoformat(), end.isoformat(),
                                                 (end + timedelta(days=5)).isoformat(), (end + timedelta(days=30)).isoformat(), stamp, stamp)).lastrowid
    c.execute("INSERT INTO tt_terms(term_id,availability_due,updated_at) VALUES(?,?,?)", (tid, (today + timedelta(days=30)).isoformat(), stamp))
    dean, home = uid["nigar"], row(c, "SELECT id FROM buildings WHERE code='EK'")["id"]
    streams = [[gids[g] for g in st["groups"]] for st in nt["streams"]]
    c.executemany("INSERT INTO tt_group_terms(term_id,group_id,shift,home_building_id,updated_by,updated_at) VALUES(?,?,?,?,?,?)",
                  [(tid, g, st["shift"], home, dean, stamp) for st, gs in zip(nt["streams"], streams, strict=True) for g in gs])

    def unit(cid, kind, teacher, groups, hours, subgroup=None, need=None, reason=None, kinds=None):
        u = c.execute("INSERT INTO teaching_units(course_id,kind,teacher_id,subgroup,active,created_at,updated_at,hours) VALUES(?,?,?,?,1,?,?,?)",
                      (cid, kind, teacher, subgroup, stamp, stamp, hours)).lastrowid
        c.executemany("INSERT INTO teaching_unit_groups(unit_id,group_id) VALUES(?,?)", [(u, g) for g in groups])
        c.execute("INSERT INTO tt_unit_needs(unit_id,room_kinds,need,need_reason,updated_by,updated_at) VALUES(?,?,?,?,?,?)",
                  (u, json.dumps(kinds), need, reason, uid["kafedra"], stamp))

    # a stream's lecture in a hall, a group's seminar in a room that holds the whole group (a classroom, or a small hall for a
    # group above the classrooms' 40 seats), a lab per subgroup of 20 in its kind of lab
    for co in nt["courses"]:
        teacher, hours = uid[co["teacher"]], co["hours"]
        cid = c.execute("INSERT INTO courses(code,name,teacher_id,credits,color,description,suggestions,tutor_modes,tutor_rules,term_id,"
                        "department_id,created_at,updated_at) VALUES(?,?,?,?,?,'','[]',?,'',?,(SELECT department_id FROM users WHERE id=?),?,?)",
                        (co["code"], co["name"], teacher, co["credits"], co["color"], json.dumps(["socratic", "explain", "practice"]), tid,
                         teacher, stamp, stamp)).lastrowid
        for gs in streams if "lecture" in hours else []:
            unit(cid, "lecture", teacher, gs, hours["lecture"], kinds=["lecture_hall"])
        for g in [g for gs in streams for g in gs]:
            if "seminar" in hours:
                unit(cid, "seminar", teacher, [g], hours["seminar"], kinds=["classroom", "lecture_hall"])
            for sub in (1, 2) if "lab" in hours else ():
                unit(cid, "lab", teacher, [g], hours["lab"], sub, 20, nt["reasons"]["lab"], [co["lab"]])
    # five teachers sent their grids and the dean's office approved them; the demo teacher has not sent his yet
    for name, cells in nt["unavailable"].items():
        c.executemany("INSERT INTO tt_availability(term_id,subject_type,subject_id,weekday,period,weeks,level,updated_by,updated_at) "
                      "VALUES(?,'teacher',?,?,?,'all','unavailable',?,?)", [(tid, uid[name], wd, p, uid[name], stamp) for wd, p in cells])
        c.execute("INSERT INTO tt_availability_status(term_id,teacher_id,confirmed_at,confirmed_by,decided_by,decided_at,approved_at,approved_by) "
                  "VALUES(?,?,?,?,?,?,?,?)", (tid, uid[name], stamp, uid[name], dean, stamp, stamp, dean))


def _seed_block_course(c, d: dict, grading: dict, sem0: date, gids: dict, stamp: str):
    """Task 49 (I-31): the summer school before the demo term, with one intensive course, for the integrity flows of the
    demo (docs/DEMO.md §10): one group, its weekly lectures marked and every score published as its teacher wrote them.
    Its statement, the orders and a correction are made through the application once the grade ledger has begun
    (``seed_integrity``); closing it freezes the summer term's rules, never the demo term's. The fourth student failed the
    exam by a few points: the correction raises it."""
    rng = random.Random(4931)
    co, start = d["course"], date(sem0.year if sem0.month >= 8 else sem0.year - 1, 7, 1)
    end = start + timedelta(weeks=co["weeks"]) - timedelta(days=1)
    term_id = c.execute("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
                        "VALUES(?,?,?,?,?,?,1,?,?)", (f"{start.year}-{d['term']['letter']}", d["term"]["name"], start.isoformat(), end.isoformat(),
                                                     (end + timedelta(days=2)).isoformat(), (end + timedelta(days=12)).isoformat(),
                                                     stamp, stamp)).lastrowid
    sem0 = start                                                    # the course's own weeks
    teacher = row(c, "SELECT id, department_id FROM users WHERE username=?", (co["teacher"],))
    cid = c.execute("INSERT INTO courses(code,name,teacher_id,credits,color,description,suggestions,tutor_modes,tutor_rules,term_id,"
                    "department_id,created_at,updated_at) VALUES(?,?,?,?,?,'','[]',?,'',?,?,?,?)",
                    (co["code"], co["name"], teacher["id"], co["credits"], co["color"], json.dumps(["socratic", "explain"]), term_id,
                     teacher["department_id"], stamp, stamp)).lastrowid
    unit = c.execute("INSERT INTO teaching_units(course_id,kind,teacher_id,active,created_at,updated_at,hours) VALUES(?,'lecture',?,1,?,?,?)",
                     (cid, teacher["id"], stamp, stamp, 2 * co["weeks"])).lastrowid
    c.execute("INSERT INTO teaching_unit_groups(unit_id,group_id) VALUES(?,?)", (unit, gids[co["group"]]))
    students = [r["id"] for r in rows(c, "SELECT id FROM users WHERE group_id=? AND role='student' ORDER BY id", (gids[co["group"]],))]
    # the group they studied in that summer (a student who changes group later stays on this statement, SA-14)
    c.executemany("INSERT INTO enrollments(user_id,course_id,group_id) VALUES(?,?,?)", [(x, cid, gids[co["group"]]) for x in students])
    failed = students[3]
    att = []
    for w, topic in enumerate(co["topics"][:co["weeks"]]):
        day = (sem0 + timedelta(days=(co["weekday"] - sem0.isoweekday()) % 7 + 7 * w)).isoformat()
        lid = c.execute("INSERT INTO lessons(course_id,day,start,end,kind,room,topic,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                        "VALUES(?,?,?,?,'Mühazirə',?,?,?,?,2,?,?)", (cid, day, co["start"], co["end"], co["room"], topic, unit, teacher["id"],
                                                                     day, co["start"])).lastrowid
        att += [(lid, x, "present" if x == failed or rng.random() > 0.07 else "absent") for x in students]
    c.executemany("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,?)", att)
    comps = [x for x in grading["components"] if not x.get("attendance")] + [grading["exam"]]
    gr = []
    for x in students:
        skill = 0.5 if x == failed else rng.uniform(0.62, 0.97)
        for k in comps:
            score = 18 if x == failed and k is grading["exam"] else round(k["max"] * min(1, max(0.3, rng.gauss(skill, 0.08))) * 2) / 2
            gr.append((x, cid, k["name"], score, k["max"], "published", iso(datetime.combine(end + timedelta(days=5), time(12)))))
    c.executemany("INSERT INTO grades(user_id,course_id,component,score,max,status,updated_at) VALUES(?,?,?,?,?,?,?)", gr)


def seed_integrity(c):
    """Task 49 (I-31): after the ledger's genesis, the block course's statement submitted by its teacher and closed by the
    dean's office, two orders in the academic office's registry and a correction the dean's office approved, waiting for
    the academic office; each act through the journal's services in its person's name (the grade ledger, the audit, the
    QR document and the two alerts follow). Only a database the demo seed has just made."""
    from ..modules.journal import corrections, statements
    from ..modules.journal import service as journal
    d = _load("seed.json")["integrity_demo"]
    co = row(c, "SELECT * FROM courses WHERE code=?", (d["course"]["code"],))
    if not co:
        return
    gid = row(c, "SELECT id FROM study_groups WHERE name=?", (d["course"]["group"],))["id"]
    students = [r["user_id"] for r in rows(c, "SELECT user_id FROM enrollments WHERE course_id=? ORDER BY user_id", (co["id"],))]

    def person(username: str, role: str) -> dict:
        u = dict(row(c, "SELECT * FROM users WHERE username=?", (username,)))
        return {**u, "role": role, "primary_role": u["role"]}

    def act(u: dict | None, fn, *args):
        token = reqctx.start(actor_id=u["id"], role=u["role"]) if u else reqctx.start()
        try:
            status, value = fn(*args)
        finally:
            reqctx.reset(token)
        if status != "ok":
            raise RuntimeError(fn.__name__, status, value)      # the demo's act was refused: the demo data no longer fit it
        c.commit()
        return value

    teacher, office = person(d["course"]["teacher"], "teacher"), person("nigar", "office")
    registrar = person("tedris", "academic_office")
    journal.refresh_finals(c, co["id"], students)                 # as the nightly refresh: the scores were published
    c.commit()
    sheet = act(teacher, statements.submit, c, teacher, co["id"], gid, {"absent": []})["statement"]["id"]
    act(office, statements.close, c, office, sheet)
    today = now().date()
    for o in d["orders"]:
        f = save_file(c, registrar["id"], f"emr-{o['no'].replace('/', '-')}.pdf", demo_pdf([f"AzTU EMR No {o['no']}", "Demo skan"]))
        act(registrar, corrections.enter_order, c, registrar, {"order_no": o["no"], "order_date": (today - timedelta(days=o["days_ago"])).isoformat(),
                                                               "kind": o["kind"], "subject": o["subject"], "file_id": f["id"]})
    k, failed = d["correction"], students[3]
    order = next(o for o in d["orders"] if o["no"] == k["order"])
    kid = act(teacher, corrections.request, c, teacher, {"statement_id": sheet, "student_id": failed, "component": k["component"], "new": k["new"],
                                                         "reason": k["reason"], "order_no": order["no"],
                                                         "order_date": (today - timedelta(days=order["days_ago"])).isoformat()})["id"]
    act(office, corrections.approve, c, office, kid)


def seed(c):
    """The demo: the catalogue plus synthetic people, courses, activity and documents (random.Random(42))."""
    rng = random.Random(42)
    s = _load("seed.json")
    t0 = now()
    today = t0.date()
    seed_catalog(c, s)
    c.execute("UPDATE request_types SET enabled=1")        # the demo offers every e-service (Task 46: prod starts with none)
    # the demo's host (Render's free plan: a tenth of a CPU) solves the demo's next term in one 60 s job chunk, not 20 s + 30 s pause + more;
    # the demo university set its term dates, bell and hours pattern up long ago: a draft is published without a settings step first
    set_setting(c, "tenant", {**s["tenant"], "timetable": {"solver": {**tenant.DEFAULTS["timetable"]["solver"], "chunk_s": 60},
                                                           "confirmed": list(tenant.DEFAULTS["timetable"]["publish_requires"])}})
    for k in ("demo_logins", "past_semesters"):
        set_setting(c, k, s[k])
    sem0 = demo_term_start(today)

    # the structure (Task 15): one faculty and its specialty; the groups belong to them
    stamp = iso(t0)
    for k in ("faculty", "specialty"):              # the demo's one faculty names its dashboard; a real one has a registry only
        set_setting(c, k, s[k])
    fid = c.execute("INSERT INTO faculties(code,name,name_en,active,created_at,updated_at) VALUES(?,?,?,1,?,?)",
                    (s["faculty"]["short"], s["faculty"]["name"], s["faculty"]["name_en"], stamp, stamp)).lastrowid
    spid = c.execute("INSERT INTO specialties(faculty_id,code,name,name_en,years,degree,active,created_at,updated_at) VALUES(?,?,?,?,?,'bachelor',1,?,?)",
                     (fid, "KM-050616", s["specialty"]["name"], s["specialty"]["name_en"], s["specialty"]["years"], stamp, stamp)).lastrowid
    gids = {g["name"]: c.execute("INSERT INTO study_groups(name,year,faculty_id,specialty_id,study_form) VALUES(?,?,?,?,'full')",
                                 (g["name"], g["year"], fid, spid)).lastrowid for g in s["groups"]}
    # the current term (Task 17: semester dates are a term, not a setting): 15 teaching weeks, then the exam session
    t_end = sem0 + timedelta(weeks=15) - timedelta(days=1)
    term_id = c.execute("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
                        "VALUES(?,?,?,?,?,?,1,?,?)", (f"{sem0.year}-{'P' if sem0.month >= 8 else 'Y'}", s["university"]["semester"],
                                                     sem0.isoformat(), t_end.isoformat(), (t_end + timedelta(days=5)).isoformat(),
                                                     (t_end + timedelta(days=30)).isoformat(), stamp, stamp)).lastrowid
    # the demo's teachers record their hours at once: the deadline is a month ahead, not 21 days before the term began
    c.execute("INSERT INTO tt_terms(term_id,availability_due,updated_at) VALUES(?,?,?)", (term_id, (today + timedelta(days=30)).isoformat(), stamp))
    uid = {}
    for u in s["users"]:
        uid[u["username"]] = c.execute(
            "INSERT INTO users(username,full_name,patronymic,role,title,group_id,color,student_no,admission_year,funding,form,dept)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (u["username"], u["full_name"], u.get("patronymic"), u["role"], u["title"], gids.get(u.get("group")), u["color"],
             u.get("student_no"), u.get("admission_year"), u.get("funding"), u.get("form"), u.get("dept"))).lastrowid
    for u in s["users"]:                  # a dean's office serves its own faculty (Task 13): the demo's one faculty
        if u["role"] == "office":
            c.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'office','faculty',?,?)",
                      (uid[u["username"]], fid, stamp))
            # the demo's "Dekanlıq və tədris hissəsi" also acts as the academic office, whose e-service steps it does (Task 46)
            c.execute("INSERT INTO role_grants(user_id,role,granted_at) VALUES(?,'academic_office',?)", (uid[u["username"]], stamp))
    for g in s["groups"]:                 # a group's monitor files its timetable changes (the owner, 2026-12-04)
        if g.get("monitor"):
            c.execute("UPDATE study_groups SET monitor_user_id=? WHERE id=?", (uid[g["monitor"]], gids[g["name"]]))
    students = [uid["aysel"]]
    used = {"Aysel Məmmədova"}
    while len(students) < 120:
        female = rng.random() < 0.45
        name = f"{rng.choice(F_NAMES if female else M_NAMES)} {rng.choice(SURN)}{'a' if female else ''}"
        if name in used:
            continue
        used.add(name)
        father = rng.choice(M_NAMES)
        students.append(c.execute(
            "INSERT INTO users(username,full_name,patronymic,role,title,group_id,color,consent_at,synthetic,student_no,admission_year,funding,form)"
            " VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?)",
            (f"s{len(students):03d}", name, f"{father} {'qızı' if female else 'oğlu'}", "student", "Kompüter mühəndisliyi",
             rng.choice(list(gids.values())), rng.choice(COLORS), iso(t0 - timedelta(days=15)), f"25-1{rng.randint(10000, 99999)}",
             2025, rng.choice(["Dövlət sifarişi", "Dövlət sifarişi", "Ödənişli"]), "Əyani")).lastrowid)
    depts = ["Elektronika", "Kompüter texnologiyaları", "Ali riyaziyyat", "Fizika", "Mühəndis qrafikası", "Xarici dillər"]
    teachers_synth = [c.execute("INSERT INTO users(username,full_name,role,title,color,synthetic,dept) VALUES(?,?,?,?,?,1,?)",
                                (f"t{i:02d}", f"{rng.choice(F_NAMES + M_NAMES)} {rng.choice(SURN)}", "teacher", "Müəllim",
                                 rng.choice(COLORS), depts[i % len(depts)])).lastrowid for i in range(18)]
    # the departments of the demo's teachers, the synthetic ones too (F10); the demo's department head holds the grant of
    # its own (the syllabus approval), and its department runs the demo's specialty (F6: the coverage report)
    for d in s["departments"]:
        did = c.execute("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?,?,?,1,?,?)",
                        (fid, d["code"], d["name"], stamp, stamp)).lastrowid
        c.execute("UPDATE users SET department_id=? WHERE dept=?", (did, d["dept"]))
        if d.get("specialty"):
            c.execute("UPDATE specialties SET department_id=? WHERE id=?", (did, spid))
    for u in s["users"]:
        if u["role"] == "dept_head":
            c.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) SELECT id,'dept_head','department',"
                      "department_id,? FROM users WHERE id=?", (stamp, uid[u["username"]]))

    # ---- courses, materials, timetable, lessons
    course_ids, mats, chunk_by = {}, {}, {}
    for co in s["courses"]:
        cid = c.execute("INSERT INTO courses(code,name,teacher_id,credits,color,description,suggestions,tutor_modes,tutor_rules,"
                        "prereq,term_id,department_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,(SELECT department_id FROM users WHERE id=?))",
                        (co["code"], co["name"], uid[co["teacher"]], co["credits"], co["color"], co["description"],
                         json.dumps(co["suggestions"], ensure_ascii=False), json.dumps(["socratic", "explain", "practice"]),
                         "Vahidləri həmişə SI sistemində göstər." if co["code"] == "ELM-2105" else "", co.get("prereq"), term_id,
                         uid[co["teacher"]])).lastrowid
        course_ids[co["code"]] = cid
        c.executemany("INSERT INTO enrollments(user_id,course_id) VALUES(?,?)", [(st, cid) for st in students])
        mats[co["code"]] = []
        for i, (fname, title) in enumerate(co["materials"]):
            text = (CONTENT / "materials" / fname).read_text(encoding="utf-8")
            when = t0 - timedelta(days=16 - min(i * 5, 15))
            original = save_file(c, uid[co["teacher"]], fname, text.encode("utf-8"), accept="material", when=when)   # Task 22
            info = add_material(c, cid, title, fname, text, uid[co["teacher"]], iso(when), file_id=original["id"])
            mats[co["code"]].append(info["id"])
            for ch in rows(c, "SELECT id, heading FROM chunks WHERE material_id=?", (info["id"],)):
                chunk_by.setdefault((info["id"], re.sub(r"\s*\(\d+\)$", "", ch["heading"])), ch["id"])
        units: dict[str, int] = {}
        for wd, st_, en_, kind, room in co["schedule"]:
            if kind not in units:             # Task 19: one teaching unit per kind, for the whole stream of the demo's groups
                # its Forma №3 hours: 2 academic hours a week per weekly slot over the term's 15 teaching weeks
                hours = 2 * 15 * sum(1 for x in co["schedule"] if x[3] == kind)
                units[kind] = c.execute("INSERT INTO teaching_units(course_id,kind,teacher_id,active,created_at,updated_at,hours) "
                                        "VALUES(?,?,?,1,?,?,?)", (cid, UNIT_OF_LABEL[kind], uid[co["teacher"]], stamp, stamp,
                                                                 hours)).lastrowid
                c.executemany("INSERT INTO teaching_unit_groups(unit_id,group_id) VALUES(?,?)", [(units[kind], g) for g in gids.values()])
            c.execute("INSERT INTO timetable(course_id,weekday,start,end,kind,room,unit_id,academic_hours,weeks,updated_at) "
                      "VALUES(?,?,?,?,?,?,?,2,'all',?)", (cid, wd, st_, en_, kind, room, units[kind], stamp))
    _seed_rooms(c, s["facilities"], stamp)
    _seed_next_term(c, s["next_term"], sem0, today, uid, gids, stamp)
    tt = rows(c, "SELECT t.*, co.code, co.teacher_id FROM timetable t JOIN courses co ON co.id=t.course_id")
    titles = {code: [m[1] for m in next(x for x in s["courses"] if x["code"] == code)["materials"]] for code in course_ids}
    lesson_count = {}
    d = sem0
    lessons = []
    while d < today:
        for t in tt:
            if t["weekday"] == d.isoweekday():
                n = lesson_count.get(t["course_id"], 0)
                lesson_count[t["course_id"]] = n + 1
                topics = titles[t["code"]]
                topic = topics[min(n // 3, len(topics) - 1)].split(". ", 1)[-1]
                lid = c.execute("INSERT INTO lessons(course_id,day,start,end,kind,room,topic,unit_id,teacher_id,academic_hours,"
                                "timetable_id,room_id,slot_day,slot_start) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (t["course_id"], d.isoformat(), t["start"], t["end"], t["kind"], t["room"], topic, t["unit_id"],
                                 t["teacher_id"], t["academic_hours"], t["id"], t["room_id"], d.isoformat(), t["start"])).lastrowid
                lessons.append((lid, d, t["course_id"]))
        d += timedelta(days=1)
    _seed_future_lessons(c, term_id)
    # Demo student was ill on the last Monday and Tuesday before today.
    last_mon = today - timedelta(days=(today.isoweekday() - 1) or 7)
    if (today - last_mon).days < 2:
        last_mon -= timedelta(days=7)
    sick = {last_mon, last_mon + timedelta(days=1)}
    att = []
    for st in students:
        p_abs = 0.035 if st == uid["aysel"] else rng.choice([0.02, 0.04, 0.06, 0.09, 0.14])
        for lid, day, _cid in lessons:
            if st == uid["aysel"]:
                status = "absent" if day in sick else ("late" if lid % 23 == 0 else "present")
            else:
                r = rng.random()
                status = "absent" if r < p_abs else "late" if r < p_abs + 0.03 else "present"
            att.append((lid, st, status))
    c.executemany("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,?)", att)
    # grades: current semester components
    gr = []
    for st in students:
        skill = rng.uniform(0.62, 0.97) if st != uid["aysel"] else 0.9
        for cid in course_ids.values():
            gr.append((st, cid, "Sərbəst iş 1", round(min(5, max(2, rng.gauss(5 * skill, 0.6))), 1), 5, iso(t0 - timedelta(days=4))))
            gr.append((st, cid, "Laboratoriya / məşğələ", round(min(10, max(4, rng.gauss(10 * skill, 1.1))), 1), 10, iso(t0 - timedelta(days=2))))
    c.executemany("INSERT INTO grades(user_id,course_id,component,score,max,updated_at) VALUES(?,?,?,?,?,?)", gr)
    _seed_history(c, students, uid["aysel"], s["past_semesters"], sem0, stamp)
    _seed_block_course(c, s["integrity_demo"], s["tenant"]["grading"], sem0, gids, stamp)

    # ---- question bank & quizzes
    qids = []
    for q in s["question_bank"]:
        cid = course_ids[q["course"]]
        mid = mats[q["course"]][q["material"]]
        first = row(c, "SELECT id FROM chunks WHERE material_id=? ORDER BY seq", (mid,))["id"]
        qids.append(c.execute(
            "INSERT INTO questions(course_id,chunk_id,qtype,text,options,answer,unit,explanation,bloom,difficulty,topic,status,origin,flags,created_by,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,'approved','manual','[]',?,?)",
            (cid, chunk_by.get((mid, q["topic"]), first), q["qtype"], q["text"], json.dumps(q.get("options", []), ensure_ascii=False),
             json.dumps(q["answer"]), q.get("unit", ""), q["explanation"], q["bloom"], q["difficulty"], q["topic"],
             row(c, "SELECT teacher_id FROM courses WHERE id=?", (cid,))["teacher_id"], iso(t0 - timedelta(days=12)))).lastrowid)
    quiz_ids = {}
    for i, qz in enumerate(s["quizzes"]):
        quiz_ids[qz["title"]] = c.execute(
            "INSERT INTO quizzes(course_id,title,kind,question_ids,time_limit,attempts,created_at) VALUES(?,?,?,?,?,?,?)",
            (course_ids[qz["course"]], qz["title"], qz["kind"], json.dumps([qids[k] for k in qz["questions"]]),
             qz["time_limit"], qz["attempts"], iso(t0 - timedelta(days=14 - i)))).lastrowid
    skill = {}
    for title, qzid in quiz_ids.items():
        qz = row(c, "SELECT * FROM quizzes WHERE id=?", (qzid,))
        if title.startswith("Kollokvium"):
            continue
        qlist = json.loads(qz["question_ids"])
        for st in rng.sample(students[1:], 85):
            skill.setdefault(st, rng.betavariate(5, 2.2))
            details = [{"qid": qid, "correct": rng.random() < min(0.97, skill[st] * (1.08 - 0.07 * k))} for k, qid in enumerate(qlist)]
            day = t0 - timedelta(days=rng.randint(1, 12), minutes=rng.randint(0, 600))
            c.execute("INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at,finished_at,synthetic) VALUES(?,?,?,?,?,?,?,?,1)",
                      (qzid, st, "{}", json.dumps(details), sum(d_["correct"] for d_ in details), len(qlist),
                       iso(day - timedelta(minutes=9)), iso(day)))
    for title, pattern in s["demo_attempts"]:
        qz = row(c, "SELECT * FROM quizzes WHERE id=?", (quiz_ids[title],))
        details = []
        for qid, ok in zip(json.loads(qz["question_ids"]), pattern, strict=False):     # lengths: tests/unit/test_content.py
            details.append({"qid": qid, "correct": ok, "topic": row(c, "SELECT topic FROM questions WHERE id=?", (qid,))["topic"]})
        day = t0 - timedelta(days=3, hours=qz["id"])
        c.execute("INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at,finished_at) VALUES(?,?,?,?,?,?,?,?)",
                  (qz["id"], students[0], "{}", json.dumps(details, ensure_ascii=False), sum(pattern), len(pattern),
                   iso(day - timedelta(minutes=8)), iso(day)))

    # ---- synthetic tutor usage
    msgs = []
    weights = {"ELM-2105": 520, "KOMP-1102": 380, "RİY-1101": 300, "FİZ-1103": 260, "QRF-1104": 170, "İNG-1105": 210}
    for code, items in SYNTH_Q.items():
        cid = course_ids[code]
        topic_chunk = {}
        for mid in mats[code]:
            for (m_, tp), chid in chunk_by.items():
                if m_ == mid:
                    topic_chunk.setdefault(tp, chid)
        for _ in range(weights[code]):
            text, topic = rng.choice(items)
            day = t0 - timedelta(days=int(55 * (1 - rng.random() ** 0.5)), minutes=rng.randint(0, 900))
            st = rng.choice(students[1:])
            chunk = topic_chunk.get(topic) if topic else None
            rating = rng.choices([1, -1, None], [0.31, 0.04, 0.65])[0]
            meta = json.dumps({"mode": rng.choice(["socratic", "socratic", "explain", "practice"]), "topic": topic,
                               "no_source": chunk is None}, ensure_ascii=False)
            msgs.append((st, cid, "tutor", "user", text, "[]", "{}", None, iso(day), 1))
            msgs.append((st, cid, "tutor", "assistant", "…", json.dumps([chunk] if chunk else []), meta, rating, iso(day + timedelta(seconds=4)), 1))
    c.executemany("INSERT INTO messages(user_id,course_id,channel,role,content,cites,meta,rating,created_at,synthetic) VALUES(?,?,?,?,?,?,?,?,?,?)", msgs)

    elm = course_ids["ELM-2105"]
    for st, q, anon, hrs in [(students[7], "Kirxhofun ikinci qanununda EHQ-nin işarəsini necə seçməliyəm? Laboratoriya işində nəticəm mənfi çıxdı.", 0, 5),
                             (students[23], "Ev tapşırığının 3-cü məsələsində paralel hissəni düzgün tapmışam, amma ümumi cərəyan uyğun gəlmir. Yoxlaya bilərsinizmi?", 1, 20),
                             (students[41], "RC dövrəsində kondensator boşalanda gərginlik hansı düsturla dəyişir? Materialda yalnız dolma var.", 0, 30)]:
        c.execute("INSERT INTO teacher_questions(course_id,student_id,anonymous,title,question,context,status,created_at,private) "
                  "VALUES(?,?,?,?,?,?,'open',?,1)",
                  (elm, st, anon, textwrap.shorten(q.split("?")[0] + "?", 80, placeholder="…"), q, "AI tutor söhbətindən göndərilib", iso(t0 - timedelta(hours=hrs))))

    # ---- e-services
    rtypes = {rt["code"]: rt for rt in s["request_types"]}
    nigar = uid["nigar"]
    places = ["Hərbi komissarlıq", "Dövlət Sosial Müdafiə Fondu (DSMF)", "Bank", "İş yeri", "Səfirlik / viza"]

    def default_data(code, st):
        return {
            "enrollment_certificate": {"purpose": rng.choice(places), "purpose_other": "", "org": "", "lang": "Azərbaycan dili", "copies": "1", "delivery": "Elektron (QR kodlu PDF)"},
            "transcript": {"purpose": "Mübadilə proqramı (Erasmus+ və s.)", "lang": "İngilis dili", "scope": "Bütün semestrlər", "delivery": "Elektron (QR kodlu PDF)"},
            "absence_excuse": {"reason": "Xəstəlik", "period": {"from": (today - timedelta(days=9)).isoformat(), "to": (today - timedelta(days=8)).isoformat()}, "absences": [], "details": ""},
            "leave_permission": {"reason": "Olimpiada / müsabiqə", "period": {"from": (today + timedelta(days=5)).isoformat(), "to": (today + timedelta(days=6)).isoformat()},
                                 "courses": [course_ids["RİY-1101"], course_ids["FİZ-1103"]], "details": "Respublika tələbə riyaziyyat olimpiadasında iştirak"},
            "academic_leave": {"reason": "Səhhət", "period": "1 semestr", "start": "2026/2027 payız semestri", "details": "Uzunmüddətli müalicə tövsiyə olunub."},
            "grade_appeal": {"course": course_ids["KOMP-1102"], "exam_type": "Test", "score": "62", "details": "3-cü sualdakı cavabım düzgün qiymətləndirilməyib."},
            "dormitory": {"city": rng.choice(["Gəncə", "Şəki", "Lənkəran", "Quba", "Şamaxı"]), "basis": "Bölgədən gəlmişəm", "details": ""},
            "student_card": {"reason": "İtib", "details": ""},
            "free_application": {"to": "Dekanlıq", "subject": "Kurs layihəsinin mövzusunun dəyişdirilməsi", "body": "Kurs layihəsinin mövzusunu dəyişməyə icazə verməyinizi xahiş edirəm."},
        }[code]

    def make_request(st, code, status, hours_ago, step=0, data=None, attach=False):
        rt = rtypes[code]
        created = office_hours(t0 - timedelta(hours=hours_ago), t0)
        if status == "ready":                      # issued the same working day: filed in the morning, ready within a few hours
            created = created.replace(hour=rng.randint(9, 11))
            if created > t0:
                created -= timedelta(days=1)
        acted = min(next_office_time(created + timedelta(hours=2)), t0)          # the dean's office answers in office hours
        data = data or default_data(code, st)
        rid = c.execute("INSERT INTO requests(type_code,student_id,data,status,step,created_at,updated_at,due_at) VALUES(?,?,?,?,?,?,?,?)",
                        (code, st, json.dumps(data, ensure_ascii=False), status, step, iso(created), iso(created),
                         iso(created + timedelta(hours=rt["sla_hours"])))).lastrowid
        c.execute("INSERT INTO request_events(request_id,actor_id,action,note,created_at,role) VALUES(?,?,?,?,?,'student')",
                  (rid, st, "submitted", "", iso(created)))
        if attach:
            stu = row(c, "SELECT full_name FROM users WHERE id=?", (st,))
            f = save_file(c, st, "hekim_arayisi.pdf", demo_pdf(["SINTETIK NUMUNE - REAL SENED DEYIL", "", "HEKIM ARAYISI (DEMO)",
                                                                engine.translit(stu["full_name"]), "Ambulator mualice tovsiye olunub."]),
                          when=created)
            c.execute("UPDATE files SET request_id=? WHERE id=?", (rid, f["id"]))
        if status in ("in_progress", "returned", "rejected"):
            act = {"in_progress": "approved", "returned": "returned", "rejected": "rejected"}[status]
            note = {"returned": "Təqdim ediləcəyi qurumun adını dəqiqləşdirin.", "rejected": "Eyni məzmunlu arayış artıq verilib."}.get(status, rt["steps"][0])
            c.execute("INSERT INTO request_events(request_id,actor_id,action,note,created_at,role) VALUES(?,?,?,?,?,?)",
                      (rid, nigar, act, note, iso(acted), rt["step_roles"][0]))
            if status == "returned":
                c.execute("INSERT INTO request_messages(request_id,author_id,text,created_at) VALUES(?,?,?,?)",
                          (rid, nigar, "Salam! Zəhmət olmasa, arayışın təqdim ediləcəyi qurumun tam adını yazın.", iso(acted)))
        if status == "ready":
            issued = min(next_office_time(created + timedelta(hours=rng.uniform(2.5, 6))), t0)
            if rt.get("document"):
                stu = row(c, "SELECT * FROM users WHERE id=?", (st,))
                doc = issue_document(c, "request", st, rt["document"], {"type": code, **data, "student": stu["full_name"]}, nigar, rt["prefix"], rid, issued)
                c.execute("UPDATE requests SET document_id=? WHERE id=?", (doc["id"], rid))
            else:
                from .r_services import answer_of        # here: that module imports this one
                c.execute("UPDATE requests SET answer=? WHERE id=?", (_txt(answer_of(rt)), rid))
            c.execute("UPDATE requests SET updated_at=?, step=? WHERE id=?", (iso(issued), len(rt["steps"]) - 1, rid))
            c.execute("INSERT INTO request_events(request_id,actor_id,action,note,created_at,role) VALUES(?,?,?,?,?,?)",
                      (rid, nigar, "issued", "", iso(issued), rt["step_roles"][-1]))
        return rid

    aysel = uid["aysel"]
    r1 = make_request(aysel, "enrollment_certificate", "ready", 70, data={"purpose": "Bank", "purpose_other": "", "org": "Kapital Bank",
                                                                       "lang": "Azərbaycan dili", "copies": "1", "delivery": "Elektron (QR kodlu PDF)"})
    make_request(aysel, "transcript", "submitted", 3)
    pool = students[1:]
    for code, status, h, step, att_ in [("enrollment_certificate", "submitted", 30, 0, False), ("enrollment_certificate", "submitted", 6, 0, False),
                                        ("absence_excuse", "submitted", 20, 0, True), ("absence_excuse", "submitted", 4, 0, True),
                                        ("leave_permission", "submitted", 9, 0, False), ("academic_leave", "in_progress", 50, 1, True),
                                        ("grade_appeal", "submitted", 26, 0, False), ("dormitory", "submitted", 40, 0, False),
                                        ("student_card", "submitted", 2, 0, False), ("enrollment_certificate", "returned", 28, 0, False),
                                        ("transcript", "submitted", 12, 0, False), ("free_application", "submitted", 8, 0, False),
                                        ("transcript", "rejected", 90, 0, False)]:
        make_request(rng.choice(pool), code, status, h, step, attach=att_)
    for _ in range(18):
        make_request(rng.choice(pool), rng.choice(["enrollment_certificate"] * 4 + ["transcript", "free_application", "absence_excuse", "dormitory"]),
                     "ready", rng.randint(30, 600), attach=False)
    docs = rows(c, "SELECT id FROM documents ORDER BY id")
    if len(docs) > 4:
        amend_document(c, docs[3]["id"], status="revoked", revoked_reason="Məlumatlarda səhv aşkar edildi, yeni arayış verilib.",
                       revoked_at=iso(t0 - timedelta(days=2)))

    # ---- academy
    mod_by_track: dict[str, list[int]] = {}   # same order as when the catalogue inserted them: track seq, module seq
    for m in rows(c, "SELECT m.id, m.track_key FROM academy_modules m JOIN academy_tracks t ON t.key=m.track_key ORDER BY t.seq, m.seq"):
        mod_by_track.setdefault(m["track_key"], []).append(m["id"])
    prog = []
    for i, mid in enumerate(mod_by_track["ai"][:5]):
        prog.append((uid["rauf"], mid, "completed", 100, iso(t0 - timedelta(days=30 - i * 5))))
    prog.append((uid["rauf"], mod_by_track["emi"][0], "completed", 100, iso(t0 - timedelta(days=3))))
    prog.append((uid["rauf"], mod_by_track["syllabus"][0], "completed", 50, iso(t0 - timedelta(days=2))))
    all_mods = [m for ms in mod_by_track.values() for m in ms]
    for t in [uid[k] for k in ("leyla", "elcin", "sebine", "tural", "gunel")] + teachers_synth:
        for mid in rng.sample(all_mods, rng.choice([0, 1, 2, 3, 4, 5, 6, 8, 10])):
            prog.append((t, mid, "completed", rng.choice([100, 100, 50]), iso(t0 - timedelta(days=rng.randint(2, 40)))))
    c.executemany("INSERT OR IGNORE INTO academy_progress(user_id,module_id,status,score,completed_at) VALUES(?,?,?,?,?)", prog)
    c.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps({"self_assessment": {"ai": 3, "emi": 2, "syllabus": 3, "communication": 4, "pedagogy": 3, "research": 2, "edtech": 2}}), uid["rauf"]))

    for co in s["courses"]:
        for tk in co["tools"]:
            c.execute("INSERT INTO course_tools(course_id,tool_key,added_by,created_at) VALUES(?,?,?,?)",
                      (course_ids[co["code"]], tk, uid[co["teacher"]], iso(t0 - timedelta(days=10))))

    # ---- news
    nw = _load("news.json")
    news_ids = {}
    for n in nw["news"]:
        ev = n.get("event")
        start = end = None
        if ev:
            hh, mm = map(int, ev["time"].split(":"))
            start = datetime.combine(today + timedelta(days=ev["in_days"]), time(hh, mm))
            end = start + timedelta(hours=ev["duration_h"])
        pub = office_hours(t0 - timedelta(days=n["days_ago"], hours=rng.randint(1, 6)), t0)
        nid = c.execute("INSERT INTO news(kind,title,summary,body,cover,author_id,audience,pinned,important,published_at,event_start,event_end,"
                        "location,capacity,registration,tags) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (n["kind"], n["title"], n["summary"], n["body"], json.dumps(n["cover"]), uid["rektorluq"], n["audience"],
                         1 if n["pinned"] else 0, 1 if n["important"] else 0, iso(pub), iso(start) if start else None, iso(end) if end else None,
                         ev["location"] if ev else None, ev["capacity"] if ev else None, 1 if ev and ev["registration"] else 0,
                         json.dumps(n["tags"], ensure_ascii=False))).lastrowid
        news_ids[n["title"]] = nid
        if ev and ev["registration"]:
            cap = ev["capacity"] or 50
            for st in rng.sample(pool, min(len(pool), int(cap * rng.uniform(0.25, 0.6)))):
                c.execute("INSERT OR IGNORE INTO news_rsvp(news_id,user_id,created_at) VALUES(?,?,?)", (nid, st, iso(pub + timedelta(hours=rng.randint(1, 40)))))
        for st in rng.sample(pool, rng.randint(20, 90)):
            c.execute("INSERT OR IGNORE INTO news_reads(news_id,user_id) VALUES(?,?)", (nid, st))
    for title in list(news_ids)[7:]:
        c.execute("INSERT OR IGNORE INTO news_reads(news_id,user_id) VALUES(?,?)", (news_ids[title], aysel))

    # ---- notifications
    hack = next(k for k in news_ids if "Hakaton" in k)
    sick_s = f"{min(sick):%d.%m}–{max(sick):%d.%m}"
    notify(c, aysel, "attendance", T3("{dates} tarixlərində 6 qayıbınız qeydə alınıb", dates=sick_s),
           T3("Üzrlü səbəbiniz varsa, təsdiqedici sənədi yükləyin — qayıblar üzrlü hesab ediləcək."), "/student/attendance", t0 - timedelta(hours=20))
    notify(c, aysel, "news", T3("Hakaton: «AzTU AI Challenge 2026» — qeydiyyat açıqdır"), T3("Komandanızla qoşulun, yerlərin sayı məhduddur."),
           f"/news/{news_ids[hack]}", t0 - timedelta(days=2, hours=20))
    notify(c, aysel, "quiz", T3("Yeni test: {title}", title="Məşq: Sinusoidal cərəyan"), T3("{course} · {n} sual", course=tr3("Elektrik dövrələrinin nəzəriyyəsi"), n=4),
           "/student/quizzes", t0 - timedelta(days=2))
    notify(c, aysel, "request", T3("Arayışınız hazırdır"), T3("Təhsil aldığını təsdiq edən arayış (bank üçün)"), f"/student/requests/{r1}", t0 - timedelta(hours=64), read=True)
    notify(c, uid["rauf"], "question", T3("{n} yeni tələbə sualı", n=3), T3("AI tutordan müəllimə yönləndirilmiş suallar"), "/teacher/questions", t0 - timedelta(hours=5))
    notify(c, uid["rauf"], "academy", T3("AI Akademiya: sertifikata 1 modul qalıb"), T3("«Təhsildə süni intellekt» istiqaməti"), "/teacher/academy", t0 - timedelta(days=1))
    notify(c, nigar, "request", T3("Yeni müraciətlər"), T3("Bu gün {n} yeni müraciət daxil olub", n=4), "/office", t0 - timedelta(hours=2))
    notify(c, nigar, "sla", T3("İcra müddəti keçmiş müraciət var"), T3("Növbədə qırmızı rənglə işarələnib"), "/office", t0 - timedelta(hours=1))
    notify(c, uid["rektorluq"], "report", T3("Həftəlik hesabat hazırdır"), T3("Göstəricilərə baxın"), "/leader", t0 - timedelta(hours=8))
    # Task 40: the demo's people have consented to the AI study aids (the profile withdraws it); prod seeds nobody.
    # Before the Radar seed: Radar reads tutor activity only on this consent (review F1)
    from ..modules.identity import privacy      # here: it imports this module
    ai = privacy.version("ai")
    c.execute("INSERT OR IGNORE INTO consent_texts(version,purpose,text,first_at) VALUES(?,'ai',?,?)", (ai, privacy.PURPOSES["ai"], stamp))
    c.execute("UPDATE users SET consent_at=COALESCE(consent_at, ?)", (stamp,))
    c.execute("INSERT INTO consents(user_id,purpose,version,granted,method,lang,at) SELECT id,'ai',?,1,'portal','az',consent_at FROM users", (ai,))
    from . import support
    support.seed(c, uid, t0)
    from . import radar_seed
    story = radar_seed.seed(c, t0)
    audit(c, None, "seed", "system", "Demo məlumatları yaradıldı")
    return {"course": course_ids[_load("classwork.json")["course"]], "student": uid["aysel"], "at": t0, "story": story}


def seed_classwork(c, seeded: dict):
    """Task 50 (CW-53): the demo's assignments in every state, a post and a hint, after the grade ledger's genesis: their
    scores reach the journal through journal.service, whose events need the chain started (Task 49). ``seeded``: what
    ``seed`` answered (the course, the demo student, its clock and the Zəka Radar storylines' students, whose work stays
    ungraded)."""
    from ..modules.classwork import service as classwork
    classwork.seed_demo(c, seeded["course"], seeded["student"], _load("classwork.json"), seeded["at"],
                        ungraded=set(seeded["story"].values()))


def seed_messaging(c, seeded: dict):
    """Task 52 (SC-03): the demo's conversations (two of the demo student's, a member of staff's, a class conversation)
    and two teachers' office hours, after the demo's classwork: no notice, e-mail or push."""
    from ..modules.messaging import service as messaging
    from ..modules.qa import office_hours
    spec = _load("messaging.json")
    messaging.seed_demo(c, spec, seeded["at"])
    office_hours.seed_demo(c, spec["office_hours"], seeded["at"])


def seed_content(c, seeded: dict):
    """Task 53 (C-40, F8): one course's published syllabus and its teaching documents (a published lab work, a draft, a
    submitted one for the department head's queue). The demo's department head also holds that course's review: a grant
    of the one course, its own department being another."""
    from ..modules.content import flow
    from ..modules.syllabus import service as syllabus
    spec, at = _load("teaching-docs.json"), seeded["at"]
    cid = row(c, "SELECT id FROM courses WHERE code=?", (spec["course"],))["id"]
    head, office = (row(c, "SELECT id FROM users WHERE username=?", (spec[k],))["id"] for k in ("head", "office"))
    c.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'dept_head','course',?,?)", (head, cid, iso(at)))
    svid = syllabus.seed_demo(c, cid, spec["syllabus"], head, office, at)
    flow.seed_demo(c, cid, spec["docs"], svid, head, at)


def seed_planner(c, seeded: dict):
    """Task 54 (D-01): the demo student's two accepted study blocks and the term's warnings, last: they read the
    timetable, the classwork, the support plans and the ledger as the seeds before left them; no notice, e-mail or push."""
    from ..modules.planner import service as planner
    planner.seed_demo(c, seeded["student"])


LEGACY_SCHEMA_VERSION = 4   # PRAGMA user_version of demo databases created before the migration engine


def _rebuild_reason() -> str | None:
    """Why an existing file cannot be migrated in place: it is not a database, or a pre-migration demo of another version."""
    probe = sqlite3.connect(DB_PATH)
    try:
        has_log = probe.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
        version = probe.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.OperationalError:
        raise                        # locked, unreadable, no permission: never a reason to delete the file
    except sqlite3.DatabaseError:
        return "not a database"
    finally:
        probe.close()                # an open handle would make the unlink() below fail on Windows
    if not has_log and version not in (0, LEGACY_SCHEMA_VERSION):
        return f"pre-migration demo schema {version}"
    return None


def _private(*folders: Path):
    """The data and upload folders for this account only (0700, Task 50 SA-62), whatever the umask and wherever the VAPID
    key comes from; a folder this account does not own keeps its mode (its files' own modes still hold)."""
    if os.name != "posix":
        return
    for d in folders:
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass


def init(reset: bool = False):
    """Open or create the database: migrate the schema, seed an empty database, rebuild the search indexes.

    An existing database is never deleted because the code changed: schema changes go through backend/migrations/.
    Only ``reset`` (``run.py --reset``), a file that is not a database or a demo database older than the migration
    engine is recreated. Raises ``migrate.MigrationError`` when the files and the database disagree.
    """
    UPLOADS.mkdir(parents=True, exist_ok=True)
    _private(DATA, UPLOADS)
    drain()
    ledger.load(DATA, config.prod())                # Task 49: no grade is written without the ledger's key (prod: never in DATA)
    reason = DB_PATH.exists() and ("reset" if reset else _rebuild_reason())
    if reason and config.prod():
        raise migrate.MigrationError(f"{DB_PATH}: {reason}; prod mode never deletes the database (restore a backup instead)")
    if reason:
        for p in (DB_PATH, DB_PATH.with_suffix(".db-wal"), DB_PATH.with_suffix(".db-shm")):
            if p.exists():
                p.unlink()
    c, seeded = connect(), None
    try:
        migrate.apply(c, backup_dir=DATA / "backups")
        security.attach_database(DB_PATH)          # rate limits count across worker processes from now on
        from ..modules.syllabus import frameworks  # Bloom and EQF are built in, in prod too (Task 24)
        frameworks.ensure_builtin(c)
        fill_chunk_locs(c)                         # Task 51 (T-10): the sections written before 0510 get their place
        from ..modules.syllabus import service as syllabus   # a syllabus published before 0251 is sealed once (SA-4)
        syllabus.seal_published(c)
        syllabus.withdraw_superseded(c)                      # a version a later one replaced before the program (SYL-R3)
        seal_registry(c)
        c.commit()
        if config.prod():
            if not row(c, "SELECT 1 FROM settings WHERE key='university'"):
                seed_catalog(c)        # product content only: accounts come from manage.py create-admin and imports
            else:
                unpublish_samples(c)
            c.commit()
        elif not row(c, "SELECT 1 FROM users LIMIT 1"):
            seeded = seed(c)
            c.execute(f"PRAGMA user_version={LEGACY_SCHEMA_VERSION}")
            c.commit()
        if row(c, "SELECT 1 FROM settings WHERE key='university'") and not row(c, "SELECT 1 FROM settings WHERE key='tenant'"):
            content = _load("seed.json").get("tenant")      # a database from before Task 17: the university's own rules
            if content:
                set_setting(c, "tenant", content)
        _ensure_baseline(c)
        if seeded:
            seed_classwork(c, seeded)
            seed_messaging(c, seeded)
            seed_integrity(c)
            from . import radar_seed                     # Task 51 (T-30): the tutor insights' synthetic cohort
            radar_seed.tutor_events(c, seeded["at"])
            seed_content(c, seeded)
            seed_planner(c, seeded)
        from ..modules.ai import service as ai     # Task 51: the counts of the seeded chats; the AI mode audited in prod (SA-T02)
        if seeded:
            ai.backfill(c)
        ai.audit_mode(c)
        from ..modules.integrity import service as integrity
        integrity.sink_roots(c)                     # the start's roots, once committed (prod: the genesis root outside)
        purge_expired(c)
        c.commit()
        from ..modules.comms import service as comms   # Task 50: the VAPID key, made once here before the workers fork
        comms.ensure_key(c)
        build_indexes(c)
    finally:
        c.close()


def _ensure_baseline(c):
    """The grade ledger's genesis, once in the database's life (Task 49, I-03, SA-06); prod also asks the outside folder."""
    from ..modules.integrity import service as integrity
    from ..modules.journal import service as journal
    journal.ensure_baseline(c, sink_roots=config.prod() and integrity.sink_has_roots())
    c.commit()


def purge_expired(c, batched: bool = True) -> int:
    """Enforce the chat retention period: older AI conversations are deleted. The period is the one the privacy notice
    shows (identity.privacy.retention, Task 40), a bad stored value included (Checkpoint F, SF-F8). ``batched=False``
    is one DELETE in the caller's open transaction, so a request commits or rolls back as a whole (Checkpoint F, R1)."""
    from ..modules.identity import privacy             # privacy reads the settings through this module
    from ..modules.ai import service as ai             # Task 51 (SA-T08): the tutor events follow the chats' period
    days = privacy.retention(c)["chats_days"]
    args = (iso(now() - timedelta(days=days)),)
    if not batched:
        ai.purge(c, args[0], batched=False)
        return c.execute("DELETE FROM messages WHERE created_at<?", args).rowcount
    ai.purge(c, args[0])
    return purge(c, "messages", "created_at<?", args)


PURGE_BATCH = 5000


def purge(c, table: str, where: str, args: tuple = ()) -> int:
    """Delete the rows of ``table`` matching ``where`` PURGE_BATCH at a time, committing after each batch: a shortened
    retention period never holds the single write lock for millions of rows (Checkpoint F, AR-F5). Commits what the
    connection had open before."""
    total = 0
    while True:
        # bandit B608: table names and conditions are the callers' constants
        n = c.execute(f'DELETE FROM "{table}" WHERE rowid IN (SELECT rowid FROM "{table}" WHERE {where} LIMIT {int(PURGE_BATCH)})',  # nosec B608
                      args).rowcount
        c.commit()
        total += n
        if n < PURGE_BATCH:
            return total


def reseed():
    if config.prod():
        raise migrate.MigrationError(f"{DB_PATH}: prod mode never deletes its data")
    c = connect()
    try:
        # the append-only tables (exam_events 0301, audit 0410, student_status_events 0151, …) refuse a DELETE: the reset
        # lifts every trigger inside one write transaction and puts them back before it commits, so a failure rolls back both
        c.execute("BEGIN IMMEDIATE")
        guards = rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger'")
        for g in guards:
            c.execute(f'DROP TRIGGER "{g["name"]}"')  # nosec B608 - names from sqlite_master
        # the migration log describes the schema, not the demo data: it survives a reset
        for t in [r["name"] for r in rows(c, "SELECT name FROM sqlite_master WHERE type='table' AND name<>'schema_migrations'")]:
            # bandit B608: table names from sqlite_master
            c.execute(f'DELETE FROM "{t}"')  # nosec B608
        for g in guards:
            c.execute(g["sql"])
        seeded_demo = seed(c)
        _ensure_baseline(c)
        seed_classwork(c, seeded_demo)
        seed_messaging(c, seeded_demo)
        seed_integrity(c)
        from . import radar_seed
        radar_seed.tutor_events(c, seeded_demo["at"])
        seed_content(c, seeded_demo)
        seed_planner(c, seeded_demo)
        c.commit()
    except BaseException:
        c.rollback()
        c.close()
        raise
    try:
        build_indexes(c)
    finally:
        c.close()
