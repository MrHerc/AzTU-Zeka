"""The rules of a course forum (tasks/todo.md, Task 33). No I/O."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from ...core.i18n import E, S_
from ..classwork.domain import quiet_start

ANONYMOUS = S_("Anonim tələbə")
FAQ_TITLE = S_("Fənnin FAQ-ı")


def topic_input(body) -> tuple[dict, dict | None]:
    v = {"title": " ".join(body.text("title", 300).split()), "text": body.text("text", 5000), "tag": " ".join(body.text("tag", 80).split()) or None,
         "anonymous": bool(body.get("anonymous") is True)}
    if not 5 <= len(v["title"]) <= 140:
        return v, E("Başlıq 5–140 simvol olmalıdır")
    if not 10 <= len(v["text"]) <= 4000:
        return v, E("Sualı 10–4000 simvolla yazın")
    if v["tag"] and len(v["tag"]) > 40:
        return v, E("Etiket ən çox 40 simvoldur")
    return v, None


def reply_input(body) -> tuple[str, dict | None]:
    text = body.text("text", 5000)
    return text, (None if 2 <= len(text) <= 4000 else E("Cavabı 2–4000 simvolla yazın"))


def report_input(body) -> tuple[str, dict | None]:
    reason = " ".join(body.text("reason", 400).split())
    return reason, (None if 3 <= len(reason) <= 300 else E("Şikayətin səbəbini 3–300 simvolla yazın"))


def faq_text(topic: dict, answer: str) -> str:
    """The FAQ section the tutor searches and cites: the question and the teacher's accepted answer."""
    return f"{topic['text'].strip()}\n\n{answer.strip()}"


# ---------------------------------------------------------------- office hours (Task 34; Task 52, B3)
SLOT_MINUTES = (10, 15, 20, 30, 45, 60)
BOOK_AHEAD_DAYS = 14
ONE_OFF_AHEAD_DAYS = 90           # a one-off date or a closed day is at most this far ahead
MAX_OPEN_PER_TEACHER = 2          # future bookings a student holds with one teacher: nobody takes a whole week
MAX_OPEN = 6                      # future bookings a student holds with all their teachers (MSA-44)
MAX_CAPACITY = 10                 # students in one slot (a consultation before an exam)
MAX_SEATS_DAY = 60                # seats a teacher offers on one date: closing a day cancels at most this many (MSA-44)
LATE_CANCEL = timedelta(hours=2)  # a student's cancel closer than this to the start is «son anda» to the teacher (§1.12)
REMIND_TIERS = (("day", timedelta(hours=24)), ("hour", timedelta(hours=1)))   # OH-04
REMIND_LEAD = timedelta(minutes=15)   # the job runs every 15 minutes: a tier goes out up to this much before its time
REMIND_LATE = timedelta(hours=2)      # a day-before reminder later than this is noise (the hour tier holds until the meeting)


HHMM = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")        # ASCII digits only: "+9:00" and other digits are refused
YMD = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _minutes(hhmm: str) -> int | None:
    if not isinstance(hhmm, str) or not HHMM.fullmatch(hhmm):
        return None
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def _date(text: str) -> date | None:
    if not isinstance(text, str) or not YMD.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _same_dates(a: dict, b: dict) -> bool:
    """Whether two ranges are ever held on one date: both weekly on a weekday, or a one-off date on that weekday."""
    if a.get("day") and b.get("day"):
        return a["day"] == b["day"]
    return a["weekday"] == b["weekday"]


def overlaps(v: dict, ranges: list[dict]) -> bool:
    """A new range held on a date of an existing one that shares a minute with it (Checkpoint E, CR-E5)."""
    a, b = _minutes(v["start"]) or 0, _minutes(v["end"]) or 0
    return any(_same_dates(v, r) and a < (_minutes(r["end"]) or 0) and (_minutes(r["start"]) or 0) < b for r in ranges)


def seats(h: dict) -> int:
    return len(slots_of(h)) * (h.get("capacity") or 1)


