"""Small helpers for reading HTML form values with friendly error messages."""

import datetime as dt

from fastapi.responses import RedirectResponse

from .models import now


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def text(form, key: str, max_len: int | None = None) -> str:
    value = str(form.get(key) or "").strip()
    return value[:max_len] if max_len else value


def parse_date(value: str, label: str, errors: list[str], required: bool = True) -> dt.date | None:
    value = (value or "").strip()
    if not value:
        if required:
            errors.append(f"{label} is required")
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        errors.append(f"{label} isn't a valid date")
        return None


def parse_recorded_at(value: str, errors: list[str]) -> dt.datetime | None:
    value = (value or "").strip()
    if not value:
        return now()
    try:
        when = dt.datetime.fromisoformat(value)
    except ValueError:
        errors.append("Date and time isn't valid")
        return None
    if when > now() + dt.timedelta(hours=1):
        errors.append("Updates can't be dated in the future")
        return None
    return when


def datetime_input(value: dt.datetime | None = None) -> str:
    return (value or now()).strftime("%Y-%m-%dT%H:%M")
