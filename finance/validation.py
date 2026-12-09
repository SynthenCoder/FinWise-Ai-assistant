"""Strict validation for everything that enters the database."""
from __future__ import annotations

import re
from datetime import datetime

from finance.utils.money import to_cents

MAX_DESCRIPTION = 120
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def parse_date(value) -> str:
    """Return an ISO date string (YYYY-MM-DD) or raise ValueError."""
    text = str(value or "").strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Date must look like 2024-11-30.") from None


def clean_description(value) -> str:
    text = " ".join(str(value or "").split())
    if _CONTROL.search(text):
        raise ValueError("Description contains invalid characters.")
    if not 1 <= len(text) <= MAX_DESCRIPTION:
        raise ValueError(f"Description must be 1-{MAX_DESCRIPTION} characters.")
    return text


def parse_amount_cents(value) -> int:
    cents = to_cents(value)
    if cents == 0:
        raise ValueError("Amount cannot be zero.")
    return cents
