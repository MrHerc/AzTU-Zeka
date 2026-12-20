"""Task 50 (SA-42): every classwork write answers malformed input with a translated 4xx, never a 500: each field of
each POST and PUT route, on objects that exist, with every wrong JSON type and with values far over their limits."""
import json

import pytest

from tests.integration.classfix import assignment, q, uid

WEIRD = ["abc", "", 1.5, -1, 0, 10 ** 30, True, False, None, [], ["x"], [1, "a", None], {}, {"a": 1}, "x" * 100_000,
         list(range(600)), [[1]], "1e309", -0.0]
# every field alone, the rest missing: a valid value may pass (a comment "abc", a score of 0); none may crash
FIELDS = {"create": ("title", "body", "due_at", "max_score", "component", "late_rule", "targets", "file_ids", "rubric", "week", "draft",
                     "publish_at"),
          "submit": ("text", "file_ids"), "grade": ("score", "feedback", "version_no", "rubric_marks", "score_reason"), "comment": ("body",),
          "edit": ("title", "body", "due_at", "max_score", "component", "late_rule", "targets", "rubric", "week", "draft", "publish_at"),
          "files": ("file_ids",), "copy": ("source_id", "due_at", "title", "max_score", "component"),
          "extend": ("due_at", "student_id", "group_id"), "grade_student": ("score", "feedback", "version_no", "rubric_marks", "score_reason"),
          "grades": ("grades",),
          "return": ("student_ids",), "remind": ("student_ids",), "revision": ("note", "due_at", "version_no"), "post": ("body", "targets", "file_ids"),
          "post_edit": ("body", "targets", "file_ids")}
LIMITED = ("title", "body", "text", "due_at", "component", "late_rule", "note", "feedback")


@pytest.fixture(scope="module")
def k(app_db):
    teacher, student = app_db.client("teacher"), app_db.client("student")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    a = assignment(teacher, course, title="Qarışıq giriş")["id"]
    sub = student.post(f"/api/assignments/{a}/submit", {"text": "cavab"}).json["id"]
    post = teacher.post(f"/api/courses/{course}/posts", {"body": "Elan"}).json["id"]
    return {"teacher": teacher, "student": student, "course": course, "a": a, "sub": sub, "post": post}


@pytest.mark.parametrize("route", sorted(FIELDS))
def test_wrong_types_and_oversized_values_are_400_never_500(app_db, k, route):
    t, a, sub = k["teacher"], k["a"], k["sub"]
    who, method, path = {"create": (t, "POST", f"/api/courses/{k['course']}/assignments"),
                         "submit": (k["student"], "POST", f"/api/assignments/{a}/submit"),
                         "grade": (t, "POST", f"/api/submissions/{sub}/grade"),
                         "comment": (t, "POST", f"/api/assignments/{a}/comments?student={uid('aysel')}"),
                         "edit": (t, "PUT", f"/api/assignments/{a}"), "files": (t, "POST", f"/api/assignments/{a}/files"),
                         "copy": (t, "POST", f"/api/courses/{k['course']}/assignments/copy"),
                         "extend": (t, "POST", f"/api/assignments/{a}/extend"),
                         "grade_student": (t, "POST", f"/api/assignments/{a}/students/{uid('aysel')}/grade"),
                         "grades": (t, "POST", f"/api/assignments/{a}/grades"), "return": (t, "POST", f"/api/assignments/{a}/return"),
                         "remind": (t, "POST", f"/api/assignments/{a}/remind"),
                         "revision": (t, "POST", f"/api/submissions/{sub}/revision"), "post": (t, "POST", f"/api/courses/{k['course']}/posts"),
                         "post_edit": (t, "PUT", f"/api/posts/{k['post']}")}[route]
    crashes = []
    for field in FIELDS[route]:
        for value in WEIRD:
            r = who.request(method, path, {**({"source_id": a} if route == "copy" else {}), field: value})   # a copy names its source
            if r.status >= 500:
                crashes.append(f"{field}={json.dumps(value)[:40]} -> {r.status}")
            elif r.status != 200:
                assert r.json["error"], (field, value)
            if value == "x" * 100_000 and field in LIMITED:
                assert r.status == 400, (field, "far over its limit")
    assert not crashes, crashes
    for raw in (b"[]", b"null", b'"x"', b"{", b'{"text": NaN}'):
        r = who.request(method, path, raw=raw, headers={"Content-Type": "application/json"})
        assert r.status == 400, (raw, r.status)
