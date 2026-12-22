"""Schema migration engine (backend/zeka/core/migrate.py) and its use by store.init() (tasks/todo.md, Task 4)."""
import re
import sqlite3

import pytest

from zeka.core import migrate
from zeka.legacy import store


@pytest.fixture
def mdir(tmp_path):
    d = tmp_path / "migrations"
    d.mkdir()
    return d


@pytest.fixture
def conn(tmp_path):
    c = sqlite3.connect(tmp_path / "t.db")
    yield c
    c.close()


def put(d, name, sql):
    (d / name).write_text(sql, encoding="utf-8")


ALL = [v for v, _, _ in migrate.discover()]      # every file in backend/migrations


def versions(c):
    return [r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version")]


def test_a_task_s_file_never_takes_a_lower_task_s_number():
    """tasks/todo.md: NNNN = task × 10; a file may come later than its range (Task 35 → 0365), never earlier."""
    for v, name, path in migrate.discover():
        m = re.match(r"-- Task (\d+)\b", path.read_text(encoding="utf-8"))
        assert not m or v // 10 >= int(m.group(1)), f"{v:04d}_{name}.sql is Task {m and m.group(1)}'s file"


def test_applies_in_number_order_once(conn, mdir):
    put(mdir, "0001_a.sql", "CREATE TABLE a(x);")
    put(mdir, "0030_c.sql", "ALTER TABLE a ADD COLUMN y;")
    assert migrate.apply(conn, mdir) == [1, 30]
    assert migrate.apply(conn, mdir) == []
    assert versions(conn) == [1, 30]


def test_a_lower_number_added_later_is_applied(conn, mdir):
    put(mdir, "0001_a.sql", "CREATE TABLE a(x);")
    put(mdir, "0030_c.sql", "CREATE TABLE c(x);")
    migrate.apply(conn, mdir)
    put(mdir, "0020_b.sql", "CREATE TABLE b(x);")
    assert migrate.apply(conn, mdir) == [20]
    assert versions(conn) == [1, 20, 30]


def test_an_edited_applied_file_refuses(conn, mdir):
    put(mdir, "0001_a.sql", "CREATE TABLE a(x);")
    migrate.apply(conn, mdir)
    put(mdir, "0001_a.sql", "CREATE TABLE a(x, y);")
    with pytest.raises(migrate.MigrationError, match="edited"):
        migrate.apply(conn, mdir)


def test_a_database_newer_than_the_code_refuses(conn, mdir):
    put(mdir, "0001_a.sql", "CREATE TABLE a(x);")
    put(mdir, "0002_b.sql", "CREATE TABLE b(x);")
    migrate.apply(conn, mdir)
    (mdir / "0002_b.sql").unlink()
    with pytest.raises(migrate.MigrationError, match="newer than the code"):
        migrate.status(conn, mdir)


@pytest.mark.parametrize("names", [("0001_a.sql", "0001_b.sql"), ("1_a.sql",), ("0001_A.sql",)])
def test_duplicate_numbers_and_bad_names_refuse(conn, mdir, names):
    for n in names:
        put(mdir, n, "SELECT 1;")
    with pytest.raises(migrate.MigrationError):
        migrate.apply(conn, mdir)


def test_a_failing_migration_leaves_no_trace(conn, mdir):
    put(mdir, "0001_a.sql", "CREATE TABLE a(x);")
    put(mdir, "0002_b.sql", "CREATE TABLE b(x);\nINSERT INTO missing VALUES(1);")
    with pytest.raises(migrate.MigrationError, match="rolled back"):
        migrate.apply(conn, mdir)
    assert versions(conn) == [1]
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='b'").fetchone() is None


def test_a_copy_is_saved_before_pending_files_and_only_five_are_kept(conn, mdir, tmp_path):
    backups = tmp_path / "backups"
    put(mdir, "0001_a.sql", "CREATE TABLE a(x);")
    migrate.apply(conn, mdir, backup_dir=backups)
    assert not backups.exists()                     # an empty database has nothing to save
    conn.execute("INSERT INTO a VALUES(42)")
    conn.commit()
    for n in range(2, 9):
        put(mdir, f"{n:04d}_m{n}.sql", f"CREATE TABLE t{n}(x);")
        migrate.apply(conn, mdir, backup_dir=backups)
    kept = sorted(backups.glob("pre-*.db"))
    assert len(kept) == migrate.KEEP_BACKUPS
    assert [k.name[:8] for k in kept] == ["pre-0004", "pre-0005", "pre-0006", "pre-0007", "pre-0008"]   # the newest five
    copy = sqlite3.connect(kept[-1])
    try:
        assert copy.execute("SELECT x FROM a").fetchall() == [(42,)]
        assert copy.execute("SELECT 1 FROM sqlite_master WHERE name='t8'").fetchone() is None   # saved before 0008
    finally:
        copy.close()


def _counts(c):
    names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name<>'schema_migrations'")]
    return {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in names}  # nosec B608


def _to_baseline(c):
    """Turn a current database into one from before the migration engine: the 0001 schema with its rows, no log."""
    base = sqlite3.connect(":memory:")
    base.executescript((migrate.DIR / "0001_baseline.sql").read_text(encoding="utf-8"))
    keep = set(base.execute("SELECT type, name FROM sqlite_master"))
    columns = {t: {r[1] for r in base.execute(f'PRAGMA table_info("{t}")')} for kind, t in keep if kind == "table"}
    create = dict(base.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"))
    base.close()
    for t, allowed in columns.items():                    # a table a later migration rebuilt: back to its old, empty form
        now_cols = {r[1] for r in c.execute(f'PRAGMA table_info("{t}")')}
        if not allowed <= now_cols:
            c.execute(f'DROP TABLE "{t}"')
            c.execute(create[t])
    have = c.execute("SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
    # later triggers first (one of them names a later table: 0496), then later indexes (one of them uses a later column)
    for kind in ("trigger", "index", "table"):
        for k, name in have:
            if k == kind and (k, name) not in keep:
                c.execute(f'DROP {kind.upper()} "{name}"')
    for t, allowed in columns.items():
        for col in [r[1] for r in c.execute(f'PRAGMA table_info("{t}")') if r[1] not in allowed]:
            c.execute(f'ALTER TABLE "{t}" DROP COLUMN "{col}"')
    c.execute(f"PRAGMA user_version={store.LEGACY_SCHEMA_VERSION}")
    c.commit()


def test_a_demo_database_from_before_the_engine_keeps_every_row(db):
    _to_baseline(db)
    before = _counts(db)
    db.close()
    store.init()
    c = store.connect()
    try:
        assert {t: n for t, n in _counts(c).items() if t in before} == before and sum(before.values()) > 1000
        assert versions(c) == ALL
    finally:
        c.close()


def test_a_demo_reset_keeps_the_migration_log(db):
    store.reseed()
    assert versions(db) == ALL


def test_init_refuses_a_database_newer_than_the_code(db):
    db.execute("INSERT INTO schema_migrations VALUES(9990, 'future', 'x', '2030-01-01T00:00:00')")
    db.commit()
    with pytest.raises(migrate.MigrationError, match="newer than the code"):
        store.init()


def test_0450_starts_each_registry_sequence_after_the_largest_issued_number(tmp_path, mdir):
    """Checkpoint C, D4: the back-fill of doc_sequences from the registry numbers issued before Task 45."""
    for v, _, path in migrate.discover():
        if v < 450:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "seq.db")
    try:
        migrate.apply(c, mdir)
        for reg in ("AzTU-ARY-2026-000007", "AzTU-ARY-2026-000003", "AzTU-ARY-2025-000003", "AzTU-TRN-2026-000012", "zibil", "AzTU-ARY-2026-12"):
            c.execute("INSERT INTO documents(kind,title,reg_no,verify_code,data,hash,issued_at,status) VALUES('request','x',?,?,'{}','',"
                      "'2026-01-01','valid')", (reg, reg))
        c.commit()
        src = next(p for v, _, p in migrate.discover() if v == 450)
        put(mdir, src.name, src.read_text(encoding="utf-8"))
        migrate.apply(c, mdir)
        got = {(p, y): n for p, y, n in c.execute("SELECT prefix, year, last_no FROM doc_sequences")}
        assert got == {("AzTU-ARY", 2026): 7, ("AzTU-ARY", 2025): 3, ("AzTU-TRN", 2026): 12}, got   # the key issue_document uses
    finally:
        c.close()


def test_0331_makes_every_question_not_posted_in_the_forum_private(tmp_path, mdir):
    """Checkpoint E, SEC-E1: forwards from the tutor (with or without a context) stay private; forum topics do not."""
    for v, _, path in migrate.discover():
        if v < 331:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "qa.db")
    try:
        migrate.apply(c, mdir)
        ids = [c.execute("INSERT INTO teacher_questions(course_id,student_id,question,context,status,created_at) VALUES(1,2,'q',?,'open','2026-01-01')",
                         (ctx,)).lastrowid for ctx in ("tutor", "", "")]
        c.execute("INSERT INTO audit(action,entity,detail) VALUES('qa_topic','course',?)", (f"ELM-2105 #{ids[2]}",))
        c.execute("INSERT INTO audit(action,entity,detail) VALUES('forward_question','course','ELM-2105')")
        c.commit()
        src = next(p for v, _, p in migrate.discover() if v == 331)
        put(mdir, src.name, src.read_text(encoding="utf-8"))
        migrate.apply(c, mdir)
        assert [r[0] for r in c.execute("SELECT private FROM teacher_questions ORDER BY id")] == [1, 1, 0]
    finally:
        c.close()


def test_0462_gives_a_demo_database_s_office_the_academic_office_and_leaves_prod_alone(tmp_path, mdir):
    """Checkpoint E, TE46-5: a demo database seeded before Task 46 had nobody for the academic office's steps."""
    for v, _, path in migrate.discover():
        if v < 462:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    src = next(p for v, _, p in migrate.discover() if v == 462)
    for demo in (True, False):
        c = sqlite3.connect(tmp_path / f"{demo}.db")
        try:
            migrate.apply(c, mdir)
            office = c.execute("INSERT INTO users(username,full_name,role) VALUES('nigar','Nigar','office')").lastrowid
            if demo:
                c.execute("INSERT INTO settings(key,value) VALUES('demo_logins','{}')")
            c.commit()
            put(mdir, src.name, src.read_text(encoding="utf-8"))
            migrate.apply(c, mdir)
            got = c.execute("SELECT COUNT(*) FROM role_grants WHERE user_id=? AND role='academic_office'", (office,)).fetchone()[0]
            assert got == (1 if demo else 0), demo
        finally:
            c.close()
            (mdir / src.name).unlink()


def test_0421_fills_the_active_days_from_the_events_already_logged(tmp_path, mdir):
    """Task 42 (AR-F11): a database with a year of events gets their days at once; the tiles count those, not the events."""
    for v, _, path in migrate.discover():
        if v < 421:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "t.db")
    try:
        migrate.apply(c, mdir)
        c.executemany("INSERT INTO events(user_id,role,action,module,created_at) VALUES(?,?,'x','core',?)",
                      [(7, "student", "2026-11-18T09:00:00"), (7, "student", "2026-11-18T17:30:00"), (7, "teacher", "2026-11-18T10:00:00"),
                       (8, "student", "2026-11-19T08:00:00"), (None, "student", "2026-11-19T08:00:00")])
        c.commit()
        src = next(p for v, _, p in migrate.discover() if v == 421)
        put(mdir, src.name, src.read_text(encoding="utf-8"))
        migrate.apply(c, mdir)
        assert c.execute("SELECT day, role, user_id FROM active_days ORDER BY day, role, user_id").fetchall() == [
            ("2026-11-18", "student", 7), ("2026-11-18", "teacher", 7), ("2026-11-19", "student", 8)]
    finally:
        c.close()


