"""The office-hours rules of Task 52 (B3), without a database: tiers out of the quiet hours, late cancels, the share of
seats booked, the online address, the seats of a day and the free seats."""
from datetime import date, datetime, time

import pytest

from zeka.core.web import Body
from zeka.modules.qa import domain

QUIET = (time(22, 0), time(8, 0))
MON = date(2026, 11, 23)


def test_the_hour_tier_of_an_0830_meeting_goes_before_22_00_the_evening_before():
    meeting, booked = datetime(2026, 11, 20, 8, 30), datetime(2026, 11, 18, 12, 0)
    assert domain.remind_plan(meeting, booked, QUIET, set(), datetime(2026, 11, 19, 21, 40)) == (None, [])
    assert domain.remind_plan(meeting, booked, QUIET, set(), datetime(2026, 11, 19, 21, 50)) == ("hour", ["day"])
    assert domain.remind_plan(meeting, booked, None, set(), datetime(2026, 11, 19, 21, 50)) == (None, [])   # no quiet hours: 07:30
    assert domain.remind_plan(meeting, booked, QUIET, {"day", "hour"}, datetime(2026, 11, 20, 7, 20)) == (None, [])


def test_the_day_tier_goes_once_and_not_before_the_booking_was_made():
    meeting = datetime(2026, 11, 21, 14, 0)
    assert domain.remind_plan(meeting, datetime(2026, 11, 19, 10, 0), QUIET, set(), datetime(2026, 11, 20, 13, 50)) == ("day", [])
    assert domain.remind_plan(meeting, datetime(2026, 11, 20, 15, 0), QUIET, set(), datetime(2026, 11, 20, 15, 1)) == (None, ["day"])
    assert domain.remind_plan(meeting, datetime(2026, 11, 19, 10, 0), QUIET, {"day"}, datetime(2026, 11, 21, 12, 50)) == ("hour", [])
    assert domain.remind_plan(meeting, datetime(2026, 11, 19, 10, 0), QUIET, set(), datetime(2026, 11, 21, 14, 0)) == (None, [])


def test_a_student_s_cancel_within_two_hours_is_late_and_a_teacher_s_never_is():
    b = {"status": "cancelled", "student_id": 5, "teacher_id": 9, "day": "2026-11-23", "start": "14:00"}
    assert domain.late_cancel({**b, "cancelled_by": 5, "cancelled_at": "2026-11-23T12:30:00"})
    assert not domain.late_cancel({**b, "cancelled_by": 5, "cancelled_at": "2026-11-23T11:59:00"})
    assert not domain.late_cancel({**b, "cancelled_by": 9, "cancelled_at": "2026-11-23T13:30:00"})
    assert not domain.late_cancel({**b, "status": "booked", "cancelled_by": None, "cancelled_at": None})


def test_the_share_of_seats_names_few_below_five_bookings():
    assert domain.fill(0, 0) is None and domain.fill(4, 10) == "few" and domain.fill(5, 10) == 50 and domain.fill(6, 9) == 67


@pytest.mark.parametrize("url, ok", [("https://meet.aztu.az/x", True), ("https://aztu.edu.az@evil.example/x", False), ("https://", False),
                                     ("https:// meet.aztu.az", False), ("http://meet.aztu.az", False), ("javascript:alert(1)", False),
                                     ("https://[::1", False), ("https://" + "a" * 300, False)])
def test_an_online_address_is_https_with_a_host_and_no_user(url, ok):
    assert domain.online_url_ok(url) is ok


def test_a_one_off_date_takes_its_weekday_and_a_day_offers_at_most_sixty_seats():
    v, problem = domain.hours_input(Body({"day": "2026-11-24", "start": "10:00", "end": "11:00", "slot_min": 30, "place": "EK", "capacity": 4}), MON)
    assert problem is None and v["weekday"] == 2 and v["capacity"] == 4
    assert domain.hours_input(Body({"day": "2026-11-29", "start": "10:00", "end": "11:00", "slot_min": 30, "place": "EK"}), MON)[1], "a Sunday"
    weekly = {"weekday": 2, "day": None, "start": "08:00", "end": "11:00", "slot_min": 30, "capacity": 5}      # 6 slots x 5 = 30
    other = {"weekday": 2, "day": "2026-12-01", "start": "12:00", "end": "13:00", "slot_min": 10, "capacity": 4}   # 6 x 4 = 24
    new = {"weekday": 2, "day": None, "start": "14:00", "end": "15:00", "slot_min": 60, "capacity": 6}
    assert domain.busiest_day(new, [weekly, other]) == 60
    assert domain.busiest_day({**new, "capacity": 7}, [weekly, other]) == 61
    assert domain.busiest_day({**new, "day": "2026-11-24"}, [weekly, other]) == 36, "another Tuesday's date is not this one"
    assert domain.overlaps({**new, "start": "12:30", "end": "13:30"}, [weekly, other])
    assert not domain.overlaps({**new, "day": "2026-11-24", "start": "12:30", "end": "13:30"}, [weekly, other])


def test_free_seats_leave_out_full_slots_one_s_own_and_closed_days():
    h = {"id": 1, "weekday": 1, "day": None, "start": "10:00", "end": "11:00", "slot_min": 30, "place": "EK", "online_url": "https://x.az",
         "capacity": 2}
    week = domain.free_slots([h], {("2026-11-23", "10:00"): 2, ("2026-11-23", "10:30"): 1}, set(), set(), date(2026, 11, 22), "09:00", 1)
    assert [(s["start"], s["left"]) for s in week] == [("10:30", 1)] and "online_url" not in week[0] and week[0]["online"] is True
    assert domain.free_slots([h], {}, {("2026-11-23", "10:30")}, set(), date(2026, 11, 22), "09:00", 1)[0]["start"] == "10:00"
    assert domain.free_slots([h], {}, set(), {"2026-11-23"}, date(2026, 11, 22), "09:00", 1) == []
    once = {**h, "day": "2026-11-30"}
    assert {s["day"] for s in domain.free_slots([once], {}, set(), set(), date(2026, 11, 22), "09:00", 14)} == {"2026-11-30"}


def test_the_slots_of_a_period_count_from_the_day_a_range_was_made_to_the_day_it_ended():
    h = {"weekday": 1, "day": None, "start": "10:00", "end": "11:00", "slot_min": 30, "capacity": 3, "active": 1,
         "created_at": "2026-11-09T09:00:00", "ended_at": "2026-11-24T09:00:00"}
    mondays = [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)]
    assert domain.period_slots([h], set(), mondays) == (6, 18)
    assert domain.period_slots([h], {"2026-11-16"}, mondays) == (4, 12)
    assert domain.weekly_hours([h, {**h, "day": "2026-11-30"}, {**h, "active": 0}]) == 1.0
