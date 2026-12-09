"""FinWise - recurring payment (subscription / bill) detection."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from finance.ml.classifier import normalize


def _d(s: str) -> date:
    return date.fromisoformat(s)


def detect_recurring(transactions: list[dict]) -> list[dict]:
    """Find expenses that repeat roughly monthly with a similar amount.

    A group qualifies when the same merchant appears in at least two different
    months, amounts stay within 10% of each other and consecutive charges are
    25-35 days apart.
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in transactions:
        if t["amount"] < 0:
            key = normalize(t["description"])
            if key:
                groups[key].append(t)

    found = []
    for key, items in groups.items():
        items = sorted(items, key=lambda t: t["date"])
        if len({t["date"][:7] for t in items}) < 2:
            continue
        amounts = [-t["amount"] for t in items]
        if max(amounts) > min(amounts) * 1.10:
            continue
        gaps = [(_d(b["date"]) - _d(a["date"])).days for a, b in zip(items, items[1:])]
        if not gaps or not all(25 <= g <= 35 for g in gaps):
            continue
        monthly = round(sum(amounts) / len(amounts), 2)
        last = _d(items[-1]["date"])
        found.append({
            "description": items[-1]["description"],
            "category": items[-1].get("category", "Other"),
            "monthly_cost": monthly,
            "occurrences": len(items),
            "last_date": items[-1]["date"],
            "next_expected": (last + timedelta(days=30)).isoformat(),
        })
    return sorted(found, key=lambda r: -r["monthly_cost"])