def test_0480_to_0483_keep_the_rows_already_there(tmp_path, mdir):
    """Task 48: the builder's tables and columns land on a database with rooms and manual timetable rows; the rows stay as
    they were, a room is schedulable and shared, a manual row has no meeting."""
    for v, _, path in migrate.discover():
        if v < 480:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "t.db")
    try:
        migrate.apply(c, mdir)
        c.execute("INSERT INTO rooms(id,building_id,code,number,kind,capacity,created_at,updated_at) VALUES(1,1,'EK-101','101','classroom',30,'t','t')")
        c.execute("INSERT INTO timetable(id,course_id,weekday,start,end,kind,unit_id,weeks) VALUES(1,1,2,'09:00','10:20','Mühazirə',5,'odd')")
        c.commit()
        before = c.execute("SELECT * FROM timetable").fetchall()
        for v, _, path in migrate.discover():
            if 480 <= v < 490:
                put(mdir, path.name, path.read_text(encoding="utf-8"))
        assert migrate.apply(c, mdir) == [v for v in ALL if 480 <= v < 490]
        assert c.execute("SELECT schedulable, dedicated FROM rooms").fetchall() == [(1, 0)]
        assert [r[:len(before[0])] for r in c.execute("SELECT * FROM timetable")] == before
        assert c.execute("SELECT meeting_key, period, version_id FROM timetable").fetchall() == [(None, None, None)]
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'tt_%'")}
        assert tables == {"tt_terms", "tt_dept_status", "tt_unit_needs", "tt_group_terms", "tt_availability", "tt_availability_status",
                          "tt_blocks", "tt_runs", "tt_versions", "tt_placements", "tt_unplaced", "tt_reviews", "tt_notes"}
        run = "INSERT INTO tt_runs(term_id,kind,seed,iter_budget,time_budget_s,requested_by,requested_at) VALUES(1,?,1,1,10,1,'t')"
        c.execute(run, ("solve",))
        with pytest.raises(sqlite3.IntegrityError):      # one active run per term, whichever worker asks
            c.execute(run, ("check",))
    finally:
        c.close()


