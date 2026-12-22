"""The AI tutor's screens in a browser (Task 51, batch D: T-31, T-32, T-33; SA-T11, SA-T31), run by tests/e2e/tutor.js.

The student: a stored answer's code block (its language label, «Kopyala» copies the code) and formulas as MathML; an
explanation with its check question; a cited slide named in the source panel with its section path, «Materialda aç»
scrolled and focused on the section, Escape giving the focus back; rate, copy, forward, «Yeni söhbət» (the day's limit
stays); a question about an open assignment answered with hints only, the assignment named; a teacher's lock with its
reason; a section titled with markup opened by its anchor, the title as text. The teacher: the insights tab names no
student and shows «5-dən az»; a course with too few askers says only that; the term lines are saved. The administrator:
no key field, the budget's percent after a save, the change in the audit log. At 390 px, light and dark: no horizontal
scroll, the source as a sheet. The static rules of the new code are checked without a browser.
"""
import base64
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.integration.classfix import q, run
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "tutor.js"
JS = ROOT / "frontend" / "js"
HINT = "Ulduz və üçbucaq birləşmələrində xətt və faza gərginlikləri arasındakı əlaqəni necə çıxarım?"
SLIDES = """# Tranzistorlar

## Slayd 1: Tranzistor nədir

Tranzistor elektrik siqnalını gücləndirən və ya açıb-bağlayan yarımkeçirici cihazdır. Onun üç çıxışı var: emitter, baza və kollektor.

## Slayd 2: Tranzistorun iş rejimləri

Tranzistor aktiv, doyma və kəsilmə rejimlərində işləyir. Gücləndirici aktiv rejimdə işləyir.
"""
HOSTILE = """# Təhlükəsiz başlıq

## "]<img src=x onerror=window.__pwned=1>

Bu bölmənin başlığı işarələmə kimi yazılıb, amma ekranda yalnız mətn kimi görünməlidir və heç nə icra olunmamalıdır.
"""


def test_the_new_frontend_code_builds_no_selector_and_no_markup_from_data():
    """SA-T11, SA-T31: the material dialog finds a section by data-* equality; math.js writes no attribute of its input;
    a code block's language label passes a fixed pattern; nothing of a stored answer reaches innerHTML unescaped."""
    chat = (JS / "chat.js").read_text(encoding="utf-8")
    assert "n.dataset.anchor === String(focus.anchor)" in chat and "querySelector(`[data-anchor" not in chat
    assert "getElementById(" not in chat.split("export async function openMaterial")[1].split("export async function chatView")[0]
    core = (JS / "core.js").read_text(encoding="utf-8")
    assert "const CODE_LANG = /^[a-z0-9+#.-]{1,20}$/;" in core and "CODE_LANG.test(lang) ? lang" in core
    assert "code.textContent" in core, "«Kopyala» copies the code's own text"
    math = (JS / "math.js").read_text(encoding="utf-8")
    assert "import " not in math and "document" not in math and "innerHTML" not in math, "math.js is pure"
    assert re.findall(r"<math\$\{block \? ' display=\"block\"' : \"\"\}>", math), "the one attribute is the renderer's own"


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


browser = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


def _upload(teacher, course: int, name: str, text: str) -> int:
    r = teacher.post(f"/api/courses/{course}/materials", {"filename": name, "content_b64": base64.b64encode(text.encode()).decode()})
    assert r.status == 200, r.text
    return r.json["id"]


