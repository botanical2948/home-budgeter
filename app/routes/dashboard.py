import datetime as dt

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..db import SessionDep
from ..models import Pot
from ..services.debts import build_debt_view
from ..services.views import (
    STALE_AFTER_DAYS,
    balance_by_kind,
    build_goal_view,
    build_planner,
    goal_sort_key,
    load_pot_points,
    pot_summary,
)
from ..web import templates

router = APIRouter()


@router.get("/")
def dashboard(request: Request, session: SessionDep):
    today = dt.date.today()
    pot_points = load_pot_points(session)
    pots = session.scalars(
        select(Pot)
        .where(Pot.archived.is_(False))
        .options(selectinload(Pot.owners))
        .order_by(Pot.name)
    ).all()
    alloc, book = build_planner(session, pot_points)
    goals = alloc.goals
    debts = [build_debt_view(d, book, today) for d in book.debts]

    summaries = [pot_summary(p, pot_points.get(p.id, []), today) for p in pots]
    views = sorted((build_goal_view(g, alloc, today) for g in goals), key=goal_sort_key)
    stale_pots = [s.pot.name for s in summaries if s.stale]
    stale_debts = [
        d.debt.name
        for d in debts
        if d.status != "paid_off"
        and (d.last_update is None or (today - d.last_update).days > STALE_AFTER_DAYS)
    ]
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "pots": summaries,
            "goals": views,
            "assets": sum(s.balance_pence for s in summaries),
            "owed": sum(d.owed_pence for d in debts),
            "debts": debts,
            "by_kind": balance_by_kind(summaries),
            "stale_pots": stale_pots,
            "stale_debts": stale_debts,
        },
    )
