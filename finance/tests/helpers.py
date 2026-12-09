import itertools
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model

SAMPLE_CSV = str(Path(settings.BASE_DIR) / "data" / "transactions.csv")
PASSWORD = "pw-12345-xyz"
_counter = itertools.count(1)


def make_user():
    return get_user_model().objects.create_user(username=f"user{next(_counter)}", password=PASSWORD)


def make_store(seed=True, user=None):
    from finance.store import UserStore
    store = UserStore(user or make_user())
    if seed:
        with open(SAMPLE_CSV, "rb") as fh:
            store.import_csv(fh.read())
    return store


def make_service(seed=True, user=None):
    from finance.engine.service import FinanceService
    return FinanceService(make_store(seed, user))


def tx(i, date, desc, amount, category=None):
    """A classified transaction dict for engine tests."""
    from finance.ml.classifier import classify_transactions
    row = {"id": i, "date": date, "description": desc, "amount": amount, "override": category}
    return classify_transactions([row])[0]
