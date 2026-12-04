"""Debts: what's owed, what's set aside in pots against it, and how fast it's coming down.

A pot linked to a debt is reserved for it: the debt has first claim on the pot's balance (up to
what's owed), and only the rest of the pot can fund goals. The "true debt" is what's owed minus
what's set aside.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Debt, DebtPot, DebtUpdate, Pot
from .projections import AVG_MONTH_DAYS, saving_rate
from .timeseries import Point, daily_balances, monthly_changes, value_on

MAX_PROJECTION_DAYS = 100 * 365


def active_debts(session: Session, include: Debt | None = None) -> list[Debt]:
    debts = list(
        session.scalars(
            select(Debt)
            .where(Debt.archived.is_(False))
            .options(
                selectinload(Debt.owners),
                selectinload(Debt.pot_links).selectinload(DebtPot.pot),
            )
            .order_by(Debt.name)
        )
    )
    if include is not None and include not in debts:
        debts.append(include)
    return debts


def load_debt_points(session: Session) -> dict[int, list[Point]]:
    q = select(DebtUpdate.debt_id, DebtUpdate.recorded_at, DebtUpdate.balance_pence).where(
        DebtUpdate.deleted_at.is_(None)
    )
    raw: dict[int, list[tuple[dt.datetime, int]]] = defaultdict(list)
    for debt_id, when, pence in session.execute(q):
        raw[debt_id].append((when, pence))
    return {debt_id: daily_balances(snaps) for debt_id, snaps in raw.items()}


class DebtBook:
    """How much of each linked pot is set aside against each debt, on any day."""

    def __init__(
        self,
        debts: Sequence[Debt],
        debt_points: dict[int, list[Point]],
        pot_points: dict[int, list[Point]],
    ):
        self.debts = list(debts)
        self.debt_points = debt_points
        self.pot_points = pot_points
        self.debt_pots = {d.id: sorted(link.pot_id for link in d.pot_links) for d in debts}
        self._cache: dict[dt.date, dict[tuple[int, int], int]] = {}

    def owed(self, debt_id: int, day: dt.date) -> int:
        return value_on(self.debt_points.get(debt_id, []), day)

    def covered(self, day: dt.date) -> dict[tuple[int, int], int]:
        """{(debt_id, pot_id): pence set aside}. Pots fill a debt in order, never beyond it."""
        if day not in self._cache:
            out: dict[tuple[int, int], int] = {}
            for debt_id, pots in self.debt_pots.items():
                need = self.owed(debt_id, day)
                for pot_id in pots:
                    take = max(0, min(value_on(self.pot_points.get(pot_id, []), day), need))
                    out[(debt_id, pot_id)] = take
                    need -= take
            self._cache[day] = out
        return self._cache[day]

    def reserved(self, day: dt.date) -> dict[int, int]:
        """Pence of each pot that's spoken for by a debt (so goals can't count it too)."""
        out: dict[int, int] = defaultdict(int)
        for (_, pot_id), pence in self.covered(day).items():
            out[pot_id] += pence
        return out

    def debt_for_pot(self, pot_id: int) -> Debt | None:
        return next((d for d in self.debts if pot_id in self.debt_pots[d.id]), None)

    def covered_total(self, debt_id: int, day: dt.date) -> int:
        return sum(pence for (d, _), pence in self.covered(day).items() if d == debt_id)

    def true_debt(self, debt_id: int, day: dt.date) -> int:
        return self.owed(debt_id, day) - self.covered_total(debt_id, day)

    def change_days(self) -> set[dt.date]:
        days = {pt.day for pts in self.debt_points.values() for pt in pts}
        for pots in self.debt_pots.values():
            days |= {pt.day for p in pots for pt in self.pot_points.get(p, [])}
        return days

    def true_debt_history(self, debt_id: int) -> list[Point]:
        own = self.debt_points.get(debt_id, [])
        if not own:
            return []
        pots = self.debt_pots.get(debt_id, [])
        days = {pt.day for pt in own} | {pt.day for p in pots for pt in self.pot_points.get(p, [])}
        return [Point(d, self.true_debt(debt_id, d)) for d in sorted(days) if d >= own[0].day]


@dataclass
class DebtLink:
    pot: Pot
    balance_pence: int
    covered_pence: int


@dataclass
class DebtView:
    debt: Debt
    owed_points: list[Point]
    true_points: list[Point]
    owed_pence: int
    covered_pence: int
    links: list[DebtLink]
    daily_change: float | None  # pence/day in the true debt; negative = going down
    clear_date: dt.date | None
    status: str

    @property
    def true_pence(self) -> int:
        return self.owed_pence - self.covered_pence

    @property
    def peak_pence(self) -> int:
        return max((p.pence for p in self.true_points), default=0)

    @property
    def baseline_pence(self) -> int:
        """What progress is measured from: the starting amount if given, else the highest point."""
        return self.debt.original_pence or self.peak_pence

    @property
    def progress(self) -> float:
        """Share of the baseline that's been cleared (paid off or set aside)."""
        if self.baseline_pence <= 0:
            return 1.0 if self.owed_points else 0.0
        return max(0.0, min(1 - self.true_pence / self.baseline_pence, 1.0))

    @property
    def paid_off_pence(self) -> int | None:
        """How much has been repaid since the debt started (None without a starting amount)."""
        if not self.debt.original_pence or not self.owed_points:
            return None
        return max(self.debt.original_pence - self.owed_pence, 0)

    @property
    def monthly_paydown_pence(self) -> int | None:
        if self.daily_change is None:
            return None
        return round(-self.daily_change * AVG_MONTH_DAYS)

    @property
    def last_update(self) -> dt.date | None:
        return self.owed_points[-1].day if self.owed_points else None


