import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import alerts, anomaly, budget, forecast, recurring, savings  # noqa: E402
from tests.helpers import make_service, tx  # noqa: E402


class TestBudget(unittest.TestCase):
    def test_basic_summary_and_status(self):
        rows = [tx(1, "2024-11-01", "Salary", 1000), tx(2, "2024-11-02", "Rent", -700)]
        s = budget.analyse_budget(rows)
        self.assertEqual((s["total_income"], s["total_expense"], s["balance"], s["savings_rate"], s["status"]),
                         (1000, 700, 300, 30.0, "healthy"))
        self.assertEqual(budget.analyse_budget([tx(1, "2024-11-01", "Salary", 1000), tx(2, "2024-11-02", "Rent", -850)])["status"], "warning")
        self.assertEqual(budget.analyse_budget([tx(1, "2024-11-01", "Salary", 1000), tx(2, "2024-11-02", "Rent", -950)])["status"], "critical")

    def test_no_income_or_no_data_never_divides_by_zero(self):
        self.assertEqual(budget.analyse_budget([])["savings_rate"], 0.0)
        s = budget.analyse_budget([tx(1, "2024-11-02", "Rent", -50)])
        self.assertEqual((s["savings_rate"], s["status"]), (-100.0, "critical"))

    def test_budget_variance(self):
        s = budget.analyse_budget([tx(1, "2024-11-02", "Rent", -50)], monthly_budget=200)
        self.assertEqual((s["budget_variance"], s["budget_used_pct"]), (150, 25.0))

    def test_category_summary_sorted_expenses_only(self):
        rows = [tx(1, "2024-11-01", "Salary", 500), tx(2, "2024-11-02", "Netflix", -10), tx(3, "2024-11-03", "Supermarket", -90)]
        self.assertEqual(list(budget.category_summary(rows).items()), [("Groceries", 90.0), ("Entertainment", 10.0)])

    def test_month_over_month(self):
        s = {"2024-10": {"total_income": 100, "total_expense": 50, "savings_rate": 50.0},
             "2024-11": {"total_income": 100, "total_expense": 75, "savings_rate": 25.0}}
        m = budget.month_over_month(s, "2024-11")
        self.assertEqual((m["previous_month"], m["expense_change"], m["expense_change_pct"], m["savings_rate_change"]),
                         ("2024-10", 25, 50.0, -25.0))
        self.assertIsNone(budget.month_over_month(s, "2024-10"))
        self.assertIsNone(budget.month_over_month(s, "2030-01"))

    def test_budget_usage_status(self):
        rows = budget.budget_usage({"Food & Dining": 120, "Groceries": 90, "Shopping": 10}, {"Food & Dining": 100, "Groceries": 100, "Shopping": 100})
        self.assertEqual({r["category"]: r["status"] for r in rows}, {"Food & Dining": "over", "Groceries": "near", "Shopping": "ok"})
        self.assertEqual(budget.budget_usage({"Groceries": 85}, {"Groceries": 100})[0]["status"], "near")


class TestSavings(unittest.TestCase):
    def test_simple_plan(self):
        p = savings.calculate_savings_plan(600, "Laptop", 3000, 6)
        self.assertEqual((p["monthly_needed"], p["achievable"], p["months_to_goal"], p["shortfall"]), (500.0, True, 5, 0))

    def test_months_to_goal_rounds_up(self):
        self.assertEqual(savings.calculate_savings_plan(400, goal_amount=1000, months=12)["months_to_goal"], 3)  # 2.5 -> 3

    def test_not_achievable_reports_shortfall(self):
        p = savings.calculate_savings_plan(100, goal_amount=1200, months=6)
        self.assertEqual((p["monthly_needed"], p["achievable"], p["shortfall"], p["months_to_goal"]), (200.0, False, 100.0, 12))

    def test_interest_lowers_required_deposit(self):
        flat = savings.calculate_savings_plan(1000, goal_amount=12000, months=12)["monthly_needed"]
        grown = savings.calculate_savings_plan(1000, goal_amount=12000, months=12, annual_rate=6)["monthly_needed"]
        self.assertLess(grown, flat)
        # verify with the future-value formula: FV = P * ((1+r)^n - 1) / r
        r = 0.06 / 12
        self.assertAlmostEqual(grown * ((1 + r) ** 12 - 1) / r, 12000, delta=0.5)

    def test_current_savings_and_already_reached(self):
        self.assertEqual(savings.calculate_savings_plan(100, goal_amount=1000, months=10, current_savings=500)["monthly_needed"], 50.0)
        p = savings.calculate_savings_plan(0, goal_amount=1000, months=10, current_savings=1500)
        self.assertEqual((p["months_to_goal"], p["monthly_needed"], p["achievable"]), (0, 0.0, False))
        self.assertIn("already reached", p["message"])

    def test_zero_or_negative_surplus_has_consistent_shape(self):
        for surplus in (0, -50):
            p = savings.calculate_savings_plan(surplus, "Trip", 1000, 5)
            self.assertIsNone(p["months_to_goal"])
            self.assertFalse(p["achievable"])
            self.assertEqual(p["goal"], "Trip")           # the old code returned a different shape here

    def test_invalid_inputs_raise_value_error(self):
        for kw in (dict(months=0), dict(months=601), dict(months=1.5), dict(goal_amount=0), dict(goal_amount=-5),
                   dict(goal_amount=float("nan")), dict(annual_rate=-1), dict(annual_rate=101), dict(current_savings=-1)):
            args = dict(monthly_surplus=100, goal_amount=1000, months=10)
            args.update(kw)
            with self.assertRaises(ValueError, msg=kw):
                savings.calculate_savings_plan(**args)

    def test_goal_name_is_trimmed(self):
        self.assertEqual(savings.calculate_savings_plan(100, "  " + "x" * 200, 1000, 10)["goal"], "x" * 60)

    def test_tips_use_the_same_guidelines_as_alerts(self):
        cats = {"Food & Dining": 600.0}
        tips = savings.generate_saving_tips(cats, 2000, 40.0)
        self.assertEqual(tips[0]["category"], "Food & Dining")
        self.assertEqual(tips[0]["potential_saving"], 300.0)  # 600 - 15% of 2000
        self.assertEqual(savings.generate_saving_tips({}, 2000, 40.0)[0]["category"], "General")
        self.assertEqual(savings.generate_saving_tips({}, 0, 0.0)[0]["category"], "General")

    def test_tips_for_low_savings_rate(self):
        tips = savings.generate_saving_tips({}, 1000, 5.0)
        self.assertEqual(tips[0]["category"], "Savings habit")
        self.assertEqual(tips[0]["potential_saving"], 150.0)


