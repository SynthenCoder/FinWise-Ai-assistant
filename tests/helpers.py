import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_CSV = os.path.join(ROOT, "data", "transactions.csv")


def make_store(seed=True):
    from storage.store import Store
    path = os.path.join(tempfile.mkdtemp(prefix="finwise-test-"), "t.db")
    return Store(path, SAMPLE_CSV if seed else None)


def make_service(seed=True):
    from engine.service import FinanceService
    return FinanceService(make_store(seed))


def tx(i, date, desc, amount, category=None):
    """A classified transaction dict for engine tests."""
    from models.classifier import classify_transactions
    row = {"id": i, "date": date, "description": desc, "amount": amount, "override": category}
    return classify_transactions([row])[0]
