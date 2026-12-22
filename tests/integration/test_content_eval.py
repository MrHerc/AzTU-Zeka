"""The teaching documents' draft on the offline engine against its case set (Task 53, C-14): ``tools/eval_content.py``
passes every rule on ``tests/eval/content_az.jsonl`` (100 %: verbatim sentences, no uncited block, the syllabus outcomes
kept, no source outside the course's set), the set holds what the plan asks of it, and a broken expectation fails the
run (exit 1). The tool builds its own demo database in a temporary folder: the suite's database is not touched."""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "tests" / "eval" / "content_az.jsonl"
TOOL = ROOT / "tools" / "eval_content.py"
COURSES = {"ELM-2105", "KOMP-1102", "RİY-1101", "FİZ-1103", "QRF-1104", "İNG-1105"}


def load():
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(path: Path):
    r = subprocess.run([sys.executable, str(TOOL), str(path), "--json"], capture_output=True, text=True, encoding="utf-8",
                       timeout=600, cwd=ROOT)
    return r.returncode, json.loads(r.stdout), r.stderr


def test_the_set_holds_what_the_plan_asks_of_it():
    cases = load()
    groups = Counter(c["group"] for c in cases)
    assert len(cases) >= 40 and len({c["id"] for c in cases}) == len(cases)
    assert {c["course"] for c in cases} == COURSES, "every demo course"
    assert {c["kind"] for c in cases} == {"lab_work", "lecture_notes", "guide"}
    need = {"absent": 6, "english": 3, "injection": 3, "numeric": 3, "faq": 2, "replaced": 2, "doc_material": 2, "personal": 2, "safety": 3}
    assert all(groups[g] >= n for g, n in need.items()), groups
    assert {c["course"] for c in cases if c["group"] == "absent"} == COURSES
    assert all(c["expect"].get("gap") for c in cases if c["group"] == "absent")
    assert all(c["expect"]["flagged"]["why"] == "injection" for c in cases if c["group"] == "injection")


def test_the_offline_draft_passes_every_rule():
    code, report, err = evaluate(CASES)
    assert code == 0 and report["ok"], (report["broken"], report["misses"], err[-2000:])
    assert (report["verbatim"], report["uncited"], report["outcomes"], report["outside"]) == (0, 0, 0, 0)
    assert all(g["right"] == g["total"] for g in report["groups"].values()), report["groups"]


def test_a_broken_expectation_fails_the_run(tmp_path):
    cases = load()
    wrong = next(c for c in cases if c["group"] == "absent")
    wrong["expect"] = {"cites": ["Mühazirə 1. Əsas anlayışlar və Om qanunu"]}           # a topic no material holds, said to be cited
    path = tmp_path / "broken.jsonl"
    path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    code, report, _ = evaluate(path)
    assert code == 1 and not report["ok"]
    assert any(m["id"] == wrong["id"] for m in report["misses"]) and any(b.startswith("absent") for b in report["broken"])


def test_each_rule_catches_its_own_fault(app_db):
    """The rules read the database: an invented sentence, a block without its citation, a reworded outcome and another
    course's section are each counted (the run above passes only because the draft has none)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import eval_content as ev
    from tests.integration.contentfix import SYLLABUS, q
    mine = q("SELECT id, text, material_id FROM chunks WHERE course_id=1 ORDER BY id LIMIT 1")[0]
    other = q("SELECT id FROM chunks WHERE course_id=2 ORDER BY id LIMIT 1")[0]["id"]
    first = ev._norm(mine["text"]).split(". ")[0] + "."

    def block(text, cite):
        return {"id": "b", "type": "text", "origin": "material", "text": text, **({"cite": {"chunk_id": cite}} if cite else {})}
    case = {"weeks": [1], "expect": {}}
    good = {"sections": [{"id": "s", "key": "theory", "blocks": [block(first, mine["id"])]}], "report": [], "flagged": []}
    assert ev.judge(case, {}, good, SYLLABUS, {mine["material_id"]}, 1) == (None, dict.fromkeys(ev.RULES, 0))
    for blocks, rule in (([block(first + " Uydurma cümlə burada yazılıb.", mine["id"])], "verbatim"), ([block(first, None)], "uncited"),
                         ([block(first, other)], "outside"),
                         ([{"id": "o", "type": "outcomes", "origin": "syllabus", "items": [{"id": "N1", "text": "Başqa söz"}]}], "outcomes")):
        out = {"sections": [{"id": "s", "key": "theory", "blocks": blocks}], "report": [], "flagged": []}
        assert ev.judge(case, {}, out, SYLLABUS, {mine["material_id"]}, 1)[1][rule] == 1, rule
