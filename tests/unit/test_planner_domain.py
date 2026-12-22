"""Task 54 (PL-03, PL-07): the planner's rules without I/O: an item's hours (D8, D9), the suggestion rule (D-5.2, D10,
D11, final-plan §1.8) as properties over random inputs, and the preferences' and a block's input."""
import random
from datetime import date, datetime, timedelta

import pytest

from zeka.modules.planner import domain

NOW = "2026-11-19T10:07"
PREFS = domain.prefs_of(None)


def m(s: str) -> int:
    return domain.mins(s)


# ---------------------------------------------------------------- effort (D8, D9)
@pytest.mark.parametrize("item,hours", [
    ({"kind": "work", "max_score": 10}, 2), ({"kind": "work", "max_score": 11}, 3), ({"kind": "work", "max_score": 1}, 1),
    ({"kind": "work", "max_score": 0}, 1), ({"kind": "work", "max_score": None}, 1), ({"kind": "work", "max_score": 100}, 6),
    ({"kind": "exam", "credits": 5}, 5), ({"kind": "exam", "credits": 1}, 3), ({"kind": "exam", "credits": 12}, 8),
    ({"kind": "exam", "credits": None}, 3), ({"kind": "step"}, 1)])
def test_an_item_s_hours(item, hours):
    assert domain.effort(item) == hours


# ---------------------------------------------------------------- the rule as properties
def random_case(rng: random.Random) -> tuple:
    today = date.fromisoformat(NOW[:10])
    busy = []
    for i in range(15):
        d = (today + timedelta(days=i)).isoformat()
        for _ in range(rng.randint(0, 4)):
            s = rng.randrange(8 * 60, 19 * 60, 10)
            busy.append((d, domain.hhmm(s), domain.hhmm(s + rng.choice((45, 80, 90)))))
    items = []
    for i in range(rng.randint(1, 9)):
        kind = rng.choice(domain.KINDS)
        late = kind == "work" and rng.random() < 0.15
        due = datetime.fromisoformat(NOW) + timedelta(hours=rng.randint(-200, 340))
        items.append({"kind": kind, "ref": str(i + 1) if kind != "step" else f"plan:{i + 1}:0", "hours": rng.randint(1, 8),
                      "due": None if late else due.strftime("%Y-%m-%dT%H:%M"), "late": late, "credits": rng.randint(2, 8)})
    blocks = []
    for it in rng.sample(items, k=min(2, len(items))):
        d = (today + timedelta(days=rng.randint(0, 3))).isoformat()
        s = rng.randrange(9 * 60, 20 * 60, 30)
        if not any(b["day"] == d and abs(m(b["start"]) - s) < 60 for b in blocks):
            blocks.append({"kind": it["kind"], "ref": it["ref"], "day": d, "start": domain.hhmm(s), "end": domain.hhmm(s + 60)})
    lo = rng.choice((8 * 60, 9 * 60, 10 * 60))
    prefs = {**PREFS, "from": domain.hhmm(lo), "to": domain.hhmm(lo + rng.choice((180, 600, 720))),
             "days": sorted(rng.sample(range(1, 8), rng.randint(1, 7))), "daily_max": rng.randint(0, 6)}
    return items, busy, blocks, prefs