@pytest.fixture(scope="module")
def seen(app_db):
    teacher = app_db.client("teacher")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    few = q("SELECT id FROM courses WHERE code='ELM-2206'")[0]["id"]
    _upload(teacher, course, "tranzistorlar.md", SLIDES)
    hostile = _upload(teacher, course, "basliq.md", HOSTILE)
    anchor = next(ch["anchor"] for ch in teacher.get(f"/api/materials/{hostile}").json["chunks"] if "img" in ch["heading"])
    aysel = q("SELECT id FROM users WHERE username='aysel'")[0]["id"]
    t = store.iso(store.now())
    run("INSERT INTO messages(user_id,course_id,channel,role,content,cites,meta,created_at) VALUES(?,?,'tutor','user','Kod və düstur',"
        "'[]','{\"mode\": \"explain\"}',?)", (aysel, course, t))
    run("INSERT INTO messages(user_id,course_id,channel,role,content,cites,meta,created_at) VALUES(?,?,'tutor','assistant',?,'[]',"
        "'{\"mode\": \"explain\"}',?)", (aysel, course, "Kod:\n\n```python\nprint(\"Om\")\n```\n\nDüstur: $I = \\frac{U}{R}$ və\n\n$$P = I^2 R$$", t))
    names = [r["full_name"] for r in q("SELECT u.full_name FROM users u JOIN enrollments e ON e.user_id=u.id WHERE e.course_id=? "
                                       "AND u.role='student' ORDER BY u.id LIMIT 40", (course,))]
    forwarded = q("SELECT COUNT(*) n FROM teacher_questions WHERE course_id=?", (course,))[0]["n"]
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps({
        "course": course, "few": few, "slides": "Tranzistorun emitter, baza və kollektor çıxışları nədir?", "hint": HINT, "hostile": {"id": hostile, "anchor": anchor}, "names": names})],
        capture_output=True, text=True, timeout=900)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, res["fatal"]
    res["forwarded_rows"] = q("SELECT COUNT(*) n FROM teacher_questions WHERE course_id=?", (course,))[0]["n"] - forwarded
    res["audit"] = q("SELECT detail FROM audit WHERE action='ai_settings' ORDER BY id DESC LIMIT 1")
    return res


def got(seen, key):
    assert "error" not in seen[key], seen[key]["error"]
    return seen[key]


@browser
def test_the_student_s_chat(seen):
    s = got(seen, "student")
    assert s["codeLabel"] == "python" and s["codeRegion"] == ["0", "region", True] and s["codeCopied"] == 'print("Om")'
    assert s["math"] >= 2 and s["mfrac"], "SA-T31: formulas are MathML"
    assert s["check"], "T-21: the explanation's check question offers «Keç»"
    assert s["place"] == "Slayd 1" and "Tranzistorlar" in s["path"], (s["place"], s["path"])
    assert s["opened"] == {"focused": True, "heading": "Slayd 1: Tranzistor nədir"} and s["backTo"], "«Materialda aç» and Escape"
    assert s["chip"] == {"dialogs": [], "fetches": 1, "byNumber": 0, "shown": True}, ("ACC-T1: the chip shows its section in the panel only", s["chip"])
    assert s["rated"] == "true" and s["copied"] and s["forwarded"] is True
    assert seen["forwarded_rows"] == 1
    assert s["hint"] == {"note": True, "task": "Tapşırıq: Ev tapşırığı: Üçfazalı dövrələr", "badge": True}, s["hint"]
    assert "Gündəlik limit sıfırlanmır" in s["clearText"] and s["cleared"]
    assert s["locked"] == {"reason": "locked", "disabled": True}
    assert s["hostile"] == {"pwned": False, "imgs": 0, "heading": '"]<img src=x onerror=window.__pwned=1>'}, s["hostile"]
    assert not seen["errors"], seen["errors"]


@browser
def test_the_teacher_s_insights_and_terms(seen):
    t = got(seen, "teacher")
    assert t["fewBadge"] and t["notProof"] and t["names"] == [], t
    assert {"Materialda cavabı olmayan mövzular", "Yanlış təsəvvürlər", "Yalnız ipucu verilən tapşırıqlar", "Bloklanan cəhdlər"} <= set(t["sections"]), t["sections"]
    assert t["fewPage"], "a course with fewer than five askers says only that"
    assert t["terms"] == "tutum = kondensatorun tutumu, C"


@browser
def test_the_administrator_s_ai_page(seen):
    a = got(seen, "admin")
    assert a["keyField"] == 0, "SA-T06: no key field"
    assert a["pctBefore"] == "Büdcə təyin edilməyib" and a["pctAfter"] == "0% istifadə olunub" and a["bar"]
    assert a["audited"] and seen["audit"] and '"course_daily": [30, 40]' in seen["audit"][0]["detail"]


@browser
@pytest.mark.parametrize("view", ("390/light", "390/dark"))
def test_the_screens_fit_a_phone(seen, view):
    v = got(seen, view)
    assert v["sheet"] and v["sheetOpen"] and not v["wideSheet"], "the source opens as a sheet with «Materialda aç»"
    assert v["chip"] == {"dialogs": ["modal lg src-sheet"], "fetches": 1, "byNumber": 0, "shown": True}, ("ACC-T1: one sheet, the cited section", v["chip"])
    assert v["answerSeen"], "WALK-T1: the new answer is scrolled into view above the composer"
    for role in ("student", "teacher", "admin"):
        assert not v[role]["wide"], (role, "a horizontal scroll")
