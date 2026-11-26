"""FinWise - transaction classifier.

How it works (and why it replaced the old "first substring wins" approach):

1. The description is normalised (lower-case, accents and apostrophes removed:
   "McDonald's" -> "mcdonalds").
2. It is split into whole words, so "store" no longer matches inside
   "bookstore", and "eat" no longer matches inside "great".
3. Longest phrases are matched first ("phone bill" beats "bill",
   "uber eats" beats "uber") and each category collects a weighted score.
4. The sign of the amount is respected: money coming in is only ever
   income, money going out is never income.
5. Unknown but similar words are matched fuzzily ("starbuks" -> starbucks).
6. Rules learned from the user's own corrections always win.

The ``confidence`` value is a heuristic score between 0 and 1, not a
calibrated probability.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Food & Dining": [
        "mcdonalds", "burger king", "restaurant", "pizza", "coffee", "cafe", "dining", "dinner",
        "lunch", "breakfast", "burger", "kfc", "starbucks", "sushi", "food delivery", "takeaway",
        "bakery cafe", "bistro", "diner", "ramen", "kimchi", "momo", "uber eats", "doordash",
        "deliveroo", "foodpanda", "foodmandu", "baemin", "subway", "dominos", "eat", "tea house",
    ],
    "Groceries": [
        "carrefour", "supermarket", "grocery", "groceries", "lulu", "hypermarket", "market",
        "vegetables", "bakery", "walmart", "tesco", "aldi", "emart", "homeplus", "lotte mart",
        "bhatbhateni", "big mart", "fruit", "butcher",
    ],
    "Transport": [
        "uber", "taxi", "petrol", "fuel", "metro", "bus", "careem", "parking", "transport", "ride",
        "gas station", "petrol station", "train", "subway fare", "kakao taxi", "kakao t", "t money",
        "tmoney", "pathao", "tootle", "toll", "tuktuk", "lyft", "cab",
    ],
    "Utilities": [
        "electricity", "water", "gas", "internet", "wifi", "broadband", "bill", "utility",
        "utilities", "sewage", "gas bill", "water bill", "electric", "heating",
    ],
    "Entertainment": [
        "netflix", "spotify", "youtube", "youtube premium", "cinema", "movie", "game", "gaming",
        "hulu", "disney", "streaming", "concert", "amazon prime", "playstation", "steam",
        "karaoke", "theatre", "theater", "apple music", "twitch",
    ],
    "Shopping": [
        "amazon", "online shopping", "clothing", "zara", "h&m", "store", "mall",
        "fashion", "shoes", "coupang", "ebay", "aliexpress", "daraz", "ikea", "electronics",
        "clothes", "shopping",
    ],
    "Health": [
        "pharmacy", "doctor", "hospital", "clinic", "medicine", "gym", "fitness", "health",
        "dental", "dentist", "optical", "gym membership", "yoga", "physio", "medical",
    ],
    "Communication": [
        "phone", "mobile", "telecom", "sim", "etisalat", "vodafone", "airtel", "recharge",
        "phone bill", "mobile bill", "ncell", "ntc", "nepal telecom", "skt", "lg uplus", "verizon",
        "t mobile", "data plan",
    ],
    "Education": [
        "bookstore", "book", "books", "course", "udemy", "coursera", "tuition", "school",
        "university", "library", "textbook", "exam fee", "stationery", "edx",
    ],
    "Housing": ["rent", "mortgage", "landlord", "lease", "apartment", "deposit refund", "maintenance fee"],
    "Insurance": ["insurance", "premium payment", "policy"],
    "Travel": ["flight", "airline", "hotel", "airbnb", "booking", "hostel", "airport", "visa fee", "tour"],
    "Cash & ATM": ["atm", "withdrawal", "cash"],
    "Fees & Charges": ["bank fee", "service charge", "late fee", "overdraft", "fee", "charge", "penalty"],
    "Income": [
        "salary", "freelance", "deposit", "bonus", "transfer in", "refund", "cashback", "dividend",
        "interest", "payroll", "wage", "stipend", "scholarship", "income",
    ],
    "Other": [],
}

INCOME_CATEGORY = "Income"
EXPENSE_CATEGORIES = [c for c in CATEGORY_KEYWORDS if c != INCOME_CATEGORY]
ALL_CATEGORIES = list(CATEGORY_KEYWORDS)
_PRIORITY = {name: i for i, name in enumerate(CATEGORY_KEYWORDS)}


@dataclass(frozen=True)
class Classification:
    category: str
    confidence: float
    method: str  # "rule" | "keyword" | "fuzzy" | "fallback"


# --------------------------------------------------------------------------- text
def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("&", " and ")
    text = re.sub(r"['`]", "", text)           # mcdonald's -> mcdonalds
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _stem(token: str) -> str:
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in normalize(text).split()]


# ------------------------------------------------------------------ keyword index
def _build_index():
    index: dict[tuple[str, ...], list[str]] = {}
    for category, words in CATEGORY_KEYWORDS.items():
        for word in words:
            key = tuple(_tokens(word))
            if key:
                index.setdefault(key, [])
                if category not in index[key]:
                    index[key].append(category)
    return index


_INDEX = _build_index()
_MAX_PHRASE = max(len(k) for k in _INDEX)
_VOCAB = sorted({k[0] for k in _INDEX if len(k) == 1 and len(k[0]) >= 5})


def _weight(n_tokens: int) -> float:
    return 1.0 + 1.5 * (n_tokens - 1)


def _score(tokens: list[str], allowed: set[str]) -> tuple[dict[str, float], bool]:
    """Greedy longest-match scoring. Returns (scores, used_fuzzy)."""
    scores: dict[str, float] = {}
    used_fuzzy = False
    i = 0
    while i < len(tokens):
        matched = False
        for n in range(min(_MAX_PHRASE, len(tokens) - i), 0, -1):
            cats = _INDEX.get(tuple(tokens[i:i + n]))
            if cats:
                for cat in cats:
                    if cat in allowed:
                        scores[cat] = scores.get(cat, 0.0) + _weight(n)
                        matched = True
                if matched:
                    i += n
                    break
        if matched:
            continue
        tok = tokens[i]
        if len(tok) >= 5 and not tok.isdigit():
            close = difflib.get_close_matches(tok, _VOCAB, n=1, cutoff=0.82)
            if close:
                for cat in _INDEX[(close[0],)]:
                    if cat in allowed:
                        scores[cat] = scores.get(cat, 0.0) + 0.6
                        used_fuzzy = True
        i += 1
    return scores, used_fuzzy


# ----------------------------------------------------------------------- public API
def classify_detailed(description: str, amount: float | None = None,
                      rules: dict[str, str] | None = None) -> Classification:
    tokens = _tokens(description)

    # 1. rules learned from the user's corrections (longest pattern wins)
    if rules:
        best: tuple[int, str] | None = None
        for pattern, category in rules.items():
            p = _tokens(pattern)
            if p and any(tokens[i:i + len(p)] == p for i in range(len(tokens) - len(p) + 1)):
                if best is None or len(p) > best[0]:
                    best = (len(p), category)
        if best:
            return Classification(best[1], 1.0, "rule")

    # 2. the sign of the amount decides which categories are possible
    if amount is not None and amount > 0:
        allowed = {INCOME_CATEGORY}
    elif amount is not None and amount < 0:
        allowed = set(EXPENSE_CATEGORIES)
    else:
        allowed = set(ALL_CATEGORIES)

    scores, used_fuzzy = _score(tokens, allowed)
    if scores:
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], _PRIORITY[kv[0]]))
        top, second = ranked[0][1], (ranked[1][1] if len(ranked) > 1 else 0.0)
        confidence = round(min(0.99, top / (top + second + 0.35)), 2)
        return Classification(ranked[0][0], confidence, "fuzzy" if used_fuzzy and top < 1 else "keyword")

    if amount is not None and amount > 0:
        return Classification(INCOME_CATEGORY, 0.5, "fallback")
    return Classification("Other", 0.0, "fallback")


def classify_transaction(description: str, amount: float | None = None,
                         rules: dict[str, str] | None = None) -> str:
    return classify_detailed(description, amount, rules).category


def classify_transactions(transactions: list[dict], rules: dict[str, str] | None = None) -> list[dict]:
    """Add ``category``, ``confidence`` and ``category_source`` to each transaction.

    A category chosen manually by the user (``override``) always wins.
    """
    for t in transactions:
        if t.get("override"):
            t["category"], t["confidence"], t["category_source"] = t["override"], 1.0, "manual"
        else:
            result = classify_detailed(t["description"], t["amount"], rules)
            t["category"], t["confidence"], t["category_source"] = result.category, result.confidence, result.method
        t["type"] = "income" if t["amount"] > 0 else "expense"
    return transactions


def learn_pattern(description: str) -> str:
    """Pattern stored when the user fixes a category: the normalised description."""
    return normalize(description)

tokenize = _tokens  # public alias used by the chat engine
