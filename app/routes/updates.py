import csv
import datetime as dt
import io

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..db import SessionDep
from ..forms import datetime_input, parse_recorded_at, redirect, text
from ..models import Debt, DebtUpdate, Pot, PotUpdate, now
from ..money import parse_pounds, pence_to_input
from ..services.checks import unusual_balance
from ..services.debts import load_debt_points
from ..services.history import earlier_versions, first_logged, revise
from ..services.timeseries import value_on
from ..services.views import load_pot_points, pot_summary
from ..web import templates

router = APIRouter()


def _batch_ctx(
    session,
    values: dict,
    errors: list[str],
    recorded_at: str,
    saved: int | None,
    warnings: dict | None = None,
):
    today = dt.date.today()
    pots = session.scalars(
        select(Pot)
        .where(Pot.archived.is_(False))
        .options(selectinload(Pot.owners))
        .order_by(Pot.name)
    ).all()
    points = load_pot_points(session)
    debt_points = load_debt_points(session)
    debts = session.scalars(select(Debt).where(Debt.archived.is_(False)).order_by(Debt.name)).all()
    debt_rows = []
    for d in debts:
        pts = debt_points.get(d.id, [])
        last = pts[-1].day if pts else None
        debt_rows.append(
            {
                "debt": d,
                "owed_pence": value_on(pts, today),
                "last_day": last,
                "days_since_update": (today - last).days if last else None,
            }
        )
    return {
        "rows": [pot_summary(p, points.get(p.id, []), today) for p in pots],
        "debt_rows": debt_rows,
        "values": values,
        "errors": errors,
        "recorded_at": recorded_at,
        "saved": saved,
        "warnings": warnings or {},
    }


@router.get("/updates/new")
def log_balances(request: Request, session: SessionDep, saved: int | None = None):
    ctx = _batch_ctx(session, {}, [], datetime_input(), saved)
    return templates.TemplateResponse(request, "log_balances.html", ctx)


@router.post("/updates/new")
async def save_balances(request: Request, session: SessionDep):
    """Save every pot whose box was filled in; blank boxes are skipped."""
    form = await request.form()
    errors: list[str] = []
    when = parse_recorded_at(text(form, "recorded_at"), errors)
    note = text(form, "note", 500) or None
    values: dict[int, str] = {}
    to_save: list[tuple[int, int]] = []
    for pot in session.scalars(select(Pot).where(Pot.archived.is_(False))):
        raw = text(form, f"bal_{pot.id}")
        if not raw:
            continue
        values[pot.id] = raw
        try:
            pence = parse_pounds(raw)
        except ValueError as e:
            errors.append(f"{pot.name}: {e}")
            continue
        if pence < 0:
            errors.append(f"{pot.name}: balance can't be negative")
            continue
        to_save.append((pot.id, pence))
    debts_to_save: list[tuple[int, int]] = []
    for debt in session.scalars(select(Debt).where(Debt.archived.is_(False))):
        raw = text(form, f"debt_{debt.id}")
        if not raw:
            continue
        values[f"debt_{debt.id}"] = raw
        try:
            pence = parse_pounds(raw)
        except ValueError as e:
            errors.append(f"{debt.name}: {e}")
            continue
        if pence < 0:
            errors.append(f"{debt.name}: enter what you owe as a positive amount")
            continue
        debts_to_save.append((debt.id, pence))
    if not to_save and not debts_to_save and not errors:
        errors.append("Enter at least one balance")
    if errors:
        ctx = _batch_ctx(session, values, errors, text(form, "recorded_at"), None)
        return templates.TemplateResponse(request, "log_balances.html", ctx, status_code=400)
    if not text(form, "confirm_unusual"):
        warnings = _unusual(session, when.date(), to_save, debts_to_save)
        if warnings:
            ctx = _batch_ctx(session, values, [], text(form, "recorded_at"), None, warnings)
            return templates.TemplateResponse(request, "log_balances.html", ctx, status_code=400)
    session.add_all(
        PotUpdate(pot_id=pid, balance_pence=p, recorded_at=when, note=note) for pid, p in to_save
    )
    session.add_all(
        DebtUpdate(debt_id=did, balance_pence=p, recorded_at=when, note=note)
        for did, p in debts_to_save
    )
    session.commit()
    return redirect(f"/updates/new?saved={len(to_save) + len(debts_to_save)}")


