"""Assemble what the pages need from the database: goal progress, pot summaries, chart data."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import KIND_SECTIONS, KIND_SLOTS, POT_KINDS, Debt, Goal, GoalPot, Pot, PotUpdate
from .allocation import allocate
from .debts import DebtBook, active_debts, load_debt_points
from .projections import Projection, Status, project
from .timeseries import Point, daily_balances, month_ends, monthly_changes, value_on

STALE_AFTER_DAYS = 35
MAX_POT_SERIES = 8  # categorical palette size; extra pots fold into "Other"
MAX_PROJECTION_YEARS = 10


def load_pot_points(session: Session, pot_ids: list[int] | None = None) -> dict[int, list[Point]]:
    q = select(PotUpdate.pot_id, PotUpdate.recorded_at, PotUpdate.balance_pence).where(
        PotUpdate.deleted_at.is_(None)
    )
    if pot_ids is not None:
        q = q.where(PotUpdate.pot_id.in_(pot_ids))
    raw: dict[int, list[tuple[dt.datetime, int]]] = defaultdict(list)
    for pot_id, when, pence in session.execute(q):
        raw[pot_id].append((when, pence))
    return {pot_id: daily_balances(snaps) for pot_id, snaps in raw.items()}


# ---------------------------------------------------------------- allocation


def allocation_goals(session: Session, include: Goal | None = None) -> list[Goal]:
    """Goals that share out pot balances: every active goal, plus `include` if it's archived."""
    goals = list(
        session.scalars(
            select(Goal)
            .where(Goal.archived.is_(False))
            .options(selectinload(Goal.pot_links).selectinload(GoalPot.pot))
            .order_by(Goal.id)
        )
    )
    if include is not None and include not in goals:
        goals.append(include)
    return goals


def build_planner(
    session: Session,
    pot_points: dict[int, list[Point]] | None = None,
    include_goal: Goal | None = None,
    include_debt: Debt | None = None,
) -> tuple[Allocator, DebtBook]:
    """The goal allocator and the debt book, wired together, for every active goal and debt."""
    pot_points = load_pot_points(session) if pot_points is None else pot_points
    book = DebtBook(
        active_debts(session, include=include_debt), load_debt_points(session), pot_points
    )
    goals = allocation_goals(session, include=include_goal)
    return Allocator(goals, pot_points, book), book


class Allocator:
    """Works out how pot balances are split across goals on any given day.

    Money a debt has claimed (see services/debts.py) is taken out first, so it isn't counted twice.
    """

    def __init__(
        self,
        goals: Sequence[Goal],
        pot_points: dict[int, list[Point]],
        book: DebtBook | None = None,
    ):
        self.goals = list(goals)
        self.pot_points = pot_points
        self.book = book
        self.goal_pots = {g.id: sorted(link.pot_id for link in g.pot_links) for g in goals}
        self.targets = {g.id: g.target_pence for g in goals}
        self.priorities = {g.id: g.priority for g in goals}
        self.linked_pots = sorted({p for pots in self.goal_pots.values() for p in pots})
        self._cache: dict[dt.date, dict[tuple[int, int], int]] = {}

    def at(self, day: dt.date) -> dict[tuple[int, int], int]:
        if day not in self._cache:
            reserved = self.book.reserved(day) if self.book else {}
            balances = {
                p: max(0, value_on(self.pot_points.get(p, []), day) - reserved.get(p, 0))
                for p in self.linked_pots
            }
            self._cache[day] = allocate(balances, self.goal_pots, self.targets, self.priorities)
        return self._cache[day]

    def goal_value(self, goal_id: int, day: dt.date) -> int:
        split = self.at(day)
        return sum(split.get((goal_id, p), 0) for p in self.goal_pots.get(goal_id, []))

    def pot_shares(self, pot_id: int, day: dt.date) -> dict[int, int]:
        return {g: share for (g, p), share in self.at(day).items() if p == pot_id}

    def goals_sharing(self, pot_id: int) -> list[int]:
        return [g for g, pots in self.goal_pots.items() if pot_id in pots]

    def goal_history(self, goal_id: int) -> list[Point]:
        """The goal's value on every day it could have changed, from its first logged balance.

        Other goals' pots matter too: a shared pot's split moves when their balances move.
        """
        own = self.goal_pots.get(goal_id, [])
        own_days = {pt.day for p in own for pt in self.pot_points.get(p, [])}
        if not own_days:
            return []
        start = min(own_days)
        candidates = {pt.day for p in self.linked_pots for pt in self.pot_points.get(p, [])}
        if self.book:  # a debt balance changing changes how much of a pot is free for goals
            candidates |= self.book.change_days()
        days = sorted(d for d in candidates if d >= start)
        points: list[Point] = []
        for day in days:
            value = self.goal_value(goal_id, day)
            if day in own_days or not points or value != points[-1].pence:
                points.append(Point(day, value))
        return points


# ---------------------------------------------------------------- goals


@dataclass
class LinkView:
    pot: Pot
    balance_pence: int
    share_pence: int
    shared_with: int  # number of other goals this pot also funds


