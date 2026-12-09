"""FinWise - savings planner and personalised tips."""
from __future__ import annotations

import math

from finance.engine.budget import GUIDELINE_SHARE, HEALTHY_RATE
from finance.utils.money import fmt

SAVINGS_GOALS = {
    "Emergency Fund": {"months_of_expenses": 3},
    "Vacation": {"default_amount": 2000, "months": 12},
    "New Laptop": {"default_amount": 1500, "months": 6},
    "Car Down Payment": {"default_amount": 10000, "months": 24},
    "Home Deposit": {"default_amount": 50000, "months": 60},
}

_TIP_TEXT = {
    "Food & Dining": "Cooking at home a few more evenings a week",
    "Groceries": "Planning meals and buying store brands",
    "Entertainment": "Cancelling unused subscriptions and streaming services",
    "Shopping": "A 48-hour wait rule before non-essential purchases",
    "Transport": "Public transport, carpooling or combining trips",
}


def calculate_savings_plan(monthly_surplus: float, goal_name: str | None = None,
                           goal_amount: float = 2000, months: int = 12,
                           annual_rate: float = 0.0, current_savings: float = 0.0,
                           currency: str = "$") -> dict:
    """Plan how to reach ``goal_amount`` in ``months``.

    ``monthly_surplus`` is what you can realistically put aside each month.
    ``annual_rate`` is the yearly interest in percent (compounded monthly).
    Raises ValueError for impossible inputs (the API turns that into HTTP 400).
    """
    if not isinstance(months, int) or not 1 <= months <= 600:
        raise ValueError("Months must be a whole number between 1 and 600.")
    if not (goal_amount > 0 and math.isfinite(goal_amount)):
        raise ValueError("Goal amount must be greater than zero.")
    if not (0 <= annual_rate <= 100 and math.isfinite(annual_rate)):
        raise ValueError("Interest rate must be between 0 and 100 percent.")
    if not (current_savings >= 0 and math.isfinite(current_savings)):
        raise ValueError("Current savings cannot be negative.")

    name = (goal_name or "Savings goal").strip()[:60] or "Savings goal"
    remaining = max(goal_amount - current_savings, 0.0)
    r = annual_rate / 100 / 12

    # Required deposit per month (annuity formula; plain division when r == 0)
    if remaining == 0:
        needed = 0.0
    elif r == 0:
        needed = remaining / months
    else:
        growth = (1 + r) ** months
        needed = (goal_amount - current_savings * growth) * r / (growth - 1)
        needed = max(needed, 0.0)

    # Months until the goal at the current surplus
    months_to_goal: int | None
    if remaining == 0:
        months_to_goal = 0
    elif monthly_surplus <= 0:
        months_to_goal = None
    elif r == 0:
        months_to_goal = math.ceil(remaining / monthly_surplus)
    else:
        ratio = (goal_amount * r + monthly_surplus) / (current_savings * r + monthly_surplus)
        months_to_goal = math.ceil(math.log(ratio) / math.log(1 + r))

    achievable = monthly_surplus > 0 and needed <= monthly_surplus + 1e-9
    shortfall = round(max(needed - max(monthly_surplus, 0), 0), 2)

    if remaining == 0:
        message = "You have already reached this goal."
    elif monthly_surplus <= 0:
        message = "You are spending at least as much as you earn, so there is nothing left to save yet."
    elif achievable:
        message = f"Save {fmt(needed, currency)} per month to reach {fmt(goal_amount, currency)} in {months} months."
    else:
        message = (f"Reaching {fmt(goal_amount, currency)} in {months} months needs {fmt(needed, currency)} per month, "
                   f"{fmt(shortfall, currency)} more than your surplus. At your current surplus it takes "
                   f"{months_to_goal} months.")

    return {
        "goal": name,
        "target_amount": round(goal_amount, 2),
        "months_planned": months,
        "monthly_needed": round(needed, 2),
        "available": round(monthly_surplus, 2),
        "achievable": achievable,
        "shortfall": shortfall,
        "months_to_goal": months_to_goal,
        "annual_rate": annual_rate,
        "current_savings": round(current_savings, 2),
        "message": message,
    }


def generate_saving_tips(category_summary: dict[str, float], income: float,
                         savings_rate: float | None = None, recurring: list[dict] | None = None,
                         currency: str = "$") -> list[dict]:
    """Tips ranked by how much they could save, based on the same guidelines as the alerts."""
    tips: list[dict] = []

    for category, share in GUIDELINE_SHARE.items():
        spent = category_summary.get(category, 0.0)
        ceiling = income * share
        if income > 0 and spent > ceiling:
            saving = round(spent - ceiling, 2)
            tips.append({
                "category": category,
                "tip": (f"You spent {fmt(spent, currency)} on {category.lower()}, above the guideline of "
                        f"{share:.0%} of income ({fmt(ceiling, currency)}). {_TIP_TEXT[category]} "
                        f"could bring you back under it."),
                "potential_saving": saving,
            })

    subs = [r for r in (recurring or []) if r.get("category") == "Entertainment"]
    if len(subs) >= 3:
        total = round(sum(s["monthly_cost"] for s in subs), 2)
        tips.append({
            "category": "Subscriptions",
            "tip": f"You pay for {len(subs)} entertainment subscriptions ({fmt(total, currency)} per month). "
                   "Keep the ones you use weekly and pause the rest.",
            "potential_saving": round(total * 0.3, 2),
        })

    if savings_rate is not None and income > 0 and savings_rate < HEALTHY_RATE:
        target_gap = round(income * HEALTHY_RATE / 100 - income * max(savings_rate, 0) / 100, 2)
        tips.append({
            "category": "Savings habit",
            "tip": f"Your savings rate is {savings_rate:.1f}%. Moving {fmt(target_gap, currency)} to savings on payday "
                   f"would reach the {HEALTHY_RATE:.0f}% target.",
            "potential_saving": target_gap,
        })

    tips.sort(key=lambda t: -t["potential_saving"])
    if not tips:
        tips.append({
            "category": "General",
            "tip": "Your spending is within the guidelines. A good next step is building an emergency fund "
                   "of about three months of expenses.",
            "potential_saving": 0,
        })
    return tips
