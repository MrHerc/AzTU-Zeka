"""Task 53, SA-C22: what the teaching documents' screens draw, run in Node with hostile texts in every field a teacher, a
reviewer or a material fills: nothing but the page's own markup comes out (blocks as read, the marks, the comparison, the
checklist, the review notes)."""
import json
import re
import shutil

import pytest

from tests.unit.test_frontend_math import JS, MD_STUBS, node

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

X = "<img src=x onerror=alert(1)>\"'><script>alert(2)</script>[a](javascript:alert(3))"
BLOCKS = [
    {"id": "a", "type": "text", "text": X}, {"id": "b", "type": "gap", "text": X}, {"id": "c", "type": "formula", "tex": X, "caption": X},
    {"id": "c2", "type": "formula", "tex": "\\text{" + X + "}"}, {"id": "c3", "type": "formula", "tex": "\\href{javascript:alert(1)}{x}"},
    {"id": "d", "type": "outcomes", "items": [{"id": X, "text": X}]},
    {"id": "e", "type": "figure", "file_id": X, "alt": X, "caption": X, "rights": "third", "credit": X, "source": X, "licence": X},
    {"id": "f", "type": "questions", "items": [{"text": X, "answer": X}]},
    {"id": "g", "type": "table", "caption": X, "header": True, "rows": [[X, X], [X, X]]},
    {"id": "h", "type": "rubric", "max_score": 5, "criteria": [{"title": X, "text": X, "levels": [{"title": X, "points": 5, "text": X}]}]}]
BLOCKS = [b | {"origin": "material", "cite": {"material": X, "section": X, "page": 3}} for b in BLOCKS]
SECTION = {"id": "s1", "title": X, "level": 1, "blocks": BLOCKS}
TAGS = {"div", "span", "b", "i", "strong", "em", "p", "br", "ul", "ol", "li", "h2", "h3", "h4", "section", "header", "article", "figure", "figcaption",
        "img", "svg", "path", "table", "thead", "tbody", "tr", "th", "td", "button", "code", "del", "ins", "math", "mrow", "mi", "mo", "mn",
        "mtext", "mfrac", "msub", "msup", "semantics", "annotation", "mstyle", "mspace", "a", "small", "time", "details", "summary"}


def drawn(expr: str) -> str:
    return node(MD_STUBS + f"""
const v = await import({json.dumps((JS / "teaching-doc-view.js").as_uri())});
const X = {json.dumps(X)}, BLOCKS = {json.dumps(BLOCKS)}, S = {json.dumps(SECTION)};
const out = {expr};
console.log(JSON.stringify([].concat(out).flat(Infinity).map((x) => (x && x.__html !== undefined ? x.__html : "")).join("")));
""")


def clean(out: str):
    assert out
    assert set(re.findall(r"<\s*([a-zA-Z][\w-]*)", out)) <= TAGS, set(re.findall(r"<\s*([a-zA-Z][\w-]*)", out)) - TAGS
    inside = re.findall(r"<[a-zA-Z][^>]*>", out)
    assert not [t for t in inside if re.search(r"""\son\w+\s*=|=\s*["']?\s*javascript:""", re.sub(r'"[^"]*"', '""', t))], inside
    assert "javascript:" not in "".join(re.findall(r'href="([^"]*)"', out))
    assert all(re.fullmatch(r"/api/teaching-docs/files/(NaN|\d+)", s) for s in re.findall(r'<img[^>]*\ssrc="([^"]*)"', out))


def test_every_block_type_and_the_whole_document_are_escaped():
    out = drawn("[BLOCKS.map(v.readBlock), BLOCKS.map(v.marks), v.readDoc([S], () => \"\")]")
    clean(out)
    assert "&lt;script&gt;" in out


def test_the_comparison_the_checklist_and_the_notes_are_escaped():
    diff = {"sections": [{"id": "s1", "title": X, "before": X, "status": "changed", "blocks": [
        {"id": "a", "type": "text", "status": "changed", "parts": [{"op": "del", "text": X}, {"op": "add", "text": X}, {"op": "same", "text": X}]},
        {"id": "g", "type": X, "status": "added"}]}]}
    note = {"id": 1, "section": X, "section_title": X, "version": 2, "text": X, "author": X, "resolver": X, "created_at": "2026-12-22T10:00:00"}
    check = {"id": X, "level": "block", "where": "sections." + X, "text": X}
    notes = {"items": [note, note | {"resolved_at": "2026-12-22T11:00:00"}], "can_resolve": True}
    out = drawn(f"[v.compareView({json.dumps(diff)}), v.checkList({json.dumps([check])}, true), v.notesList({json.dumps(notes)}, true), v.formula(X), v.citeLine(BLOCKS[0].cite)]")
    clean(out)
    assert out.count("<del>") == out.count("<ins>") == 1 and out.count("data-resolve") == 1
    assert "data-jump" in out
