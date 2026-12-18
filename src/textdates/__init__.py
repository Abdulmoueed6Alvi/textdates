"""textdates: find natural-language dates in text, with their positions.

    >>> from datetime import datetime
    >>> from textdates import parse
    >>> ref = datetime(2027, 3, 3, 10, 0)   # a Wednesday
    >>> [(m.text, m.index, m.start) for m in parse("Lunch tomorrow at 1pm?", ref)]
    [('tomorrow at 1pm', 6, datetime.datetime(2027, 3, 4, 13, 0))]
"""

from ._core import DateMatch, parse, parse_date

__all__ = ["DateMatch", "parse", "parse_date"]
__version__ = "0.1.0"
