"""Task 50 (CW-08): 0500-0502 on a database with Task 22's assignments. Every submission becomes its version 1 with its
file, a graded one counts as returned (its student saw the score at once), the rows stay as many as they were, the old
file routes lose the submission files (SA-01), versions are append-only (SA-20), and a second run changes nothing."""
import sqlite3

import pytest

from zeka.core import migrate


def put(d, path):
    (d / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")


@pytest.fixture
def old(tmp_path):
    """A database at the last migration before 0500, with a text, a file and a graded submission."""
    d = tmp_path / "migrations"
    d.mkdir()
    for v, _, path in migrate.discover():
        if v < 500:
            put(d, path)
    c = sqlite3.connect(tmp_path / "t.db")
    migrate.apply(c, d)
    c.executemany("INSERT INTO files(id,owner_id,filename,mime,size,sha256,path,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  [(7, 30, "hesabat.pdf", "application/pdf", 5, "ab" * 32, "ab" * 32 + ".bin", "2026-10-01T10:00:00"),
                   (8, 30, "arayis.pdf", "application/pdf", 5, "cd" * 32, "cd" * 32 + ".bin", "2026-10-01T10:00:00")])
    c.execute("INSERT INTO assignments(id,course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at) "
              "VALUES(1,1,'Hesabat','Yazın','2026-10-05T23:59',3,'Sərbəst iş 1','mark',2,'2026-10-01T09:00:00','2026-10-01T09:00:00')")
    c.executemany("INSERT INTO submissions(assignment_id,student_id,text,file_id,submitted_at,late,score,feedback,graded_by,graded_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)",
                  [(1, 30, None, 7, "2026-10-04T10:00:00", 0, None, None, None, None),
                   (1, 31, "R = U / I", None, "2026-10-06T08:00:00", 1, None, None, None, None),
                   (1, 32, "cavab", None, "2026-10-03T12:00:00", 0, 2.5, "Yaxşı", 2, "2026-10-07T09:00:00")])
    c.commit()
    yield c, d
    c.close()


def test_every_submission_becomes_version_1_and_a_graded_one_is_returned(old):
    c, d = old
    before = c.execute("SELECT id, assignment_id, student_id, submitted_at, late, score, feedback FROM submissions ORDER BY id").fetchall()
    for v, _, path in migrate.discover():
        if 500 <= v <= 502:
            put(d, path)
    assert migrate.apply(c, d) == [500, 501, 502]
    after = c.execute("SELECT id, assignment_id, student_id, submitted_at, late, score, feedback FROM submissions ORDER BY id").fetchall()
    assert after == before, "no row lost or changed"
    assert c.execute("SELECT student_id, version_no, returned_at, returned_by FROM submissions ORDER BY id").fetchall() == \
        [(30, 1, None, None), (31, 1, None, None), (32, 1, "2026-10-07T09:00:00", 2)]
    assert c.execute("SELECT s.student_id, v.version_no, v.text, v.submitted_at, v.late, v.receipt FROM submission_versions v "
                     "JOIN submissions s ON s.id = v.submission_id ORDER BY s.id").fetchall() == \
        [(30, 1, None, "2026-10-04T10:00:00", 0, None), (31, 1, "R = U / I", "2026-10-06T08:00:00", 1, None),
         (32, 1, "cavab", "2026-10-03T12:00:00", 0, None)]
    assert c.execute("SELECT x.file_id, s.student_id FROM submission_files x JOIN submission_versions v ON v.id = x.version_id "
                     "JOIN submissions s ON s.id = v.submission_id").fetchall() == [(7, 30)]
    assert c.execute("SELECT id, purpose FROM files ORDER BY id").fetchall() == [(7, "submission"), (8, None)], \
        "the submission's file leaves the old routes (SA-01); another file of the student stays"
    cols = {r[1] for r in c.execute("PRAGMA table_info(submissions)")}
    assert not {"text", "file_id"} & cols and c.execute("SELECT published_at FROM assignments").fetchall() == [("2026-10-01T09:00:00",)]
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        c.execute("UPDATE submission_versions SET text='başqa' WHERE version_no=1")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        c.execute("DELETE FROM submission_files")
    assert migrate.apply(c, d) == [], "a second start applies nothing"


def test_the_targets_and_extensions_keep_one_row_per_target(old):
    c, d = old
    for v, _, path in migrate.discover():
        if 500 <= v <= 502:
            put(d, path)
    migrate.apply(c, d)
    c.execute("INSERT INTO assignment_targets(assignment_id, group_id, subgroup) VALUES(1, 2, NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO assignment_targets(assignment_id, group_id, subgroup) VALUES(1, 2, NULL)")
    c.execute("INSERT INTO assignment_extensions(assignment_id, student_id, due_at, granted_by, granted_at) VALUES(1, 30, 'x', 2, 't')")
    with pytest.raises(sqlite3.IntegrityError):         # a student's or a group's, never both or neither
        c.execute("INSERT INTO assignment_extensions(assignment_id, student_id, group_id, due_at, granted_by, granted_at) "
                  "VALUES(1, 31, 2, 'x', 2, 't')")
