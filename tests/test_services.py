import datetime as dt

import pytest

from app.money import format_gbp, parse_pounds, pence_to_input
from app.services.allocation import allocate, water_fill
from app.services.projections import Status, project
from app.services.timeseries import (
    Point,
    daily_balances,
    month_ends,
    monthly_changes,
    value_on,
)

D = dt.date


@pytest.mark.parametrize(
    ("text", "pence"),
    [("1234.56", 123456), ("£1,234.5", 123450), (" 10 ", 1000), ("0.005", 1), ("-5", -500)],
)
def test_parse_pounds(text, pence):
    assert parse_pounds(text) == pence


@pytest.mark.parametrize("bad", ["", "abc", "1.2.3", "nan", "inf"])
def test_parse_pounds_rejects(bad):
    with pytest.raises(ValueError):
        parse_pounds(bad)


def test_formatting():
    assert format_gbp(123456) == "£1,234.56"
    assert format_gbp(-5) == "-£0.05"
    assert format_gbp(123456, decimals=False) == "£1,235"
    assert pence_to_input(123456) == "1234.56"


def test_daily_balances_keeps_latest_per_day():
    pts = daily_balances(
        [
            (dt.datetime(2026, 1, 2, 18), 300),
            (dt.datetime(2026, 1, 1, 9), 100),
            (dt.datetime(2026, 1, 2, 9), 200),
        ]
    )
    assert pts == [Point(D(2026, 1, 1), 100), Point(D(2026, 1, 2), 300)]


def test_value_on_carries_forward():
    pts = [Point(D(2026, 1, 10), 100), Point(D(2026, 2, 10), 200)]
    assert value_on(pts, D(2026, 1, 1)) == 0
    assert value_on(pts, D(2026, 1, 10)) == 100
    assert value_on(pts, D(2026, 2, 9)) == 100
    assert value_on(pts, D(2030, 1, 1)) == 200


def test_water_fill_fills_everyone_when_possible():
    assert water_fill(10_000, [3_000, 4_000]) == [3_000, 4_000]  # surplus 3,000 left over


def test_water_fill_shares_equally_when_short():
    assert water_fill(6_000, [5_000, 8_000]) == [3_000, 3_000]


def test_water_fill_passes_on_what_a_goal_cannot_use():
    assert water_fill(9_000, [1_000, 20_000, 20_000]) == [1_000, 4_000, 4_000]


def test_water_fill_pennies_and_edge_cases():
    assert water_fill(100, [1_000, 1_000, 1_000]) == [33, 33, 34]  # spare penny goes last
    assert sum(water_fill(100, [1_000, 1_000, 1_000])) == 100
    assert water_fill(0, [5, 5]) == [0, 0]
    assert water_fill(50, []) == []


def test_allocate_applies_dedicated_pots_before_shared_ones():
    # Goal 1 (target 10k): saver (6k, only goal 1) + ISA. Goal 2 (target 20k): ISA only.
    split = allocate({1: 6_000, 2: 10_000}, {1: [1, 2], 2: [2]}, {1: 10_000, 2: 20_000})
    assert split[(1, 1)] == 6_000
    # Goal 1 still needs 4k, goal 2 needs 20k: equal split would be 5k each, goal 1 caps at 4k.
    assert split[(1, 2)] == 4_000 and split[(2, 2)] == 6_000


def test_allocate_fills_higher_priority_first():
    # One saver (8k) funds an essential emergency fund (10k) and a nice-to-have holiday (3k).
    split = allocate({1: 8_000}, {1: [1], 2: [1]}, {1: 10_000, 2: 3_000}, {1: 1, 2: 3})
    assert split == {(1, 1): 8_000, (2, 1): 0}
    # Once the emergency fund is full, the rest cascades down.
    split = allocate({1: 12_000}, {1: [1], 2: [1]}, {1: 10_000, 2: 3_000}, {1: 1, 2: 3})
    assert split == {(1, 1): 10_000, (2, 1): 2_000}


def test_allocate_same_priority_still_shares_equally():
    split = allocate({1: 6_000}, {1: [1], 2: [1]}, {1: 5_000, 2: 8_000}, {1: 2, 2: 2})
    assert split == {(1, 1): 3_000, (2, 1): 3_000}


def test_allocate_priority_uses_dedicated_pot_before_shared():
    # Emergency (essential, 10k): saver 6k + ISA. House (important, 20k): ISA only.
    split = allocate(
        {1: 6_000, 2: 10_000}, {1: [1, 2], 2: [2]}, {1: 10_000, 2: 20_000}, {1: 1, 2: 2}
    )
    assert split[(1, 1)] == 6_000 and split[(1, 2)] == 4_000  # ISA tops up the emergency fund
    assert split[(2, 2)] == 6_000  # the house gets what's left of the ISA


