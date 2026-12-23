"""Every action code the server writes to the audit log has words in the page (STAFF-8): about 200 of 230 were shown as raw
codes and the filter did not offer them. A code built from a value is listed here with the values it takes."""
import ast
import json
import re
from pathlib import Path

import pytest

from tests.unit.test_frontend_math import MD_STUBS, node
from zeka.legacy.common import TRACED_WRITES
from zeka.modules.directory.domain import ENTITIES, STATUS_KINDS
from zeka.modules.integration.domain import COLUMNS
from zeka.modules.integration.export import KINDS as EXPORTS
from zeka.modules.integration.importer import TARGETS

ROOT = Path(__file__).resolve().parents[2]
BUILT = {                                       # what the call writes, as it stands in the source: the codes it makes
    "f'read_{req.audit_kind}'": [],             # the literal audit_read= of each route, collected below
    "'radar_plan_' + st": ["radar_plan_completed", "radar_plan_cancelled"],
    "f'admin_request_{status}'": [f"admin_request_{x}" for x in ("approved", "cancelled", "rejected", "expired")],
    "f'exam_{action}'": [f"exam_{x}" for x in ("extend", "pause", "resume", "end", "reopen", "unlock")],
    "f'club_{action}'": [f"club_{x}" for x in ("approve", "remove", "mute")],
    "f'club_message_{outcome}'": ["club_message_hide", "club_message_keep"],
    "f'syllabus_{action}'": [f"syllabus_{x}" for x in ("submit", "approve", "publish", "return")],
    "'status_' + values['kind']": [f"status_{x}" for x in STATUS_KINDS],
}


def written() -> set[str]:
    codes: set[str] = set()
    for p in (ROOT / "backend" / "zeka").rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            codes |= {"read_" + k.value.value for k in n.keywords if k.arg == "audit_read"}
            name = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
            if name != "audit" or len(n.args) < 3:
                continue
            for x in [n.args[2].body, n.args[2].orelse] if isinstance(n.args[2], ast.IfExp) else [n.args[2]]:
                if isinstance(x, ast.Constant):
                    codes.add(x.value)
                else:
                    assert ast.unparse(x) in BUILT, f"{p}:{n.lineno}: list the codes of {ast.unparse(x)} in BUILT"
                    codes |= set(BUILT[ast.unparse(x)])
    return codes


def test_every_audit_code_has_a_label():
    labelled = set(re.findall(r"\b([a-z0-9_]+): \[t\(", (ROOT / "frontend" / "js" / "audit-actions.js").read_text(encoding="utf-8")))
    codes = written()
    assert len(codes) > 230 and sorted(codes - labelled) == []


# ---------------------------------------------------------------- what the act was done to, and its detail
ENTITY_BUILT = {                                # an entity that is not a literal: the values it takes
    "req.path.split('/')[2]": {p.split("/")[2] for p in TRACED_WRITES}, "req.audit_kind": set(), "entity": set(ENTITIES),
    "kind": set(COLUMNS) | set(EXPORTS), "it.link": set(TARGETS)}


def js(expr: str):
    return json.loads(json.dumps(node(MD_STUBS + f"const a = await import({json.dumps((ROOT / 'frontend' / 'js' / 'audit-actions.js').as_uri())});"
                                      f"console.log(JSON.stringify({expr}));")))


