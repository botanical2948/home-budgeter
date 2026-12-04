import datetime as dt

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import SessionDep
from ..forms import parse_date, redirect, text
from ..models import DEFAULT_PRIORITY, GOAL_KINDS, PRIORITIES, Goal, GoalPot, Pot
from ..money import parse_pounds, pence_to_input
from ..services.views import (
    allocation_goals,
    build_goal_view,
    build_planner,
    goal_chart_data,
    goal_sort_key,
)
from ..web import templates

router = APIRouter(prefix="/goals")


def _get_goal(session: Session, goal_id: int) -> Goal:
    goal = session.scalars(
        select(Goal)
        .where(Goal.id == goal_id)
        .options(selectinload(Goal.pot_links).selectinload(GoalPot.pot))
    ).first()
    if goal is None:
        raise HTTPException(404, "Goal not found")
    return goal


def _form_context(session: Session, goal: Goal | None, values: dict, errors: list[str]) -> dict:
    """Pots to choose from, with the other active goals each one already funds."""
    pots = session.scalars(select(Pot).where(Pot.archived.is_(False)).order_by(Pot.name)).all()
    linked = {link.pot_id: link.pot for link in goal.pot_links} if goal else {}
    pots = list(pots) + [p for p in linked.values() if p.archived]
    others: dict[int, list[str]] = {}
    for g in allocation_goals(session):
        if goal is None or g.id != goal.id:
            for link in g.pot_links:
                others.setdefault(link.pot_id, []).append(f"{g.name} ({g.priority_label})")
    rows = [
        {"pot": p, "checked": p.id in values["links"], "also_funds": others.get(p.id, [])}
        for p in pots
    ]
    return {"goal": goal, "values": values, "errors": errors, "pot_rows": rows}


def _values_from_goal(goal: Goal | None) -> dict:
    if goal is None:
        return {
            "name": "",
            "target": "",
            "start_date": dt.date.today().isoformat(),
            "target_date": "",
            "priority": DEFAULT_PRIORITY,
            "kind": "",
            "notes": "",
            "links": set(),
        }
    return {
        "name": goal.name,
        "target": pence_to_input(goal.target_pence),
        "start_date": goal.start_date.isoformat(),
        "target_date": goal.target_date.isoformat() if goal.target_date else "",
        "priority": goal.priority,
        "kind": goal.kind or "",
        "notes": goal.notes or "",
        "links": {link.pot_id for link in goal.pot_links},
    }


def _parse(form, session: Session, goal: Goal | None):
    errors: list[str] = []
    values = {
        "name": text(form, "name", 120),
        "target": text(form, "target"),
        "start_date": text(form, "start_date"),
        "target_date": text(form, "target_date"),
        "priority": text(form, "priority"),
        "kind": text(form, "kind"),
        "notes": text(form, "notes"),
        "links": set(),
    }
    if not values["name"]:
        errors.append("Name is required")
    elif session.scalar(
        select(Goal.id).where(Goal.name == values["name"], Goal.id != (goal.id if goal else -1))
    ):
        errors.append(f"There's already a goal called '{values['name']}'")

    target = None
    try:
        target = parse_pounds(values["target"])
        if target <= 0:
            errors.append("Target must be more than £0")
    except ValueError as e:
        errors.append(f"Target: {e}")

    start = parse_date(values["start_date"], "Start date", errors)
    target_date = parse_date(values["target_date"], "Target date", errors, required=False)
    if start and target_date and target_date <= start:
        errors.append("Target date must be after the start date")

    try:
        values["priority"] = int(values["priority"] or DEFAULT_PRIORITY)
    except ValueError:
        values["priority"] = None
    if values["priority"] not in PRIORITIES:
        errors.append("Choose a priority")

    if values["kind"] and values["kind"] not in GOAL_KINDS:
        errors.append("Choose a goal type from the list")

    for pot_id_str in form.getlist("pot"):
        if pot_id_str.isdigit() and session.get(Pot, int(pot_id_str)) is not None:
            values["links"].add(int(pot_id_str))

    parsed = {
        "name": values["name"],
        "target_pence": target,
        "start_date": start,
        "target_date": target_date,
        "priority": values["priority"],
        "kind": values["kind"] or None,
        "notes": values["notes"] or None,
    }
    return values, errors, parsed, values["links"]


def _apply(goal: Goal, parsed: dict, links: set[int]) -> None:
    for key, val in parsed.items():
        setattr(goal, key, val)
    existing = {link.pot_id: link for link in goal.pot_links}
    goal.pot_links = [existing.get(pid) or GoalPot(pot_id=pid) for pid in sorted(links)]


@router.get("")
def list_goals(request: Request, session: SessionDep):
    today = dt.date.today()
    alloc, _ = build_planner(session)
    views = sorted((build_goal_view(g, alloc, today) for g in alloc.goals), key=goal_sort_key)
    archived = session.scalars(
        select(Goal).where(Goal.archived.is_(True)).order_by(Goal.name)
    ).all()
    return templates.TemplateResponse(request, "goals.html", {"goals": views, "archived": archived})


@router.get("/new")
def new_goal(request: Request, session: SessionDep):
    ctx = _form_context(session, None, _values_from_goal(None), [])
    return templates.TemplateResponse(request, "goal_form.html", ctx)


@router.post("/new")
async def create_goal(request: Request, session: SessionDep):
    form = await request.form()
    values, errors, parsed, links = _parse(form, session, None)
    if errors:
        ctx = _form_context(session, None, values, errors)
        return templates.TemplateResponse(request, "goal_form.html", ctx, status_code=400)
    goal = Goal()
    _apply(goal, parsed, links)
    session.add(goal)
    session.commit()
    return redirect(f"/goals/{goal.id}")


@router.get("/{goal_id}")
def goal_detail(goal_id: int, request: Request, session: SessionDep):
    today = dt.date.today()
    goal = _get_goal(session, goal_id)
    alloc, _ = build_planner(session, include_goal=goal)
    view = build_goal_view(goal, alloc, today)
    return templates.TemplateResponse(
        request,
        "goal_detail.html",
        {"view": view, "goal": goal, "chart": goal_chart_data(view, alloc, today)},
    )


@router.get("/{goal_id}/edit")
def edit_goal(goal_id: int, request: Request, session: SessionDep):
    goal = _get_goal(session, goal_id)
    ctx = _form_context(session, goal, _values_from_goal(goal), [])
    return templates.TemplateResponse(request, "goal_form.html", ctx)


@router.post("/{goal_id}/edit")
async def update_goal(goal_id: int, request: Request, session: SessionDep):
    goal = _get_goal(session, goal_id)
    form = await request.form()
    values, errors, parsed, links = _parse(form, session, goal)
    if errors:
        ctx = _form_context(session, goal, values, errors)
        return templates.TemplateResponse(request, "goal_form.html", ctx, status_code=400)
    _apply(goal, parsed, links)
    session.commit()
    return redirect(f"/goals/{goal.id}")


@router.post("/{goal_id}/archive")
def toggle_archive(goal_id: int, session: SessionDep):
    goal = _get_goal(session, goal_id)
    goal.archived = not goal.archived
    session.commit()
    return redirect("/goals" if goal.archived else f"/goals/{goal.id}")
