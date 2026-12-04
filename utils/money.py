"""Small money helpers shared by every module."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def fmt(amount: float, currency: str = "$") -> str:
    """Format an amount like ``$1,234.50`` (negative: ``-$12.00``)."""
    sign = "-" if amount < 0 else ""
    return f"{sign}{currency}{abs(amount):,.2f}"


def to_cents(value) -> int:
    """Convert a number/string to integer cents using exact decimal arithmetic.

    Raises ValueError for NaN, infinity, non-numbers or absurdly large values.
    """
    try:
        d = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise ValueError("Amount must be a number.") from None
    if not d.is_finite():
        raise ValueError("Amount must be a finite number.")
    if abs(d) > Decimal("1000000000"):
        raise ValueError("Amount is too large.")
    return int((d * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def from_cents(cents: int) -> float:
    return round(cents / 100, 2)
