"""Money is stored as integer pence everywhere; these helpers convert at the edges."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def parse_pounds(text: str) -> int:
    """Turn user input such as '£1,234.56' into pence (123456)."""
    cleaned = (text or "").strip().replace("£", "").replace(",", "").replace(" ", "")
    if not cleaned:
        raise ValueError("Enter an amount")
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"'{text}' isn't a valid amount") from None
    if not amount.is_finite():
        raise ValueError(f"'{text}' isn't a valid amount")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_gbp(pence: int | float | None, decimals: bool = True) -> str:
    if pence is None:
        return "–"
    pence = round(pence)
    sign = "-" if pence < 0 else ""
    p = abs(pence)
    if decimals:
        return f"{sign}£{p // 100:,}.{p % 100:02d}"
    return f"{sign}£{round(p / 100):,}"


def parse_rate(text: str) -> int:
    """Turn an interest rate such as '4.25%' into hundredths of a percent (425)."""
    cleaned = (text or "").strip().replace("%", "").replace(" ", "")
    try:
        rate = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"'{text}' isn't a valid rate") from None
    if not rate.is_finite() or rate < 0 or rate > 100:
        raise ValueError("enter a rate between 0% and 100%")
    return int((rate * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_rate(bp: int | None) -> str:
    """425 -> '4.25%', 410 -> '4.1%', 500 -> '5%'."""
    if bp is None:
        return ""
    return f"{Decimal(bp) / 100:f}".rstrip("0").rstrip(".") + "%" if bp % 100 else f"{bp // 100}%"


def rate_to_input(bp: int | None) -> str:
    return format_rate(bp).removesuffix("%")


def monthly_interest(pence: int, bp: int | None) -> int:
    """Roughly a month's interest on a balance at a yearly rate (AER or APR), in pence."""
    if not bp or pence <= 0:
        return 0
    return round(pence * ((1 + bp / 10_000) ** (1 / 12) - 1))


def pence_to_input(pence: int | None) -> str:
    """Plain value for an <input>, e.g. 123456 -> '1234.56'."""
    if pence is None:
        return ""
    sign = "-" if pence < 0 else ""
    p = abs(pence)
    return f"{sign}{p // 100}.{p % 100:02d}"
