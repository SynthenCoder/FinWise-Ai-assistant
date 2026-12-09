"""FinWise - simple, transparent spending forecast.

This is a statistical estimate (least-squares trend blended with the average),
not a prediction you should rely on for big decisions. With fewer than two
months of history it refuses to guess.
"""
from __future__ import annotations

import statistics


def next_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y + (m == 12)}-{(m % 12) + 1:02d}"


def _trend_predict(values: list[float]) -> float:
    n = len(values)
    xs = list(range(n))
    mx, my = statistics.fmean(xs), statistics.fmean(values)
    denom = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom if denom else 0.0
    return my + slope * (n - mx)


def forecast_series(values: list[float]) -> dict | None:
    """Predict the next value of a monthly series. Returns None if < 2 points."""
    values = [v for v in values][-6:]
    if len(values) < 2:
        return None
    mean = statistics.fmean(values)
    if len(values) >= 3:
        # blend trend and mean, and keep the trend from running away
        blended = 0.5 * _trend_predict(values) + 0.5 * mean
        predicted = min(max(blended, mean * 0.6), mean * 1.4)
        method = "trend+average"
    else:
        predicted, method = mean, "average"
    spread = statistics.pstdev(values)
    margin = max(spread, predicted * 0.05)
    return {
        "predicted": round(max(predicted, 0), 2),
        "low": round(max(predicted - margin, 0), 2),
        "high": round(predicted + margin, 2),
        "method": method,
        "months_used": len(values),
    }


def forecast_next_month(monthly_expense: dict[str, float],
                        monthly_by_category: dict[str, dict[str, float]]) -> dict | None:
    months = sorted(monthly_expense)
    if len(months) < 2:
        return None
    total = forecast_series([monthly_expense[m] for m in months])
    categories = {}
    all_cats = {c for m in months for c in monthly_by_category.get(m, {})}
    for cat in all_cats:
        f = forecast_series([monthly_by_category.get(m, {}).get(cat, 0.0) for m in months])
        if f and f["predicted"] > 0:
            categories[cat] = f["predicted"]
    return {
        "month": next_month(months[-1]),
        "total": total,
        "categories": dict(sorted(categories.items(), key=lambda kv: -kv[1])),
        "disclaimer": "A simple statistical estimate based on your past months, not financial advice.",
    }
