"""Task 50 (CW-43, decision 20; SA-05, SA-18): the similarity hint. The job classwork.similarity compares each work handed
in with the other students' works of the same assignment and of the one it was copied from: the same file bytes, or texts
of at least 200 characters of their own that share 85% of their terms. A hint is the teachers' only and never a verdict:
no student answer carries it, another class's student is not named to a teacher who does not teach them, nothing is
computed on a request, and a hostile file costs the job nothing but its own child process."""
import hashlib
import io
import json
import subprocess
import sys
import zipfile

import pytest

from tests.integration.classfix import assignment, build_class, q, upload, uid
from zeka.legacy import store
from zeka.modules.classwork import repo, service

TASK = ("Bu tapşırıqda sabit cərəyan dövrəsində Om qanununu tətbiq edərək hər müqavimətdən keçən cərəyanı və gərginlik "
        "düşgüsünü tapın. Hesablamaları addım-addım göstərin, vahidləri yazın və nəticəni qısa izahla yekunlaşdırın. "
        "Dövrə üç ardıcıl və iki paralel müqavimətdən ibarətdir, mənbəyin gərginliyi on iki voltdur.")
ESSAY = ("Əvvəlcə paralel qolların ekvivalent müqavimətini hesabladım: iki müqavimət paralel olduqda onların hasilini cəminə "
         "bölürük və altı omla üç omdan iki om alınır. Sonra ardıcıl müqavimətləri topladım və ümumi müqavimət on iki om oldu. "
         "Om qanununa görə ümumi cərəyan bir amperdir. Hər ardıcıl müqavimətdəki gərginlik düşgüsünü cərəyanı müqavimətə vurmaqla "
         "tapdım, paralel qolda isə gərginlik iki volt olduğundan qolların cərəyanları üçdə bir və üçdə iki amper alınır.")
OTHER = ("Kirxhof qanunlarından istifadə etdim: düyündə cərəyanların cəmi sıfırdır, qapalı konturda gərginliklərin cəmi də sıfırdır. "
         "Üç tənlik yazıb onları Kramer üsulu ilə həll etdim, determinantları ayrıca hesabladım və hər qolun cərəyanını tapdım. "
         "Nəticələri yoxlamaq üçün güc balansını qurdum: mənbənin verdiyi güc müqavimətlərdə ayrılan gücə bərabər çıxdı, "
         "bu da hesablamanın doğru olduğunu göstərir. Sonda alınan qiymətləri cədvəl şəklində yazdım.")


def job() -> str:
    c = store.connect()
    try:
        return service.similarity(c)
    finally:
        c.close()


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-431")


def hand_in(who, aid: int, text: str | None = None, data: bytes | None = None, name: str = "hesabat.pdf") -> dict:
    body: dict = {"text": text} if text else {}
    if data is not None:
        body["file_ids"] = [upload(who, name, data).json["id"]]
    r = who.post(f"/api/assignments/{aid}/submit", body)
    assert r.status == 200, r.text
    return r.json


def flags(who, sid: int) -> list:
    r = who.get(f"/api/submissions/{sid}")
    assert r.status == 200, r.text
    return r.json["flags"]


def test_the_same_file_in_two_classes_is_a_hint_naming_only_whom_the_teacher_teaches(k):
    lead, ta, s1, s2 = k["lead"], k["ta"], k["s1"], k["s2"]
    a = assignment(lead, k["course"], title="Eyni fayl")
    pdf = b"%PDF-1.4\n" + b"eyni hesabat " * 40
    w1, w2 = hand_in(s1, a["id"], data=pdf), hand_in(s2, a["id"], data=pdf)
    assert flags(lead, w1["id"]) == [], "nothing is computed on a request: the job has not run"
    assert job().startswith("compared 2")
    seen = flags(lead, w1["id"])
    assert [(f["kind"], f["where"], f["other"]["student"]) for f in seen] == [("file", "same", k["s2"].user["full_name"])]
    assert flags(lead, w2["id"])[0]["other"]["submission_id"] == w1["id"], "both works carry it"
    # SA-05: leyla teaches İT-25-1 only: s002 (İT-25-2) is neither named nor pointed to
    hers = ta.get(f"/api/submissions/{w1['id']}")
    assert hers.json["flags"] == [{"kind": "file", "score": 1.0, "where": "same", "other": None}]
    assert k["s2"].user["full_name"] not in hers.text and str(w2["id"]) not in json.dumps(hers.json["flags"])
    assert ta.get(f"/api/submissions/{w2['id']}").status == 404
    rows = {r["student_id"]: r for r in lead.get(f"/api/assignments/{a['id']}/status").json["rows"]}
    assert rows[uid("aysel")]["flagged"] and rows[uid("s002")]["flagged"] and not rows[uid("s003")].get("flagged")
    # a new version is compared afresh: its old flags go until the job has read it
    hand_in(s2, a["id"], text="Yeni versiya, başqa fayl yoxdur.")
    assert flags(lead, w1["id"]) == []
    job()
    assert flags(lead, w1["id"]) == []