def test_0251_gives_each_published_syllabus_a_code_and_guards_every_version(tmp_path, mdir):
    """The syllabus program, batch 2 (K12, SA-4): a version published before 0251 gets a 12-character code, the others
    none; afterwards a version's text never changes, a published one is never deleted, and 0252's protocol is the
    approval's only."""
    for v, _, path in migrate.discover():
        if v < 251:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "syl.db")
    try:
        migrate.apply(c, mdir)
        ids = [c.execute("INSERT INTO syllabus_versions(course_id,version,status,data,created_at) VALUES(1,?,?,'{}','2026-01-01')",
                         (n, status)).lastrowid for n, status in enumerate(("published", "published", "approved", "draft"), 1)]
        c.commit()
        for v, _, path in migrate.discover():
            if v in (251, 252):
                put(mdir, path.name, path.read_text(encoding="utf-8"))
        migrate.apply(c, mdir)
        codes = [r[0] for r in c.execute("SELECT verify_code FROM syllabus_versions ORDER BY id")]
        assert all(re.fullmatch(r"[0-9A-F]{12}", x) for x in codes[:2]) and codes[0] != codes[1] and codes[2:] == [None, None], codes
        for sql, vid in (("UPDATE syllabus_versions SET data='{}' WHERE id=?", ids[2]), ("DELETE FROM syllabus_versions WHERE id=?", ids[0]),
                         ("UPDATE syllabus_versions SET status='draft' WHERE id=?", ids[0]),
                         ("UPDATE syllabus_versions SET verify_code='X' WHERE id=?", ids[0]),
                         ("UPDATE syllabus_versions SET protocol_no='1' WHERE id=?", ids[2])):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql, (vid,))
        c.execute("DELETE FROM syllabus_versions WHERE id=?", (ids[3],))      # a draft is deleted
    finally:
        c.close()


