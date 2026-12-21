"""Task 50 (CW-30; decisions 4 to 6): when a due-time reminder goes and by which channels, as pure rules.

A tier (48, 24, 2 hours before, the due time itself) that falls within the student's quiet hours moves earlier, to their
start, never after the due time; the deadline tier stays at the due time and, within the quiet hours, goes in the portal
only. A job that stood still sends only the nearest tier still worth it; a tier before the moment the due time came into
force (the publication, an extension, a return for revision) is not sent; each tier once per due time."""
import random
from datetime import datetime, time, timedelta

import pytest

from zeka.modules.classwork import domain

NIGHT = (time(22, 0), time(8, 0))
TIERS = [t for t, _ in domain.TIERS]
DUE = datetime(2026, 11, 20, 9, 0)


def test_a_two_hour_tier_at_seven_in_the_morning_moves_to_ten_the_evening_before():
    assert domain.fire_time(DUE, "2h", NIGHT) == datetime(2026, 11, 19, 22, 0)
    assert domain.fire_time(DUE, "24h", NIGHT) == datetime(2026, 11, 19, 9, 0), "outside the quiet hours: its own time"
    assert domain.fire_time(DUE, "due", NIGHT) == DUE, "the deadline tier never moves"
    assert domain.fire_time(DUE, "2h", None) == datetime(2026, 11, 20, 7, 0), "no quiet hours: its own time"


@pytest.mark.parametrize("quiet, at, start", [
    (NIGHT, datetime(2026, 11, 19, 23, 30), datetime(2026, 11, 19, 22, 0)),
    (NIGHT, datetime(2026, 11, 20, 7, 59), datetime(2026, 11, 19, 22, 0)),
    (NIGHT, datetime(2026, 11, 20, 8, 0), None),
    (NIGHT, datetime(2026, 11, 19, 21, 59), None),
    ((time(13, 0), time(15, 0)), datetime(2026, 11, 19, 14, 0), datetime(2026, 11, 19, 13, 0)),
    ((time(13, 0), time(15, 0)), datetime(2026, 11, 19, 15, 0), None),
])
def test_the_start_of_the_quiet_hours_a_moment_falls_in(quiet, at, start):
    assert domain.quiet_start(quiet, at) == start


def test_no_tier_goes_after_the_due_time_or_inside_the_quiet_hours():
    """A property over 10 000 random due times, tiers and quiet hours (a fixed seed): a tier before the due time is never
    later than its own time, at most a day earlier, and outside the quiet hours (their first minute is where it moves);
    the job sends it at most LEAD earlier, so it reaches the student before they begin."""
    rng = random.Random(50)
    for _ in range(10_000):
        due = datetime(2026, 9, 1) + timedelta(minutes=rng.randrange(0, 200 * 24 * 60))
        tier = rng.choice(TIERS[:3])
        a, b = rng.randrange(24 * 60), rng.randrange(24 * 60)
        quiet = None if a == b or rng.random() < 0.1 else (time(a // 60, a % 60), time(b // 60, b % 60))
        at = domain.fire_time(due, tier, quiet)
        own = due - dict(domain.TIERS)[tier]
        assert at <= own < due and own - at < domain.MAX_PULL, (due, tier, quiet, at)
        assert domain.quiet_start(quiet, at) in (None, at), (due, tier, quiet, at)
        if quiet and at != own:
            assert domain.quiet_start(quiet, at - domain.LEAD) is None or (b - a) % (24 * 60) > 24 * 60 - 10, \
                "moved: the job's earliest moment is before the quiet hours (unless they leave less than LEAD free)"


def plan(due=DUE, since=datetime(2026, 11, 1), quiet=NIGHT, settled=(), now=None):
    return domain.reminder_plan(due, since, quiet, set(settled), now)


def test_each_tier_goes_in_its_turn_and_once():
    assert plan(now=datetime(2026, 11, 18, 8, 0)) == (None, []), "nothing is due 49 hours before"
    assert plan(now=datetime(2026, 11, 18, 8, 55)) == ("48h", []), "up to LEAD early"
    assert plan(settled=["48h"], now=datetime(2026, 11, 18, 12, 0)) == (None, [])
    assert plan(settled=["48h"], now=datetime(2026, 11, 19, 9, 0)) == ("24h", [])
    assert plan(settled=["48h", "24h"], now=datetime(2026, 11, 19, 21, 50)) == ("2h", []), "before the quiet hours, not at 07:00"
    assert plan(settled=["48h", "24h", "2h"], now=datetime(2026, 11, 20, 8, 59)) == (None, []), "the deadline tier never early"
    assert plan(settled=["48h", "24h", "2h"], now=DUE) == ("due", [])
    assert plan(settled=TIERS, now=DUE + timedelta(hours=1)) == (None, [])


def test_a_job_that_stood_still_for_thirty_hours_sends_one_reminder():
    assert plan(now=datetime(2026, 11, 20, 8, 0)) == ("2h", ["48h", "24h"])
    assert plan(now=DUE + timedelta(hours=5)) == ("due", ["48h", "24h", "2h"])
    assert plan(now=DUE + domain.LATE_WINDOW) == (None, []), "«vaxt keçdi» goes until six hours after the due time only"


def test_a_tier_before_the_due_time_came_into_force_is_not_sent():
    since = datetime(2026, 11, 19, 15, 0)                 # published (or extended) 18 hours before the due time
    assert plan(since=since, now=since) == (None, ["48h", "24h"])
    assert plan(since=since, settled=["48h", "24h"], now=datetime(2026, 11, 19, 21, 55)) == ("2h", [])
    late = datetime(2026, 11, 20, 8, 30)                  # set half an hour before the due time
    assert plan(since=late, now=late) == (None, ["48h", "24h", "2h"])
    assert plan(since=late, settled=TIERS[:3], now=DUE) == ("due", [])


def test_the_channels_of_each_tier():
    day = datetime(2026, 11, 19, 12, 0)
    assert domain.reminder_channels("48h", DUE, NIGHT, day) == (False, True)
    assert domain.reminder_channels("24h", DUE, NIGHT, day) == (True, True), "e-mail on the 24-hour tier only"
    assert domain.reminder_channels("2h", DUE, NIGHT, day) == (False, True)
    assert domain.reminder_channels("due", datetime(2026, 11, 20, 12, 0), NIGHT, datetime(2026, 11, 20, 12, 0)) == (False, True)
    assert domain.reminder_channels("due", datetime(2026, 11, 20, 23, 0), NIGHT, datetime(2026, 11, 20, 23, 0)) == (False, False), \
        "a due time within the quiet hours: the portal only"
    assert domain.reminder_channels("due", datetime(2026, 11, 20, 23, 0), None, datetime(2026, 11, 20, 23, 0)) == (False, True)


def test_who_still_owes_the_work():
    assert domain.to_do(None)
    assert domain.to_do({"submitted_at": None, "score": None, "revision_at": None})
    assert not domain.to_do({"submitted_at": "2026-11-19T10:00:00", "score": None, "revision_at": None})
    assert not domain.to_do({"submitted_at": None, "score": 0.0, "revision_at": None}), "graded without a submission"
    assert domain.to_do({"submitted_at": "2026-11-19T10:00:00", "score": None, "revision_at": "2026-11-19T11:00:00"})
