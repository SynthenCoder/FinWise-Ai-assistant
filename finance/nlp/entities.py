"""FinWise - pull categories, months, amounts and durations out of a question."""
from __future__ import annotations

import difflib
import re

from finance.ml.classifier import ALL_CATEGORIES, tokenize

CATEGORY_ALIASES: dict[str, list[str]] = {
    "Food & Dining": ["food", "dining", "eating out", "restaurant", "cafe", "coffee", "takeaway", "meals", "lunch", "dinner"],
    "Groceries": ["grocery", "groceries", "supermarket", "food shopping"],
    "Transport": ["transport", "transportation", "taxi", "uber", "fuel", "petrol", "commute", "commuting", "gas"],
    "Utilities": ["utilities", "utility", "electricity", "water", "internet", "bills", "bill"],
    "Entertainment": ["entertainment", "fun", "movies", "cinema", "streaming", "games"],
    "Shopping": ["shopping", "clothes", "clothing", "amazon"],
    "Health": ["health", "medical", "pharmacy", "gym", "doctor", "fitness"],
    "Communication": ["communication", "phone", "mobile"],
    "Education": ["education", "books", "school", "tuition", "course", "courses"],
    "Housing": ["housing", "rent", "mortgage"],
    "Insurance": ["insurance"],
    "Travel": ["travel", "flights", "flight", "hotel", "holiday", "vacation"],
    "Cash & ATM": ["cash", "atm", "withdrawals"],
    "Fees & Charges": ["fees", "charges"],
}

_ALIAS_INDEX: dict[tuple[str, ...], str] = {}
for _cat, _aliases in CATEGORY_ALIASES.items():
    for _a in _aliases:
        _ALIAS_INDEX[tuple(tokenize(_a))] = _cat
for _cat in ALL_CATEGORIES:
    _ALIAS_INDEX[tuple(tokenize(_cat))] = _cat
_ALIAS_MAX = max(len(k) for k in _ALIAS_INDEX)
_ALIAS_WORDS = sorted({k[0] for k in _ALIAS_INDEX if len(k) == 1 and len(k[0]) >= 5})


def extract_category(query: str) -> str | None:
    tokens = tokenize(query)
    i = 0
    while i < len(tokens):
        for n in range(min(_ALIAS_MAX, len(tokens) - i), 0, -1):
            cat = _ALIAS_INDEX.get(tuple(tokens[i:i + n]))
            if cat:
                return cat
        i += 1
    for tok in tokens:  # typos such as "grocerys" or "transprot"
        if len(tok) >= 5:
            close = difflib.get_close_matches(tok, _ALIAS_WORDS, n=1, cutoff=0.84)
            if close:
                return _ALIAS_INDEX[(close[0],)]
    return None


# ------------------------------------------------------------------------ months
_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
_ISO = re.compile(r"\b(20\d\d)-(0[1-9]|1[0-2])\b")
_NAME = re.compile(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b(?:\s+(20\d\d))?")
_PREP = re.compile(r"\b(in|for|during|of|since|from|to|and|vs|versus|with)\s*$")


def extract_months(query: str, available: list[str]) -> dict:
    """Return {'months': [YYYY-MM, ...], 'unavailable': [labels]} in query order."""
    q = query.lower()
    found: list[tuple[int, str]] = []
    missing: list[str] = []

    for m in _ISO.finditer(q):
        label = f"{m.group(1)}-{m.group(2)}"
        (found if label in available else missing).append((m.start(), label) if label in available else label)

    for m in _NAME.finditer(q):
        word, year = m.group(1), m.group(2)
        if word == "may" and not (year or _PREP.search(q[:m.start()])):
            continue
        number = _MONTHS[word]
        if year:
            label = f"{year}-{number:02d}"
            candidates = [label] if label in available else []
        else:
            candidates = [a for a in available if int(a[5:7]) == number]
            label = word.capitalize()
        if candidates:
            found.append((m.start(), candidates[-1]))
        else:
            missing.append(label)

    ordered = [label for _, label in sorted(found)]
    deduped = list(dict.fromkeys(ordered))
    if not available:
        return {"months": [], "unavailable": missing}
    current = available[-1]
    previous = available[-2] if len(available) > 1 else None
    if re.search(r"\b(last|previous|prior) month\b", q):
        if previous:
            deduped.append(previous)
        else:
            missing.append("last month")
    if re.search(r"\bthis month\b|\bcurrent month\b", q):
        deduped.append(current)
    return {"months": list(dict.fromkeys(deduped)), "unavailable": missing}


# ----------------------------------------------------------------------- numbers
_WORD_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "eighteen": 18, "twenty four": 24}
_DURATION = re.compile(
    r"\b(\d+(?:\.\d+)?|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|eighteen)\s*"
    r"(months?|mos?|years?|yrs?)\b")
_RATE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_AMOUNT = re.compile(
    r"(?<![\w.])(?:[$€£₩₹]|rs\.?\s?|npr\s?|usd\s?|krw\s?)?\s*"
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(k|m|thousand|million)?(?![\w])")


def extract_duration_months(query: str) -> int | None:
    m = _DURATION.search(query.lower())
    if not m:
        return None
    raw = m.group(1)
    value = float(raw) if raw[0].isdigit() else float(_WORD_NUM[raw])
    months = value * 12 if m.group(2).startswith(("y",)) else value
    return int(round(months)) if 1 <= months <= 600 else None


def extract_rate(query: str) -> float | None:
    m = _RATE.search(query)
    return float(m.group(1)) if m else None


def extract_amount(query: str) -> float | None:
    """First money-like number, ignoring dates, durations and percentages."""
    q = query.lower()
    q = _ISO.sub(" ", q)
    q = _NAME.sub(" ", q)
    q = _DURATION.sub(" ", q)
    q = _RATE.sub(" ", q)
    q = re.sub(r"\b20\d\d\b", " ", q)
    m = _AMOUNT.search(q)
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    suffix = m.group(2)
    if suffix in ("k", "thousand"):
        value *= 1_000
    elif suffix in ("m", "million"):
        value *= 1_000_000
    return value if value > 0 else None