def test_0253_keeps_a_publication_s_decision(tmp_path, mdir):
    """The syllabus program's review (SEC-SYL-1): a published version's time, person and note stay; a publication still
    writes them while the version is approved."""
    for v, _, path in migrate.discover():
        if v <= 253:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "syl.db")
    try:
        migrate.apply(c, mdir)
        add = "INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at,decided_at) VALUES(1,?,?,'{}',7,'2026-01-01',?)"
        pub, appr = (c.execute(add, (n, st, "2026-01-02")).lastrowid for n, st in ((1, "published"), (2, "approved")))
        for sql in ("UPDATE syllabus_versions SET decided_at='2020-01-01' WHERE id=?", "UPDATE syllabus_versions SET decided_by=1 WHERE id=?",
                    "UPDATE syllabus_versions SET note='x' WHERE id=?"):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql, (pub,))
        c.execute("UPDATE syllabus_versions SET status='published', decided_at='2026-02-01', decided_by=3 WHERE id=?", (appr,))
    finally:
        c.close()


def test_0153_keeps_a_number_already_held_twice_and_refuses_a_new_double(tmp_path, mdir):
    """The races audit: an existing database may hold duplicates, so the migration must not fail on them."""
    files = [(v, path) for v, _, path in migrate.discover() if v <= 153]
    for v, path in files:
        if v < 153:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "no.db")
    try:
        migrate.apply(c, mdir)
        add = "INSERT INTO users(username,full_name,role,student_no) VALUES(?,'Ad','student',?)"
        a, b, other = (c.execute(add, x).lastrowid for x in (("a", "S-1"), ("b", "S-1"), ("c", "S-2")))
        c.commit()
        put(mdir, files[-1][1].name, files[-1][1].read_text(encoding="utf-8"))
        assert migrate.apply(c, mdir) == [153]
        c.execute("UPDATE users SET full_name='Yeni', student_no='S-1' WHERE id=?", (b,))         # its own number: still editable
        for sql, args in ((add, ("d", "S-2")), ("UPDATE users SET student_no='S-1' WHERE id=?", (other,))):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql, args)
        c.execute("UPDATE users SET student_no='S-3' WHERE id=?", (a,))
        c.execute(add, ("e", None))
        c.execute(add, ("f", None))
    finally:
        c.close()


