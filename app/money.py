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


def pence_to_input(pence: int | None) -> str:
    """Plain value for an <input>, e.g. 123456 -> '1234.56'."""
    if pence is None:
        return ""
    sign = "-" if pence < 0 else ""
    p = abs(pence)
    return f"{sign}{p // 100}.{p % 100:02d}"
