# textdates

Find natural-language dates in any text, and get back **where** each one was found.

```python
from datetime import datetime
from textdates import parse

ref = datetime(2027, 3, 3, 10, 0)  # a Wednesday; leave it out to use "now"
for m in parse("Can we meet tomorrow at 5pm, or next Friday morning?", ref):
    print(m.index, repr(m.text), m.start)

# 12 'tomorrow at 5pm' 2027-03-04 17:00:00
# 32 'next Friday morning' 2027-03-12 09:00:00
```

Python already has good parsers for a string that *is* a date. Pulling dates *out of* a sentence is harder:
`dateparser.search` says itself that its search is limited, and neither it nor `datefinder` tells you where in the text
each date was. JavaScript has had this for years with chrono-node. `textdates` brings the same idea to Python:

- Every match carries `index` and `end_index`, so you can highlight, replace or link it.
- Ranges come back as one match with `start` and `end` ("March 5-7", "3-5pm", "Monday to Friday").
- Pure Python, no dependencies, Python 3.8+, fully typed.

## Install

```
pip install textdates
```

## What it understands

| Kind | Examples |
| --- | --- |
| Casual | `now`, `today`, `tonight`, `tomorrow`, `yesterday`, `the day after tomorrow`, `last night`, `this morning` |
| Weekdays | `Friday`, `on Wed`, `next Monday`, `last Friday`, `this Thursday`, `coming Tuesday` |
| Month names | `March 5`, `Mar. 5th, 2029`, `5 March`, `the 21st of June 2026`, `Mon, Jan 4 2027`, `December 2027` |
| Numeric | `2027-04-01`, `2027-04-01T09:30:00Z`, `04/05/2027`, `4/5/27`, `4.5.2027` |
| Times | `5pm`, `5:30 a.m.`, `17:45`, `noon`, `midnight`, `7 o'clock`, `tomorrow morning`, `Friday evening` |
| Durations | `in 2 hours`, `in half an hour`, `in 2 hours and 15 minutes`, `3 days ago`, `a month from now`, `a couple of hours later` |
| Relative | `next week`, `last month`, `next year` |
| Ranges | `March 5-7`, `5 to 8 April`, `Friday 3-5pm`, `tomorrow from 9am to 11:30am`, `between 3pm and 5pm on Friday`, `Dec 30 - Jan 2` |

## API

### `parse(text, ref=None, *, dayfirst=False, prefer_future=False) -> list[DateMatch]`

- `ref`: the moment words like "tomorrow" are counted from. Defaults to `datetime.now()`.
- `dayfirst`: read `05/03/2027` as 5 March instead of May 3. A first number above 12 is always read as the day.
- `prefer_future`: for a date without a year, or a time without a date, choose the next one instead of the nearest one.

### `parse_date(text, ref=None, **options) -> datetime | None`

The `start` of the first match, or `None`.

### `DateMatch`

| Field | Meaning |
| --- | --- |
| `text` | The matched part of the input |
| `index`, `end_index` | Its position: `input[index:end_index] == text` |
| `start` | The `datetime` it refers to |
| `end` | The end of a range, otherwise `None` |
| `has_time` | `False` when only a day was given; `start` is then at midnight |

## Rules worth knowing

- A weekday on its own ("Friday", "on Friday", "this Friday") is the next one, today included.
- "next Friday" is the Friday of next week (weeks start on Monday). "last Friday" is the most recent one before today.
- A date without a year gets the year that puts it nearest to `ref`, unless `prefer_future=True`.
- Parts of the day: morning 9:00, afternoon 15:00, evening 18:00, night and tonight 20:00. They only count next to a day ("tomorrow morning"), so "the morning was cold" finds nothing.
- Durations of a day or more give a day ("3 days ago"). Durations with hours, minutes or seconds give an exact time ("in 2 hours").
- An ISO date with `Z` or an offset gives a timezone-aware `datetime`. Everything else is naive, like `ref`.
- English only for now.

## License

MIT, by Abdul Moueed Alvi.
