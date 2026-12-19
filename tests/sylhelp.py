"""Test helper for the syllabus's submission gate (C2): a test that submits a syllabus to reach a later step aligns it
first, so the step under test is what it checks, not the gate (which test_syllabus_workflow.py checks on its own)."""
from __future__ import annotations

from zeka.modules.syllabus.domain import PLACEHOLDERS


def aligned(d: dict) -> dict:
    """``d`` (a syllabus's data) with every outcome taught in a week and assessed by a component, and every week with a
    topic of its own: what the blocks of a submission and a publication ask for. Changes ``d`` and returns it."""
    ids = [o["id"] for o in d.get("outcomes", [])]
    for p in d.get("plan", []):
        if p.get("topic") in PLACEHOLDERS:
            p["topic"] = f"Mövzu {p['week']}"
    taught = {x for p in d.get("plan", []) for x in p.get("outcomes", [])}
    if d.get("plan"):
        first = d["plan"][0]
        first["outcomes"] = list(dict.fromkeys([*first.get("outcomes", []), *(i for i in ids if i not in taught)]))
    assessed = {x for a in d.get("assessment", []) for x in a.get("outcomes", [])}
    exam = next((a for a in d.get("assessment", []) if a.get("kind") == "exam"), None)
    if exam is not None:
        exam["outcomes"] = list(dict.fromkeys([*exam.get("outcomes", []), *(i for i in ids if i not in assessed)]))
    return d
