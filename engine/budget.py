"""FinWise - budget analysis: summaries, categories, month-over-month, budgets."""
from __future__ import annotations

from collections import defaultdict

HEALTHY_RATE = 20.0   # savings rate (%) considered healthy
WARNING_RATE = 10.0   # below this the situation is critical

# Share of monthly income that is a sensible ceiling per category. The same
# numbers drive the alerts AND the tips so the two never contradict each other.
GUIDELINE_SHARE = {
    "Food & Dining": 0.15,
    "Groceries": 0.15,
    "Entertainment": 0.07,
    "Shopping": 0.10,
    "Transport": 0.10,
}


def month_of(date: str) -> str:
    return date[:7]


def analyse_budget(transactions: list[dict], monthly_budget: float | None = None) -> dict:
    income = sum(t["amount"] for t in transactions if t["amount"] > 0)
    expense = sum(-t["amount"] for t in transactions if t["amount"] < 0)
    balance = income - expense
    savings_rate = (balance / income * 100) if income > 0 else (-100.0 if expense > 0 else 0.0)

    if savings_rate < WARNING_RATE:
        status = "critical"
    elif savings_rate < HEALTHY_RATE:
        status = "warning"
    else:
        status = "healthy"

    result = {
        "total_income": round(income, 2),
        "total_expense": round(expense, 2),
        "balance": round(balance, 2),
        "savings_rate": round(savings_rate, 1),
        "status": status,
    }
    if monthly_budget:
        result["budget_variance"] = round(monthly_budget - expense, 2)
        result["budget_used_pct"] = round(expense / monthly_budget * 100, 1)
    return result


def category_summary(transactions: list[dict]) -> dict[str, float]:
    """Total spent per category (expenses only), biggest first."""
    totals: dict[str, float] = defaultdict(float)
    for t in transactions:
        if t["amount"] < 0:
            totals[t.get("category", "Other")] += -t["amount"]
    return {k: round(v, 2) for k, v in sorted(totals.items(), key=lambda kv: -kv[1])}


def get_top_expenses(transactions: list[dict], top_n: int = 5) -> list[dict]:
    expenses = [t for t in transactions if t["amount"] < 0]
    expenses.sort(key=lambda t: t["amount"])
    return expenses[:top_n]


def get_daily_spending(transactions: list[dict]) -> dict[str, float]:
    daily: dict[str, float] = defaultdict(float)
    for t in transactions:
        if t["amount"] < 0:
            daily[t["date"]] += -t["amount"]
    return {k: round(v, 2) for k, v in sorted(daily.items())}


def monthly_summaries(transactions: list[dict]) -> dict[str, dict]:
    """{'2024-11': {total_income, total_expense, balance, savings_rate, status}, ...}"""
    by_month: dict[str, list[dict]] = defaultdict(list)
    for t in transactions:
        by_month[month_of(t["date"])].append(t)
    return {m: analyse_budget(rows) for m, rows in sorted(by_month.items())}


def month_over_month(summaries: dict[str, dict], month: str) -> dict | None:
    """Change versus the previous month that has data (None if there is none)."""
    months = sorted(summaries)
    if month not in months or months.index(month) == 0:
        return None
    prev = months[months.index(month) - 1]
    cur, old = summaries[month], summaries[prev]

    def pct(new, base):
        return round((new - base) / base * 100, 1) if base else None

    return {
        "previous_month": prev,
        "expense_change": round(cur["total_expense"] - old["total_expense"], 2),
        "expense_change_pct": pct(cur["total_expense"], old["total_expense"]),
        "income_change": round(cur["total_income"] - old["total_income"], 2),
        "income_change_pct": pct(cur["total_income"], old["total_income"]),
        "savings_rate_change": round(cur["savings_rate"] - old["savings_rate"], 1),
    }


def budget_usage(categories: dict[str, float], budgets: dict[str, float]) -> list[dict]:
    """How much of each user-set category budget has been used."""
    rows = []
    for category, limit in sorted(budgets.items()):
        spent = categories.get(category, 0.0)
        pct = round(spent / limit * 100, 1) if limit else 0.0
        rows.append({
            "category": category,
            "budget": round(limit, 2),
            "spent": round(spent, 2),
            "remaining": round(limit - spent, 2),
            "used_pct": pct,
            "status": "over" if pct > 100 else "near" if pct >= 80 else "ok",
        })
    return rows
