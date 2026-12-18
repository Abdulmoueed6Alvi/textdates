"""Core of textdates: find natural-language dates in text, with their positions."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional

__all__ = ["DateMatch", "parse", "parse_date"]


@dataclass(frozen=True)
class DateMatch:
    """One date (or date range) found in a piece of text.

    Attributes:
        text: The exact slice of the input that was matched.
        index: Position of the first character of ``text`` in the input.
        end_index: Position just after the last character (``input[index:end_index] == text``).
        start: The date and time the text refers to.
        end: The end of a range ("March 5 to March 7", "3-5pm"), otherwise ``None``.
        has_time: ``True`` when the text gave a time of day ("5pm", "noon", "in 2 hours").
            When ``False``, ``start`` is at midnight and only its date matters.
    """

    text: str
    index: int
    end_index: int
    start: datetime
    end: Optional[datetime] = None
    has_time: bool = False


# --------------------------------------------------------------------------- words

_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}
_FULL_WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_ANY_WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues|tue|wed|thurs|thur|thu|fri|sat|sun)"

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\.?"
)

_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "couple": 2, "couple of": 2, "a couple of": 2,
    "a few": 3, "few": 3,
}
_NUM = (
    r"(?:\d+(?:\.\d+)?|a\s+couple\s+of|couple\s+of|a\s+few|few|an|a|one|two|three|four|five|six|seven"
    r"|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen"
    r"|nineteen|twenty|thirty|forty|fifty|sixty)"
)
_UNIT = (
    r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|wks?|fortnights?"
    r"|months?|years?|yrs?)"
)
_NUM_UNIT = rf"{_NUM}\s*{_UNIT}"
_DURATION = rf"(?:half\s+an\s+hour|{_NUM_UNIT}(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s+){_NUM_UNIT})*)"

# Hours used for parts of the day ("tomorrow morning").
_PART_OF_DAY = {"morning": 9, "afternoon": 15, "evening": 18, "night": 20}

_ORD = r"(?:st|nd|rd|th)?"


def _flags(pattern: str) -> "re.Pattern[str]":
    return re.compile(pattern, re.IGNORECASE)


# --------------------------------------------------------------------------- tokens


@dataclass
class _Tok:
    start: int
    end: int
    day: Optional[date] = None
    tm: Optional[time] = None
    end_day: Optional[date] = None
    end_tm: Optional[time] = None
    moment: Optional[datetime] = None  # a full datetime ("now", "in 2 hours")
    tod: bool = False  # time came from a part-of-day word only
    lonely_ok: bool = True  # may stand on its own
    other: Optional["_Tok"] = None  # the end of a range joined with "to"
    own_end: int = 0  # where this token ended before a range was joined to it
    weekday: bool = False  # came from a weekday name
    guessed_year: bool = False  # the year was not written

    @property
    def time_only(self) -> bool:
        return self.day is None and self.moment is None and self.tm is not None

    @property
    def date_only(self) -> bool:
        return self.moment is None and self.day is not None and (self.tm is None or self.tod)


def _num(word: str) -> float:
    word = re.sub(r"\s+", " ", word.lower().strip())
    if word in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[word])
    return float(word)


def _unit_key(unit: str) -> str:
    u = unit.lower()
    if u.startswith("sec"):
        return "seconds"
    if u.startswith("min"):
        return "minutes"
    if u.startswith("h"):
        return "hours"
    if u.startswith("d"):
        return "days"
    if u.startswith("f"):
        return "fortnights"
    if u.startswith("w"):
        return "weeks"
    if u.startswith("mo"):
        return "months"
    return "years"


def _add_months(d: datetime, months: int) -> datetime:
    total = d.month - 1 + months
    year, month = d.year + total // 12, total % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return d.replace(year=year, month=month, day=day)


_NUM_UNIT_RE = _flags(rf"({_NUM})\s*({_UNIT})")


def _shift(ref: datetime, text: str, sign: int) -> "tuple[datetime, bool]":
    """Move ``ref`` by the duration written in ``text``. Returns (moment, has_time)."""
    if re.fullmatch(r"half\s+an\s+hour", text.strip(), re.IGNORECASE):
        return ref + sign * timedelta(minutes=30), True
    out = ref
    small = False
    for m in _NUM_UNIT_RE.finditer(text):
        n = _num(m.group(1))
        key = _unit_key(m.group(2))
        if key in ("months", "years"):
            months = n * (12 if key == "years" else 1)
            whole = int(months)
            out = _add_months(out, sign * whole)
            out += sign * timedelta(days=(months - whole) * 30)
        else:
            if key in ("seconds", "minutes", "hours"):
                small = True
            seconds = {"seconds": 1, "minutes": 60, "hours": 3600, "days": 86400,
                       "weeks": 604800, "fortnights": 1209600}[key]
            out += sign * timedelta(seconds=n * seconds)
            if n != int(n) and key in ("days", "weeks", "fortnights"):
                small = True
    return out, small


def _pick_year(month: int, day: int, ref: date, prefer_future: bool) -> Optional[date]:
    """Year for a date written without one: nearest to ``ref``, or next one if ``prefer_future``."""
    options = []
    for year in (ref.year - 1, ref.year, ref.year + 1):
        try:
            options.append(date(year, month, day))
        except ValueError:
            continue
    if not options:
        return None
    if prefer_future:
        future = [d for d in options if d >= ref]
        return min(future) if future else max(options)
    return min(options, key=lambda d: (abs((d - ref).days), d < ref))


def _make_date(year: Optional[str], month: int, day: int, ref: date, prefer_future: bool) -> Optional[date]:
    if year is None:
        return _pick_year(month, day, ref, prefer_future)
    try:
        return date(int(year), month, day)
    except ValueError:
        return None


def _full_year(y: str) -> int:
    v = int(y)
    if len(y) <= 2:
        return 2000 + v if v < 70 else 1900 + v
    return v


def _hour(h: int, meridiem: Optional[str]) -> Optional[int]:
    if meridiem:
        if not 1 <= h <= 12:
            return None
        pm = meridiem.lower().startswith("p")
        if h == 12:
            return 12 if pm else 0
        return h + 12 if pm else h
    return h if 0 <= h <= 23 else None


# --------------------------------------------------------------------------- patterns

_P_CASUAL = _flags(
    r"\b(?:the\s+)?(day\s+after\s+tomorrow|day\s+before\s+yesterday)\b"
    r"|\b(right\s+now|now|today|tonight|tomorrow|tmrw|tmr|yesterday|last\s+night"
    r"|this\s+(?:morning|afternoon|evening))\b"
)
_P_IN = _flags(rf"\b(?:in|within)\s+({_DURATION})\b")
_P_AGO = _flags(rf"\b({_DURATION})\s+(ago|before\s+now|earlier)\b")
_P_LATER = _flags(rf"\b({_DURATION})\s+(from\s+now|later|hence)\b")
_P_REL_UNIT = _flags(r"\b(next|last|past|previous|coming|this)\s+(week|month|year)\b")
_P_WEEKDAY = _flags(
    rf"\b(?:(next|last|past|previous|coming|this|on)\s+({_ANY_WEEKDAY})|({_FULL_WEEKDAY}))\b"
)
_P_MONTH_DAY = _flags(
    rf"\b(?:{_ANY_WEEKDAY}\.?,?\s+)?({_MONTH})\s+(\d{{1,2}}){_ORD}"
    rf"(?:\s*(?:-|–|to|until|through|thru)\s*(\d{{1,2}}){_ORD})?"
    rf"(?:,?\s+(\d{{4}}))?\b(?![:./]\d)"
)
_P_DAY_MONTH = _flags(
    rf"\b(?:{_ANY_WEEKDAY}\.?,?\s+)?(?:the\s+)?(\d{{1,2}}){_ORD}"
    rf"(?:\s*(?:-|–|to|until|through|thru)\s*(\d{{1,2}}){_ORD})?"
    rf"\s+(?:of\s+)?({_MONTH})(?:,?\s+(\d{{4}}))?\b"
)
_P_MONTH_YEAR = _flags(rf"\b({_MONTH})\s+(\d{{4}})\b")
_P_ISO = _flags(
    r"\b(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?(?![\w:])"
)
_P_SLASH = _flags(r"(?<![\w/.:-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?![\w/.:-])")
_P_TIME_RANGE = _flags(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*(?:-|–|to|until)\s*"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?!\w)"
)
_P_TIME_MERIDIEM = _flags(
    r"\b(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?!\w)"
)
_P_TIME_24 = _flags(r"(?<![\w:.\-/])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\w:]|\.\d)")
_P_OCLOCK = _flags(r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+o'?clock\b")
_P_NOON = _flags(r"\b(noon|midday|midnight)\b")
_P_TOD = _flags(r"\b(?:in\s+the\s+)?(morning|afternoon|evening|night)\b")

_GAP_JOIN = _flags(r"\s*(?:,\s*)?(?:(?:at|@|on|from|by|around|about|in\s+the)\s*)?")
_GAP_RANGE = _flags(r"\s*(?:-|–|—|to|until|till|til|through|thru)\s*")
_GAP_AND = _flags(r"\s*and\s*")
_BETWEEN = _flags(r"between\s*$")


def _collect(text: str, ref: datetime, dayfirst: bool, prefer_future: bool) -> List[_Tok]:
    today = ref.date()
    toks: List[_Tok] = []

    for m in _P_CASUAL.finditer(text):
        word = re.sub(r"\s+", " ", (m.group(1) or m.group(2)).lower())
        t = _Tok(m.start(), m.end())
        if word in ("now", "right now"):
            t.moment = ref
        elif word == "today":
            t.day = today
        elif word in ("tomorrow", "tmr", "tmrw"):
            t.day = today + timedelta(days=1)
        elif word == "yesterday":
            t.day = today - timedelta(days=1)
        elif word == "day after tomorrow":
            t.day = today + timedelta(days=2)
        elif word == "day before yesterday":
            t.day = today - timedelta(days=2)
        elif word == "tonight":
            t.day, t.tm, t.tod = today, time(_PART_OF_DAY["night"]), True
        elif word == "last night":
            t.day, t.tm, t.tod = today - timedelta(days=1), time(_PART_OF_DAY["night"]), True
        else:  # this morning / afternoon / evening
            t.day, t.tm, t.tod = today, time(_PART_OF_DAY[word.split()[1]]), True
        toks.append(t)

    for pattern, sign in ((_P_IN, 1), (_P_LATER, 1), (_P_AGO, -1)):
        for m in pattern.finditer(text):
            try:
                moment, small = _shift(ref, m.group(1), sign)
            except (ValueError, OverflowError):
                continue  # past year 9999
            t = _Tok(m.start(), m.end())
            if small:
                t.moment = moment
            else:
                t.day = moment.date()
            toks.append(t)

    for m in _P_REL_UNIT.finditer(text):
        mod, unit = m.group(1).lower(), m.group(2).lower()
        if mod == "this":
            continue  # "this week" has no single day
        sign = -1 if mod in ("last", "past", "previous") else 1
        try:
            if unit == "week":
                d = today + timedelta(days=7 * sign)
            elif unit == "month":
                d = _add_months(ref, sign).date()
            else:
                d = _add_months(ref, 12 * sign).date()
        except (ValueError, OverflowError):
            continue
        toks.append(_Tok(m.start(), m.end(), day=d))

    for m in _P_WEEKDAY.finditer(text):
        mod = (m.group(1) or "").lower()
        target = _WEEKDAYS[(m.group(2) or m.group(3)).lower()]
        now = today.weekday()
        if mod in ("last", "past", "previous"):
            delta = -((now - target) % 7 or 7)
        elif mod == "next":
            delta = (7 - now) + target  # the given day in the following week
        else:  # bare, "on", "this", "coming": the next one, today included
            delta = (target - now) % 7
            if mod == "coming" and delta == 0:
                delta = 7
        toks.append(_Tok(m.start(), m.end(), day=today + timedelta(days=delta), weekday=True))

    for m in _P_MONTH_DAY.finditer(text):
        month = _MONTHS[m.group(1).lower().rstrip(".")]
        d = _make_date(m.group(4), month, int(m.group(2)), today, prefer_future)
        if d is None:
            continue
        t = _Tok(m.start(), m.end(), day=d, guessed_year=m.group(4) is None)
        if m.group(3):
            try:
                t.end_day = date(d.year, month, int(m.group(3)))
            except ValueError:
                continue
            if t.end_day < d:
                continue
        toks.append(t)

    for m in _P_DAY_MONTH.finditer(text):
        month = _MONTHS[m.group(3).lower().rstrip(".")]
        first = int(m.group(1))
        second = int(m.group(2)) if m.group(2) else None
        d = _make_date(m.group(4), month, first, today, prefer_future)
        if d is None:
            continue
        t = _Tok(m.start(), m.end(), day=d, guessed_year=m.group(4) is None)
        if second is not None:
            try:
                t.end_day = date(d.year, month, second)
            except ValueError:
                continue
            if t.end_day < d:
                continue
        toks.append(t)

    for m in _P_MONTH_YEAR.finditer(text):
        month = _MONTHS[m.group(1).lower().rstrip(".")]
        toks.append(_Tok(m.start(), m.end(), day=date(int(m.group(2)), month, 1)))

    for m in _P_ISO.finditer(text):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        t = _Tok(m.start(), m.end(), day=d)
        if m.group(4):
            try:
                tm = time(int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
            except ValueError:
                continue
            tz = m.group(7)
            tzinfo = None
            if tz:
                if tz.upper() == "Z":
                    tzinfo = timezone.utc
                else:
                    sign = 1 if tz[0] == "+" else -1
                    digits = tz[1:].replace(":", "")
                    tzinfo = timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))
            t.moment = datetime.combine(d, tm, tzinfo)
            t.day = None
        toks.append(t)

    for m in _P_SLASH.finditer(text):
        a, b, year = int(m.group(1)), int(m.group(3)), _full_year(m.group(4))
        if m.group(2) in "-." and len(m.group(4)) == 2:
            continue  # "12-05-27" and "1.2.33" look like versions or codes
        month, day = (b, a) if dayfirst else (a, b)
        if month > 12 and day <= 12:
            month, day = day, month
        try:
            toks.append(_Tok(m.start(), m.end(), day=date(year, month, day)))
        except ValueError:
            continue

    for m in _P_TIME_RANGE.finditer(text):
        end_mer = m.group(6)
        start_mer = m.group(3) or end_mer
        h1 = _hour(int(m.group(1)), start_mer)
        h2 = _hour(int(m.group(4)), end_mer)
        if h1 is None or h2 is None:
            continue
        if not m.group(3) and h1 > h2 and h1 - 12 >= 0 and _hour(int(m.group(1)), "am") is not None:
            # "11-1pm": 11 is in the morning
            h1 = _hour(int(m.group(1)), "am")
        mi1, mi2 = int(m.group(2) or 0), int(m.group(5) or 0)
        if mi1 > 59 or mi2 > 59:
            continue
        toks.append(_Tok(m.start(), m.end(), tm=time(h1, mi1), end_tm=time(h2, mi2)))

    for m in _P_TIME_MERIDIEM.finditer(text):
        h = _hour(int(m.group(1)), m.group(4))
        mi, s = int(m.group(2) or 0), int(m.group(3) or 0)
        if h is None or mi > 59 or s > 59:
            continue
        toks.append(_Tok(m.start(), m.end(), tm=time(h, mi, s)))

    for m in _P_TIME_24.finditer(text):
        h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
        if h > 23 or mi > 59 or s > 59:
            continue
        toks.append(_Tok(m.start(), m.end(), tm=time(h, mi, s)))

    for m in _P_OCLOCK.finditer(text):
        h = int(_num(m.group(1)))
        if 0 <= h <= 23:
            toks.append(_Tok(m.start(), m.end(), tm=time(h)))

    for m in _P_NOON.finditer(text):
        h = 0 if m.group(1).lower() == "midnight" else 12
        toks.append(_Tok(m.start(), m.end(), tm=time(h)))

    for m in _P_TOD.finditer(text):
        toks.append(_Tok(m.start(), m.end(), tm=time(_PART_OF_DAY[m.group(1).lower()]),
                         tod=True, lonely_ok=False))

    return toks


def _pick(toks: List[_Tok]) -> List[_Tok]:
    """Keep the longest matches; drop the ones that overlap them."""
    chosen: List[_Tok] = []
    for t in sorted(toks, key=lambda t: (-(t.end - t.start), t.start)):
        if all(t.end <= c.start or t.start >= c.end for c in chosen):
            chosen.append(t)
    return sorted(chosen, key=lambda t: t.start)


def _join_date_time(text: str, toks: List[_Tok]) -> List[_Tok]:
    """Join a date and a time that sit next to each other ("tomorrow at 5pm", "5pm on Friday")."""
    out: List[_Tok] = []
    i = 0
    while i < len(toks):
        a = toks[i]
        if i + 1 < len(toks):
            b = toks[i + 1]
            pair = (a, b) if a.date_only and b.time_only else (b, a) if b.date_only and a.time_only else None
            if pair is not None and _GAP_JOIN.fullmatch(text[a.end:b.start]):
                d, t = pair
                if not (d.tm is not None and t.tod):
                    out.append(replace(d, start=a.start, end=b.end, tm=t.tm, end_tm=t.end_tm,
                                       tod=t.tod, lonely_ok=True))
                    i += 2
                    continue
        out.append(a)
        i += 1
    return out


def _join_ranges(text: str, toks: List[_Tok]) -> List[_Tok]:
    out: List[_Tok] = []
    i = 0
    while i < len(toks):
        a = toks[i]
        if i + 1 < len(toks) and a.end_day is None and a.end_tm is None:
            b = toks[i + 1]
            gap = text[a.end:b.start]
            between = _BETWEEN.search(text[:a.start]) is not None
            ok = _GAP_RANGE.fullmatch(gap) or (between and _GAP_AND.fullmatch(gap))
            if ok and b.end_day is None and b.end_tm is None and a.lonely_ok and b.lonely_ok:
                out.append(replace(a, end=b.end, other=b, own_end=a.end))
                i += 2
                continue
        out.append(a)
        i += 1
    return out


def _resolve_start(t: _Tok, ref: datetime, prefer_future: bool) -> "tuple[datetime, bool]":
    if t.moment is not None:
        return t.moment, True
    if t.day is not None:
        if t.tm is not None:
            return datetime.combine(t.day, t.tm), True
        return datetime.combine(t.day, time()), False
    when = datetime.combine(ref.date(), t.tm or time())
    if prefer_future and when < ref:
        when += timedelta(days=1)
    return when, True


def parse(
    text: str,
    ref: Optional[datetime] = None,
    *,
    dayfirst: bool = False,
    prefer_future: bool = False,
) -> List[DateMatch]:
    """Find every date, time and date range written in ``text``.

    Args:
        text: Any text, such as an email or a chat message.
        ref: The moment that "today", "tomorrow" and "in 2 hours" are counted from.
            Defaults to ``datetime.now()``.
        dayfirst: Read ``05/03/2027`` as 5 March instead of May 3.
        prefer_future: For dates without a year and times without a date,
            choose the next one instead of the nearest one.

    Returns:
        A list of :class:`DateMatch`, in the order they appear in ``text``.
    """
    if ref is None:
        ref = datetime.now()
    toks = _pick(_collect(text, ref, dayfirst, prefer_future))
    toks = _join_date_time(text, toks)
    toks = [t for t in toks if t.lonely_ok]
    toks = _join_ranges(text, toks)

    results: List[DateMatch] = []
    for t in toks:
        results.extend(_build(text, t, ref, prefer_future))
    return results


def _build(text: str, t: _Tok, ref: datetime, prefer_future: bool) -> List[DateMatch]:
    """Turn a token into a match. A range whose end comes before its start is split in two."""
    other = t.other
    if other is not None:
        try:
            match = _build_range(text, t, other, ref, prefer_future)
        except (TypeError, ValueError):  # naive vs aware datetimes, impossible dates
            match = None
        if match is not None:
            return [match]
        first = replace(t, other=None, end=t.own_end)
        return _build(text, first, ref, prefer_future) + _build(text, other, ref, prefer_future)

    start, has_time = _resolve_start(t, ref, prefer_future)
    end: Optional[datetime] = None
    if t.end_day is not None or t.end_tm is not None:
        end_day = t.end_day or start.date()
        end_tm = t.end_tm if t.end_tm is not None else (t.tm if t.end_day is None else None)
        end = datetime.combine(end_day, end_tm or time(), start.tzinfo)
        if end < start and t.end_day is None:
            end += timedelta(days=1)
    return [DateMatch(text[t.start:t.end], t.start, t.end, start, end, has_time)]


def _build_range(text: str, t: _Tok, other: _Tok, ref: datetime, prefer_future: bool) -> Optional[DateMatch]:
    if t.time_only and other.day is not None:
        # "between 3pm and 5pm on Friday": the start takes the end's day
        t = replace(t, day=other.day)
    start, has_time = _resolve_start(t, ref, prefer_future)
    if other.time_only and other.moment is None:
        end = datetime.combine(start.date(), other.tm, start.tzinfo)
        if end < start:
            end += timedelta(days=1)
    else:
        end, end_has_time = _resolve_start(other, ref, prefer_future)
        has_time = has_time or end_has_time
        if end < start and other.weekday:
            end += timedelta(days=7)  # "Monday - Friday"
        elif end < start and other.guessed_year:
            end = end.replace(year=end.year + 1)  # "Dec 30 - Jan 2"
        elif t.guessed_year and other.day is not None and not other.guessed_year:
            # "March 5 to March 8, 2029": the start takes the end's year
            for year in (end.year, end.year - 1):
                try:
                    moved = start.replace(year=year)
                except ValueError:
                    continue
                if moved <= end:
                    start = moved
                    break
    if end < start:
        return None
    return DateMatch(text[t.start:other.end], t.start, other.end, start, end, has_time)


def parse_date(
    text: str,
    ref: Optional[datetime] = None,
    *,
    dayfirst: bool = False,
    prefer_future: bool = False,
) -> Optional[datetime]:
    """Return the first date found in ``text``, or ``None``. Same options as :func:`parse`."""
    found = parse(text, ref, dayfirst=dayfirst, prefer_future=prefer_future)
    return found[0].start if found else None
