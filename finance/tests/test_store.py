from django.test import TestCase

from finance.store import ImportError_
from finance.tests.helpers import make_store, make_service, make_user


class TestStore(TestCase):
    def test_seeded_from_csv(self):
        self.assertEqual(make_store().count(), 85)
        self.assertEqual(make_store(seed=False).count(), 0)

    def test_add_get_delete(self):
        s = make_store(seed=False)
        i = s.add("2024-11-05", "  Coffee   Shop ", "-6.50")
        self.assertEqual(s.get(i), {"id": i, "date": "2024-11-05", "description": "Coffee Shop", "amount": -6.5, "override": None})
        self.assertTrue(s.delete(i))
        self.assertFalse(s.delete(i))

    def test_money_is_exact(self):
        s = make_store(seed=False)
        for _ in range(10):
            s.add("2024-11-05", "x", "0.1")
        self.assertEqual(round(sum(t["amount"] for t in s.all_transactions()), 2), 1.0)
        self.assertEqual(s.get(s.add("2024-11-05", "y", "1.005"))["amount"], 1.01)  # half-up rounding

    def test_validation_rejects_bad_input(self):
        s = make_store(seed=False)
        bad = [("2024-13-01", "x", 5), ("11/05/2024", "x", 5), ("2024-11-05", "", 5), ("2024-11-05", "x" * 121, 5),
               ("2024-11-05", "x", "abc"), ("2024-11-05", "x", 0), ("2024-11-05", "x", float("nan")),
               ("2024-11-05", "x", float("inf")), ("2024-11-05", "x", 1e12), ("2024-11-05", "bad\x00char", 5)]
        for d, desc, amt in bad:
            with self.assertRaises(ValueError, msg=(d, desc, amt)):
                s.add(d, desc, amt)
        self.assertEqual(s.count(), 0)

    def test_sql_injection_text_is_just_text(self):
        s = make_store(seed=False)
        evil = "x'); DROP TABLE transactions;--"
        i = s.add("2024-11-05", evil, 5)
        self.assertEqual(s.get(i)["description"], evil)
        self.assertEqual(s.count(), 1)

    def test_import_is_all_or_nothing(self):
        s = make_store(seed=False)
        with self.assertRaises(ImportError_) as ctx:
            s.import_csv(b"date,description,amount\n2024-11-01,Ok,-5\n2024-99-01,Bad date,-5\n2024-11-02,,-5\n")
        self.assertEqual(len(ctx.exception.errors), 2)
        self.assertIn("Row 3", ctx.exception.errors[0])
        self.assertEqual(s.count(), 0)

    def test_import_variants(self):
        s = make_store(seed=False)
        self.assertEqual(s.import_csv("\ufeffDate,Description,Amount\n2024-11-01,Rent,-500\n".encode("utf-8")), 1)
        self.assertEqual(s.import_csv(b"date,description,amount\n2024-11-02,Pay,100\n", replace=True), 1)
        self.assertEqual(s.count(), 1)
        for raw in (b"", b"date,description\n2024-11-01,x\n", b"date,description,amount\n", b"\xff\xfe\x00bad"):
            with self.assertRaises(ImportError_):
                s.import_csv(raw)

    def test_import_row_limit(self):
        s = make_store(seed=False)
        rows = "date,description,amount\n" + "2024-11-01,x,-1\n" * 5001
        with self.assertRaises(ImportError_):
            s.import_csv(rows.encode())

    def test_export_blocks_formula_injection_and_roundtrips(self):
        s = make_store(seed=False)
        s.add("2024-11-01", "=HYPERLINK(\"http://evil\")", -5)
        s.add("2024-11-02", "Normal", -6)
        out = s.export_csv()
        self.assertIn("'=HYPERLINK", out)
        s2 = make_store(seed=False)
        self.assertEqual(s2.import_csv(out.encode()), 2)

    def test_rules_budgets(self):
        s = make_store(seed=False)
        s.add_rule("zxqv", "Health")
        self.assertEqual(s.get_rules(), {"zxqv": "Health"})
        s.set_budgets({"Groceries": 250, "Shopping": 0})
        self.assertEqual(s.get_budgets(), {"Groceries": 250.0})
        with self.assertRaises(ValueError):
            s.set_budgets({"Groceries": -1})

    def test_recategorise_teaches_the_classifier(self):
        svc = make_service(seed=False)
        i = svc.store.add("2024-11-05", "Zxqv Blorp", -10)
        self.assertEqual(svc.transactions()[0]["category"], "Other")
        self.assertTrue(svc.recategorise(i, "Health"))
        j = svc.store.add("2024-11-06", "ZXQV BLORP again", -12)
        cats = {t["id"]: t for t in svc.transactions()}
        self.assertEqual((cats[i]["category_source"], cats[j]["category"], cats[j]["category_source"]), ("manual", "Health", "rule"))
        self.assertFalse(svc.recategorise(9999, "Health"))

    def test_each_user_only_sees_their_own_data(self):
        a, b = make_user(), make_user()
        sa, sb = make_store(seed=False, user=a), make_store(seed=False, user=b)
        ia = sa.add("2024-11-05", "Private", -5)
        sa.add_rule("zxqv", "Health")
        sa.set_budgets({"Groceries": 100})
        self.assertEqual((sb.count(), sb.get_rules(), sb.get_budgets()), (0, {}, {}))
        self.assertIsNone(sb.get(ia))
        self.assertFalse(sb.delete(ia))
        self.assertFalse(sb.set_category(ia, "Health"))
        self.assertEqual(sa.count(), 1)
