"""ORM-backed storage for ONE user's transactions, learned category rules and budgets.

It exposes the same small interface the finance engine, the chat and the Claude
agent were written against, so none of that logic needed to change when the app
moved from Flask + raw SQLite to Django. Every query is scoped to `self.user`.
"""
from __future__ import annotations

import csv
import io

from django.db import transaction as db_transaction

from finance.models import Budget, CategoryRule, Transaction
from finance.utils.money import from_cents, to_cents
from finance.validation import clean_description, parse_amount_cents, parse_date

MAX_IMPORT_ROWS = 5000


def _safe_cell(text: str) -> str:
    """Stop spreadsheet formula injection: a cell starting with = + - @ is executed by Excel."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class ImportError_(ValueError):
    """Raised when a CSV import contains invalid rows."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def parse_csv(raw: bytes) -> list[tuple[str, str, int]]:
    """Validate a `date,description,amount` CSV. All-or-nothing; returns (date, description, cents) rows."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportError_(["File must be UTF-8 text."]) from None
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ImportError_(["The CSV file is empty."])
    fields = {(f or "").strip().lower(): f for f in reader.fieldnames}
    missing = {"date", "description", "amount"} - fields.keys()
    if missing:
        raise ImportError_([f"Missing column(s): {', '.join(sorted(missing))}."])

    rows, errors = [], []
    for n, row in enumerate(reader, start=2):  # row 1 is the header
        if len(rows) >= MAX_IMPORT_ROWS:
            errors.append(f"Too many rows (limit {MAX_IMPORT_ROWS}).")
            break
        try:
            rows.append((
                parse_date(row[fields["date"]]),
                clean_description(row[fields["description"]]),
                parse_amount_cents(row[fields["amount"]]),
            ))
        except ValueError as exc:
            errors.append(f"Row {n}: {exc}")
    if errors:
        raise ImportError_(errors)
    if not rows:
        raise ImportError_(["No transactions found in the file."])
    return rows


class UserStore:
    def __init__(self, user):
        self.user = user

    @staticmethod
    def _row(t: Transaction) -> dict:
        return {"id": t.id, "date": t.date.isoformat(), "description": t.description,
                "amount": from_cents(t.amount_cents), "override": t.category}

    def _qs(self):
        return Transaction.objects.filter(user=self.user)

    # ------------------------------------------------------------- transactions
    def count(self) -> int:
        return self._qs().count()

    def all_transactions(self) -> list[dict]:
        return [self._row(t) for t in self._qs().order_by("date", "id")]

    def get(self, tx_id: int) -> dict | None:
        t = self._qs().filter(pk=tx_id).first()
        return self._row(t) if t else None

    def add(self, date, description, amount) -> int:
        d, text, cents = parse_date(date), clean_description(description), parse_amount_cents(amount)
        return Transaction.objects.create(user=self.user, date=d, description=text, amount_cents=cents).id

    def delete(self, tx_id: int) -> bool:
        deleted, _ = self._qs().filter(pk=tx_id).delete()
        return deleted > 0

    def set_category(self, tx_id: int, category: str | None) -> bool:
        return self._qs().filter(pk=tx_id).update(category=category) > 0

    # --------------------------------------------------------------------- CSV
    def import_csv(self, raw: bytes, replace: bool = False) -> int:
        """Import `date,description,amount` rows. All-or-nothing; returns rows added."""
        rows = parse_csv(raw)
        with db_transaction.atomic():
            if replace:
                self._qs().delete()
            Transaction.objects.bulk_create(
                [Transaction(user=self.user, date=d, description=text, amount_cents=c) for d, text, c in rows])
        return len(rows)

    def export_csv(self) -> str:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["date", "description", "amount"])
        for t in self.all_transactions():
            writer.writerow([t["date"], _safe_cell(t["description"]), f"{t['amount']:.2f}"])
        return out.getvalue()

    # ------------------------------------------------------------ learned rules
    def get_rules(self) -> dict[str, str]:
        return {r.pattern: r.category for r in CategoryRule.objects.filter(user=self.user)}

    def add_rule(self, pattern: str, category: str) -> None:
        CategoryRule.objects.update_or_create(user=self.user, pattern=pattern, defaults={"category": category})

    # ------------------------------------------------------------------ budgets
    def get_budgets(self) -> dict[str, float]:
        return {b.category: from_cents(b.amount_cents) for b in Budget.objects.filter(user=self.user)}

    def set_budgets(self, budgets: dict[str, float]) -> None:
        cleaned = {}
        for category, amount in budgets.items():
            cents = to_cents(amount)
            if cents < 0:
                raise ValueError("Budgets cannot be negative.")
            cleaned[category] = cents
        with db_transaction.atomic():
            Budget.objects.filter(user=self.user).delete()
            Budget.objects.bulk_create(
                [Budget(user=self.user, category=k, amount_cents=v) for k, v in cleaned.items() if v > 0])
