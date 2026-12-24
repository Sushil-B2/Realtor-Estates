"""0033: support deadlines run on working time, Mon to Fri 10:00 to 18:00 India time, minus holidays.

Pure tests (no server). Rules under test:
- first reply: 4 working hours; P2: 3 working days (24 working hours); P1: close of the same working day
- closed days: national holidays (26 Jan, 15 Aug, 2 Oct), the central gazetted list, and the Maharashtra
  state holidays on a weekday
- a year with no list uses the national holidays only and is reported as missing
"""
from __future__ import annotations

from datetime import date, datetime

import pytest

from app import business_calendar as bc

IST = bc.IST


def _ts(*args) -> int:
    return int(datetime(*args, tzinfo=IST).timestamp())


def _ist(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, IST)


def test_four_working_hours_from_friday_evening_land_on_monday_afternoon():
    due = _ist(bc.add_working_seconds(_ts(2026, 11, 20, 17), 4 * 3600))
    assert due.replace(tzinfo=None) == datetime(2026, 11, 23, 13, 0)


def test_four_working_hours_from_saturday_noon_start_monday_morning():
    due = _ist(bc.add_working_seconds(_ts(2026, 11, 21, 12), 4 * 3600))
    assert due.replace(tzinfo=None) == datetime(2026, 11, 23, 14, 0)


def test_christmas_is_skipped_in_working_time():
    # Thu 24 Dec 17:00 +4 h: 1 h that day, 25 Dec is a holiday, the weekend is closed, so Mon 28 Dec 13:00.
    due = _ist(bc.add_working_seconds(_ts(2026, 12, 24, 17), 4 * 3600))
    assert due.replace(tzinfo=None) == datetime(2026, 12, 28, 13, 0)


def test_three_working_days_skip_guru_nanak_birthday():
    # Mon 23 Nov 10:00 + 24 working hours. Tue 24 Nov is a holiday, so it ends Thu 26 Nov 18:00.
    due = _ist(bc.add_working_seconds(_ts(2026, 11, 23, 10), 3 * bc.DAY_SECONDS))
    assert due.replace(tzinfo=None) == datetime(2026, 11, 26, 18, 0)


def test_republic_day_2027_is_closed_and_the_next_working_hours_follow():
    # Mon 25 Jan 2027 17:00 +2 h: 1 h that day, Tue 26 Jan is a holiday, so Wed 27 Jan 11:00.
    due = _ist(bc.add_working_seconds(_ts(2027, 1, 25, 17), 2 * 3600))
    assert due.replace(tzinfo=None) == datetime(2027, 1, 27, 11, 0)


def test_p1_is_the_close_of_the_same_working_day():
    assert _ist(bc.same_working_day_close(_ts(2026, 11, 18, 9))).replace(tzinfo=None) == datetime(2026, 11, 18, 18, 0)
    assert _ist(bc.same_working_day_close(_ts(2026, 11, 18, 19))).replace(tzinfo=None) == datetime(2026, 11, 19, 18, 0)
    assert _ist(bc.same_working_day_close(_ts(2026, 11, 20, 19))).replace(tzinfo=None) == datetime(2026, 11, 23, 18, 0)


def test_zero_working_seconds_is_the_start_itself():
    start = _ts(2026, 11, 21, 12)
    assert bc.add_working_seconds(start, 0) == start


def test_maharashtra_weekday_holidays_in_2027_are_closed():
    assert not bc.is_working_day(date(2027, 2, 19))   # Shivaji Maharaj Jayanti, Friday
    assert not bc.is_working_day(date(2027, 4, 7))    # Gudi Padwa, Wednesday
    assert bc.is_working_day(date(2027, 4, 8))        # the day after is open


def test_a_year_with_no_list_uses_national_holidays_only():
    assert bc.is_working_day(date(2029, 12, 25))          # Christmas is not in the national list
    assert not bc.is_working_day(date(2029, 8, 15))       # Independence Day always is
    assert bc.holiday_status(2029) == {"year": 2029, "source": "national only", "missing": True, "count": 3}


def test_the_2027_list_is_reported_as_provisional_for_maharashtra():
    status = bc.holiday_status(2027)
    assert status["source"] == "central DoPT list + Maharashtra (provisional)"
    assert status["missing"] is False
    # 14 central entries, plus 26 Jan and 2 Oct (national, not in the central entries), plus 3 Maharashtra dates
    # (15 Aug is in both the central list and the national list, so it counts once)
    assert status["count"] == 14 + 2 + 3


def test_the_2026_list_is_reported_without_a_provisional_flag():
    status = bc.holiday_status(2026)
    assert status["source"] == "central DoPT list" and status["missing"] is False


def test_holi_2027_follows_the_central_list_and_monday_before_stays_open():
    # Holi 2027 is 23 Mar (Tuesday) in the central list. Monday 22 Mar stays open.
    assert not bc.is_working_day(date(2027, 3, 23))
    assert bc.is_working_day(date(2027, 3, 22))


def test_p1_on_a_closed_day_moves_to_the_next_working_close():
    # Sat 26 Dec 2026 09:00: P1 is the close of Mon 28 Dec.
    assert _ist(bc.same_working_day_close(_ts(2026, 12, 26, 9))).replace(tzinfo=None) == datetime(2026, 12, 28, 18, 0)