def busiest_day(v: dict, ranges: list[dict]) -> int:
    """The most seats the teacher would offer on one date with ``v`` added: a weekly range meets the weekly ranges of its
    weekday and the one-off dates that fall on it; a one-off date meets that date's ranges and the weekly ones."""
    weekly = sum(seats(r) for r in ranges if not r.get("day") and r["weekday"] == v["weekday"])
    dates: dict[str, int] = {}
    for r in ranges:
        if r.get("day") and r["weekday"] == v["weekday"]:
            dates[r["day"]] = dates.get(r["day"], 0) + seats(r)
    other = dates.get(v["day"], 0) if v.get("day") else max(dates.values(), default=0)
    return weekly + other + seats(v)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


ONLINE_URL = re.compile(r"https://[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*(:[0-9]{1,5})?([/?#][^\s]*)?")   # a host; no user part, no space


def online_url_ok(url: str) -> bool:
    """MSA-41: an https address with a host, no user part and no space, at most 300 characters."""
    return len(url) <= 300 and ONLINE_URL.fullmatch(url) is not None and "@" not in url.split("/", 3)[2]


def hours_input(body, today: date) -> tuple[dict, dict | None]:
    """A weekly range (``weekday``) or a range held on one date (``day``, its weekday taken from it)."""
    v = {"weekday": body.integer("weekday", 0), "start": body.text("start", 5), "end": body.text("end", 5), "slot_min": body.integer("slot_min", 15),
         "place": " ".join(body.text("place", 120).split()) or None, "online_url": body.text("online_url", 400) or None,
         "capacity": body.integer("capacity", 1), "day": body.text("day", 10) or None}
    a, b = _minutes(v["start"]), _minutes(v["end"])
    if v["day"]:
        d = _date(v["day"])
        if d is None or not today <= d <= today + timedelta(days=ONE_OFF_AHEAD_DAYS):
            return v, E("Tarix bu gündən {n} gün irəliyə qədər olmalıdır", n=ONE_OFF_AHEAD_DAYS)
        v["weekday"] = d.isoweekday()
    if not 1 <= v["weekday"] <= 6:
        return v, E("Həftənin günü bazar ertəsindən şənbəyə qədərdir")
    if a is None or b is None or b <= a or b - a > 360:
        return v, E("Vaxt aralığı SS:DD formatında, ən çox 6 saat olmalıdır")
    if v["slot_min"] not in SLOT_MINUTES or (b - a) < v["slot_min"]:
        return v, E("Görüşün müddəti 10, 15, 20, 30, 45 və ya 60 dəqiqədir və aralığa sığmalıdır")
    if not 1 <= v["capacity"] <= MAX_CAPACITY:
        return v, E("Bir görüşə 1–{n} tələbə yazıla bilər", n=MAX_CAPACITY)
    if not (v["place"] or v["online_url"]):
        return v, E("Otaq və ya onlayn keçid göstərin")
    if v["place"] and len(v["place"]) > 80:
        return v, E("Otaq ən çox 80 simvoldur")
    if v["online_url"] and not online_url_ok(v["online_url"]):
        return v, E("Onlayn keçid https:// ilə başlamalıdır")
    return v, None


def close_input(body, today: date) -> tuple[dict, dict | None]:
    v = {"day": body.text("day", 10), "reason": " ".join(body.text("reason", 400).split())}
    d = _date(v["day"])
    if d is None or not today <= d <= today + timedelta(days=ONE_OFF_AHEAD_DAYS):
        return v, E("Tarix bu gündən {n} gün irəliyə qədər olmalıdır", n=ONE_OFF_AHEAD_DAYS)
    if not 3 <= len(v["reason"]) <= 300:
        return v, E("Səbəbi 3–300 simvolla yazın")
    return v, None


def cancel_reason(body, required: bool) -> tuple[str | None, dict | None]:
    """A teacher's cancel names its reason (OH-03); a student's may."""
    reason = " ".join(body.text("reason", 400).split()) or None
    if (required and not reason) or (reason and not 3 <= len(reason) <= 300):
        return reason, E("Səbəbi 3–300 simvolla yazın")
    return reason, None


def slots_of(h: dict) -> list[tuple[str, str]]:
    """The (start, end) slots of one range."""
    a, b = _minutes(h["start"]) or 0, _minutes(h["end"]) or 0
    return [(_hhmm(m), _hhmm(m + h["slot_min"])) for m in range(a, b - h["slot_min"] + 1, h["slot_min"])]