def test_every_audited_object_has_a_name():
    found: set[str] = set()
    for p in (ROOT / "backend" / "zeka").rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            found |= {k.value.value for k in n.keywords if k.arg == "audit_read"}
            if (n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")) == "audit" and len(n.args) > 3:
                x = n.args[3]
                found |= {x.value} if isinstance(x, ast.Constant) else ENTITY_BUILT[ast.unparse(x)]
    assert len(found) > 70 and sorted(found - set(js("Object.keys(a.ENTITIES)"))) == []


def test_every_directory_field_is_read_in_words():
    fields = sorted({f for e in ENTITIES.values() for f in e["fields"]})
    said = js(f"{json.dumps(fields)}.map((f) => a.detailWords(`7 · ${{f}}: 1 → 2`))")
    assert [f for f, x in zip(fields, said, strict=True) if f in x] == []


@pytest.mark.parametrize(("stored", "read"), (
    ("12 · faculty_id: 3 → 4, study_form: None → extramural", "12 · Fakültə: 3 → 4, Təhsil forması: — → Qiyabi"),
    ("aysel · №7 · 2026-12-01 → 2026-12-05", "aysel · №7 · 01.12.2026 → 05.12.2026"),
    ("#4 · due_at: 2026-12-01T10:00 → 2026-12-02T23:59 · rubric", "№ 4 · Son tarix: 01.12.2026 10:00 → 02.12.2026 23:59 · Rubrika"),
    ('{"llm_enabled": [false, true]}', "Model yandırılıb: xeyr → bəli"),
    ('syllabus · {"min_outcomes": 1} → {"min_outcomes": 3}', "Sillabus · Ən az təlim nəticəsi: 1 → Ən az təlim nəticəsi: 3"),
    ("demo rol: admin", "demo rol: Administrator"), ("#9 v2 published: Final exam 2026", "№ 9 versiya 2 dərc olunub: Final exam 2026"),
    ("#3 · v2 · sha256 " + "ab" * 32, "№ 3 · versiya 2 · sha256 abababababab…"),
    ("Final exam · draft of #3", "Final exam · draft of #3"), ("", "—"), (None, "—")))
def test_a_detail_is_read_in_words_and_a_typed_text_stays_as_it_was_written(stored, read):
    assert js(f"a.detailWords({json.dumps(stored)})") == read


@pytest.mark.parametrize(("action", "stored", "read"), (
    ("role_granted", "office · teacher · faculty:1", "office · Müəllim · faculty:1"),          # a user name is never read as a role
    ("admin_request", "#3 · temp_password · admin", "№ 3 · Parolun bərpası · admin"), ("enrollment_create", "12 · office", "12 · office"),
    ("quiz_publish", "lab 1", "lab 1"), ("news_publish", "exam · late", "exam · late"), ("assignment_archive", "#4 · lab 1", "№ 4 · lab 1"),
    ("exam_end", "#5 · #7 · late", "№ 5 · № 7 · late"), ("exam_end", "#5 · #7 · 2026-02-31", "№ 5 · № 7 · 2026-02-31"),
    ("lesson_cancel", "8 · ELM-2190 · 2026-12-19 10:00 · excused", "8 · ELM-2190 · 19.12.2026 10:00 · excused"),
    ("attendance_corrected", "#8 · #30: absent → present · late", "№ 8 · № 30: qayıb → iştirak edib · late"),
    ("assignment_graded", "#9 · 3.0 → 4.0 · reason: late", "№ 9 · 3.0 → 4.0 · səbəb: late"), ("material_delete", "[1]", "[1]")))
def test_a_typed_title_or_reason_is_never_reworded(action, stored, read):
    assert js(f"a.detailWords({json.dumps(stored)}, {json.dumps(action)})") == read


def test_every_act_with_a_typed_text_is_listed():
    typed: set[str] = set()
    for p in (ROOT / "backend" / "zeka").rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and (n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")) == "audit" and len(n.args) > 4 \
                    and any(isinstance(x, (ast.Name, ast.Constant)) and getattr(x, "id", getattr(x, "value", "")) in ("reason", "note", "title", "filename")
                            for x in ast.walk(n.args[4])):
                for x in [n.args[2].body, n.args[2].orelse] if isinstance(n.args[2], ast.IfExp) else [n.args[2]]:
                    typed |= {x.value} if isinstance(x, ast.Constant) else set(BUILT[ast.unparse(x)])
    assert len(typed) > 30 and sorted(a for a, ok in js(f"{json.dumps(sorted(typed))}.map((x) => [x, a.TYPED.test(x)])") if not ok) == []
