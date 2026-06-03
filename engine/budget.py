"""
FinWise — Budget Analyser
Calculates financial summary, surplus/deficit, and spending ratios.
"""


def analyse_budget(transactions: list, monthly_budget: float = None) -> dict:
    total_income  = sum(t["amount"] for t in transactions if t["amount"] > 0)
    total_expense = sum(abs(t["amount"]) for t in transactions if t["amount"] < 0)
    balance       = total_income - total_expense
    savings_rate  = (balance / total_income * 100) if total_income > 0 else 0

    status = "healthy"
    if savings_rate < 10:
        status = "critical"
    elif savings_rate < 20:
        status = "warning"

    result = {
        "total_income":   round(total_income, 2),
        "total_expense":  round(total_expense, 2),
        "balance":        round(balance, 2),
        "savings_rate":   round(savings_rate, 1),
        "status":         status,
    }

    if monthly_budget:
        result["budget_variance"]    = round(monthly_budget - total_expense, 2)
        result["budget_used_pct"]    = round(total_expense / monthly_budget * 100, 1)

    return result


def get_top_expenses(transactions: list, top_n: int = 5) -> list:
    """Return the top N individual expenses."""
    expenses = [t for t in transactions if t["amount"] < 0]
    expenses.sort(key=lambda x: x["amount"])
    return expenses[:top_n]


def get_daily_spending(transactions: list) -> dict:
    """Return spending grouped by date."""
    daily = {}
    for t in transactions:
        if t["amount"] < 0:
            daily[t["date"]] = daily.get(t["date"], 0) + abs(t["amount"])
    return dict(sorted(daily.items()))