def test_0262_drops_the_attempts_no_page_can_finish_any_more(tmp_path, mdir):
    """The races audit (C5): an opened page left an unfinished attempt that counted for nothing until this release."""
    files = [(v, path) for v, _, path in migrate.discover() if v <= 262]
    for v, path in files:
        if v < 262:
            put(mdir, path.name, path.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "no.db")
    try:
        migrate.apply(c, mdir)
        quiz = c.execute("INSERT INTO quizzes(course_id,title,kind,question_ids,time_limit,attempts,published,created_at) VALUES(1,'T','graded','[]',15,1,1,'x')").lastrowid
        add = "INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at,finished_at) VALUES(?,1,'{}','[]',0,1,?,?)"
        for started, finished in (("2020-01-01T10:00:00", None), ("2020-01-01T10:00:00", "2020-01-01T10:09:00"), ("2999-01-01T10:00:00", None)):
            c.execute(add, (quiz, started, finished))
        c.commit()
        put(mdir, files[-1][1].name, files[-1][1].read_text(encoding="utf-8"))
        assert migrate.apply(c, mdir) == [262]
        assert c.execute("SELECT started_at, finished_at FROM attempts ORDER BY id").fetchall() == \
            [("2020-01-01T10:00:00", "2020-01-01T10:09:00"), ("2999-01-01T10:00:00", None)], "a result and an attempt in its time stay"
    finally:
        c.close()


