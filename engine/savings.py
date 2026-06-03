"""
FinWise — Savings Planner
Generates personalised savings goals and monthly targets.
"""


SAVINGS_GOALS = {
    "Emergency Fund":    {"multiplier": 3, "unit": "monthly expenses"},
    "Vacation":          {"default_amount": 2000,  "months": 12},
    "New Laptop":        {"default_amount": 1500,  "months": 6},
    "Car Down Payment":  {"default_amount": 10000, "months": 24},
    "Home Deposit":      {"default_amount": 50000, "months": 60},
}


def calculate_savings_plan(balance: float, income: float, goal_name: str = None,
                            goal_amount: float = None, months: int = 12) -> dict:
    """Calculate how much to save per month to reach a goal."""
    if balance <= 0:
        return {
            "message": "You are currently spending more than you earn. No savings possible.",
            "monthly_savings": 0,
            "achievable": False
        }

    target = goal_amount or 2000
    monthly_needed = round(target / months, 2)
    achievable     = monthly_needed <= balance
    months_needed  = round(target / balance) if balance > 0 else None

    return {
        "goal":            goal_name or "General Savings",
        "target_amount":   target,
        "months_planned":  months,
        "monthly_needed":  monthly_needed,
        "available":       round(balance, 2),
        "achievable":      achievable,
        "months_to_goal":  months_needed,
        "message":         (
            f"Save {monthly_needed} per month to reach {target} in {months} months."
            if achievable else
            f"Goal is tight. At current surplus you'll reach {target} in {months_needed} months."
        )
    }


def generate_saving_tips(category_summary: dict, income: float) -> list:
    """Generate personalised saving tips based on spending patterns."""
    tips = []

    food = category_summary.get("Food & Dining", 0)
    entertainment = category_summary.get("Entertainment", 0)
    shopping = category_summary.get("Shopping", 0)
    transport = category_summary.get("Transport", 0)

    if food > income * 0.15:
        tips.append({
            "category": "Food & Dining",
            "tip": f"You spent {food:.0f} on dining — over 15% of income. "
                   "Cooking at home 3x per week could save ~30% of this.",
            "potential_saving": round(food * 0.3, 2)
        })

    if entertainment > income * 0.05:
        tips.append({
            "category": "Entertainment",
            "tip": f"You have {entertainment:.0f} in entertainment costs. "
                   "Review your subscriptions — cancel unused ones.",
            "potential_saving": round(entertainment * 0.4, 2)
        })

    if shopping > income * 0.10:
        tips.append({
            "category": "Shopping",
            "tip": f"Shopping expenses ({shopping:.0f}) are high. "
                   "Try a 48-hour wait rule before non-essential purchases.",
            "potential_saving": round(shopping * 0.25, 2)
        })

    if transport > income * 0.08:
        tips.append({
            "category": "Transport",
            "tip": f"Transport costs ({transport:.0f}) could be reduced "
                   "by using public transport or carpooling.",
            "potential_saving": round(transport * 0.2, 2)
        })

    if not tips:
        tips.append({
            "category": "General",
            "tip": "Your spending looks balanced! Consider investing your surplus.",
            "potential_saving": 0
        })

    return tips
