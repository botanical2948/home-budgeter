import datetime as dt

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import providers
from ..db import SessionDep
from ..forms import datetime_input, parse_date, parse_recorded_at, redirect, text
from ..models import DEBT_KINDS, Debt, DebtPot, DebtUpdate, Person, Pot, now
from ..money import parse_pounds, parse_rate, pence_to_input, rate_to_input
from ..services.debts import build_debt_view, debt_chart_data
from ..services.history import earlier_versions, first_logged, revise
from ..services.views import build_planner
from ..web import templates

router = APIRouter()


def _get_debt(session: Session, debt_id: int) -> Debt:
    debt = session.scalars(
        select(Debt)
        .where(Debt.id == debt_id)
        .options(selectinload(Debt.owners), selectinload(Debt.pot_links).selectinload(DebtPot.pot))
    ).first()
    if debt is None:
        raise HTTPException(404, "Debt not found")
    return debt


@router.get("/debts")
def list_debts(request: Request, session: SessionDep):
    today = dt.date.today()
    _, book = build_planner(session)
    views = [build_debt_view(d, book, today) for d in book.debts]
    archived = session.scalars(
        select(Debt).where(Debt.archived.is_(True)).order_by(Debt.name)
    ).all()
    return templates.TemplateResponse(request, "debts.html", {"debts": views, "archived": archived})


# ---------------------------------------------------------------- create / edit


def _form_ctx(session: Session, debt: Debt | None, values: dict, errors: list[str]) -> dict:
    people = session.scalars(select(Person).order_by(Person.name)).all()
    pots = session.scalars(
        select(Pot)
        .where(Pot.archived.is_(False))
        .options(selectinload(Pot.debt_link).selectinload(DebtPot.debt))
        .order_by(Pot.name)
    ).all()
    pot_rows = [
        {
            "pot": p,
            "checked": p.id in values["pots"],
            # A pot can only be set against one debt.
            "taken_by": p.debt_link.debt.name
            if p.debt_link and (debt is None or p.debt_link.debt_id != debt.id)
            else None,
        }
        for p in pots
    ]
    return {
        "debt": debt,
        "values": values,
        "errors": errors,
        "people": people,
        "pot_rows": pot_rows,
    }


def _values(debt: Debt | None) -> dict:
    if debt is None:
        return {
            "name": "",
            "kind": "credit_card",
            "lender": "",
            "interest": "",
            "ends_on": "",
            "original": "",
            "started_on": "",
            "notes": "",
            "owners": set(),
            "pots": set(),
            "opening": "",
            "opening_at": datetime_input(),
        }
    return {
        "name": debt.name,
        "kind": debt.kind,
        "lender": debt.lender or "",
        "interest": rate_to_input(debt.interest_bp),
        "ends_on": debt.ends_on.isoformat() if debt.ends_on else "",
        "original": pence_to_input(debt.original_pence) if debt.original_pence else "",
        "started_on": debt.started_on.isoformat() if debt.started_on else "",
        "notes": debt.notes or "",
        "owners": {p.id for p in debt.owners},
        "pots": {link.pot_id for link in debt.pot_links},
    }


