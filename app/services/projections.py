"""Is a goal on track? Based on the average saving rate over recent months."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from enum import StrEnum

from .timeseries import Point, value_on

AVG_MONTH_DAYS = 30.4375
LOOKBACK_DAYS = 182  # rate is measured over (up to) the last six months
MIN_SPAN_DAYS = 14  # less history than this is too noisy to project from
MAX_PROJECTION_DAYS = 100 * 365


class Status(StrEnum):
    REACHED = "reached"
    ON_TRACK = "on_track"
    BEHIND = "behind"
    NO_DEADLINE = "no_deadline"
    NEEDS_DATA = "needs_data"


@dataclass(frozen=True)
class Projection:
    status: Status
    current_pence: int
    daily_rate: float | None  # pence per day over the lookback window
    eta: dt.date | None  # when the target is reached at the current rate
    required_monthly_pence: int | None  # saving per month needed to hit target_date

    @property
    def monthly_rate_pence(self) -> int | None:
        return None if self.daily_rate is None else round(self.daily_rate * AVG_MONTH_DAYS)


def saving_rate(points: list[Point], today: dt.date) -> float | None:
    if len(points) < 2:
        return None
    window_start = max(points[0].day, today - dt.timedelta(days=LOOKBACK_DAYS))
    span = (today - window_start).days
    if span < MIN_SPAN_DAYS:
        return None
    return (value_on(points, today) - value_on(points, window_start)) / span


def project(
    points: list[Point], target_pence: int, target_date: dt.date | None, today: dt.date
) -> Projection:
    current = value_on(points, today)
    rate = saving_rate(points, today)
    remaining = target_pence - current

    eta = None
    if remaining > 0 and rate and rate > 0:
        days = math.ceil(remaining / rate)
        if days <= MAX_PROJECTION_DAYS:
            eta = today + dt.timedelta(days=days)

    required = None
    if target_date and remaining > 0:
        months_left = max((target_date - today).days / AVG_MONTH_DAYS, 1)
        required = math.ceil(remaining / months_left)

    if remaining <= 0:
        status = Status.REACHED
    elif target_date is None:
        status = Status.NO_DEADLINE
    elif target_date < today:
        status = Status.BEHIND
    elif rate is None:
        status = Status.NEEDS_DATA
    elif eta is not None and eta <= target_date:
        status = Status.ON_TRACK
    else:
        status = Status.BEHIND

    return Projection(status, current, rate, eta, required)