def test_alike_texts_are_a_hint_texts_that_repeat_the_task_are_not(k):
    lead, s1, s2, s3 = k["lead"], k["s1"], k["s2"], k["s3"]
    a = assignment(lead, k["course"], title="Dövrə", body=TASK)
    w1 = hand_in(s1, a["id"], text=ESSAY)
    w2 = hand_in(s2, a["id"], text=ESSAY.replace("Əvvəlcə", "İlk olaraq"))
    w3 = hand_in(s3, a["id"], text=OTHER)
    job()
    hit = flags(lead, w1["id"])
    assert [f["kind"] for f in hit] == ["text"] and hit[0]["score"] >= 0.85 and hit[0]["other"]["submission_id"] == w2["id"]
    assert flags(lead, w3["id"]) == [], "another solution"
    # two short answers that copy the task's own text: no hint
    b = assignment(lead, k["course"], title="Dövrə 2", body=TASK)
    x1 = hand_in(s1, b["id"], text=TASK + " Cavab: bir amper.")
    hand_in(s2, b["id"], text=TASK + " Cavab: bir amper.")
    job()
    assert flags(lead, x1["id"]) == []


def test_the_copied_from_assignment_is_compared_and_named_by_direction(k):
    lead, s1, s2 = k["lead"], k["s1"], k["s2"]
    src = assignment(lead, k["course"], title="Keçən semestrin tapşırığı")
    zipdata = io.BytesIO()
    with zipfile.ZipFile(zipdata, "w") as z:
        z.writestr("main.py", "print('salam')\n" * 20)
    blob = zipdata.getvalue()
    old = hand_in(s1, src["id"], data=blob, name="kod.zip")
    job()
    cp = lead.post(f"/api/courses/{k['course']}/assignments/copy", {"source_id": src["id"], "due_at": src["due_at"]}).json
    assert lead.post(f"/api/assignments/{cp['id']}/publish").status == 200
    new = hand_in(s2, cp["id"], data=blob, name="kod.zip")
    job()
    assert [(f["kind"], f["where"]) for f in flags(lead, new["id"])] == [("file", "source")]
    assert [(f["kind"], f["where"], f["other"]["submission_id"]) for f in flags(lead, old["id"])] == [("file", "copy", new["id"])]


def test_no_student_answer_carries_a_hint(k):
    lead, s1, s2 = k["lead"], k["s1"], k["s2"]
    a = assignment(lead, k["course"], title="Tələbə görmür")
    pdf = b"%PDF-1.4\n" + b"tam eyni " * 50
    w1 = hand_in(s1, a["id"], data=pdf)
    hand_in(s2, a["id"], data=pdf)
    job()
    assert flags(lead, w1["id"]), "there is a hint to hide"
    lead.post(f"/api/submissions/{w1['id']}/grade", {"version_no": 1, "score": 2})
    lead.post(f"/api/submissions/{w1['id']}/return")
    other = s2.user["full_name"]
    for path in (f"/api/assignments/{a['id']}", "/api/me/work", f"/api/courses/{k['course']}/assignments", f"/api/submissions/{w1['id']}",
                 "/api/badges", "/api/notifications", f"/api/assignments/{a['id']}/comments", "/api/me/export"):
        r = s1.get(path)
        assert r.status in (200, 404), (path, r.status)
        assert "flag" not in r.text and other not in r.text, path


def test_a_large_queue_is_worked_through_in_runs(k, monkeypatch):
    a = assignment(k["lead"], k["course"], title="Üç yüz iş")
    t = store.iso(store.now())
    c = store.connect()
    try:
        for i in range(300):
            sid = c.execute("INSERT INTO submissions(assignment_id, student_id, submitted_at, version_no) VALUES(?,?,?,1)",
                            (a["id"], 9_000_000 + i, t)).lastrowid
            vid = c.execute("INSERT INTO submission_versions(submission_id, version_no, text, submitted_at) VALUES(?,1,?,?)",
                            (sid, f"{OTHER} Variant {i % 150}.", t)).lastrowid
            repo.queue_text(c, vid, sid, a["id"], 9_000_000 + i, t)
        c.commit()
    finally:
        c.close()
    assert job().startswith("compared 200"), "a run takes at most SIM_ROWS works"
    assert len(q("SELECT 1 FROM submission_texts WHERE assignment_id=? AND state='queued'", (a["id"],))) == 100
    assert job().startswith("compared 100")
    assert not q("SELECT 1 FROM submission_texts WHERE state='queued'")
    pairs = q("SELECT COUNT(*) AS n FROM submission_flags WHERE assignment_id=?", (a["id"],))[0]["n"]
    assert pairs == 300 * 299 // 2, "every pair of near-identical texts once"
    monkeypatch.setattr(service, "SIM_BUDGET_S", 0.0)
    b = assignment(k["lead"], k["course"], title="Büdcə")
    hand_in(k["s1"], b["id"], text=OTHER)
    assert job().startswith("compared 0"), "out of time: the work waits for the next run"
    monkeypatch.undo()
    assert job().startswith("compared 1")


