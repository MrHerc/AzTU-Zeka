"""Every action code the server writes to the audit log has words in the page (STAFF-8): about 200 of 230 were shown as raw
codes and the filter did not offer them. A code built from a value is listed here with the values it takes."""
import ast
import re
from pathlib import Path

from zeka.modules.directory.domain import STATUS_KINDS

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