def _parse(form, session: Session, debt: Debt | None):
    errors: list[str] = []
    values = {
        "name": text(form, "name", 120),
        "kind": text(form, "kind"),
        "lender": text(form, "lender", 120),
        "interest": text(form, "interest"),
        "ends_on": text(form, "ends_on"),
        "original": text(form, "original"),
        "started_on": text(form, "started_on"),
        "notes": text(form, "notes"),
        "owners": {int(x) for x in form.getlist("owner") if x.isdigit()},
        "pots": {int(x) for x in form.getlist("pot") if x.isdigit()},
        "opening": text(form, "opening"),
        "opening_at": text(form, "opening_at"),
    }
    if not values["name"]:
        errors.append("Name is required")
    elif session.scalar(
        select(Debt.id).where(Debt.name == values["name"], Debt.id != (debt.id if debt else -1))
    ):
        errors.append(f"There's already a debt called '{values['name']}'")
    if values["kind"] not in DEBT_KINDS:
        errors.append("Choose a debt type")
    values["lender"] = providers.parse(
        values["lender"], debt.lender if debt else None, "Lender", errors
    )
    values["interest_bp"] = None
    if values["interest"]:
        try:
            values["interest_bp"] = parse_rate(values["interest"])
        except ValueError as e:
            errors.append(f"Interest rate: {e}")
    dates = {
        "ends_on": parse_date(values["ends_on"], "End date", errors, required=False),
        "started_on": parse_date(values["started_on"], "Start date", errors, required=False),
        "original_pence": None,
    }
    if values["original"]:
        try:
            dates["original_pence"] = parse_pounds(values["original"])
            if dates["original_pence"] <= 0:
                errors.append("Starting amount must be more than £0")
        except ValueError as e:
            errors.append(f"Starting amount: {e}")
    if dates["started_on"] and dates["started_on"] > dt.date.today():
        errors.append("Start date can't be in the future")
    if dates["started_on"] and dates["ends_on"] and dates["ends_on"] <= dates["started_on"]:
        errors.append("End date must be after the start date")

    for pot_id in values["pots"]:
        link = session.scalar(select(DebtPot).where(DebtPot.pot_id == pot_id))
        if link and (debt is None or link.debt_id != debt.id):
            pot = session.get(Pot, pot_id)
            errors.append(f"{pot.name} is already set aside for {link.debt.name}")

    opening = opening_at = None
    if debt is None and values["opening"]:
        try:
            opening = parse_pounds(values["opening"])
            if opening < 0:
                errors.append("Enter what you owe as a positive amount")
        except ValueError as e:
            errors.append(f"Amount owed: {e}")
        opening_at = parse_recorded_at(values["opening_at"], errors)
    return values, errors, dates, opening, opening_at


def _apply(session: Session, debt: Debt, values: dict, dates: dict) -> None:
    for key, val in dates.items():
        setattr(debt, key, val)
    debt.name = values["name"]
    debt.kind = values["kind"]
    debt.lender = values["lender"] or None
    debt.interest_bp = values["interest_bp"]
    debt.notes = values["notes"] or None
    debt.owners = list(session.scalars(select(Person).where(Person.id.in_(values["owners"]))))
    existing = {link.pot_id: link for link in debt.pot_links}
    debt.pot_links = [existing.get(pid) or DebtPot(pot_id=pid) for pid in sorted(values["pots"])]


@router.get("/debts/new")
def new_debt(request: Request, session: SessionDep):
    return templates.TemplateResponse(
        request, "debt_form.html", _form_ctx(session, None, _values(None), [])
    )


@router.post("/debts/new")
async def create_debt(request: Request, session: SessionDep):
    form = await request.form()
    values, errors, parsed, opening, opening_at = _parse(form, session, None)
    if errors:
        ctx = _form_ctx(session, None, values, errors)
        return templates.TemplateResponse(request, "debt_form.html", ctx, status_code=400)
    debt = Debt()
    _apply(session, debt, values, parsed)
    if opening is not None:
        debt.updates.append(
            DebtUpdate(balance_pence=opening, recorded_at=opening_at, note="Starting balance")
        )
    session.add(debt)
    session.commit()
    return redirect(f"/debts/{debt.id}")


@router.get("/debts/{debt_id}/edit")
def edit_debt(debt_id: int, request: Request, session: SessionDep):
    debt = _get_debt(session, debt_id)
    return templates.TemplateResponse(
        request, "debt_form.html", _form_ctx(session, debt, _values(debt), [])
    )


@router.post("/debts/{debt_id}/edit")
async def update_debt(debt_id: int, request: Request, session: SessionDep):
    debt = _get_debt(session, debt_id)
    form = await request.form()
    values, errors, parsed, _, _ = _parse(form, session, debt)
    if errors:
        ctx = _form_ctx(session, debt, values, errors)
        return templates.TemplateResponse(request, "debt_form.html", ctx, status_code=400)
    _apply(session, debt, values, parsed)
    session.commit()
    return redirect(f"/debts/{debt.id}")


