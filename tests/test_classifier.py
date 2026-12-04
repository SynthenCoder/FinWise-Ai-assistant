import csv
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.classifier import classify_detailed, classify_transaction as c, normalize  # noqa: E402
from scripts.evaluate_classifier import evaluate, load, old_classify  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data")


class TestOldBugsStayFixed(unittest.TestCase):
    def test_substring_false_positives(self):
        self.assertEqual(c("Bookstore", -22), "Education")        # used to be Shopping ("store")
        self.assertEqual(c("Great Eastern Restaurant", -30), "Food & Dining")
        self.assertNotEqual(c("Business Lunch Cafe", -20), "Transport")  # "bus" inside "business"

    def test_phrase_beats_single_word(self):
        self.assertEqual(c("Phone Bill", -35), "Communication")    # used to be Utilities ("bill")
        self.assertEqual(c("Internet Bill", -50), "Utilities")
        self.assertEqual(c("Uber Eats Order", -20), "Food & Dining")
        self.assertEqual(c("Uber Ride", -12), "Transport")
        self.assertEqual(c("Amazon Prime Video", -9), "Entertainment")

    def test_apostrophes_and_case(self):
        self.assertEqual(c("McDonald's", -18), "Food & Dining")    # used to be Other
        self.assertEqual(c("MCDONALDS #123", -18), "Food & Dining")
        self.assertEqual(normalize("McDonald’s  Café"), "mcdonalds cafe")

    def test_sign_of_amount_decides_income(self):
        self.assertEqual(c("Credit Card Payment", -200), "Other")  # used to be Income ("payment")
        self.assertEqual(c("Salary Deposit", 3500), "Income")
        self.assertEqual(c("Amazon Refund", 40), "Income")
        self.assertEqual(c("Unknown deposit", 50), "Income")
        self.assertNotEqual(c("Salary", -10), "Income")

    def test_typos_are_matched_fuzzily(self):
        r = classify_detailed("Starbuks Coffe", -5)
        self.assertEqual((r.category, r.method in ("fuzzy", "keyword")), ("Food & Dining", True))
        self.assertEqual(c("Netflx", -15), "Entertainment")

    def test_unknown_falls_back_to_other_with_zero_confidence(self):
        r = classify_detailed("Zxqv Blorp", -5)
        self.assertEqual((r.category, r.confidence, r.method), ("Other", 0.0, "fallback"))

    def test_user_rules_win(self):
        rules = {"zxqv blorp": "Health"}
        self.assertEqual(classify_detailed("ZXQV Blorp Store", -5, rules).category, "Health")
        self.assertEqual(classify_detailed("ZXQV Blorp", -5, rules).method, "rule")
        self.assertEqual(c("Netflix", -15, {"netflix": "Education"}), "Education")

    def test_empty_and_weird_input_never_crash(self):
        for text in ("", "   ", "!!!", "💸💸", "a" * 5000, "\x00\x01"):
            self.assertIsInstance(c(text, -1), str)


class TestMeasuredAccuracy(unittest.TestCase):
    """Guards against regressions; the numbers come from scripts/evaluate_classifier.py."""

    def test_dev_set(self):
        rows = load(os.path.join(DATA, "labelled_dev.csv"))
        acc, _ = evaluate(rows, lambda d, a: c(d, a))
        self.assertGreaterEqual(acc, 0.97)

    def test_holdout_set_and_beats_original(self):
        rows = load(os.path.join(DATA, "labelled_holdout.csv"))
        new, _ = evaluate(rows, lambda d, a: c(d, a))
        old, _ = evaluate(rows, lambda d, a: old_classify(d))
        self.assertGreaterEqual(new, 0.92)
        self.assertGreater(new, old + 0.3)

    def test_labels_are_valid_categories(self):
        from models.classifier import ALL_CATEGORIES
        for name in ("labelled_dev.csv", "labelled_holdout.csv"):
            with open(os.path.join(DATA, name), encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    self.assertIn(row["category"], ALL_CATEGORIES, row)


if __name__ == "__main__":
    unittest.main()