def test_0534_remembers_who_was_told_of_a_teaching_document_before_the_upgrade(tmp_path, mdir):
    """RB-2: the once-a-day rule reads the step, so a publication of the day before must not look untold."""
    for v, _, p in migrate.discover():
        if v < 533:
            put(mdir, p.name, p.read_text(encoding="utf-8"))
    c = sqlite3.connect(tmp_path / "t.db")
    migrate.apply(c, mdir)
    c.executemany("INSERT INTO users(id,username,role) VALUES(?,?,?)", [(1, "head", "teacher"), (2, "student", "student")])
    c.executemany("INSERT INTO content_versions(id,doc_id,version,status,reason,data,meta,digest,created_at) VALUES(?,?,1,'published','x','{}','{}','x','x')",
                  [(11, 5), (12, 6), (13, 7)])
    at = "2026-11-19T10:00:00"
    c.executemany("INSERT INTO content_steps(version_id,action,user_id,at) VALUES(?,?,1,?)", [(11, "approve", at), (11, "publish", at), (12, "publish", at), (13, "publish", at)])
    c.executemany("INSERT INTO notifications(user_id,kind,title,link,created_at) VALUES(?,'content','x',?,?)",
                  [(2, "/teaching-doc/5", "2026-11-19T10:00:01"), (1, "/teaching-doc/6", at), (2, "/teaching-doc/7", "2026-11-19T12:00:00")])
    c.commit()
    for v, _, p in migrate.discover():
        if v in (533, 534):
            put(mdir, p.name, p.read_text(encoding="utf-8"))
    assert migrate.apply(c, mdir) == [533, 534]
    assert c.execute("SELECT version_id, action, told FROM content_steps ORDER BY id").fetchall() == \
        [(11, "approve", 0), (11, "publish", 1), (12, "publish", 0), (13, "publish", 0)]
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        c.execute("UPDATE content_steps SET told = 0")
    c.close()


def test_0155_makes_a_demo_database_s_groups_full_time_and_leaves_a_real_one_not_stated(tmp_path, mdir):
    src = next(p for v, _, p in migrate.discover() if v == 155)
    for v, _, p in migrate.discover():
        if v != 155:
            put(mdir, p.name, p.read_text(encoding="utf-8"))
    for demo in (True, False):
        c = sqlite3.connect(tmp_path / f"{demo}.db")
        try:
            migrate.apply(c, mdir)
            c.execute("INSERT INTO study_groups(name,year) VALUES('G-1',2025)")
            if demo:
                c.execute("INSERT INTO settings(key,value) VALUES('demo_logins','{}')")
            c.commit()
            put(mdir, src.name, src.read_text(encoding="utf-8"))
            assert migrate.apply(c, mdir) == [155]
            assert c.execute("SELECT study_form FROM study_groups").fetchall() == [("full" if demo else None,)]
        finally:
            c.close()
            (mdir / src.name).unlink()


def test_0156_gives_a_demo_database_s_groups_their_admission_year(tmp_path, mdir):
    src = next(p for v, _, p in migrate.discover() if v == 156)
    for v, _, p in migrate.discover():
        if v != 156:
            put(mdir, p.name, p.read_text(encoding="utf-8"))
    for demo in (True, False):
        c = sqlite3.connect(tmp_path / f"{demo}.db")
        try:
            migrate.apply(c, mdir)
            c.execute("INSERT INTO study_groups(name,year) VALUES('G-1',2),('G-2',2024)")
            if demo:
                c.execute("INSERT INTO settings(key,value) VALUES('demo_logins','{}')")
            c.commit()
            put(mdir, src.name, src.read_text(encoding="utf-8"))
            assert migrate.apply(c, mdir) == [156]
            assert c.execute("SELECT year FROM study_groups ORDER BY id").fetchall() == [(2025 if demo else 2,), (2024,)]
        finally:
            c.close()
            (mdir / src.name).unlink()