@dataclass
class GoalView:
    goal: Goal
    links: list[LinkView]
    points: list[Point]
    projection: Projection

    @property
    def current_pence(self) -> int:
        return self.projection.current_pence

    @property
    def progress(self) -> float:
        if self.goal.target_pence <= 0:
            return 1.0
        return max(0.0, min(self.current_pence / self.goal.target_pence, 1.0))

    @property
    def remaining_pence(self) -> int:
        return max(self.goal.target_pence - self.current_pence, 0)


def build_goal_view(goal: Goal, alloc: Allocator, today: dt.date) -> GoalView:
    split = alloc.at(today)
    links = [
        LinkView(
            link.pot,
            value_on(alloc.pot_points.get(link.pot_id, []), today),
            split.get((goal.id, link.pot_id), 0),
            len(alloc.goals_sharing(link.pot_id)) - 1,
        )
        for link in goal.pot_links
    ]
    points = alloc.goal_history(goal.id)
    return GoalView(
        goal, links, points, project(points, goal.target_pence, goal.target_date, today)
    )


def goal_sort_key(view: GoalView):
    return (
        view.projection.status == Status.REACHED,
        view.goal.priority,
        view.goal.target_date or dt.date.max,
        view.goal.name.lower(),
    )


def goal_chart_data(view: GoalView, alloc: Allocator, today: dt.date) -> dict:
    goal, proj = view.goal, view.projection
    pts = view.points
    line = [[p.day.isoformat(), p.pence] for p in pts]
    extended = bool(pts) and pts[-1].day < today
    if extended:  # carry the latest value to today so the line meets "now"
        line.append([today.isoformat(), view.current_pence])

    ideal = None
    if goal.target_date and goal.target_date > goal.start_date:
        ideal = [
            [goal.start_date.isoformat(), value_on(pts, goal.start_date)],
            [goal.target_date.isoformat(), goal.target_pence],
        ]

    projection = None
    if proj.status != Status.REACHED and proj.daily_rate and proj.daily_rate > 0 and pts:
        horizon = today + dt.timedelta(days=365 * MAX_PROJECTION_YEARS)
        end = min(proj.eta or horizon, horizon)
        end_value = min(
            round(view.current_pence + proj.daily_rate * (end - today).days), goal.target_pence
        )
        projection = [[today.isoformat(), view.current_pence], [end.isoformat(), end_value]]

    # Month-end amount each pot contributed (only meaningful with 2+ pots).
    by_pot = None
    if len(view.links) >= 2 and pts:
        ends = month_ends(pts[0].day, today)
        series = [
            {
                "name": lv.pot.name,
                "values": [alloc.at(d).get((goal.id, lv.pot.id), 0) for d in ends],
            }
            for lv in view.links
        ]
        if len(series) > MAX_POT_SERIES:
            keep, rest = series[: MAX_POT_SERIES - 1], series[MAX_POT_SERIES - 1 :]
            other = [sum(s["values"][i] for s in rest) for i in range(len(ends))]
            series = [*keep, {"name": "Other", "values": other}]
        by_pot = {"months": [d.isoformat() for d in ends], "series": series}

    changes = monthly_changes(pts, today)
    return {
        "points": line,
        "extendedToToday": extended,
        "target": goal.target_pence,
        "ideal": ideal,
        "projection": projection,
        "byPot": by_pot,
        "monthly": {
            "months": [d.isoformat() for d, _ in changes],
            "values": [v for _, v in changes],
        },
    }


# ---------------------------------------------------------------- pots


@dataclass
class PotSummary:
    pot: Pot
    points: list[Point]
    balance_pence: int
    last_day: dt.date | None
    days_since_update: int | None

    @property
    def stale(self) -> bool:
        return self.days_since_update is None or self.days_since_update > STALE_AFTER_DAYS


def pot_summary(pot: Pot, points: list[Point], today: dt.date) -> PotSummary:
    last = points[-1].day if points else None
    return PotSummary(
        pot,
        points,
        value_on(points, today),
        last,
        (today - last).days if last else None,
    )


def balance_by_kind(summaries: list[PotSummary]) -> list[dict]:
    """Totals per pot type in a fixed order, so each type always gets the same colour."""
    total = sum(s.balance_pence for s in summaries)
    out = []
    for kind in POT_KINDS:
        label, slot = KIND_SECTIONS[kind], KIND_SLOTS[kind]
        pence = sum(s.balance_pence for s in summaries if s.pot.kind == kind)
        if pence > 0 and total > 0:
            share = pence / total
            out.append(
                {
                    "kind": kind,
                    "label": label,
                    "slot": slot,
                    "pence": pence,
                    "share": share,
                    "share_label": f"{share * 100:.0f}%",
                }
            )
    return out


def pot_chart_data(summary: PotSummary, today: dt.date) -> dict:
    pts = summary.points
    line = [[p.day.isoformat(), p.pence] for p in pts]
    extended = bool(pts) and pts[-1].day < today
    if extended:
        line.append([today.isoformat(), summary.balance_pence])
    return {"points": line, "extendedToToday": extended}
