"""Sample data for `home-budgeter serve --demo`."""

import datetime as dt
import random
from pathlib import Path

from sqlalchemy.orm import Session

from .db import make_engine, run_migrations
from .models import Debt, DebtPot, DebtUpdate, Goal, GoalPot, Person, Pot, PotUpdate


def create_demo_db(path: Path) -> str:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    url = f"sqlite:///{path}"
    engine = make_engine(url)
    run_migrations(engine)
    with Session(engine) as session:
        seed(session, dt.date.today())
        session.commit()
    engine.dispose()
    return url


def seed(session: Session, today: dt.date, months: int = 20) -> None:
    rng = random.Random(42)
    me, partner = Person(name="Me"), Person(name="Partner")
    saver = Pot(
        name="Easy Access Saver",
        kind="savings",
        provider="Demo Bank",
        interest_bp=425,
        owners=[me, partner],
    )
    isa = Pot(name="Stocks & Shares ISA", kind="isa", provider="Demo Invest", owners=[me])
    lisa = Pot(name="Lifetime ISA", kind="isa", provider="Demo Bank", owners=[partner])
    pension = Pot(name="Workplace pension", kind="pension", provider="Demo Pensions", owners=[me])
    holiday = Pot(name="Holiday", kind="monzo_pot", provider="Monzo", owners=[me, partner])
    session.add_all([me, partner, saver, isa, lisa, pension, holiday])

    start = today - dt.timedelta(days=round(months * 30.44))
    balances = {saver: 4_000_00, isa: 9_500_00, lisa: 2_000_00, pension: 21_000_00, holiday: 0}
    monthly_in = {saver: 300_00, isa: 400_00, lisa: 250_00, pension: 350_00, holiday: 100_00}
    growth = {
        saver: (0.003, 0.0),
        isa: (0.006, 0.035),
        lisa: (0.003, 0.0),
        pension: (0.005, 0.025),
        holiday: (0.0, 0.0),
    }
    for m in range(months + 1):
        day = start + dt.timedelta(days=round(m * 30.44))
        when = dt.datetime.combine(min(day, today), dt.time(19, 0))
        for pot in balances:
            mean, vol = growth[pot]
            balances[pot] = round(balances[pot] * (1 + rng.gauss(mean, vol)) + monthly_in[pot])
            if pot is saver and m == 9:
                balances[pot] -= 1_800_00  # a car repair dipped into the emergency fund
            session.add(PotUpdate(pot=pot, balance_pence=balances[pot], recorded_at=when))

    session.add_all(
        [
            Goal(
                name="Emergency fund",
                kind="emergency",
                priority=1,
                target_pence=10_000_00,
                start_date=start,
                target_date=today + dt.timedelta(days=200),
                pot_links=[GoalPot(pot=saver)],
            ),
            Goal(
                name="House deposit",
                priority=2,
                target_pence=40_000_00,
                start_date=start,
                target_date=today + dt.timedelta(days=900),
                pot_links=[
                    GoalPot(pot=isa),
                    GoalPot(pot=lisa),
                ],
            ),
            Goal(
                name="Early retirement pot",
                priority=2,
                target_pence=150_000_00,
                start_date=start,
                target_date=today.replace(year=today.year + 12),
                pot_links=[
                    GoalPot(pot=isa),
                    GoalPot(pot=pension),
                ],
            ),
            Goal(
                name="Holiday 2027",
                kind="holiday",
                priority=3,
                target_pence=3_000_00,
                start_date=start,
                pot_links=[GoalPot(pot=holiday), GoalPot(pot=saver)],
            ),
        ]
    )

    # Debts: a credit card that stays flat while a pot saves up to clear it, and a loan
    # that's paid down each month.
    card_pot = Pot(name="Credit card fund", kind="monzo_pot", provider="Monzo", owners=[me])
    card = Debt(
        name="Credit card",
        kind="credit_card",
        lender="Demo Card Co",
        interest_bp=0,
        ends_on=today + dt.timedelta(days=150),
        owners=[me],
        pot_links=[DebtPot(pot=card_pot)],
    )
    loan = Debt(
        name="Car loan",
        kind="loan",
        lender="Demo Finance",
        interest_bp=690,
        owners=[me, partner],
        # Taken out before tracking began, so its starting amount is recorded separately.
        original_pence=12_000_00,
        started_on=start - dt.timedelta(days=540),
        ends_on=start + dt.timedelta(days=4 * 365),
    )
    session.add_all([card_pot, card, loan])
    owed_loan, saved = 8_000_00, 0
    for m in range(months + 1):
        day = start + dt.timedelta(days=round(m * 30.44))
        when = dt.datetime.combine(min(day, today), dt.time(19, 5))
        session.add(DebtUpdate(debt=loan, balance_pence=owed_loan, recorded_at=when))
        owed_loan = max(0, owed_loan - 220_00 + round(owed_loan * 0.005))
        if m >= months - 10:
            session.add(DebtUpdate(debt=card, balance_pence=3_000_00, recorded_at=when))
        if m >= months - 8:
            session.add(PotUpdate(pot=card_pot, balance_pence=saved, recorded_at=when))
            saved += 250_00
