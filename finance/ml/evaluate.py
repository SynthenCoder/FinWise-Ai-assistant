"""Measure the transaction classifier on labelled data.

Usage:  python scripts/evaluate_classifier.py [path/to/labelled.csv ...]

Compares the new classifier with the ORIGINAL keyword classifier (kept below
as a baseline) so the improvement is measured, not claimed.
"""
from __future__ import annotations

import csv
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from finance.ml.classifier import classify_transaction  # noqa: E402

# ---- the original FinWise classifier, unchanged (first substring match wins) ----
_OLD = {
    "Food & Dining": ["mcdonalds", "restaurant", "pizza", "coffee", "cafe", "dining", "burger", "kfc", "starbucks", "food", "sushi", "delivery", "eat"],
    "Groceries": ["carrefour", "supermarket", "grocery", "lulu", "hypermarket", "market", "vegetables", "bakery"],
    "Transport": ["uber", "taxi", "petrol", "fuel", "metro", "bus", "careem", "station", "parking", "transport", "ride"],
    "Utilities": ["electricity", "water", "gas", "internet", "wifi", "broadband", "bill", "utility", "sewage"],
    "Entertainment": ["netflix", "spotify", "youtube", "cinema", "movie", "game", "hulu", "disney", "streaming", "concert", "premium"],
    "Shopping": ["amazon", "online shopping", "clothing", "zara", "h&m", "store", "mall", "purchase", "fashion", "shoes"],
    "Health": ["pharmacy", "doctor", "hospital", "clinic", "medicine", "gym", "fitness", "health", "dental", "optical"],
    "Communication": ["phone", "mobile", "telecom", "sim", "du ", "etisalat", "vodafone", "airtel", "recharge"],
    "Education": ["bookstore", "book", "course", "udemy", "coursera", "tuition", "school", "university", "library"],
    "Income": ["salary", "freelance", "payment", "deposit", "bonus", "transfer in", "refund", "cashback"],
    "Other": [],
}


def old_classify(description: str) -> str:
    d = description.lower()
    for cat, words in _OLD.items():
        if any(w in d for w in words):
            return cat
    return "Other"


def load(path: str):
    with open(path, newline="", encoding="utf-8") as fh:
        return [(r["description"], float(r["amount"]), r["category"]) for r in csv.DictReader(fh)]


def evaluate(rows, fn):
    correct, errors = 0, []
    for desc, amount, truth in rows:
        pred = fn(desc, amount)
        if pred == truth:
            correct += 1
        else:
            errors.append((desc, amount, truth, pred))
    return correct / len(rows), errors


def main(paths):
    for path in paths:
        rows = load(path)
        new_acc, new_err = evaluate(rows, lambda d, a: classify_transaction(d, a))
        old_acc, _ = evaluate(rows, lambda d, a: old_classify(d))
        print(f"\n{os.path.basename(path)}: {len(rows)} labelled transactions")
        print(f"  original keyword classifier : {old_acc:6.1%}")
        print(f"  new classifier              : {new_acc:6.1%}")
        if new_err:
            print("  remaining mistakes:")
            for d, a, truth, pred in new_err:
                print(f"    {d!r:42} expected {truth!r}, got {pred!r}")
        per = defaultdict(lambda: [0, 0])
        for d, a, truth in rows:
            per[truth][1] += 1
            per[truth][0] += classify_transaction(d, a) == truth
        weak = [(c, ok / n) for c, (ok, n) in per.items() if ok / n < 1]
        if weak:
            print("  categories below 100%: " + ", ".join(f"{c} ({v:.0%})" for c, v in sorted(weak, key=lambda x: x[1])))


if __name__ == "__main__":
    main(sys.argv[1:] or [os.path.join(ROOT, "tests", "data", "labelled_dev.csv")])
