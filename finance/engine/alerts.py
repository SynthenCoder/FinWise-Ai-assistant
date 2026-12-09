"""FinWise - smart alerts, ordered from most to least urgent."""
from __future__ import annotations

from finance.engine.budget import GUIDELINE_SHARE, HEALTHY_RATE, WARNING_RATE
from finance.utils.money import fmt

_ICON = {"danger": "🔴", "warning": "🟡", "info": "🔵", "success": "🟢"}
_ORDER = {"danger": 0, "warning": 1, "info": 2, "success": 3}


def _alert(kind: str, title: str, message: str, **extra) -> dict:
    return {"type": kind, "icon": _ICON[kind], "title": title, "message": message, **extra}


def generate_alerts(budget_summary: dict, category_summary: dict, income: float, *,
                    budgets_usage: list[dict] | None = None, unusual: list[dict] | None = None,
                    duplicates: list[dict] | None = None, largest: dict | None = None,
                    currency: str = "$") -> list[dict]:
    alerts: list[dict] = []
    rate = budget_summary["savings_rate"]
    balance = budget_summary["balance"]

    if budget_summary["total_expense"] > income:
        alerts.append(_alert("danger", "Spending exceeds income",
                             f"You spent {fmt(budget_summary['total_expense'], currency)} but earned "
                             f"{fmt(income, currency)} this month, a deficit of {fmt(-balance, currency)}."))
    elif rate < WARNING_RATE:
        alerts.append(_alert("danger", "Very low savings",
                             f"You kept only {rate}% of your income. Aim for at least {HEALTHY_RATE:.0f}%."))
    elif rate < HEALTHY_RATE:
        alerts.append(_alert("warning", "Below the savings target",
                             f"You kept {rate}% of your income; the target is {HEALTHY_RATE:.0f}%."))
    else:
        alerts.append(_alert("success", "Great job!",
                             f"You saved {rate}% of your income this month. Consider building an emergency fund."))

    if income > 0:
        for category, share in GUIDELINE_SHARE.items():
            spent = category_summary.get(category, 0.0)
            if spent > income * share:
                alerts.append(_alert("warning", f"High {category} spending",
                                     f"{fmt(spent, currency)} on {category.lower()} is {spent / income * 100:.1f}% of "
                                     f"income; the guideline is {share:.0%}.", category=category))

    for row in budgets_usage or []:
        if row["status"] == "over":
            alerts.append(_alert("danger", f"{row['category']} budget exceeded",
                                 f"You spent {fmt(row['spent'], currency)} of your {fmt(row['budget'], currency)} budget "
                                 f"({row['used_pct']}%).", category=row["category"]))
        elif row["status"] == "near":
            alerts.append(_alert("warning", f"{row['category']} budget almost used",
                                 f"{row['used_pct']}% of your {fmt(row['budget'], currency)} budget is gone.",
                                 category=row["category"]))

    for u in (unusual or [])[:3]:
        alerts.append(_alert("info", "Unusual charge",
                             f"'{u['description']}' on {u['date']} was {fmt(-u['amount'], currency)}, much more than your "
                             f"typical {u['category'].lower()} charge of {fmt(u['typical'], currency)}.",
                             transaction_id=u["id"]))

    for d in (duplicates or [])[:3]:
        a, b = d["first"], d["second"]
        alerts.append(_alert("info", "Possible duplicate charge",
                             f"'{b['description']}' was charged {fmt(-b['amount'], currency)} on {a['date']} and again on "
                             f"{b['date']}. Check this was intended.", transaction_id=b["id"]))

    if largest and income > 0 and -largest["amount"] > income * 0.15 and not unusual:
        alerts.append(_alert("info", "Large transaction",
                             f"'{largest['description']}' on {largest['date']} was {fmt(-largest['amount'], currency)}, "
                             f"over 15% of your monthly income.", transaction_id=largest["id"]))

    return sorted(alerts, key=lambda a: _ORDER[a["type"]])
