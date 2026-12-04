"""Automatic split of pot balances across the goals each pot is linked to.

Rules:
1. Goals have a priority. A pot's money fills its highest-priority goals first; only what is left
   over moves down to the next priority, and so on.
2. Within one priority, a pot linked to several goals is shared equally among them
   ("water-filling"): each goal gets an equal share, but never more than it still needs, and
   whatever a goal can't use is passed on to the others.
3. Within one priority, pots linked to fewer goals are applied first - so a goal's dedicated pot
   fills it before money from a shared pot is used. Ties go to the oldest pot.
4. Money no goal needs stays unallocated - a goal never counts more than its target.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from ..models import DEFAULT_PRIORITY


def water_fill(amount: int, needs: Sequence[int]) -> list[int]:
    """Split `amount` pence equally across `needs`, capping each at its need."""
    shares = [0] * len(needs)
    remaining = max(amount, 0)
    # Smallest needs first: anything they can't absorb raises the share for the rest.
    order = sorted(range(len(needs)), key=lambda i: needs[i])
    for pos, i in enumerate(order):
        equal = remaining // (len(order) - pos)
        shares[i] = min(max(needs[i], 0), equal)
        remaining -= shares[i]
    # Hand out pennies left over from integer division to goals that still need them.
    for i in order:
        if remaining <= 0:
            break
        extra = min(remaining, needs[i] - shares[i])
        if extra > 0:
            shares[i] += extra
            remaining -= extra
    return shares


def allocate(
    balances: Mapping[int, int],
    goal_pots: Mapping[int, Sequence[int]],
    targets: Mapping[int, int],
    priorities: Mapping[int, int] | None = None,
) -> dict[tuple[int, int], int]:
    """Return {(goal_id, pot_id): pence} for the given pot balances.

    `goal_pots` maps each goal to its linked pots, `targets` maps goals to target pence and
    `priorities` maps goals to a rank (1 = filled first).
    """
    priorities = priorities or {}
    rank = {g: priorities.get(g, DEFAULT_PRIORITY) for g in goal_pots}

    pot_goals: dict[int, list[int]] = defaultdict(list)
    for goal_id in sorted(goal_pots):
        for pot_id in goal_pots[goal_id]:
            pot_goals[pot_id].append(goal_id)

    need = {g: max(targets.get(g, 0), 0) for g in goal_pots}
    left = {p: max(balances.get(p, 0), 0) for p in pot_goals}
    result = {(g, p): 0 for p, goals in pot_goals.items() for g in goals}

    for tier in sorted(set(rank.values())):
        tier_goals = {p: [g for g in goals if rank[g] == tier] for p, goals in pot_goals.items()}
        order = sorted(
            (p for p in pot_goals if tier_goals[p]),
            key=lambda p: (len(tier_goals[p]), len(pot_goals[p]), p),
        )
        for pot_id in order:
            goals = tier_goals[pot_id]
            shares = water_fill(left[pot_id], [need[g] for g in goals])
            for goal_id, share in zip(goals, shares, strict=True):
                result[(goal_id, pot_id)] += share
                need[goal_id] -= share
                left[pot_id] -= share
    return result