class TestForecast(unittest.TestCase):
    def test_needs_two_months(self):
        self.assertIsNone(forecast.forecast_series([100]))
        self.assertIsNone(forecast.forecast_next_month({"2024-11": 5}, {}))

    def test_two_months_is_average(self):
        f = forecast.forecast_series([100, 200])
        self.assertEqual((f["predicted"], f["method"]), (150.0, "average"))

    def test_rising_trend_predicts_more_but_is_bounded(self):
        f = forecast.forecast_series([100, 110, 120, 130])
        self.assertGreater(f["predicted"], 115)
        wild = forecast.forecast_series([10, 10, 10, 1000])
        self.assertLessEqual(wild["predicted"], statistics_mean([10, 10, 10, 1000]) * 1.4 + 0.01)

    def test_range_contains_prediction_and_never_negative(self):
        f = forecast.forecast_series([5, 500, 5, 500])
        self.assertTrue(0 <= f["low"] <= f["predicted"] <= f["high"])

    def test_month_rollover(self):
        self.assertEqual(forecast.next_month("2024-12"), "2025-01")
        self.assertEqual(forecast.next_month("2024-02"), "2024-03")

    def test_category_forecast(self):
        f = forecast.forecast_next_month({"2024-10": 100, "2024-11": 120}, {"2024-10": {"A": 60, "B": 40}, "2024-11": {"A": 70, "B": 50}})
        self.assertEqual((f["month"], f["categories"]), ("2024-12", {"A": 65.0, "B": 45.0}))


def statistics_mean(xs):
    return sum(xs) / len(xs)


class TestRecurring(unittest.TestCase):
    def test_detects_monthly_subscription(self):
        rows = [tx(i, d, "Netflix", -15.99) for i, d in enumerate(["2024-09-02", "2024-10-02", "2024-11-02"], 1)]
        r = recurring.detect_recurring(rows)
        self.assertEqual((len(r), r[0]["monthly_cost"], r[0]["occurrences"], r[0]["next_expected"]), (1, 15.99, 3, "2024-12-02"))

    def test_ignores_irregular_or_varying(self):
        irregular = [tx(1, "2024-09-02", "Cafe", -5), tx(2, "2024-09-20", "Cafe", -5), tx(3, "2024-11-02", "Cafe", -5)]
        varying = [tx(4, "2024-09-02", "Gas Co", -50), tx(5, "2024-10-02", "Gas Co", -90)]
        single_month = [tx(6, "2024-09-02", "Rent", -500), tx(7, "2024-09-30", "Rent", -500)]
        self.assertEqual(recurring.detect_recurring(irregular + varying + single_month), [])

    def test_sample_data_finds_the_subscriptions(self):
        names = [r["description"] for r in make_service().snapshot()["recurring"]]
        for expected in ("Netflix Subscription", "Spotify", "Gym Membership", "YouTube Premium"):
            self.assertIn(expected, names)