def build_debt_view(debt: Debt, book: DebtBook, today: dt.date) -> DebtView:
    owed_points = book.debt_points.get(debt.id, [])
    true_points = book.true_debt_history(debt.id)
    owed = book.owed(debt.id, today)
    covered = book.covered_total(debt.id, today)
    split = book.covered(today)
    links = [
        DebtLink(
            link.pot,
            value_on(book.pot_points.get(link.pot_id, []), today),
            split.get((debt.id, link.pot_id), 0),
        )
        for link in debt.pot_links
    ]
    true = owed - covered
    rate = saving_rate(true_points, today)

    clear_date = None
    if true > 0 and rate is not None and rate < 0:
        days = math.ceil(true / -rate)
        if days <= MAX_PROJECTION_DAYS:
            clear_date = today + dt.timedelta(days=days)

    deadline = next_deadline(debt, today)
    if not owed_points:
        status = "needs_data"
    elif owed == 0:
        status = "paid_off"
    elif true <= 0:
        status = "covered"
    elif deadline and deadline >= today:
        status = "clearing" if clear_date and clear_date <= deadline else "at_risk"
    elif rate is None:
        status = "needs_data"
    elif rate < 0:
        status = "reducing"
    else:
        status = "not_reducing"
    return DebtView(debt, owed_points, true_points, owed, covered, links, rate, clear_date, status)


def next_deadline(debt: Debt, today: dt.date) -> dt.date | None:
    """The soonest date still to come that the debt should be cleared by: a 0% deal ending, or the
    debt's end date."""
    upcoming = [d for d in (debt.interest_free_until, debt.ends_on) if d and d >= today]
    return min(upcoming, default=None)


def debt_chart_data(view: DebtView, today: dt.date) -> dict:
    def line(points: list[Point], current: int) -> list:
        out = [[p.day.isoformat(), p.pence] for p in points]
        if points and points[-1].day < today:
            out.append([today.isoformat(), current])
        return out

    start = None
    d = view.debt
    if d.original_pence and d.started_on and view.owed_points:
        first = view.owed_points[0]
        if d.started_on < first.day:
            start = [
                [d.started_on.isoformat(), d.original_pence],
                [first.day.isoformat(), first.pence],
            ]

    projection = None
    if view.clear_date:
        projection = [[today.isoformat(), view.true_pence], [view.clear_date.isoformat(), 0]]
    changes = monthly_changes(view.true_points, today)
    return {
        "owed": line(view.owed_points, view.owed_pence),
        "trueDebt": line(view.true_points, view.true_pence) if view.links else None,
        "extendedToToday": bool(view.owed_points) and view.owed_points[-1].day < today,
        "projection": projection,
        "interestFreeUntil": (
            view.debt.interest_free_until.isoformat() if view.debt.interest_free_until else None
        ),
        "endsOn": view.debt.ends_on.isoformat() if view.debt.ends_on else None,
        # Dashed line from the starting amount to the first logged balance.
        "start": start,
        "monthly": {
            "months": [d.isoformat() for d, _ in changes],
            "values": [v for _, v in changes],
        },
    }
