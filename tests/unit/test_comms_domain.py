"""Which notification kinds are e-mailed by default and which a person can switch off (Checkpoint D, CR-9)."""
from zeka.modules.comms import domain


def test_live_kinds_can_be_switched_off_and_a_support_plan_is_off_by_default():
    for kind in ("question", "answer", "plan"):
        assert kind in domain.KINDS
        assert domain.prefs_input({"email": {kind: False}}) == ({kind: False}, None)
    assert domain.wants_email({}, "answer") and not domain.wants_email({}, "plan"), "a plan follows radar: off unless chosen"
    assert domain.wants_email({"email": {"plan": True}}, "plan")


# ---------------------------------------------------------------- Task 50: kinds, push, quiet hours, endpoints
from datetime import datetime, timedelta  # noqa: E402

import pytest  # noqa: E402

from zeka.core import webpush  # noqa: E402


def test_the_classroom_kinds_and_their_defaults_per_channel():
    for kind in ("assignment", "deadline", "grade", "announcement", "comment", "security"):
        assert kind in domain.KINDS
    # §1.18: a new assignment, an announcement and a comment come in the portal and by push, not by e-mail
    assert not domain.wants_email({}, "assignment") and domain.wants_push({}, "assignment")
    assert domain.wants_email({}, "grade") and domain.wants_push({}, "grade") and domain.wants_email({}, "deadline")
    assert not domain.wants_email({}, "comment") and domain.wants_push({}, "announcement")
    # the flooding kinds stay off on both channels; an explicit old choice still wins
    assert not domain.wants_push({}, "news") and not domain.wants_email({}, "news")
    assert domain.wants_email({"email": {"assignment": True}}, "assignment")
    assert not domain.wants_push({"push": {"grade": False}}, "grade")
    assert domain.wants_push({"push": "nonsense"}, "grade"), "a damaged stored value falls back to the default"


def test_settings_input_takes_known_kinds_booleans_and_strict_quiet_hours():
    assert domain.settings_input({"push": {"grade": False}, "quiet": {"from": "23:00", "to": "07:30"}}) == \
        ({"push": {"grade": False}, "quiet": {"from": "23:00", "to": "07:30"}}, None)
    assert domain.settings_input({"quiet": None}) == ({"quiet": "off"}, None)
    for bad in ({}, {"push": {"x": True}}, {"push": {"news": 1}}, {"quiet": "25:00"}, {"quiet": {"from": "25:00", "to": "07:00"}},
                {"quiet": {"from": "7:00", "to": "08:00"}}, {"quiet": {"from": "08:00", "to": "08:00"}}, {"quiet": {"from": "08:00"}},
                {"email": {"news": True}, "other": 1}, {"push": []}, "x"):
        assert domain.settings_input(bad)[1] is not None, bad


@pytest.mark.parametrize("at, quiet, ends", [
    ("2026-11-19 22:30", None, "2026-11-20 08:00"),              # the default 22:00-08:00, evening part
    ("2026-11-19 07:59", None, "2026-11-19 08:00"),              # morning part
    ("2026-11-19 08:00", None, None),
    ("2026-11-19 21:59", None, None),
    ("2026-11-19 22:00", None, "2026-11-20 08:00"),
    ("2026-11-19 13:30", {"from": "13:00", "to": "15:00"}, "2026-11-19 15:00"),
    ("2026-11-19 15:00", {"from": "13:00", "to": "15:00"}, None),
    ("2026-11-19 23:30", "off", None),
])
def test_quiet_hours_hold_a_push_until_they_end(at, quiet, ends):
    prefs = {} if quiet is None else {"quiet": quiet}
    got = domain.quiet_end(prefs, datetime.fromisoformat(at))
    assert got == (datetime.fromisoformat(ends) if ends else None)


def test_a_damaged_stored_quiet_value_is_the_default():
    assert domain.quiet_of({"quiet": {"from": "99:00", "to": "x"}}) == domain.quiet_of({})


@pytest.mark.parametrize("url", ["https://fcm.googleapis.com/fcm/send/abc:APA91b", "https://updates.push.services.mozilla.com/wpush/v2/gAAAA",
                                 "https://web.push.apple.com/QOs7", "https://wns2-db5p.notify.windows.com/w/?token=BQYAAA%3d%3d",
                                 "https://fcm.googleapis.com:443/wp/x"])
def test_known_push_services_are_accepted(url):
    assert domain.endpoint_host(url)


@pytest.mark.parametrize("url", ["http://fcm.googleapis.com/x", "https://fcm.googleapis.com@evil.tld/", "https://fcm.googleapis.com.evil.tld/",
                                 "https://evilfcm.googleapis.com/", "https://fcm.googleapis.com:8443/", "https://fcm.googleapis.com./",
                                 "https://FCM.googleapis.com\\@evil/", "https://127.0.0.1/", "https://[::1]/", "https://xn--80ak6aa92e.push.apple.com/x",
                                 "https://evil.example/fcm.googleapis.com", "https://fcm.googleapis.com/" + "a" * 3000, "https://fcm.googleapis.com/a b",
                                 "https://fcm.googleapis.com/x\n", "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com#x", "", None, 5,
                                 "https://push.apple.com/x", "https://fcm.googleapis.com/x#frag", "https://fcm.googleapis.com:0/x"])
def test_anything_else_is_refused(url):
    assert domain.endpoint_host(url) is None


def test_subscription_keys_are_a_point_on_the_curve_and_a_16_byte_secret():
    good = webpush.b64u(webpush.public_key(12345))
    assert domain.keys_input(good, webpush.b64u(bytes(16)))
    off_curve = webpush.b64u(webpush.public_key(12345)[:-1] + b"\x00")
    for p, a in ((off_curve, webpush.b64u(bytes(16))), (webpush.b64u(bytes(33)), webpush.b64u(bytes(16))),
                 (good, webpush.b64u(bytes(15))), (good, None), (None, webpush.b64u(bytes(16))), (good + "!", webpush.b64u(bytes(16)))):
        assert domain.keys_input(p, a) is None


def test_the_answer_of_a_push_service_decides_the_row():
    assert [domain.outcome(s) for s in (201, 200, 404, 410, 429, 500, 503, 302, 400, 401, 403, 413)] == \
        ["sent", "sent", "gone", "gone", "retry", "retry", "retry", "retry", "failed", "failed", "failed", "failed"]
    assert domain.retry_after("120", 1) == timedelta(seconds=120)
    assert domain.retry_after("999999", 1) == timedelta(hours=1)
    assert domain.retry_after("Wed, 21 Oct 2015 07:28:00 GMT", 3) == timedelta(minutes=4)


def test_a_topic_collapses_the_same_kind_about_the_same_page():
    a, b = domain.topic("deadline", "/student/work/5"), domain.topic("deadline", "/student/work/6")
    assert a and len(a) <= 32 and a != b and a == domain.topic("deadline", "/student/work/5")
    assert set(a) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert domain.topic("deadline", "") is None


def test_a_device_is_named_by_its_browser_and_system():
    assert domain.device_label("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36") == "Chrome · Android"
    assert domain.device_label("Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit Version/17.4 Mobile Safari/604.1") == "Safari · iOS"
    assert domain.device_label("") == "Brauzer"
