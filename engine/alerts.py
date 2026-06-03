"""
FinWise — Alert Engine
Generates smart financial alerts based on spending patterns.
"""

from datetime import datetime


def generate_alerts(transactions: list, budget_summary: dict,
                    category_summary: dict, income: float) -> list:
    alerts = []

    # 1. Low balance alert
    if budget_summary["balance"] < income * 0.1:
        alerts.append({
            "type": "danger",
            "icon": "🔴",
            "title": "Low Balance Warning",
            "message": f"Your remaining balance is {budget_summary['balance']:.2f}, "
                       f"only {budget_summary['savings_rate']}% of income. "
                       "Reduce discretionary spending immediately."
        })

    # 2. Overspending on food
    food_spend = category_summary.get("Food & Dining", 0)
    if food_spend > income * 0.20:
        alerts.append({
            "type": "warning",
            "icon": "🟡",
            "title": "High Food & Dining Spend",
            "message": f"You spent {food_spend:.2f} on food this month — "
                       f"that's {food_spend/income*100:.1f}% of your income. "
                       "Recommended limit is 15%."
        })

    # 3. Entertainment overspend
    ent_spend = category_summary.get("Entertainment", 0)
    if ent_spend > income * 0.07:
        alerts.append({
            "type": "warning",
            "icon": "🟡",
            "title": "Entertainment Budget Exceeded",
            "message": f"Entertainment spending ({ent_spend:.2f}) exceeds 7% of income. "
                       "Check for unused subscriptions."
        })

    # 4. No savings alert
    if budget_summary["savings_rate"] < 10:
        alerts.append({
            "type": "danger",
            "icon": "🔴",
            "title": "Critical: No Meaningful Savings",
            "message": "You are saving less than 10% of your income. "
                       "Aim for at least 20% to build financial security."
        })

    # 5. Positive alert
    if budget_summary["savings_rate"] >= 20:
        alerts.append({
            "type": "success",
            "icon": "🟢",
            "title": "Great Job!",
            "message": f"You saved {budget_summary['savings_rate']}% of your income this month. "
                       "Consider investing the surplus."
        })

    # 6. Large single transaction alert
    for t in transactions:
        if t["amount"] < -200:
            alerts.append({
                "type": "info",
                "icon": "🔵",
                "title": "Large Transaction Detected",
                "message": f"A transaction of {abs(t['amount']):.2f} was recorded: "
                           f"'{t['description']}' on {t['date']}."
            })
            break  # only flag one

    return alerts
