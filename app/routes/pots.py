import datetime as dt

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import providers
from ..db import SessionDep
from ..forms import datetime_input, parse_recorded_at, redirect, text
from ..models import (
    KIND_SECTIONS,
    KIND_SLOTS,
    POT_KINDS,
    RATE_KINDS,
    GoalPot,
    Person,
    Pot,
    PotUpdate,
)
from ..money import parse_pounds, parse_rate, rate_to_input
from ..services.timeseries import value_on
from ..services.views import (
    build_planner,
    load_pot_points,
    pot_chart_data,
    pot_summary,
)
from ..web import templates

router = APIRouter(prefix="/pots")


def _get_pot(session: Session, pot_id: int) -> Pot:
    pot = session.scalars(
        select(Pot)
        .where(Pot.id == pot_id)
        .options(selectinload(Pot.owners), selectinload(Pot.goal_links).selectinload(GoalPot.goal))
    ).first()
    if pot is None:
        raise HTTPException(404, "Pot not found")
    return pot


@router.get("")
def list_pots(request: Request, session: SessionDep):
    today = dt.date.today()
    pots = session.scalars(select(Pot).options(selectinload(Pot.owners)).order_by(Pot.name)).all()
    points = load_pot_points(session)
    alloc, book = build_planner(session, points)
    goals = alloc.goals
    reserved = book.reserved(today)
    funds: dict[int, list[str]] = {}
    for g in sorted(goals, key=lambda g: (g.priority, g.name.lower())):
        for link in g.pot_links:
            funds.setdefault(link.pot_id, []).append(g.name)
    rows = [
        {
            "s": pot_summary(p, points.get(p.id, []), today),
            "used": sum(alloc.pot_shares(p.id, today).values()) + reserved.get(p.id, 0),
            "goals": funds.get(p.id, []),
            "debt": book.debt_for_pot(p.id),
        }
        for p in pots
    ]
    return templates.TemplateResponse(
        request,
        "pots.html",
        {
            "sections": _sections([r for r in rows if not r["s"].pot.archived]),
            "archived": [r for r in rows if r["s"].pot.archived],
        },
    )


def _sections(rows: list[dict]) -> list[dict]:
    """Active pots grouped by type, every type shown (so each has its own "add" tile)."""
    sections = [
        {
            "kind": kind,
            "title": title,
            "slot": KIND_SLOTS[kind],
            "rows": [r for r in rows if r["s"].pot.kind == kind],
        }
        for kind, title in KIND_SECTIONS.items()
    ]
    other = [r for r in rows if r["s"].pot.kind not in KIND_SECTIONS]
    if other:
        sections.append({"kind": None, "title": "Other", "slot": None, "rows": other})
    return sections


def _form_ctx(session: Session, pot: Pot | None, values: dict, errors: list[str]) -> dict:
    people = session.scalars(select(Person).order_by(Person.name)).all()
    return {
        "pot": pot,
        "values": values,
        "errors": errors,
        "people": people,
        "now_input": datetime_input(),
    }


def _values_from_pot(pot: Pot | None) -> dict:
    if pot is None:
        return {
            "name": "",
            "kind": "savings",
            "provider": "",
            "interest": "",
            "notes": "",
            "owners": set(),
            "opening": "",
            "opening_at": datetime_input(),
        }
    return {
        "name": pot.name,
        "kind": pot.kind,
        "provider": pot.provider or "",
        "interest": rate_to_input(pot.interest_bp),
        "notes": pot.notes or "",
        "owners": {p.id for p in pot.owners},
    }


def _parse(form, session: Session, pot: Pot | None):
    errors: list[str] = []
    values = {
        "name": text(form, "name", 120),
        "kind": text(form, "kind"),
        "provider": text(form, "provider", 120),
        "interest": text(form, "interest"),
        "notes": text(form, "notes"),
        "owners": {int(x) for x in form.getlist("owner")},
        "opening": text(form, "opening"),
        "opening_at": text(form, "opening_at"),
    }
    if not values["name"]:
        errors.append("Name is required")
    elif session.scalar(
        select(Pot.id).where(Pot.name == values["name"], Pot.id != (pot.id if pot else -1))
    ):
        errors.append(f"There's already a pot called '{values['name']}'")
    if values["kind"] not in POT_KINDS:
        errors.append("Choose a pot type")
    values["provider"] = providers.parse(
        values["provider"], pot.provider if pot else None, "Provider", errors
    )
    # Only savings accounts and ISAs have a rate; for other types the box is hidden and ignored.
    values["interest_bp"] = None
    if values["kind"] in RATE_KINDS and values["interest"]:
        try:
            values["interest_bp"] = parse_rate(values["interest"])
        except ValueError as e:
            errors.append(f"Interest rate: {e}")

    opening = None
    opening_at = None
    if pot is None and values["opening"]:
        try:
            opening = parse_pounds(values["opening"])
            if opening < 0:
                errors.append("Opening balance can't be negative")
        except ValueError as e:
            errors.append(f"Opening balance: {e}")
        opening_at = parse_recorded_at(values["opening_at"], errors)
    return values, errors, opening, opening_at


