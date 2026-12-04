"""Edit history for balance entries (pot and debt updates).

An edit never overwrites an entry. The old entry is hidden (soft-deleted, like a delete) and a new
one takes its place, pointing back to it with `replaces_id`. Everything that reads balances already
skips hidden entries, so only the edit pages need to know about the chain.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

from ..models import DebtUpdate, PotUpdate, now

Update = PotUpdate | DebtUpdate


def revise(
    session: Session, update: Update, balance_pence: int, recorded_at: dt.datetime, note: str | None
) -> Update:
    """Replace `update` with a new version. Returns the entry that's now current (the same one if
    nothing changed). The caller commits."""
    if (update.balance_pence, update.recorded_at, update.note) == (
        balance_pence,
        recorded_at,
        note,
    ):
        return update
    update.deleted_at = now()
    if isinstance(update, PotUpdate):
        owner = {"pot_id": update.pot_id}
    else:
        owner = {"debt_id": update.debt_id}
    new = type(update)(
        **owner,
        balance_pence=balance_pence,
        recorded_at=recorded_at,
        note=note,
        replaces_id=update.id,
    )
    session.add(new)
    return new


def earlier_versions(session: Session, update: Update) -> list[Update]:
    """The versions this entry replaced, newest first."""
    out: list[Update] = []
    seen = {update.id}
    current = update
    while current.replaces_id is not None and current.replaces_id not in seen:
        current = session.get(type(update), current.replaces_id)
        if current is None:
            break
        seen.add(current.id)
        out.append(current)
    return out


def first_logged(session: Session, update: Update) -> dt.datetime:
    """When the original version of this entry was logged."""
    versions = earlier_versions(session, update)
    return (versions[-1] if versions else update).created_at