def test_allocator_history_follows_shared_pot(tmp_path):
    from app.models import Goal, GoalPot
    from app.services.views import Allocator

    a = Goal(id=1, name="A", target_pence=1_000, start_date=D(2026, 1, 1))
    b = Goal(id=2, name="B", target_pence=10_000, start_date=D(2026, 1, 1))
    a.pot_links = [GoalPot(goal_id=1, pot_id=1)]
    b.pot_links = [GoalPot(goal_id=2, pot_id=1), GoalPot(goal_id=2, pot_id=2)]
    points = {
        1: [Point(D(2026, 1, 1), 1_000), Point(D(2026, 2, 1), 3_000)],
        2: [Point(D(2026, 1, 15), 500)],
    }
    alloc = Allocator([a, b], points)
    assert alloc.goal_history(1) == [Point(D(2026, 1, 1), 500), Point(D(2026, 2, 1), 1_000)]
    assert alloc.goal_history(2) == [
        Point(D(2026, 1, 1), 500),
        Point(D(2026, 1, 15), 1_000),  # B's own pot arrives; the shared split is unchanged
        Point(D(2026, 2, 1), 2_500),
    ]


def test_month_ends_and_changes():
    assert month_ends(D(2025, 11, 15), D(2026, 1, 20)) == [
        D(2025, 11, 30),
        D(2025, 12, 31),
        D(2026, 1, 20),
    ]
    pts = [Point(D(2025, 11, 15), 100), Point(D(2025, 12, 15), 250), Point(D(2026, 1, 10), 200)]
    assert monthly_changes(pts, D(2026, 1, 20)) == [(D(2025, 12, 31), 150), (D(2026, 1, 20), -50)]


def _linear(start: dt.date, days: int, per_day: int, start_value: int = 0):
    return [
        Point(start + dt.timedelta(d), start_value + d * per_day) for d in range(0, days + 1, 30)
    ]


def test_projection_on_track_and_behind():
    today = D(2026, 7, 1)
    pts = _linear(today - dt.timedelta(180), 180, per_day=100)  # ~£30/month, value £180 now
    on = project(pts, target_pence=30_000, target_date=today + dt.timedelta(200), today=today)
    assert on.status == Status.ON_TRACK
    assert on.eta == today + dt.timedelta(120)
    behind = project(pts, target_pence=30_000, target_date=today + dt.timedelta(60), today=today)
    assert behind.status == Status.BEHIND
    assert behind.required_monthly_pence > behind.monthly_rate_pence


def test_projection_edge_cases():
    today = D(2026, 7, 1)
    assert project([], 1000, None, today).status == Status.NO_DEADLINE
    one = [Point(today, 500)]
    assert project(one, 1000, today + dt.timedelta(100), today).status == Status.NEEDS_DATA
    assert project(one, 400, None, today).status == Status.REACHED
    assert project(one, 1000, today - dt.timedelta(1), today).status == Status.BEHIND
    falling = [Point(today - dt.timedelta(60), 900), Point(today, 600)]
    p = project(falling, 1000, today + dt.timedelta(100), today)
    assert p.status == Status.BEHIND and p.eta is None


def test_debt_book_covers_up_to_what_is_owed():
    from types import SimpleNamespace

    from app.services.debts import DebtBook

    debt = SimpleNamespace(id=1, pot_links=[SimpleNamespace(pot_id=10), SimpleNamespace(pot_id=11)])
    book = DebtBook(
        [debt],
        {1: [Point(D(2026, 1, 1), 3000), Point(D(2026, 3, 1), 1000)]},
        {10: [Point(D(2026, 1, 1), 2000)], 11: [Point(D(2026, 1, 1), 5000)]},
    )
    jan = D(2026, 1, 15)
    assert book.covered(jan) == {(1, 10): 2000, (1, 11): 1000}
    assert book.true_debt(1, jan) == 0
    mar = D(2026, 3, 15)
    assert book.reserved(mar) == {10: 1000, 11: 0}
    assert book.true_debt(1, D(2025, 12, 1)) == 0  # nothing owed before the first update


# ---------------------------------------------------------------- typo checks


def test_unusual_balance():
    from app.services.checks import unusual_balance

    assert unusual_balance(None, 500_000) is None  # first balance: nothing to compare with
    assert unusual_balance(120_000, 125_000) is None  # normal change
    assert unusual_balance(120_000, 1_200_000) == "is 10× the last balance of £1,200.00"
    assert "decimal point moved" in unusual_balance(120_000, 12_000_000)
    assert "decimal point moved" in unusual_balance(120_000, 1_200)
    assert "much less" in unusual_balance(120_000, 20_000)
    assert unusual_balance(120_000, 0) == "drops to £0 from £1,200.00"
    assert unusual_balance(120_000, 0, debt=True) is None  # paid off
    assert unusual_balance(1_000, 6_000) is None  # small amounts move a lot
    assert unusual_balance(0, 500_000) is None
