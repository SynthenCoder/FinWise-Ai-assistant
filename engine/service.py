"""FinWise - the service layer.

One place that turns raw stored transactions into everything the dashboard,
the rule-based chat and the optional Claude agent need. Having a single
service means all three always agree on the numbers.
"""
from __future__ import annotations

import re
from collections import defaultdict

from engine import alerts as alerts_mod
from engine import anomaly, budget, forecast, recurring, savings
from models.classifier import classify_transactions, learn_pattern
from storage.store import Store

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class FinanceService:
    def __init__(self, store: Store, currency: str = "$"):
        self.store = store
        self.currency = currency

    # -------------------------------------------------------------------- data
    def transactions(self) -> list[dict]:
        return classify_transactions(self.store.all_transactions(), self.store.get_rules())

    def months(self, txs: list[dict] | None = None) -> list[str]:
        txs = self.transactions() if txs is None else txs
        return sorted({t["date"][:7] for t in txs})

    def resolve_month(self, month: str | None, txs: list[dict]) -> str | None:
        months = self.months(txs)
        if not months:
            return None
        if month is None:
            return months[-1]
        if not MONTH_RE.match(month) or month not in months:
            raise ValueError(f"No data for month '{month}'. Available: {', '.join(months)}.")
        return month

    def recategorise(self, tx_id: int, category: str | None) -> bool:
        """Manual category change; also teaches the classifier for next time."""
        tx = self.store.get(tx_id)
        if tx is None:
            return False
        self.store.set_category(tx_id, category)
        if category:
            pattern = learn_pattern(tx["description"])
            if pattern:
                self.store.add_rule(pattern, category)
        return True

    # ---------------------------------------------------------------- analytics
    def snapshot(self, month: str | None = None) -> dict:
        """Everything about one month (default: the latest), plus cross-month insights."""
        txs = self.transactions()
        month = self.resolve_month(month, txs)
        in_month = [t for t in txs if t["date"][:7] == month] if month else []

        summary = budget.analyse_budget(in_month)
        income = summary["total_income"]
        categories = budget.category_summary(in_month)
        summaries = budget.monthly_summaries(txs)
        budgets = self.store.get_budgets()
        usage = budget.budget_usage(categories, budgets)

        by_month_cat: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for t in txs:
            if t["amount"] < 0:
                by_month_cat[t["date"][:7]][t["category"]] += -t["amount"]
        monthly_expense = {m: s["total_expense"] for m, s in summaries.items()}
        fc = forecast.forecast_next_month(monthly_expense, {m: dict(v) for m, v in by_month_cat.items()})

        recurring_items = recurring.detect_recurring(txs)
        unusual = anomaly.find_unusual(txs, month)
        duplicates = anomaly.find_duplicates(txs, month)
        top = budget.get_top_expenses(in_month, 5)

        alert_list = alerts_mod.generate_alerts(
            summary, categories, income, budgets_usage=usage, unusual=unusual,
            duplicates=duplicates, largest=top[0] if top else None, currency=self.currency)
        tips = savings.generate_saving_tips(
            categories, income, summary["savings_rate"], recurring_items, self.currency)

        avg_expense = (sum(monthly_expense.values()) / len(monthly_expense)) if monthly_expense else 0.0
        emergency = savings.calculate_savings_plan(
            max(summary["balance"], 0), "Emergency Fund",
            max(round(avg_expense * 3, 2), 1.0), 12, currency=self.currency)

        return {
            "month": month,
            "months": self.months(txs),
            "currency": self.currency,
            "budget": summary,
            "categories": categories,
            "category_rows": self._category_rows(in_month),
            "top_expenses": top,
            "daily_spend": budget.get_daily_spending(in_month),
            "month_over_month": budget.month_over_month(summaries, month) if month else None,
            "monthly_trend": [{"month": m, **s} for m, s in summaries.items()],
            "budgets_usage": usage,
            "budgets": budgets,
            "savings_plan": emergency,
            "tips": tips,
            "alerts": alert_list,
            "forecast": fc,
            "recurring": recurring_items,
            "unusual": unusual,
            "duplicates": duplicates,
            "transaction_count": len(in_month),
        }

    @staticmethod
    def _category_rows(in_month: list[dict]) -> list[dict]:
        total = sum(-t["amount"] for t in in_month if t["amount"] < 0) or 1
        cats = budget.category_summary(in_month)
        return [{"category": c, "amount": a, "share": round(a / total * 100, 1)} for c, a in cats.items()]

    def average_monthly_surplus(self) -> float:
        summaries = budget.monthly_summaries(self.transactions())
        if not summaries:
            return 0.0
        return round(sum(s["balance"] for s in summaries.values()) / len(summaries), 2)

    def plan_goal(self, goal_name, goal_amount, months, annual_rate=0.0, current_savings=0.0) -> dict:
        return savings.calculate_savings_plan(
            self.average_monthly_surplus(), goal_name, goal_amount, months,
            annual_rate, current_savings, self.currency)
