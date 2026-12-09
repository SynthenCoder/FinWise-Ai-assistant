"""FinWise - unusual spending and possible duplicate charges."""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date

from finance.ml.classifier import normalize

MERCHANT_HISTORY = 3    # past charges from the same merchant needed to judge it
CATEGORY_HISTORY = 8    # fallback: past charges in the same category
Z_MERCHANT = 3.5        # modified z-score thresholds
Z_CATEGORY = 5.0


def _modified_z(amount: float, history: list[float]) -> tuple[float, float]:
    """Robust "modified z-score" (median + MAD): one huge purchase cannot
    hide itself by inflating the average. Returns (score, median)."""
    med = statistics.median(history)
    mad = statistics.median(abs(h - med) for h in history)
    if mad == 0:
        return (float("inf") if amount > med * 1.5 else 0.0), med
    return 0.6745 * (amount - med) / mad, med


def find_unusual(transactions: list[dict], month: str | None = None) -> list[dict]:
    """Expenses far above what is normal for that merchant (or, for brand-new
    merchants, for that category). Comparing a petrol fill-up with taxi rides
    would raise false alarms, so the merchant baseline comes first."""
    expenses = [t for t in transactions if t["amount"] < 0]
    by_merchant: dict[str, list[dict]] = defaultdict(list)
    by_category: dict[str, list[dict]] = defaultdict(list)
    for t in expenses:
        by_merchant[normalize(t["description"])].append(t)
        by_category[t.get("category", "Other")].append(t)

    unusual = []
    for t in expenses:
        if month and not t["date"].startswith(month):
            continue
        amount = -t["amount"]
        merchant = [-o["amount"] for o in by_merchant[normalize(t["description"])] if o["id"] != t["id"]]
        if len(merchant) >= MERCHANT_HISTORY:
            history, limit = merchant, Z_MERCHANT
        elif not merchant:  # first time we see this merchant: compare with its category
            history = [-o["amount"] for o in by_category[t.get("category", "Other")] if o["id"] != t["id"]]
            limit = Z_CATEGORY
            if len(history) < CATEGORY_HISTORY:
                continue
        else:               # 1-2 earlier charges: too little to judge fairly
            continue
        score, med = _modified_z(amount, history)
        if score >= limit and amount >= med * 1.5:
            unusual.append({**t, "typical": round(med, 2), "score": round(min(score, 99.0), 1)})
    return sorted(unusual, key=lambda u: -u["score"])


def find_duplicates(transactions: list[dict], month: str | None = None) -> list[dict]:
    """The same merchant and amount charged twice within two days."""
    seen: dict[tuple[str, float], list[dict]] = defaultdict(list)
    for t in transactions:
        if t["amount"] < 0:
            seen[(normalize(t["description"]), t["amount"])].append(t)

    dupes = []
    for items in seen.values():
        items = sorted(items, key=lambda t: t["date"])
        for a, b in zip(items, items[1:]):
            gap = (date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days
            if gap <= 2 and (not month or b["date"].startswith(month)):
                dupes.append({"first": a, "second": b, "days_apart": gap})
    return dupes
