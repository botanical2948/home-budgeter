"""Pure functions for turning balance snapshots into series over time.

A pot's balance is treated as unchanged between updates (carried forward from
the latest snapshot on or before a day), and as zero before its first update.
"""

from __future__ import annotations

import calendar
import datetime as dt
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Point:
    day: dt.date
    pence: int


def daily_balances(snapshots: Iterable[tuple[dt.datetime, int]]) -> list[Point]:
    """One point per day (the latest snapshot that day wins), oldest first."""
    by_day: dict[dt.date, int] = {}
    for when, pence in sorted(snapshots, key=lambda s: s[0]):
        by_day[when.date()] = pence
    return [Point(d, p) for d, p in sorted(by_day.items())]


def value_on(points: list[Point], day: dt.date) -> int:
    i = bisect_right(points, day, key=lambda p: p.day)
    return points[i - 1].pence if i else 0


def month_end(year: int, month: int) -> dt.date:
    return dt.date(year, month, calendar.monthrange(year, month)[1])


def month_ends(start: dt.date, end: dt.date) -> list[dt.date]:
    """Last day of every month from start's month to end's month (the final one capped at end)."""
    out: list[dt.date] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(min(month_end(y, m), end))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def monthly_changes(points: list[Point], end: dt.date) -> list[tuple[dt.date, int]]:
    """Change in value over each month after the first tracked month."""
    if not points:
        return []
    ends = month_ends(points[0].day, end)
    values = [value_on(points, d) for d in ends]
    return [(ends[i], values[i] - values[i - 1]) for i in range(1, len(ends))]
