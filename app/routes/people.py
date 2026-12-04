from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..db import SessionDep
from ..forms import redirect, text
from ..models import Person
from ..web import templates

router = APIRouter(prefix="/people")


def _render(request: Request, session, errors: list[str], status: int = 200):
    people = session.scalars(
        select(Person).options(selectinload(Person.pots)).order_by(Person.name)
    ).all()
    return templates.TemplateResponse(
        request, "people.html", {"people": people, "errors": errors}, status_code=status
    )


@router.get("")
def list_people(request: Request, session: SessionDep):
    return _render(request, session, [])


def _check_name(session, name: str, exclude_id: int = -1) -> list[str]:
    if not name:
        return ["Name is required"]
    if session.scalar(select(Person.id).where(Person.name == name, Person.id != exclude_id)):
        return [f"There's already someone called '{name}'"]
    return []


@router.post("")
async def add_person(request: Request, session: SessionDep):
    name = text(await request.form(), "name", 80)
    if errors := _check_name(session, name):
        return _render(request, session, errors, 400)
    session.add(Person(name=name))
    session.commit()
    return redirect("/people")


@router.post("/{person_id}")
async def rename_person(person_id: int, request: Request, session: SessionDep):
    person = session.get(Person, person_id) or _missing()
    name = text(await request.form(), "name", 80)
    if errors := _check_name(session, name, person.id):
        return _render(request, session, errors, 400)
    person.name = name
    session.commit()
    return redirect("/people")


@router.post("/{person_id}/delete")
def delete_person(person_id: int, session: SessionDep):
    person = session.get(Person, person_id) or _missing()
    session.delete(person)  # removes them as an owner; pots and history are kept
    session.commit()
    return redirect("/people")


def _missing():
    raise HTTPException(404, "Person not found")