@pytest.mark.parametrize("seed", range(100))
def test_the_rule_holds_for_random_weeks(seed):
    items, busy, blocks, prefs = random_case(random.Random(seed))
    sug, unfit = domain.suggest(items, busy, blocks, prefs, NOW)
    again = domain.suggest([dict(x) for x in reversed(items)], list(reversed(busy)), list(reversed(blocks)), dict(prefs), NOW)
    assert (sug, unfit) == again                                    # the same input (in any order) gives the same answer
    by = {(x["kind"], x["ref"]): x for x in items}
    last = (date.fromisoformat(NOW[:10]) + timedelta(days=domain.HORIZON_DAYS)).isoformat()
    first = domain.hhmm(-(-m(NOW[11:]) // 30) * 30)
    per_day: dict = {}
    per_item_day: dict = {}
    for b in blocks:
        per_day[b["day"]] = per_day.get(b["day"], 0) + 1
        per_item_day[(b["kind"], b["ref"], b["day"])] = per_item_day.get((b["kind"], b["ref"], b["day"]), 0) + 1
    for s in sug:
        span = (m(s["start"]), m(s["end"]))
        assert span[1] - span[0] == domain.BLOCK_MIN and m(s["start"]) % 30 == 0
        assert NOW[:10] <= s["day"] <= last and (s["day"] > NOW[:10] or s["start"] >= first)
        assert date.fromisoformat(s["day"]).isoweekday() in prefs["days"]
        assert m(prefs["from"]) <= span[0] and span[1] <= m(prefs["to"])
        assert not [b for b in busy if b[0] == s["day"] and domain.overlaps(span, (m(b[1]) - 15, m(b[2]) + 15))]
        assert not [b for b in blocks if b["day"] == s["day"] and domain.overlaps(span, (m(b["start"]), m(b["end"])))]
        assert not [o for o in sug if o is not s and o["day"] == s["day"] and domain.overlaps(span, (m(o["start"]), m(o["end"])))]
        it = by[(s["kind"], s["ref"])]
        if not it["late"]:
            assert f"{s['day']}T{s['end']}" <= it["due"]
        per_day[s["day"]] = per_day.get(s["day"], 0) + 1
        k = (s["kind"], s["ref"], s["day"])
        per_item_day[k] = per_item_day.get(k, 0) + 1
    for d, n in per_day.items():
        assert n <= max(prefs["daily_max"], sum(1 for b in blocks if b["day"] == d))      # accepted blocks are the student's
    for (kind, ref, d), n in per_item_day.items():
        it = by[(kind, ref)]
        accepted = sum(1 for b in blocks if (b["kind"], b["ref"], b["day"]) == (kind, ref, d))
        two = it["late"] or (date.fromisoformat(it["due"][:10]) - date.fromisoformat(d)).days < 2
        assert n - accepted == 0 or n <= (2 if two else 1), (kind, ref, d, n)
    for it in items:
        key = (it["kind"], it["ref"])
        need = max(0, it["hours"] - sum(1 for b in blocks if (b["kind"], b["ref"]) == key))
        placed = sum(1 for s in sug if (s["kind"], s["ref"]) == key)
        left = sum(u["hours"] for u in unfit if (u["kind"], u["ref"]) == key)
        assert placed <= need and placed + left == need                # «N saat sığmadı» is what is left
        assert [s["n"] for s in sug if (s["kind"], s["ref"]) == key] == list(range(it["hours"] - need + 1, it["hours"] - need + placed + 1))


def test_a_late_work_goes_first_to_the_nearest_free_hour():
    items = [{"kind": "work", "ref": "1", "hours": 2, "due": "2026-11-20T23:59", "late": False, "credits": 8},
             {"kind": "work", "ref": "2", "hours": 1, "due": None, "late": True, "credits": 1}]
    sug, unfit = domain.suggest(items, [("2026-11-19", "10:30", "11:50")], [], PREFS, NOW)
    assert (sug[0]["ref"], sug[0]["day"], sug[0]["start"]) == ("2", "2026-11-19", "12:30")     # 11:50 + 15 minutes, on the half hour
    assert [(s["ref"], s["day"]) for s in sug[1:]] == [("1", "2026-11-19"), ("1", "2026-11-19")] and unfit == []


def test_an_item_gets_one_block_a_day_and_two_on_its_last_two_days():
    items = [{"kind": "exam", "ref": "9", "hours": 6, "due": "2026-11-24T09:00", "late": False, "credits": 6}]
    sug, unfit = domain.suggest(items, [], [], {**PREFS, "days": [1, 2, 3, 4, 5, 6, 7], "daily_max": 6}, NOW)
    days = [s["day"] for s in sug]
    assert days == ["2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23", "2026-11-23"]
    assert unfit == []


def test_what_does_not_fit_is_counted_and_a_day_s_maximum_holds():
    items = [{"kind": "work", "ref": "1", "hours": 6, "due": "2026-11-19T23:59", "late": False, "credits": 5}]
    sug, unfit = domain.suggest(items, [], [], {**PREFS, "daily_max": 1}, NOW)
    assert len(sug) == 1 and unfit == [{"kind": "work", "ref": "1", "hours": 5}]
    assert domain.suggest(items, [], [], {**PREFS, "daily_max": 0}, NOW) == ([], [{"kind": "work", "ref": "1", "hours": 6}])


def test_accepted_blocks_are_taken_off_the_hours_and_the_time():
    items = [{"kind": "work", "ref": "1", "hours": 2, "due": "2026-11-25T23:59", "late": False, "credits": 5}]
    blocks = [{"kind": "work", "ref": "1", "day": "2026-11-19", "start": "10:30", "end": "11:30"}]
    sug, _ = domain.suggest(items, [], blocks, PREFS, NOW)
    assert [(s["day"], s["start"], s["n"], s["of"]) for s in sug] == [("2026-11-20", "09:00", 2, 2)]


# ---------------------------------------------------------------- input (PL-07, PL-05)
@pytest.mark.parametrize("body", [
    {"colour": "red"}, {"student_id": 2}, {"from": "21:00", "to": "09:00"}, {"from": "10:00", "to": "11:30"}, {"days": []},
    {"days": [0]}, {"days": [1, 1]}, {"days": "1"}, {"daily_max": 7}, {"daily_max": -1}, {"daily_max": True}, {"daily_max": "3"},
    {"mute": ["grades"]}, {"mute": "work"}, {"from": "9:00"}, {"from": "09:15"}, {"to": "24:00"}, {"digest": "yes"},
    {"feed_extra": True}])
def test_wrong_preferences_are_refused(body):
    values, problem = domain.prefs_input(body, PREFS)
    assert values is None and problem and set(problem) == {"az", "en", "ru"}


def test_the_defaults_and_a_partial_change():
    assert {k: PREFS[k] for k in ("from", "to", "days", "daily_max", "mute")} == \
        {"from": "09:00", "to": "21:00", "days": [1, 2, 3, 4, 5, 6], "daily_max": 3, "mute": []}
    v, p = domain.prefs_input({"mute": ["score", "attendance"], "days": [7, 1], "daily_max": 0, "digest": True}, PREFS)
    assert p is None and v["mute"] == ["attendance", "score"] and v["days"] == [1, 7] and v["daily_max"] == 0 and v["from"] == "09:00"
    assert domain.prefs_of({"from": 9, "daily_max": 99, "mute": ["x"]})["daily_max"] == 3     # a stored value of the wrong shape


@pytest.mark.parametrize("body", [{"kind": "grade", "ref": "1"}, {"kind": "work", "ref": 1}, {"kind": "work", "ref": "01"},
                                  {"kind": "work", "ref": "1" * 11}, {"kind": "step", "ref": "plan:1"}, {"kind": "exam", "ref": "plan:1:0"},
                                  {"kind": "step", "ref": "plan:1:0:1"}, {"kind": "work", "ref": "1 OR 1=1"}])
def test_an_item_reference_has_its_kind_s_form(body):
    assert domain.item_key(body)[1]


@pytest.mark.parametrize("body", [{"day": "2026-11-31", "start": "10:00"}, {"day": "19.11.2026", "start": "10:00"},
                                  {"day": "2026-11-20", "start": "10:15"}, {"day": "2026-11-20", "start": "10:00", "end": "11:30"},
                                  {"day": "2026-11-20", "start": "23:30"}, {"day": "2026-11-20"}])
def test_a_block_is_an_hour_on_the_half_hour(body):
    assert domain.slot_input(body)[1]


def test_a_block_s_place():
    assert domain.slot_input({"day": "2026-11-20", "start": "23:00"}) == (("2026-11-20", "23:00", "24:00"), None)
    assert domain.place_problem("2026-11-19", "09:30", "10:30", NOW, None, True)            # started before now
    assert domain.place_problem("2026-12-04", "10:00", "11:00", NOW, None, True)            # beyond 14 days
    assert domain.place_problem("2026-12-03", "10:00", "11:00", NOW, None, True) is None
    assert domain.place_problem("2026-11-20", "23:30", "24:00", NOW, "2026-11-20T23:59", False)   # after the due time
    assert domain.place_problem("2026-11-21", "10:00", "11:00", NOW, "2026-11-20T23:59", True) is None  # a late work: any time


def test_the_urgency_tiers():
    tiers = [("48h", timedelta(hours=48)), ("24h", timedelta(hours=24)), ("2h", timedelta(hours=2))]
    assert domain.urgency("2026-11-19T11:00", NOW, tiers) == "2h"
    assert domain.urgency("2026-11-20T09:00", NOW, tiers) == "24h"
    assert domain.urgency("2026-11-21T09:00", NOW, tiers) == "48h"
    assert domain.urgency("2026-11-22T11:00", NOW, tiers) is None
    assert domain.urgency("2026-11-19T10:00", NOW, tiers) is None                          # already past