class TestAnomaly(unittest.TestCase):
    def history(self, n=5, amount=-100):
        return [tx(i, f"2024-0{(i % 3) + 7}-1{i % 9}", "Supermarket", amount - i) for i in range(1, n + 1)]

    def test_flags_a_huge_charge_from_a_known_merchant(self):
        rows = self.history() + [tx(99, "2024-11-20", "Supermarket", -900)]
        self.assertEqual([u["id"] for u in anomaly.find_unusual(rows)], [99])

    def test_normal_variation_is_not_flagged(self):
        self.assertEqual(anomaly.find_unusual(self.history() + [tx(99, "2024-11-20", "Supermarket", -108)]), [])

    def test_no_false_alarm_for_a_different_kind_of_merchant_in_same_category(self):
        rows = [tx(i, f"2024-09-{10 + i}", "Taxi", -15) for i in range(1, 9)] + [tx(50, "2024-11-01", "Petrol Station", -60), tx(51, "2024-10-01", "Petrol Station", -55)]
        self.assertEqual(anomaly.find_unusual(rows), [])

    def test_new_merchant_compared_with_its_category(self):
        rows = [tx(i, f"2024-09-{10 + i}", f"Store {i}", -(40 + i)) for i in range(1, 10)] + [tx(99, "2024-11-05", "Clothing Store", -900)]
        self.assertEqual([u["id"] for u in anomaly.find_unusual(rows)], [99])

    def test_month_filter(self):
        rows = self.history() + [tx(99, "2024-11-20", "Supermarket", -900)]
        self.assertEqual(anomaly.find_unusual(rows, "2024-10"), [])

    def test_duplicates(self):
        rows = [tx(1, "2024-11-05", "Coffee Shop", -6.5), tx(2, "2024-11-06", "Coffee Shop", -6.5), tx(3, "2024-11-20", "Coffee Shop", -6.5)]
        d = anomaly.find_duplicates(rows)
        self.assertEqual([(x["first"]["id"], x["second"]["id"]) for x in d], [(1, 2)])


class TestAlerts(unittest.TestCase):
    def run_alerts(self, rows, **kw):
        summary = budget.analyse_budget(rows)
        return alerts.generate_alerts(summary, budget.category_summary(rows), summary["total_income"], **kw)

    def test_zero_income_does_not_crash(self):
        a = self.run_alerts([tx(1, "2024-11-02", "Restaurant", -50)])
        self.assertEqual(a[0]["type"], "danger")

    def test_deficit_is_danger_and_ordered_first(self):
        rows = [tx(1, "2024-11-01", "Salary", 100), tx(2, "2024-11-02", "Restaurant", -150)]
        a = self.run_alerts(rows)
        self.assertEqual(a[0]["title"], "Spending exceeds income")
        self.assertEqual([x["type"] for x in a], sorted([x["type"] for x in a], key=["danger", "warning", "info", "success"].index))

    def test_category_guideline_alert_and_healthy_message(self):
        rows = [tx(1, "2024-11-01", "Salary", 1000), tx(2, "2024-11-02", "Restaurant", -200)]
        titles = [a["title"] for a in self.run_alerts(rows)]
        self.assertIn("High Food & Dining spending", titles)
        healthy = [tx(1, "2024-11-01", "Salary", 1000), tx(2, "2024-11-02", "Restaurant", -10)]
        self.assertEqual(self.run_alerts(healthy)[0]["type"], "success")

    def test_budget_alerts(self):
        rows = [tx(1, "2024-11-01", "Salary", 1000), tx(2, "2024-11-02", "Supermarket", -120)]
        usage = budget.budget_usage(budget.category_summary(rows), {"Groceries": 100})
        self.assertIn("Groceries budget exceeded", [a["title"] for a in self.run_alerts(rows, budgets_usage=usage)])


class TestService(unittest.TestCase):
    def test_snapshot_shape_and_numbers(self):
        s = make_service().snapshot()
        self.assertEqual((s["month"], s["months"], s["transaction_count"]), ("2024-11", ["2024-09", "2024-10", "2024-11"], 30))
        self.assertEqual((s["budget"]["total_income"], s["budget"]["total_expense"]), (4300.0, 1271.72))
        self.assertEqual(s["forecast"]["month"], "2024-12")
        self.assertTrue(math.isfinite(s["savings_plan"]["monthly_needed"]))

    def test_other_months_and_errors(self):
        svc = make_service()
        self.assertEqual(svc.snapshot("2024-10")["month"], "2024-10")
        for bad in ("2030-01", "garbage", "2024-13"):
            with self.assertRaises(ValueError):
                svc.snapshot(bad)

    def test_empty_database(self):
        s = make_service(seed=False).snapshot()
        self.assertEqual((s["month"], s["months"], s["budget"]["balance"], s["forecast"]), (None, [], 0, None))

    def test_budgets_feed_alerts(self):
        svc = make_service()
        svc.store.set_budgets({"Groceries": 100})
        self.assertIn("Groceries budget exceeded", [a["title"] for a in svc.snapshot()["alerts"]])


if __name__ == "__main__":
    unittest.main()
