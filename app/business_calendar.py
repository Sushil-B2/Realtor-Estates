"""0033: working time for support deadlines (docs/01 11.5, Super Admin support).

Working time = Monday to Friday, 10:00 to 18:00 India time (Asia/Kolkata), with no holidays.
Closed days are:
- the three national holidays, which fall on the same date every year (26 Jan, 15 Aug, 2 Oct);
- the central government gazetted holidays for each year (DoPT office memorandum). Restricted
  holidays are optional and are NOT closures, so they are not in the list;
- the Maharashtra state holidays that fall on a weekday (the office is in Nanded). The 2027 state
  list is provisional until the state notification is published.

Each year's list is added to CENTRAL by hand, once the memorandum is published (usually July).
From 1 January the list for that year is used automatically. A year with no list is reported as
"missing" to the Super Admin, and until its list is added only the national holidays are skipped.
No outbound call is made.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
OPEN_H, CLOSE_H = 10, 18
DAY_SECONDS = (CLOSE_H - OPEN_H) * 3600          # 8 working hours a day
NATIONAL_HOLIDAYS = ((1, 26, "Republic Day"), (8, 15, "Independence Day"), (10, 2, "Mahatma Gandhi's Birthday"))

# Central government gazetted holidays (DoPT). 2026: the rest of the year only.
# 2027: DoPT O.M. F.No.12/2/2023-JCA of 16 Jul 2026 (17 entries; Independence Day and Milad-un-Nabi share a day).
CENTRAL: dict[int, dict[str, str]] = {
    2026: {
        "2026-11-24": "Guru Nanak's Birthday",
        "2026-12-25": "Christmas Day",
    },
    2027: {
        "2027-03-10": "Id-ul-Fitr",
        "2027-03-23": "Holi",
        "2027-03-26": "Good Friday",
        "2027-04-15": "Ram Navami",
        "2027-04-19": "Mahavir Jayanti",
        "2027-05-17": "Id-ul-Zuha (Bakrid)",
        "2027-05-20": "Buddha Purnima",
        "2027-06-16": "Muharram",
        "2027-08-15": "Independence Day and Milad-un-Nabi",
        "2027-08-25": "Janmashtami",
        "2027-10-09": "Dussehra",
        "2027-10-29": "Diwali",
        "2027-11-14": "Guru Nanak's Birthday",
        "2027-12-25": "Christmas Day",
    },
}

# Maharashtra state holidays on a weekday (weekend ones change nothing under Mon to Fri).
# 2026: all weekday state dates have passed. 2027: from secondary sources, the GAD notification is pending.
MAHARASHTRA: dict[int, dict[str, str]] = {
    2027: {
        "2027-02-19": "Chhatrapati Shivaji Maharaj Jayanti",
        "2027-04-07": "Gudi Padwa",
        "2027-04-14": "Dr. Babasaheb Ambedkar Jayanti",
    },
}
MAHARASHTRA_PROVISIONAL = {2027}

_LOADED: dict[int, dict] = {}     # year -> {"holidays": {iso: name}, "source": str}


def _national(year: int) -> dict[str, str]:
    return {f"{year:04d}-{m:02d}-{d:02d}": name for m, d, name in NATIONAL_HOLIDAYS}


def _load(year: int) -> dict:
    if year in _LOADED:
        return _LOADED[year]
    if year in CENTRAL:
        holidays = {**_national(year), **CENTRAL[year], **MAHARASHTRA.get(year, {})}
        if year in MAHARASHTRA_PROVISIONAL:
            source = "central DoPT list + Maharashtra (provisional)"
        elif year in MAHARASHTRA:
            source = "central DoPT list + Maharashtra"
        else:
            source = "central DoPT list"
        _LOADED[year] = {"holidays": holidays, "source": source}
        return _LOADED[year]
    # No list for this year yet: national holidays only, reported as missing.
    return {"holidays": _national(year), "source": "national only"}


def holiday_status(year: int | None = None) -> dict:
    """For the Super Admin: which list is in use for a year, and whether the year is missing its list."""
    y = year or datetime.now(IST).year
    got = _load(y)
    return {"year": y, "source": got["source"], "missing": got["source"] == "national only",
            "count": len(got["holidays"])}


def is_working_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in _load(d.year)["holidays"]


def _open(d: date) -> datetime:
    return datetime.combine(d, time(OPEN_H), IST)


def _close(d: date) -> datetime:
    return datetime.combine(d, time(CLOSE_H), IST)


def add_working_seconds(start_ts: int, seconds: int) -> int:
    """The moment that is `seconds` of working time after `start_ts` (unix seconds, India time)."""
    if seconds <= 0:
        return int(start_ts)
    t = datetime.fromtimestamp(int(start_ts), IST)
    left = float(seconds)
    while True:
        d = t.date()
        if not is_working_day(d):
            t = _open(d + timedelta(days=1))
            continue
        if t < _open(d):
            t = _open(d)
        if t >= _close(d):
            t = _open(d + timedelta(days=1))
            continue
        room = (_close(d) - t).total_seconds()
        if left <= room:
            return int((t + timedelta(seconds=left)).timestamp())
        left -= room
        t = _open(d + timedelta(days=1))


def same_working_day_close(ts: int) -> int:
    """P1: the close (18:00) of the working day the ticket is raised in. Raised after 18:00 or on a
    closed day, it is the close of the next working day."""
    t = datetime.fromtimestamp(int(ts), IST)
    d = t.date()
    for _ in range(60):
        if is_working_day(d) and _close(d) > t:
            return int(_close(d).timestamp())
        d = d + timedelta(days=1)
    return int(_close(d).timestamp())
