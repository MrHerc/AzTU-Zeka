"""AzTU's bell and walking times (the owner's decision of 2026-12-04): a lesson is 80 minutes and a break 10; the first
shift is pairs 1-4 (09:00-14:50), the second continues with 5-7 (15:00-19:20); a walk between buildings takes at most
6 minutes. The builder's defaults, the demo tenant and the late-pair rule agree."""
import json
from pathlib import Path

from zeka.core import tenant
from zeka.modules.timetable import domain

ROOT = Path(__file__).resolve().parents[2]


def _min(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def test_the_bell_is_80_minute_lessons_with_10_minute_breaks():
    times = domain.DEFAULT_TIMES
    assert times[0] == ["09:00", "10:20"] and times[3] == ["13:30", "14:50"] and times[4] == ["15:00", "16:20"] and times[-1] == ["18:00", "19:20"]
    assert len(times) == 7
    assert all(_min(b) - _min(a) == 80 for a, b in times)
    assert all(_min(nxt[0]) - _min(cur[1]) == 10 for cur, nxt in zip(times, times[1:], strict=False))


def test_two_shifts_four_morning_pairs_and_a_six_minute_walk():
    st = tenant.DEFAULTS["timetable"]
    assert st["shifts"] == {"morning": [1, 2, 3, 4], "afternoon": [5, 6, 7]}
    assert st["travel_default_min"] == 6
    assert domain.LATE_AFTER == len(st["shifts"]["morning"])          # a pair after the first shift's four is late (S7)
    assert max(p for ps in st["shifts"].values() for p in ps) == len(domain.DEFAULT_TIMES)


def test_the_demo_tenant_rings_the_same_bell():
    seed = json.loads((ROOT / "content" / "seed.json").read_text(encoding="utf-8"))
    assert seed["tenant"]["calendar"]["lesson_times"] == domain.DEFAULT_TIMES
