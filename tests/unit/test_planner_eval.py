"""Task 54 (B3, A-01): the student assistant's offline rules on the question set ``tests/eval/planner_az.jsonl`` (40
questions in az/en/ru, each with the planning question it asks or none): at least 38 must be read right. A miss fixes
the rule's words in ``planner/domain.py``, never the threshold."""
import json
from pathlib import Path

from zeka.modules.planner import domain

SET = Path(__file__).resolve().parents[1] / "eval" / "planner_az.jsonl"
NEEDED = 38


def test_the_offline_rules_read_at_least_38_of_the_40_questions_right():
    cases = [json.loads(line) for line in SET.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(cases) == 40 and {c["lang"] for c in cases} == {"az", "en", "ru"}
    assert {c["intent"] for c in cases} == {*domain.INTENTS, None}, "every planning question and a question that is none"
    missed = [(c["q"], domain.intent(c["q"]), c["intent"]) for c in cases if domain.intent(c["q"]) != c["intent"]]
    assert len(cases) - len(missed) >= NEEDED, missed