def test_hostile_files_cost_the_job_nothing(k):
    """SA-18: an Office file that unpacks to 300 MB, a notebook nested 10 000 levels deep and a broken PDF give no text."""
    a = assignment(k["lead"], k["course"], title="Zərərli fayllar")
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        with z.open("word/document.xml", "w", force_zip64=True) as f:
            for _ in range(300):
                f.write(b" " * (1 << 20))
    files = {"bomba.docx": bomb.getvalue(), "derin.ipynb": b"[" * 10_000 + b"]" * 10_000,
             "pozuq.pdf": b"%PDF-1.7\n1 0 obj << /Type /Page /Contents 2 0 R >> endobj\n2 0 obj << /Length 99999999 /Filter /FlateDecode >> stream\nxx"}
    t = store.iso(store.now())
    c = store.connect()
    try:
        sid = c.execute("INSERT INTO submissions(assignment_id, student_id, submitted_at, version_no) VALUES(?,?,?,1)",
                        (a["id"], uid("aysel"), t)).lastrowid
        vid = c.execute("INSERT INTO submission_versions(submission_id, version_no, text, submitted_at) VALUES(?,1,NULL,?)", (sid, t)).lastrowid
        for n, (name, data) in enumerate(files.items()):
            path = _blob(data)
            fid = c.execute("INSERT INTO files(owner_id, filename, size, sha256, path, created_at, purpose) VALUES(?,?,?,?,?,?, 'submission')",
                            (uid("aysel"), name, len(data), path.split(".")[0], path, t)).lastrowid
            c.execute("INSERT INTO submission_files(version_id, file_id, position) VALUES(?,?,?)", (vid, fid, n))
        repo.queue_text(c, vid, sid, a["id"], uid("aysel"), t)
        c.commit()
    finally:
        c.close()
    try:
        import resource
    except ImportError:                       # Windows: no rusage; the parent's timeout still bounds the child
        resource = None                       # type: ignore[assignment]
    kb = 1024 * 1024 if sys.platform == "darwin" else 1024
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else 0
    assert job().startswith("compared 1")
    if resource:
        grown_mb = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / kb
        assert grown_mb < 64, f"the job process grew {grown_mb:.0f} MB"
    got = q("SELECT state, chars FROM submission_texts WHERE version_id=?", (vid,))[0]
    assert got == {"state": "done", "chars": 0}
    if resource:                              # the extractor's own peak
        # Measured by a small process between the two: Linux counts the memory of the process that starts a child in the
        # child's peak, and this one holds hundreds of MB by now.
        measure = ("import resource, subprocess, sys; p = subprocess.run(sys.argv[1:], stdout=-3, stderr=-3); "
                   "print(p.returncode, resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)")
        out = subprocess.run([sys.executable, "-I", "-c", measure, sys.executable, "-I", str(service.TEXTX), "docx"],  # nosec B603
                             input=files["bomba.docx"], stdout=subprocess.PIPE, check=True).stdout
        code, peak = map(int, out.split())
        assert code != 0 and peak / kb < 400, (code, peak / kb)


def _blob(data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    store.UPLOADS.mkdir(parents=True, exist_ok=True)
    (store.UPLOADS / f"{digest}.bin").write_bytes(data)
    return f"{digest}.bin"


def test_the_queue_follows_each_version(k):
    a = assignment(k["lead"], k["course"], title="Növbə")
    w = hand_in(k["s3"], a["id"], text="birinci")
    first = q("SELECT version_id FROM submission_texts WHERE submission_id=?", (w["id"],))
    hand_in(k["s3"], a["id"], text="ikinci")
    second = q("SELECT version_id, state FROM submission_texts WHERE submission_id=?", (w["id"],))
    assert len(second) == 1 and second[0]["version_id"] != first[0]["version_id"] and second[0]["state"] == "queued"
