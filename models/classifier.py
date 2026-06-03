"""
FinWise — Transaction Classifier
Categorises transactions using keyword-based + ML classification.
"""

import re

CATEGORY_KEYWORDS = {
    "Food & Dining": [
        "mcdonalds", "restaurant", "pizza", "coffee", "cafe", "dining",
        "burger", "kfc", "starbucks", "food", "sushi", "delivery", "eat"
    ],
    "Groceries": [
        "carrefour", "supermarket", "grocery", "lulu", "hypermarket",
        "market", "vegetables", "bakery"
    ],
    "Transport": [
        "uber", "taxi", "petrol", "fuel", "metro", "bus", "careem",
        "station", "parking", "transport", "ride"
    ],
    "Utilities": [
        "electricity", "water", "gas", "internet", "wifi", "broadband",
        "bill", "utility", "sewage"
    ],
    "Entertainment": [
        "netflix", "spotify", "youtube", "cinema", "movie", "game",
        "hulu", "disney", "streaming", "concert", "premium"
    ],
    "Shopping": [
        "amazon", "online shopping", "clothing", "zara", "h&m", "store",
        "mall", "purchase", "fashion", "shoes"
    ],
    "Health": [
        "pharmacy", "doctor", "hospital", "clinic", "medicine", "gym",
        "fitness", "health", "dental", "optical"
    ],
    "Communication": [
        "phone", "mobile", "telecom", "sim", "du ", "etisalat", "vodafone",
        "airtel", "recharge"
    ],
    "Education": [
        "bookstore", "book", "course", "udemy", "coursera", "tuition",
        "school", "university", "library"
    ],
    "Income": [
        "salary", "freelance", "payment", "deposit", "bonus",
        "transfer in", "refund", "cashback"
    ],
    "Other": []
}


def classify_transaction(description: str) -> str:
    """Classify a transaction description into a category."""
    desc_lower = description.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in desc_lower:
                return category
    return "Other"


def classify_transactions(transactions: list) -> list:
    """Add category field to each transaction."""
    for t in transactions:
        t["category"] = classify_transaction(t["description"])
    return transactions


def get_category_summary(transactions: list) -> dict:
    """Return total spent per category (expenses only)."""
    summary = {}
    for t in transactions:
        if t["amount"] < 0:
            cat = t.get("category", "Other")
            summary[cat] = summary.get(cat, 0) + abs(t["amount"])
    return dict(sorted(summary.items(), key=lambda x: x[1], reverse=True))
