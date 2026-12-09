import datetime as dt
from pathlib import Path

from fastapi.templating import Jinja2Templates

from . import providers
from .models import DEBT_KINDS, GOAL_KINDS, KIND_SLOTS, POT_KINDS, PRIORITIES, RATE_KINDS
from .money import format_gbp, format_rate, monthly_interest, pence_to_input

templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")

# Provider logos: app/static/logos/banks/<key>.svg or .png, where <key> is the provider's name in lower
# case with spaces and punctuation removed ("Trading 212" -> trading212.png). See providers.py.
LOGO_DIR = Path(__file__).resolve().parent / "static" / "logos" / "banks"


def _load_logos() -> dict[str, str]:
    files = (
        sorted(LOGO_DIR.glob("*.svg")) + sorted(LOGO_DIR.glob("*.png")) if LOGO_DIR.exists() else []
    )
    logos: dict[str, str] = {}
    for f in files:
        logos.setdefault(providers.key(f.stem), f"/static/logos/banks/{f.name}")
    return logos


LOGOS = _load_logos()


def provider_logo(provider: str | None) -> str | None:
    """URL of the provider's (or lender's) logo, if there is one. Aliases count: 'Amex' works."""
    if not provider:
        return None
    listed = providers.find(provider)
    return LOGOS.get(providers.key(listed.name if listed else provider))


# What the provider picker suggests, for the page's JavaScript.
PROVIDER_CHOICES = [
    {"name": p.name, "group": p.group, "aliases": list(p.aliases), "logo": provider_logo(p.name)}
    for p in sorted(providers.PROVIDERS, key=lambda p: p.name.lower())
]


def _nice_date(d: dt.date | dt.datetime | None) -> str:
    return f"{d.day} {d:%b %Y}" if d else ""


def _nice_datetime(d: dt.datetime | None) -> str:
    return f"{d.day} {d:%b %Y, %H:%M}" if d else ""


def _pct(x: float) -> str:
    return f"{x:.0f}%" if float(x).is_integer() else f"{x:.1f}%"


def _ago(days: int | None) -> str:
    if days is None:
        return "never"
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 60:
        return f"{days} days ago"
    return f"{days // 30} months ago"


env = templates.env
env.filters.update(
    gbp=format_gbp,
    gbp0=lambda p: format_gbp(p, decimals=False),
    pence_input=pence_to_input,
    rate=format_rate,
    pct=_pct,
    nice_date=_nice_date,
    nice_datetime=_nice_datetime,
    ago=_ago,
)
env.globals["POT_KINDS"] = POT_KINDS
env.globals["provider_logo"] = provider_logo
env.globals["PROVIDER_CHOICES"] = PROVIDER_CHOICES


def _next_deadline(debt) -> dt.date | None:
    from .services.debts import next_deadline

    return next_deadline(debt, dt.date.today())


env.globals["next_deadline"] = _next_deadline
env.globals["CSS_VERSION"] = int(
    (Path(__file__).resolve().parent / "static" / "app.css").stat().st_mtime
)
env.globals["DEBT_KINDS"] = DEBT_KINDS
env.globals["KIND_SLOTS"] = KIND_SLOTS
env.globals["PRIORITIES"] = PRIORITIES
env.globals["RATE_KINDS"] = RATE_KINDS
env.globals["monthly_interest"] = monthly_interest
env.globals["GOAL_KINDS"] = GOAL_KINDS