@router.post("/debts/{debt_id}/archive")
def toggle_archive(debt_id: int, session: SessionDep):
    debt = _get_debt(session, debt_id)
    debt.archived = not debt.archived
    session.commit()
    return redirect(f"/debts/{debt.id}")


# ---------------------------------------------------------------- detail & balances


def _detail_ctx(session: Session, debt: Debt, errors: list[str]) -> dict:
    today = dt.date.today()
    _, book = build_planner(session, include_debt=debt)
    view = build_debt_view(debt, book, today)
    updates = session.scalars(
        select(DebtUpdate)
        .where(DebtUpdate.debt_id == debt.id, DebtUpdate.deleted_at.is_(None))
        .order_by(DebtUpdate.recorded_at.desc(), DebtUpdate.id.desc())
    ).all()
    return {
        "debt": debt,
        "view": view,
        "updates": updates,
        "chart": debt_chart_data(view, today),
        "today": today,
        "now_input": datetime_input(),
        "errors": errors,
    }


@router.get("/debts/{debt_id}")
def debt_detail(debt_id: int, request: Request, session: SessionDep):
    debt = _get_debt(session, debt_id)
    return templates.TemplateResponse(request, "debt_detail.html", _detail_ctx(session, debt, []))


def _parse_owed(form, errors: list[str]) -> int | None:
    try:
        owed = parse_pounds(text(form, "balance"))
    except ValueError as e:
        errors.append(str(e))
        return None
    if owed < 0:
        errors.append("Enter what you owe as a positive amount")
        return None
    return owed


@router.post("/debts/{debt_id}/updates")
async def add_update(debt_id: int, request: Request, session: SessionDep):
    debt = _get_debt(session, debt_id)
    form = await request.form()
    errors: list[str] = []
    owed = _parse_owed(form, errors)
    when = parse_recorded_at(text(form, "recorded_at"), errors)
    if errors:
        ctx = _detail_ctx(session, debt, errors)
        return templates.TemplateResponse(request, "debt_detail.html", ctx, status_code=400)
    session.add(
        DebtUpdate(
            debt=debt, balance_pence=owed, recorded_at=when, note=text(form, "note", 500) or None
        )
    )
    session.commit()
    return redirect(f"/debts/{debt.id}")


def _get_update(session: Session, update_id: int) -> DebtUpdate:
    update = session.get(DebtUpdate, update_id)
    if update is None or update.deleted_at is not None:
        raise HTTPException(404, "Update not found")
    return update


@router.get("/debt-updates/{update_id}/edit")
def edit_update(update_id: int, request: Request, session: SessionDep):
    update = _get_update(session, update_id)
    values = {
        "balance": pence_to_input(update.balance_pence),
        "recorded_at": datetime_input(update.recorded_at),
        "note": update.note or "",
    }
    return templates.TemplateResponse(
        request, "debt_update_form.html", _edit_ctx(session, update, values, [])
    )


def _edit_ctx(session: Session, update: DebtUpdate, values: dict, errors: list[str]) -> dict:
    return {
        "update": update,
        "values": values,
        "errors": errors,
        "history": earlier_versions(session, update),
        "first_logged": first_logged(session, update),
    }


@router.post("/debt-updates/{update_id}/edit")
async def save_update(update_id: int, request: Request, session: SessionDep):
    update = _get_update(session, update_id)
    form = await request.form()
    values = {k: text(form, k) for k in ("balance", "recorded_at", "note")}
    errors: list[str] = []
    owed = _parse_owed(form, errors)
    when = parse_recorded_at(values["recorded_at"], errors)
    if errors:
        return templates.TemplateResponse(
            request,
            "debt_update_form.html",
            _edit_ctx(session, update, values, errors),
            status_code=400,
        )
    revise(session, update, owed, when, values["note"][:500] or None)
    session.commit()
    return redirect(f"/debts/{update.debt_id}")


@router.post("/debt-updates/{update_id}/delete")
def delete_update(update_id: int, session: SessionDep):
    update = _get_update(session, update_id)
    update.deleted_at = now()
    session.commit()
    return redirect(f"/debts/{update.debt_id}")