def _apply(session: Session, pot: Pot, values: dict) -> None:
    pot.name = values["name"]
    pot.kind = values["kind"]
    pot.provider = values["provider"] or None
    pot.interest_bp = values["interest_bp"]
    pot.notes = values["notes"] or None
    pot.owners = list(session.scalars(select(Person).where(Person.id.in_(values["owners"]))))


@router.get("/new")
def new_pot(request: Request, session: SessionDep, kind: str | None = None):
    values = _values_from_pot(None)
    if kind in POT_KINDS:
        values["kind"] = kind
    return templates.TemplateResponse(
        request, "pot_form.html", _form_ctx(session, None, values, [])
    )


@router.post("/new")
async def create_pot(request: Request, session: SessionDep):
    form = await request.form()
    values, errors, opening, opening_at = _parse(form, session, None)
    if errors:
        ctx = _form_ctx(session, None, values, errors)
        return templates.TemplateResponse(request, "pot_form.html", ctx, status_code=400)
    pot = Pot()
    _apply(session, pot, values)
    if opening is not None:
        pot.updates.append(
            PotUpdate(balance_pence=opening, recorded_at=opening_at, note="Opening balance")
        )
    session.add(pot)
    session.commit()
    return redirect(f"/pots/{pot.id}")


def _detail_ctx(session: Session, pot: Pot, errors: list[str]) -> dict:
    today = dt.date.today()
    all_points = load_pot_points(session)
    points = all_points.get(pot.id, [])
    summary = pot_summary(pot, points, today)
    alloc, book = build_planner(session, all_points)
    goals = alloc.goals
    shares = alloc.pot_shares(pot.id, today)
    debt = book.debt_for_pot(pot.id)
    debt_cover = (
        {"debt": debt, "covered_pence": book.covered(today).get((debt.id, pot.id), 0)}
        if debt
        else None
    )
    funded = sorted(
        (
            {"goal": g, "share_pence": shares.get(g.id, 0)}
            for g in goals
            if any(link.pot_id == pot.id for link in g.pot_links)
        ),
        key=lambda row: (row["goal"].priority, row["goal"].name.lower()),
    )
    allocated = sum(row["share_pence"] for row in funded) + (
        debt_cover["covered_pence"] if debt_cover else 0
    )
    updates = session.scalars(
        select(PotUpdate)
        .where(PotUpdate.pot_id == pot.id, PotUpdate.deleted_at.is_(None))
        .order_by(PotUpdate.recorded_at.desc(), PotUpdate.id.desc())
    ).all()
    month_ago = value_on(points, today - dt.timedelta(days=30)) if points else None
    return {
        "pot": pot,
        "summary": summary,
        "updates": updates,
        "funded": funded,
        "debt_cover": debt_cover,
        "allocated": allocated,
        "change_30d": None
        if month_ago is None or len(points) < 2
        else summary.balance_pence - month_ago,
        "chart": pot_chart_data(summary, today),
        "now_input": datetime_input(),
        "errors": errors,
    }


@router.get("/{pot_id}")
def pot_detail(pot_id: int, request: Request, session: SessionDep):
    pot = _get_pot(session, pot_id)
    return templates.TemplateResponse(request, "pot_detail.html", _detail_ctx(session, pot, []))


@router.get("/{pot_id}/edit")
def edit_pot(pot_id: int, request: Request, session: SessionDep):
    pot = _get_pot(session, pot_id)
    return templates.TemplateResponse(
        request, "pot_form.html", _form_ctx(session, pot, _values_from_pot(pot), [])
    )


@router.post("/{pot_id}/edit")
async def update_pot(pot_id: int, request: Request, session: SessionDep):
    pot = _get_pot(session, pot_id)
    form = await request.form()
    values, errors, _, _ = _parse(form, session, pot)
    if errors:
        ctx = _form_ctx(session, pot, values, errors)
        return templates.TemplateResponse(request, "pot_form.html", ctx, status_code=400)
    _apply(session, pot, values)
    session.commit()
    return redirect(f"/pots/{pot.id}")


@router.post("/{pot_id}/archive")
def toggle_archive(pot_id: int, session: SessionDep):
    pot = _get_pot(session, pot_id)
    pot.archived = not pot.archived
    session.commit()
    return redirect(f"/pots/{pot.id}")


@router.post("/{pot_id}/updates")
async def add_update(pot_id: int, request: Request, session: SessionDep):
    """Log a single balance from the pot page (handy for backfilling history)."""
    pot = _get_pot(session, pot_id)
    form = await request.form()
    errors: list[str] = []
    balance = None
    try:
        balance = parse_pounds(text(form, "balance"))
        if balance < 0:
            errors.append("Balance can't be negative")
    except ValueError as e:
        errors.append(str(e))
    when = parse_recorded_at(text(form, "recorded_at"), errors)
    if errors:
        ctx = _detail_ctx(session, pot, errors)
        return templates.TemplateResponse(request, "pot_detail.html", ctx, status_code=400)
    session.add(
        PotUpdate(
            pot=pot, balance_pence=balance, recorded_at=when, note=text(form, "note", 500) or None
        )
    )
    session.commit()
    return redirect(f"/pots/{pot.id}")
