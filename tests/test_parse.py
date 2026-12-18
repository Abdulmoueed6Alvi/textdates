from datetime import datetime, timedelta, timezone

import pytest

from textdates import DateMatch, parse, parse_date

# Wednesday, 3 March 2027, 10:00
REF = datetime(2027, 3, 3, 10, 0)


def one(text, **kw):
    found = parse(text, REF, **kw)
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("today", datetime(2027, 3, 3)),
        ("tomorrow", datetime(2027, 3, 4)),
        ("tmrw", datetime(2027, 3, 4)),
        ("yesterday", datetime(2027, 3, 2)),
        ("the day after tomorrow", datetime(2027, 3, 5)),
        ("day before yesterday", datetime(2027, 3, 1)),
        ("Friday", datetime(2027, 3, 5)),
        ("on Wed", datetime(2027, 3, 3)),
        ("this Monday", datetime(2027, 3, 8)),
        ("next Monday", datetime(2027, 3, 8)),
        ("next Friday", datetime(2027, 3, 12)),
        ("last Monday", datetime(2027, 3, 1)),
        ("last Wednesday", datetime(2027, 2, 24)),
        ("coming Wednesday", datetime(2027, 3, 10)),
        ("next week", datetime(2027, 3, 10)),
        ("last month", datetime(2027, 2, 3)),
        ("next year", datetime(2028, 3, 3)),
        ("March 5", datetime(2027, 3, 5)),
        ("Mar. 5th, 2029", datetime(2029, 3, 5)),
        ("5 March", datetime(2027, 3, 5)),
        ("the 21st of June 2026", datetime(2026, 6, 21)),
        ("Mon, Jan 4 2027", datetime(2027, 1, 4)),
        ("December 2027", datetime(2027, 12, 1)),
        ("2027-04-01", datetime(2027, 4, 1)),
        ("04/05/2027", datetime(2027, 4, 5)),
        ("4.5.2027", datetime(2027, 4, 5)),
        ("4/5/27", datetime(2027, 4, 5)),
        ("3 days ago", datetime(2027, 2, 28)),
        ("in two weeks", datetime(2027, 3, 17)),
        ("a month from now", datetime(2027, 4, 3)),
        ("in 1 year", datetime(2028, 3, 3)),
    ],
)
def test_dates(text, expected):
    m = one(text)
    assert m.start == expected
    assert m.has_time is False
    assert m.end is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("now", REF),
        ("5pm", datetime(2027, 3, 3, 17)),
        ("at 5:30 a.m.", datetime(2027, 3, 3, 5, 30)),
        ("12am", datetime(2027, 3, 3, 0)),
        ("12pm", datetime(2027, 3, 3, 12)),
        ("17:45", datetime(2027, 3, 3, 17, 45)),
        ("noon", datetime(2027, 3, 3, 12)),
        ("midnight", datetime(2027, 3, 3, 0)),
        ("7 o'clock", datetime(2027, 3, 3, 7)),
        ("tomorrow at 1pm", datetime(2027, 3, 4, 13)),
        ("1pm tomorrow", datetime(2027, 3, 4, 13)),
        ("noon tomorrow", datetime(2027, 3, 4, 12)),
        ("Friday at 3:30pm", datetime(2027, 3, 5, 15, 30)),
        ("3pm on Friday", datetime(2027, 3, 5, 15)),
        ("March 5 at 9:15", datetime(2027, 3, 5, 9, 15)),
        ("tomorrow morning", datetime(2027, 3, 4, 9)),
        ("friday evening", datetime(2027, 3, 5, 18)),
        ("tomorrow in the afternoon", datetime(2027, 3, 4, 15)),
        ("tonight", datetime(2027, 3, 3, 20)),
        ("tonight at 9pm", datetime(2027, 3, 3, 21)),
        ("last night", datetime(2027, 3, 2, 20)),
        ("this morning", datetime(2027, 3, 3, 9)),
        ("in 2 hours", datetime(2027, 3, 3, 12)),
        ("in 1.5 hours", datetime(2027, 3, 3, 11, 30)),
        ("in half an hour", datetime(2027, 3, 3, 10, 30)),
        ("in 2 hours and 15 minutes", datetime(2027, 3, 3, 12, 15)),
        ("in 1 day, 2 hours", datetime(2027, 3, 4, 12)),
        ("45 mins ago", datetime(2027, 3, 3, 9, 15)),
        ("a couple of hours later", datetime(2027, 3, 3, 12)),
        ("in 3 days at 5pm", datetime(2027, 3, 6, 17)),
        ("2027-04-01 09:30", datetime(2027, 4, 1, 9, 30)),
    ],
)
def test_times(text, expected):
    m = one(text)
    assert m.start == expected
    assert m.has_time is True


def test_iso_with_timezone():
    m = one("due 2027-04-01T09:00:00Z")
    assert m.start == datetime(2027, 4, 1, 9, tzinfo=timezone.utc)
    m = one("2027-04-01T09:00+05:00")
    assert m.start.utcoffset() == timedelta(hours=5)


def test_positions_point_back_into_text():
    text = "Ping me tomorrow at 5pm, or else March 9th works."
    found = parse(text, REF)
    assert [m.text for m in found] == ["tomorrow at 5pm", "March 9th"]
    for m in found:
        assert text[m.index:m.end_index] == m.text


