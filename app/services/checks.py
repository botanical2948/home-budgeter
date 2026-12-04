"""Spot balances that look like typos before they're saved (a missing decimal point, an extra 0).

These are warnings, not errors: the person can confirm the amount and save it anyway.
"""

from __future__ import annotations

from ..money import format_gbp

RATIO = 5  # flag a balance this many times bigger, or smaller, than the last one
IGNORE_BELOW = 100_00  # changes among small amounts (both under £100) aren't worth a warning


def unusual_balance(last: int | None, new: int, *, debt: bool = False) -> str | None:
    """A short reason if `new` looks like a mistake given the `last` balance, else None."""
    if last is None or last <= 0 or new == last:
        return None
    if new == 0:
        # A debt going to zero is it being paid off; an emptied pot is worth a second look.
        return None if debt else f"drops to £0 from {format_gbp(last)}"
    if max(last, new) < IGNORE_BELOW:
        return None
    if new == last * 100 or new * 100 == last:
        return f"looks like the decimal point moved (last balance {format_gbp(last)})"
    if new >= last * RATIO:
        return f"is {new / last:.0f}× the last balance of {format_gbp(last)}"
    if new * RATIO <= last:
        return f"is much less than the last balance of {format_gbp(last)}"
    return None
