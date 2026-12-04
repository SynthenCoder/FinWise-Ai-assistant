import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nlp.entities import extract_amount, extract_category, extract_duration_months, extract_months, extract_rate  # noqa: E402
from nlp.parser import parse_query  # noqa: E402
from nlp.state import ConversationState, StateStore  # noqa: E402
from tests.helpers import make_service  # noqa: E402

MONTHS = ["2024-09", "2024-10", "2024-11"]


class TestEntities(unittest.TestCase):
    def test_category_aliases_and_typos(self):
        for q, want in [("how much on food", "Food & Dining"), ("eating out", "Food & Dining"), ("my groceries", "Groceries"),
                        ("spent on grocerys", "Groceries"), ("transprot costs", "Transport"), ("rent", "Housing"),
                        ("Cash & ATM", "Cash & ATM"), ("hello there", None)]:
            self.assertEqual(extract_category(q), want, q)

    def test_months(self):
        self.assertEqual(extract_months("in october", MONTHS)["months"], ["2024-10"])
        self.assertEqual(extract_months("compare sep and nov", MONTHS)["months"], ["2024-09", "2024-11"])
        self.assertEqual(extract_months("last month", MONTHS)["months"], ["2024-10"])
        self.assertEqual(extract_months("this month", MONTHS)["months"], ["2024-11"])
        self.assertEqual(extract_months("2024-09 spending", MONTHS)["months"], ["2024-09"])
        self.assertEqual(extract_months("in june", MONTHS), {"months": [], "unavailable": ["June"]})
        self.assertEqual(extract_months("may I ask something", MONTHS)["months"], [])   # the verb, not the month

    def test_amounts(self):
        cases = {"can I afford 500?": 500, "a $1,200.50 laptop": 1200.5, "save 5k": 5000, "NPR 20000": 20000,
                 "save 5000 in 10 months": 5000, "spent in october 2024": None, "interest 5%": None, "1.5 million": 1_500_000}
        for q, want in cases.items():
            self.assertEqual(extract_amount(q), want, q)

    def test_durations_and_rates(self):
        self.assertEqual(extract_duration_months("in 10 months"), 10)
        self.assertEqual(extract_duration_months("within 2 years"), 24)
        self.assertEqual(extract_duration_months("in six months"), 6)
        self.assertEqual(extract_duration_months("in a year"), 12)
        self.assertIsNone(extract_duration_months("no duration"))
        self.assertEqual(extract_rate("at 4.5% interest"), 4.5)


class TestParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = make_service()

    def ask(self, q, state=None):
        return parse_query(q, self.svc, state or ConversationState())

    def test_intents(self):
        cases = {
            "How much did I spend on food?": "spend", "How much did I make?": "income", "How much did I earn last month": "income",
            "What is my financial status?": "status", "Can I afford 500?": "afford", "Give me a saving tip": "tips",
            "What is my biggest expense?": "biggest", "Where does most of my money go?": "biggest",
            "Compare this month to last month": "compare", "Did I spend more than last month?": "compare",
            "predict my spending next month": "forecast", "How much will I spend next month?": "forecast",
            "show my subscriptions": "subscriptions", "I want to save 5000 in 10 months": "goal", "how long to save 3000?": "goal",
            "any unusual charges?": "alerts", "how are my budgets": "budget", "what is my balance": "balance",
            "hello": "greeting", "thanks!": "thanks", "what can you do": "help",
        }
        for q, want in cases.items():
            self.assertEqual(self.ask(q)["intent"], want, q)

    def test_category_question_answers_with_the_category_total(self):
        r = self.ask("How much did I spend on food?")
        self.assertIn("**$167.25**", r["response"])          # the README promised this; the old code returned the total
        self.assertIn("Food & Dining", r["response"])
        self.assertEqual(r["entities"]["category"], "Food & Dining")

    def test_income_is_not_confused_with_spending(self):
        self.assertIn("$4,300.00", self.ask("how much did I make this month")["response"])

    def test_numbers_come_from_the_data(self):
        self.assertIn("$1,271.72", self.ask("total spending")["response"])
        self.assertIn("$1,268.67", self.ask("spending in october")["response"])
        self.assertIn("$3,028.28", self.ask("what is my balance")["response"])

    def test_afford_verdicts(self):
        self.assertIn("comfortably", self.ask("Can I afford 500?")["response"])
        self.assertIn("Not from this month", self.ask("Can I afford 9000?")["response"])
        self.assertIn("What amount", self.ask("Can I afford it?")["response"])

    def test_goal_with_and_without_duration(self):
        self.assertIn("$500.00 per month", self.ask("I want to save 5000 in 10 months")["response"])
        self.assertIn("2 months", self.ask("how long to save 3000?")["response"])
        self.assertIn("How much", self.ask("my savings goal")["response"])

    def test_followups_use_conversation_state(self):
        st = ConversationState()
        self.ask("How much did I spend on food?", st)
        r = self.ask("and last month?", st)
        self.assertEqual((r["intent"], r["entities"]["months"]), ("spend", ["2024-10"]))
        self.assertIn("$176.90", r["response"])
        r = self.ask("what about transport?", st)
        self.assertEqual(r["entities"]["category"], "Transport")

    def test_followup_without_context_is_not_guessed(self):
        self.assertEqual(self.ask("and last month?")["intent"], "unknown")

    def test_missing_month_is_explained(self):
        r = self.ask("how much did I spend in june")
        self.assertIn("don't have data for June", r["response"])
        self.assertIn("2024-09", r["response"])

    def test_unknown_gets_suggestions(self):
        r = self.ask("blah blah xyz")
        self.assertEqual((r["intent"], r["confidence"]), ("unknown", 0.0))
        self.assertTrue(r["suggestions"])

    def test_forecast_needs_history(self):
        from tests.helpers import make_service as ms
        svc = ms(seed=False)
        svc.store.add("2024-11-01", "Salary", 1000)
        svc.store.add("2024-11-02", "Rent", -100)
        self.assertIn("at least two months", parse_query("predict next month", svc)["response"])

    def test_empty_database(self):
        from tests.helpers import make_service as ms
        self.assertIn("no transaction data", parse_query("how much did I spend", ms(seed=False))["response"].lower())

    def test_weird_input_never_crashes(self):
        for q in ("", "   ", "?" * 400, "💸", "<script>alert(1)</script>", "how much did i spend on " + "x" * 400, "\x00"):
            self.assertIn("response", self.ask(q))


class TestState(unittest.TestCase):
    def test_anonymous_has_no_memory(self):
        s = StateStore()
        a = s.get(None); a.last_intent = "spend"
        self.assertIsNone(s.get(None).last_intent)
        self.assertIsNone(s.get("bad id!").last_intent)

    def test_named_conversation_remembers_and_is_bounded(self):
        s = StateStore(max_items=3)
        s.get("conversation-1").last_intent = "spend"
        self.assertEqual(s.get("conversation-1").last_intent, "spend")
        for i in range(5):
            s.get(f"conversation-x{i}")
        self.assertLessEqual(len(s._items), 3)
        self.assertIsNone(s.get("conversation-1").last_intent)  # evicted

    def test_history_is_trimmed(self):
        st = ConversationState()
        for i in range(20):
            st.remember("user", f"q{i}")
        self.assertEqual(len(st.history), 8)


if __name__ == "__main__":
    unittest.main()