@pytest.mark.parametrize(
    "text, start, end",
    [
        ("March 5-7", datetime(2027, 3, 5), datetime(2027, 3, 7)),
        ("5 to 8 April", datetime(2027, 4, 5), datetime(2027, 4, 8)),
        ("from March 5 to March 8, 2027", datetime(2027, 3, 5), datetime(2027, 3, 8)),
        ("Monday - Friday", datetime(2027, 3, 8), datetime(2027, 3, 5) + timedelta(days=7)),
        ("Friday 3-5pm", datetime(2027, 3, 5, 15), datetime(2027, 3, 5, 17)),
        ("11-1pm", datetime(2027, 3, 3, 11), datetime(2027, 3, 3, 13)),
        ("tomorrow from 9am to 11:30am", datetime(2027, 3, 4, 9), datetime(2027, 3, 4, 11, 30)),
        ("between 3pm and 5pm on Friday", datetime(2027, 3, 5, 15), datetime(2027, 3, 5, 17)),
        ("10pm to 2am", datetime(2027, 3, 3, 22), datetime(2027, 3, 4, 2)),
        ("Dec 30 - Jan 2", datetime(2026, 12, 30), datetime(2027, 1, 2)),
        ("March 5 to March 8, 2029", datetime(2029, 3, 5), datetime(2029, 3, 8)),
        ("Dec 30 to Jan 2, 2029", datetime(2028, 12, 30), datetime(2029, 1, 2)),
    ],
)
def test_ranges(text, start, end):
    m = one(text)
    assert (m.start, m.end) == (start, end)


@pytest.mark.parametrize(
    "text",
    [
        "I may go there",
        "march forward",
        "1/2 cup of sugar",
        "version 1.2.3",
        "version 1.2.33",
        "pi is 3.14",
        "the morning was cold",
        "it costs 5.10",
        "I have 3 days",
        "the cat sat on the mat",
        "room 12-05",
        "",
    ],
)
def test_no_false_positives(text):
    assert parse(text, REF) == []


def test_dayfirst():
    assert one("04/05/2027", dayfirst=True).start == datetime(2027, 5, 4)
    # 25 can only be a day
    assert one("25/12/2027").start == datetime(2027, 12, 25)


def test_year_guess_nearest_and_future():
    ref = datetime(2027, 12, 20)
    assert parse_date("Jan 3", ref) == datetime(2028, 1, 3)
    assert parse_date("Dec 1", ref) == datetime(2027, 12, 1)
    assert parse_date("Dec 1", ref, prefer_future=True) == datetime(2028, 12, 1)


def test_prefer_future_time():
    assert parse_date("9am", REF) == datetime(2027, 3, 3, 9)
    assert parse_date("9am", REF, prefer_future=True) == datetime(2027, 3, 4, 9)


def test_invalid_dates_are_skipped():
    assert parse("February 30", REF) == []
    assert parse("2027-13-01", REF) == []
    assert parse("25:61", REF) == []
    assert parse("13pm", REF) == []


def test_month_end_clamping():
    ref = datetime(2027, 1, 31)
    assert parse_date("in 1 month", ref) == datetime(2027, 2, 28)


def test_huge_durations_are_skipped():
    assert parse("in 99999 years", REF) == []
    assert parse("in 999999999999 days", REF) == []


def test_parse_date_none():
    assert parse_date("nothing here", REF) is None


def test_default_ref_is_now():
    m = parse("today")[0]
    assert m.start.date() == datetime.now().date()


def test_many_in_one_text():
    text = (
        "Kickoff is next Monday at 10am. Reviews run March 15-17. "
        "The report was due 2 days ago; the demo is in 3 hours."
    )
    got = [(m.text, m.start) for m in parse(text, REF)]
    assert got == [
        ("next Monday at 10am", datetime(2027, 3, 8, 10)),
        ("March 15-17", datetime(2027, 3, 15)),
        ("2 days ago", datetime(2027, 3, 1)),
        ("in 3 hours", datetime(2027, 3, 3, 13)),
    ]


def test_match_is_frozen():
    m = one("today")
    assert isinstance(m, DateMatch)
    with pytest.raises(Exception):
        m.text = "x"  # type: ignore[misc]


def test_random_text_never_crashes():
    import random

    words = [
        "next", "last", "Friday", "March", "5th", "2027", "at", "5pm", "in", "2", "hours",
        "ago", "-", "to", "tomorrow", "noon", "12:30", "04/05/2027", "the", "of", "morning",
        "between", "and", "3-5pm", "a", "few", "days", "x", "1.5", "o'clock", ",", "on",
    ]
    rng = random.Random(7)
    for _ in range(3000):
        text = " ".join(rng.choice(words) for _ in range(rng.randint(1, 12)))
        for m in parse(text, REF):
            assert text[m.index:m.end_index] == m.text
            assert m.end is None or m.end >= m.start


def test_backwards_range_is_split():
    found = parse("noon - 04/05/2027", REF)
    assert [m.text for m in found] == ["noon", "04/05/2027"]


def test_mixed_timezones_do_not_crash():
    found = parse("2027-04-01T09:00Z to tomorrow", REF)
    assert [m.text for m in found] == ["2027-04-01T09:00Z", "tomorrow"]
