"""SQLite persistence for transactions, learned category rules and budgets.

Money is stored as integer cents so totals never drift. Every query is
parameterised.
"""
from __future__ import annotations

import csv
import io
import os
import sqlite3
import threading
from contextlib import contextmanager

from storage.validation import clean_description, parse_amount_cents, parse_date
from utils.money import from_cents, to_cents

MAX_IMPORT_ROWS = 5000


def _safe_cell(text: str) -> str:
    """Stop spreadsheet formula injection: a cell starting with = + - @ is executed by Excel."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class ImportError_(ValueError):
    """Raised when a CSV import contains invalid rows."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


class Store:
    def __init__(self, db_path: str, seed_csv: str | None = None):
        self.db_path = db_path
        self._lock = threading.Lock()
        directory = os.path.dirname(db_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self._init_schema()
        if seed_csv and self.count() == 0 and os.path.exists(seed_csv):
            with open(seed_csv, "rb") as fh:
                self.import_csv(fh.read())

    # ------------------------------------------------------------------ plumbing
    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self):
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute(
                """CREATE TABLE IF NOT EXISTS transactions (
                       id INTEGER PRIMARY KEY AUTOINCREMENT,
                       date TEXT NOT NULL,
                       description TEXT NOT NULL,
                       amount_cents INTEGER NOT NULL,
                       category TEXT)"""
            )
            c.execute("CREATE INDEX IF NOT EXISTS idx_tx_date ON transactions(date)")
            c.execute(
                "CREATE TABLE IF NOT EXISTS rules (pattern TEXT PRIMARY KEY, category TEXT NOT NULL)"
            )
            c.execute(
                "CREATE TABLE IF NOT EXISTS budgets (category TEXT PRIMARY KEY, amount_cents INTEGER NOT NULL)"
            )

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        return {
            "id": r["id"],
            "date": r["date"],
            "description": r["description"],
            "amount": from_cents(r["amount_cents"]),
            "override": r["category"],
        }

    # ------------------------------------------------------------- transactions
    def count(self) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]

    def all_transactions(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM transactions ORDER BY date, id").fetchall()
        return [self._row(r) for r in rows]

    def get(self, tx_id: int) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)).fetchone()
        return self._row(r) if r else None

    def add(self, date, description, amount) -> int:
        d, text, cents = parse_date(date), clean_description(description), parse_amount_cents(amount)
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO transactions (date, description, amount_cents) VALUES (?, ?, ?)",
                (d, text, cents),
            )
            return cur.lastrowid

    def delete(self, tx_id: int) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM transactions WHERE id=?", (tx_id,)).rowcount > 0

    def set_category(self, tx_id: int, category: str | None) -> bool:
        with self._conn() as c:
            return (
                c.execute("UPDATE transactions SET category=? WHERE id=?", (category, tx_id)).rowcount > 0
            )

    # --------------------------------------------------------------------- CSV
    def import_csv(self, raw: bytes, replace: bool = False) -> int:
        """Import `date,description,amount` rows. All-or-nothing; returns rows added."""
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

        with self._lock, self._conn() as c:
            if replace:
                c.execute("DELETE FROM transactions")
            c.executemany(
                "INSERT INTO transactions (date, description, amount_cents) VALUES (?, ?, ?)", rows
            )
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
        with self._conn() as c:
            return {r["pattern"]: r["category"] for r in c.execute("SELECT * FROM rules")}

    def add_rule(self, pattern: str, category: str) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO rules (pattern, category) VALUES (?, ?)", (pattern, category))

    # ------------------------------------------------------------------ budgets
    def get_budgets(self) -> dict[str, float]:
        with self._conn() as c:
            return {r["category"]: from_cents(r["amount_cents"]) for r in c.execute("SELECT * FROM budgets")}

    def set_budgets(self, budgets: dict[str, float]) -> None:
        cleaned = {}
        for category, amount in budgets.items():
            cents = to_cents(amount)
            if cents < 0:
                raise ValueError("Budgets cannot be negative.")
            cleaned[category] = cents
        with self._conn() as c:
            c.execute("DELETE FROM budgets")
            c.executemany(
                "INSERT INTO budgets (category, amount_cents) VALUES (?, ?)",
                [(k, v) for k, v in cleaned.items() if v > 0],
            )
