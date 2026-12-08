"""Database tables.

People own pots. Pots hold money and get balance updates (snapshots) over time.
Goals are funded by one or more pots; balances are split across goals automatically.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Goal priority: lower number = filled first when pots are shared between goals.
PRIORITIES = {
    1: "Essential",
    2: "Important",
    3: "Nice to have",
}
DEFAULT_PRIORITY = 2

# Optional goal types. A goal with a type shows its icon: app/static/logos/goals/<type>.svg.
GOAL_KINDS = {
    "emergency": "Emergency fund",
    "holiday": "Holiday",
}

# Pot types, in the order the pots page shows its sections.
POT_KINDS = {
    "monzo_pot": "Monzo pot",
    "savings": "Savings account",
    "isa": "ISA",
    "investment": "Investment account",
    "pension": "Pension",
}
KIND_SECTIONS = {
    "monzo_pot": "Monzo saving pots",
    "savings": "Savings accounts",
    "isa": "ISAs",
    "investment": "Investment accounts",
    "pension": "Pensions",
}
# Colour slot per type (app.css .slot-N): red, green, purple, blue, orange. Used for tile borders
# and the net worth bar.
# Pot types that can have an interest rate (AER).
RATE_KINDS = {"savings", "isa"}
KIND_SLOTS = {"monzo_pot": 8, "savings": 6, "isa": 7, "investment": 1, "pension": 2}


DEBT_KINDS = {
    "credit_card": "Credit card",
    "loan": "Loan",
    "mortgage": "Mortgage",
    "other": "Other debt",
}


def now() -> dt.datetime:
    # Single-machine app: naive local time throughout.
    return dt.datetime.now().replace(microsecond=0)


class Base(DeclarativeBase):
    pass


pot_owners = Table(
    "pot_owners",
    Base.metadata,
    Column("pot_id", ForeignKey("pots.id", ondelete="CASCADE"), primary_key=True),
    Column("person_id", ForeignKey("people.id", ondelete="CASCADE"), primary_key=True),
)


class Person(Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)

    pots: Mapped[list[Pot]] = relationship(secondary=pot_owners, back_populates="owners")
    debts: Mapped[list[Debt]] = relationship(secondary="debt_owners", back_populates="owners")


class Pot(Base):
    __tablename__ = "pots"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="savings")
    provider: Mapped[str | None] = mapped_column(String(120))
    # Interest rate (AER) in hundredths of a percent: 425 is 4.25%. Savings accounts and ISAs.
    interest_bp: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)

    owners: Mapped[list[Person]] = relationship(
        secondary=pot_owners, back_populates="pots", order_by="Person.name"
    )
    updates: Mapped[list[PotUpdate]] = relationship(
        back_populates="pot", cascade="all, delete-orphan", order_by="PotUpdate.recorded_at"
    )
    goal_links: Mapped[list[GoalPot]] = relationship(
        back_populates="pot", cascade="all, delete-orphan"
    )
    debt_link: Mapped[DebtPot | None] = relationship(
        back_populates="pot", cascade="all, delete-orphan"
    )

    @property
    def kind_label(self) -> str:
        return POT_KINDS.get(self.kind, self.kind.title())


class PotUpdate(Base):
    """A balance snapshot: 'this pot held £X at this time'."""

    __tablename__ = "pot_updates"

    id: Mapped[int] = mapped_column(primary_key=True)
    pot_id: Mapped[int] = mapped_column(ForeignKey("pots.id", ondelete="CASCADE"), index=True)
    balance_pence: Mapped[int] = mapped_column(Integer)
    recorded_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    note: Mapped[str | None] = mapped_column(String(500))
    # Soft delete: removed entries are hidden but never lost.
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    # Edits never overwrite: the old entry is hidden and this one points back to it.
    replaces_id: Mapped[int | None] = mapped_column(ForeignKey("pot_updates.id"), index=True)

    pot: Mapped[Pot] = relationship(back_populates="updates")


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    target_pence: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[dt.date] = mapped_column(Date)
    target_date: Mapped[dt.date | None] = mapped_column(Date)
    priority: Mapped[int] = mapped_column(Integer, default=DEFAULT_PRIORITY, server_default="2")
    kind: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)

    pot_links: Mapped[list[GoalPot]] = relationship(
        back_populates="goal", cascade="all, delete-orphan", order_by="GoalPot.pot_id"
    )

    @property
    def priority_label(self) -> str:
        return PRIORITIES.get(self.priority, PRIORITIES[DEFAULT_PRIORITY])

    @property
    def kind_label(self) -> str | None:
        return GOAL_KINDS.get(self.kind) if self.kind else None

    @property
    def icon_url(self) -> str | None:
        return f"/static/logos/goals/{self.kind}.svg" if self.kind in GOAL_KINDS else None


class GoalPot(Base):
    """A pot funds a goal. How much it contributes is worked out automatically
    (see services/allocation.py)."""

    __tablename__ = "goal_pots"

    goal_id: Mapped[int] = mapped_column(
        ForeignKey("goals.id", ondelete="CASCADE"), primary_key=True
    )
    pot_id: Mapped[int] = mapped_column(ForeignKey("pots.id", ondelete="CASCADE"), primary_key=True)

    goal: Mapped[Goal] = relationship(back_populates="pot_links")
    pot: Mapped[Pot] = relationship(back_populates="goal_links")


debt_owners = Table(
    "debt_owners",
    Base.metadata,
    Column("debt_id", ForeignKey("debts.id", ondelete="CASCADE"), primary_key=True),
    Column("person_id", ForeignKey("people.id", ondelete="CASCADE"), primary_key=True),
)


class Debt(Base):
    """Money owed (credit card, loan...). Balances are logged like pots, as positive amounts."""

    __tablename__ = "debts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="credit_card")
    lender: Mapped[str | None] = mapped_column(String(120))
    # Interest rate (APR) in hundredths of a percent: 2490 is 24.9%. 0 means interest-free.
    interest_bp: Mapped[int | None] = mapped_column(Integer)
    # What was owed when the debt started, so progress can be shown on a part-repaid debt. Kept
    # apart from the balance history: one old entry would make the recent repayment rate look huge.
    original_pence: Mapped[int | None] = mapped_column(Integer)
    started_on: Mapped[dt.date | None] = mapped_column(Date)
    # When it should be paid off by, e.g. the end of a loan term.
    ends_on: Mapped[dt.date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)

    owners: Mapped[list[Person]] = relationship(
        secondary=debt_owners, back_populates="debts", order_by="Person.name"
    )
    updates: Mapped[list[DebtUpdate]] = relationship(
        back_populates="debt", cascade="all, delete-orphan", order_by="DebtUpdate.recorded_at"
    )
    pot_links: Mapped[list[DebtPot]] = relationship(
        back_populates="debt", cascade="all, delete-orphan", order_by="DebtPot.pot_id"
    )

    @property
    def kind_label(self) -> str:
        return DEBT_KINDS.get(self.kind, self.kind.title())


class DebtUpdate(Base):
    """'We owed £X on this debt at this time.'"""

    __tablename__ = "debt_updates"

    id: Mapped[int] = mapped_column(primary_key=True)
    debt_id: Mapped[int] = mapped_column(ForeignKey("debts.id", ondelete="CASCADE"), index=True)
    balance_pence: Mapped[int] = mapped_column(Integer)
    recorded_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    note: Mapped[str | None] = mapped_column(String(500))
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    replaces_id: Mapped[int | None] = mapped_column(ForeignKey("debt_updates.id"), index=True)

    debt: Mapped[Debt] = relationship(back_populates="updates")


class DebtPot(Base):
    """A pot holding money set aside to pay off a debt. A pot covers at most one debt."""

    __tablename__ = "debt_pots"

    debt_id: Mapped[int] = mapped_column(
        ForeignKey("debts.id", ondelete="CASCADE"), primary_key=True
    )
    pot_id: Mapped[int] = mapped_column(
        ForeignKey("pots.id", ondelete="CASCADE"), primary_key=True, unique=True
    )

    debt: Mapped[Debt] = relationship(back_populates="pot_links")
    pot: Mapped[Pot] = relationship(back_populates="debt_link")
