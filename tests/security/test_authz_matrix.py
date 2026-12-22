"""Role x route matrix (tasks/todo.md, Task 13).

tests/security/matrix.json holds, for every route, who may call it (``public``, ``any`` signed-in user, or the roles),
whether it exists only in demo mode, runs in the slow slots, the permission it needs, the kind of personal data whose
reading is audited and whether prod asks the second factor again for it (Task 49, ``stepup``) and, for a raw upload (Task 50) or a route with its own limit (Task 53), its largest body. A route that is new, gone or changed fails this test until matrix.json is updated on purpose:

    python tests/security/test_authz_matrix.py        # rewrite matrix.json from the route table, then review the diff
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from zeka.core import perms  # noqa: E402
from zeka.legacy import api  # noqa: E402

MATRIX = Path(__file__).with_name("matrix.json")


def current() -> dict:
    out = {}
    for method, rx, fn, roles, auth in api.R.routes:
        path = re.sub(r"\(\?P<(\w+)>\[0-9\]\+\)", r"{\1:int}", rx.pattern[1:-1])
        path = re.sub(r"\(\?P<(\w+)>\[\^/\]\+\)", r"{\1}", path)
        path = re.sub(r"\\(.)", r"\1", path)              # the literal parts are escaped in the route's regex
        out[f"{method} {path}"] = {"access": sorted(roles) if roles else "any" if auth else "public",
                                   "demo": bool(getattr(fn, "demo_only", False)), "slow": bool(getattr(fn, "slow", False)),
                                   "perm": getattr(fn, "perm", None), "audit_read": getattr(fn, "audit_read", None),
                                   **({"scope": fn.scope} if getattr(fn, "scope", None) else {}),
                                   **({"stepup": True} if getattr(fn, "stepup", False) else {}),     # Task 49: asks the code again
                                   **({"upload": fn.upload.limit} if getattr(fn, "upload", None) else {}),
                                   **({"body": fn.body_max} if getattr(fn, "body_max", None) else {})}    # Task 53 (SA-C34)
    return out


def test_every_route_is_in_the_matrix_with_the_access_it_declares():
    expected, now = json.loads(MATRIX.read_text(encoding="utf-8")), current()
    new, gone = sorted(set(now) - set(expected)), sorted(set(expected) - set(now))
    changed = {k: {"matrix": expected[k], "code": now[k]} for k in sorted(set(now) & set(expected)) if expected[k] != now[k]}
    assert not (new or gone or changed), json.dumps({"new": new, "gone": gone, "changed": changed}, ensure_ascii=False, indent=1)


def test_the_matrix_names_only_known_roles_and_permissions():
    for key, entry in current().items():
        if isinstance(entry["access"], list):
            assert set(entry["access"]) <= set(perms.ROLES), key
        assert entry["perm"] is None or entry["perm"] in perms.PERMS, key


# Task 49 (I-19, SA-23): a route that writes the academic record or the platform's rules asks the second factor again in
# prod. A write route whose path looks like one and does not is listed here with the reason; a new one fails until it is
# marked stepup=True or listed on purpose.
SENSITIVE = re.compile(r"^(POST|PUT|DELETE) /api/(journal|academic|integrity)/|^(POST|PUT|DELETE) /api/admin/(settings|users/\{id:int\}/roles)\b"
                       r"|^POST /api/admin/requests/\{id:int\}/approve|^(POST|PUT|DELETE) \S*/(statements|scores)/|^POST /api/exams/\{id:int\}/release"
                       r"|^POST /api/syllabi/\{id:int\}/versions/\{vid:int\}/publish")
NO_STEPUP = {
    "PUT /api/journal/courses/{id:int}/grades": "a draft asks none; a published score's change asks it in journal.service (SA-23)",
    "PUT /api/journal/lessons/{id:int}/attendance": "a teacher's marks within the window are limited (I-20); a correction after it "
                                                    "asks it in journal.service (SA-23)",
    "POST /api/journal/lessons/{id:int}/teacher": "who teaches one lesson, not a mark or a score",
    "POST /api/syllabi/{id:int}/versions/{vid:int}/publish": "a publication over no score, or one keeping the frozen scheme, moves no "
                                                             "grade; one with the override over scores asks it in syllabus.service "
                                                             "(MRG-SEC-5, SA-13)",
}


def test_every_academic_write_route_asks_the_second_factor():
    routes = current()
    missing = sorted(k for k, v in routes.items() if SENSITIVE.search(k) and not v.get("stepup") and k not in NO_STEPUP)
    assert not missing, "mark these stepup=True (or list them in NO_STEPUP with the reason): " + ", ".join(missing)
    assert set(NO_STEPUP) <= set(routes), "NO_STEPUP names a route that is gone"
    assert not [k for k in NO_STEPUP if routes[k].get("stepup")], "a listed route asks it now: drop it from NO_STEPUP"


if __name__ == "__main__":
    MATRIX.write_text(json.dumps(current(), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{MATRIX}: {len(current())} routes")