def _unusual(
    session, day: dt.date, pots: list[tuple[int, int]], debts: list[tuple[int, int]]
) -> dict:
    """Warnings for balances that look like typos, keyed like the form's values."""
    pot_points = load_pot_points(session, [pid for pid, _ in pots])
    debt_points = load_debt_points(session)
    out: dict = {}
    for pid, pence in pots:
        pts = pot_points.get(pid)
        reason = unusual_balance(value_on(pts, day) if pts else None, pence)
        if reason:
            out[pid] = reason
    for did, pence in debts:
        pts = debt_points.get(did)
        reason = unusual_balance(value_on(pts, day) if pts else None, pence, debt=True)
        if reason:
            out[f"debt_{did}"] = reason
    return out


def _get_update(session, update_id: int) -> PotUpdate:
    update = session.get(PotUpdate, update_id)
    if update is None or update.deleted_at is not None:
        raise HTTPException(404, "Update not found")
    return update


@router.get("/updates/{update_id}/edit")
def edit_update(update_id: int, request: Request, session: SessionDep):
    update = _get_update(session, update_id)
    values = {
        "balance": pence_to_input(update.balance_pence),
        "recorded_at": datetime_input(update.recorded_at),
        "note": update.note or "",
    }
    return templates.TemplateResponse(
        request, "update_form.html", _edit_ctx(session, update, values, [])
    )


def _edit_ctx(session, update, values: dict, errors: list[str]) -> dict:
    return {
        "update": update,
        "values": values,
        "errors": errors,
        "history": earlier_versions(session, update),
        "first_logged": first_logged(session, update),
    }


@router.post("/updates/{update_id}/edit")
async def save_update(update_id: int, request: Request, session: SessionDep):
    update = _get_update(session, update_id)
    form = await request.form()
    values = {k: text(form, k) for k in ("balance", "recorded_at", "note")}
    errors: list[str] = []
    balance = None
    try:
        balance = parse_pounds(values["balance"])
        if balance < 0:
            errors.append("Balance can't be negative")
    except ValueError as e:
        errors.append(str(e))
    when = parse_recorded_at(values["recorded_at"], errors)
    if errors:
        return templates.TemplateResponse(
            request, "update_form.html", _edit_ctx(session, update, values, errors), status_code=400
        )
    revise(session, update, balance, when, values["note"][:500] or None)
    session.commit()
    return redirect(f"/pots/{update.pot_id}")


@router.post("/updates/{update_id}/delete")
def delete_update(update_id: int, session: SessionDep):
    update = _get_update(session, update_id)
    update.deleted_at = now()
    session.commit()
    return redirect(f"/pots/{update.pot_id}")


@router.get("/export/updates.csv")
def export_updates(session: SessionDep):
    rows = session.scalars(
        select(PotUpdate)
        .where(PotUpdate.deleted_at.is_(None))
        .options(selectinload(PotUpdate.pot).selectinload(Pot.owners))
        .order_by(PotUpdate.recorded_at, PotUpdate.id)
    ).all()
    debt_rows = session.scalars(
        select(DebtUpdate)
        .where(DebtUpdate.deleted_at.is_(None))
        .options(selectinload(DebtUpdate.debt).selectinload(Debt.owners))
    ).all()
    lines = [
        ("Pot", u.pot.name, u.pot.kind_label, u.pot.owners, u.recorded_at, u.balance_pence, u.note)
        for u in rows
    ] + [
        (
            "Debt",
            u.debt.name,
            u.debt.kind_label,
            u.debt.owners,
            u.recorded_at,
            u.balance_pence,
            u.note,
        )
        for u in debt_rows
    ]
    lines.sort(key=lambda line: line[4])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["category", "account", "type", "owners", "recorded_at", "balance_gbp", "note"])
    for category, name, kind, owners, when, pence, note in lines:
        writer.writerow(
            [
                category,
                name,
                kind,
                "; ".join(p.name for p in owners),
                when.isoformat(sep=" "),
                pence_to_input(pence),
                note or "",
            ]
        )
    filename = f"balances-{dt.date.today():%Y-%m-%d}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
