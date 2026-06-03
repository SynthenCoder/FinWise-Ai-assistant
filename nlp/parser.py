"""
FinWise — NLP Intent Parser
Handles natural language financial queries from the user.
"""

import re


def parse_query(query: str, budget_summary: dict,
                category_summary: dict, tips: list, alerts: list) -> str:
    q = query.lower().strip()

    # ── Spending queries ──────────────────────────────────────────
    if any(w in q for w in ["how much", "spent", "spend", "spending"]):
        for cat in category_summary:
            if cat.lower() in q:
                return (f"You spent **{category_summary[cat]:.2f}** on "
                        f"**{cat}** this month.")
        total = budget_summary["total_expense"]
        return f"Your total spending this month is **{total:.2f}**."

    # ── Income queries ────────────────────────────────────────────
    if any(w in q for w in ["income", "earn", "salary", "how much did i make"]):
        return (f"Your total income this month is "
                f"**{budget_summary['total_income']:.2f}**.")

    # ── Balance / savings ────────────────────────────────────────
    if any(w in q for w in ["balance", "left", "remaining", "savings", "save"]):
        bal  = budget_summary["balance"]
        rate = budget_summary["savings_rate"]
        return (f"Your current balance is **{bal:.2f}**, "
                f"which is **{rate}%** of your income. "
                + ("Great savings rate! 🎉" if rate >= 20
                   else "Try to save at least 20% of your income."))

    # ── Status / health ──────────────────────────────────────────
    if any(w in q for w in ["status", "health", "doing", "financial", "overall"]):
        s = budget_summary["status"]
        emoji = {"healthy": "🟢", "warning": "🟡", "critical": "🔴"}.get(s, "")
        return (f"Your financial health is **{s.upper()}** {emoji}. "
                f"Income: {budget_summary['total_income']:.2f} | "
                f"Expenses: {budget_summary['total_expense']:.2f} | "
                f"Balance: {budget_summary['balance']:.2f}.")

    # ── Tips ─────────────────────────────────────────────────────
    if any(w in q for w in ["tip", "advice", "suggest", "improve", "help", "recommend"]):
        if tips:
            t = tips[0]
            return (f"💡 **Tip — {t['category']}:** {t['tip']} "
                    f"Potential saving: **{t['potential_saving']:.2f}** per month.")
        return "Your spending looks well-balanced! Keep it up."

    # ── Alerts ───────────────────────────────────────────────────
    if any(w in q for w in ["alert", "warn", "problem", "issue", "concern"]):
        danger = [a for a in alerts if a["type"] == "danger"]
        if danger:
            return f"{danger[0]['icon']} **{danger[0]['title']}:** {danger[0]['message']}"
        return "✅ No critical alerts at the moment. Your finances look stable."

    # ── Afford query ────────────────────────────────────────────
    if "afford" in q or "can i buy" in q:
        bal = budget_summary["balance"]
        match = re.search(r'(\d+[\.,]?\d*)', q)
        if match:
            amount = float(match.group(1).replace(",", "."))
            if amount <= bal:
                return (f"✅ Yes, you can afford it. "
                        f"It costs **{amount:.2f}** and your balance is **{bal:.2f}**.")
            else:
                return (f"❌ Not recommended. It costs **{amount:.2f}** but "
                        f"your remaining balance is only **{bal:.2f}**.")
        return f"Your current balance is **{bal:.2f}**. What amount are you considering?"

    # ── Biggest expense ──────────────────────────────────────────
    if any(w in q for w in ["biggest", "largest", "most", "top"]):
        if category_summary:
            top_cat = max(category_summary, key=category_summary.get)
            return (f"Your biggest spending category is **{top_cat}** "
                    f"at **{category_summary[top_cat]:.2f}** this month.")

    # ── Default ──────────────────────────────────────────────────
    return ("I can help with: spending by category, income, balance, "
            "financial tips, alerts, and affordability checks. "
            "Try asking: *'How much did I spend on food?'* or "
            "*'What is my financial status?'*")