def held_on(h: dict, day: date) -> bool:
    return h["day"] == day.isoformat() if h.get("day") else h["weekday"] == day.isoweekday()


def free_slots(hours: list[dict], taken: dict[tuple[str, str], int], mine: set[tuple[str, str]], closed: set[str], today: date, hhmm: str,
               days: int = BOOK_AHEAD_DAYS) -> list[dict]:
    """The slots from today (later than ``hhmm``) to ``days`` ahead with a free seat, on days the teacher did not close,
    that the student has not booked: {hours_id, day, start, end, place, online, left, capacity}. ``taken``: booked seats
    by (day, start); ``mine``: the student's own. The online address is not here: only a booking's owner reads it (MSA-41),
    and nobody reads who else took a seat (MSA-43)."""
    out = []
    for i in range(days + 1):
        day = today + timedelta(days=i)
        if day.isoformat() in closed:
            continue
        for h in hours:
            if not held_on(h, day):
                continue
            cap = h.get("capacity") or 1
            for start, end in slots_of(h):
                key = (day.isoformat(), start)
                left = cap - taken.get(key, 0)
                if (day == today and start <= hhmm) or left <= 0 or key in mine:
                    continue
                out.append({"hours_id": h["id"], "day": day.isoformat(), "start": start, "end": end, "place": h["place"],
                            "online": bool(h["online_url"]), "left": left, "capacity": cap})
    return sorted(out, key=lambda x: (x["day"], x["start"]))


def late_cancel(b: dict) -> bool:
    """A student's own cancel within LATE_CANCEL of the start (shown to the teacher as «son anda»)."""
    if b.get("status") != "cancelled" or b.get("cancelled_by") != b.get("student_id") or not b.get("cancelled_at"):
        return False
    start = datetime.fromisoformat(f"{b['day']}T{b['start']}")
    return datetime.fromisoformat(b["cancelled_at"][:19]) > start - LATE_CANCEL


def remind_plan(meeting: datetime, booked_at: datetime, quiet, settled: set[str], now: datetime) -> tuple[str | None, list[str]]:
    """(the tier to send now or None, the tiers to record as passed unsent) of one side of a booking (OH-04). A tier's
    time is moved earlier to the start of the quiet hours it falls in (the 1-hour reminder of an 08:30 meeting goes
    before 22:00 the evening before); a tier whose time is before the booking was made is not sent (the student has just
    booked); after a standstill only the nearest tier still worth it is sent, the day's no later than REMIND_LATE."""
    ready = []
    for tier, before in REMIND_TIERS:
        at = meeting - before
        at = quiet_start(quiet, at) or at
        if tier not in settled and at - REMIND_LEAD <= now < (meeting if tier == "hour" else min(meeting, at + REMIND_LATE)):
            ready.append((tier, at))
    sendable = [tier for tier, at in ready if at >= booked_at]
    send = sendable[-1] if sendable else None
    passed = [tier for tier, _ in ready if tier != send]
    if send:
        names = [t for t, _ in REMIND_TIERS]
        passed += [t for t in names[:names.index(send)] if t not in settled and t not in passed]
    return send, passed


def fill(booked: int, seats_: int) -> int | str | None:
    """The share of seats booked, in per cent; «few» below five bookings, so a small number names nobody (MSA-43)."""
    if not seats_:
        return None
    return "few" if booked < 5 else round(100 * booked / seats_)


def weekly_hours(ranges: list[dict]) -> float:
    """The hours a week the teacher's active weekly ranges offer now (a one-off date is not weekly)."""
    return round(sum((_minutes(r["end"]) or 0) - (_minutes(r["start"]) or 0) for r in ranges if r["active"] and not r.get("day")) / 60, 1)


def period_slots(ranges: list[dict], closed: set[str], days: list[date]) -> tuple[int, int]:
    """(slots, seats) the ranges offered on ``days``: a range counts from the day it was made to the day it ended, a
    closed day not at all."""
    slots = seats_ = 0
    for d in days:
        iso = d.isoformat()
        if iso in closed:
            continue
        for r in ranges:
            if held_on(r, d) and r["created_at"][:10] <= iso and (not r.get("ended_at") or r["ended_at"][:10] > iso):
                n = len(slots_of(r))
                slots, seats_ = slots + n, seats_ + n * (r.get("capacity") or 1)
    return slots, seats_
