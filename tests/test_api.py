import dataclasses
import io
import os
import sys
import tempfile
import unittest

os.environ["FINWISE_NO_AUTOCREATE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app  # noqa: E402
from config import Config  # noqa: E402
from tests.helpers import SAMPLE_CSV  # noqa: E402

H = {"X-FinWise-Client": "web"}


def make_client(**overrides):
    cfg = dataclasses.replace(
        Config(), db_path=os.path.join(tempfile.mkdtemp(prefix="finwise-api-"), "t.db"),
        seed_csv=SAMPLE_CSV, llm_mode="off", **overrides)
    app = create_app(cfg)
    return app, app.test_client()


class TestApi(unittest.TestCase):
    def setUp(self):
        self.app, self.c = make_client()

    # ------------------------------------------------------------- basics/security
    def test_page_and_health(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"FinWise", r.data)
        self.assertEqual(self.c.get("/healthz").json, {"status": "ok", "transactions": 85})

    def test_security_headers_and_strict_csp(self):
        r = self.c.get("/")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(self.c.get("/api/dashboard").headers["Cache-Control"], "no-store")

    def test_template_has_no_inline_scripts_handlers_or_external_resources(self):
        html = self.c.get("/").get_data(as_text=True)
        import re
        self.assertEqual(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html), [])
        self.assertNotRegex(html, r"\son\w+\s*=")
        self.assertNotRegex(html, r"https?://(?!www\.w3\.org)")

    def test_front_end_never_uses_innerhtml(self):
        import re
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "js", "app.js")
        with open(path, encoding="utf-8") as fh:
            code = fh.read()
        code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)          # ignore comments
        code = re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", code)
        for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertFalse(banned in code, f"front-end uses {banned}")

    def test_mutations_require_the_custom_header(self):
        for method, url in (("post", "/api/transactions"), ("delete", "/api/transactions/1"), ("put", "/api/budgets"),
                            ("patch", "/api/transactions/1"), ("post", "/api/chat"), ("post", "/api/savings"), ("post", "/api/reset")):
            r = getattr(self.c, method)(url, json={})
            self.assertEqual(r.status_code, 403, url)

    def test_unknown_routes_and_methods_return_json(self):
        self.assertEqual(self.c.get("/api/nope").json, {"error": "Not found."})
        self.assertEqual(self.c.put("/api/dashboard", headers=H).status_code, 405)

    def test_not_in_debug_mode(self):
        self.assertFalse(self.app.debug)

    # ------------------------------------------------------------------- dashboard
    def test_dashboard(self):
        d = self.c.get("/api/dashboard").json
        self.assertEqual((d["month"], d["budget"]["total_income"], d["meta"]["engine"], d["meta"]["read_only"]), ("2024-11", 4300.0, "rules", False))
        self.assertEqual(self.c.get("/api/dashboard?month=2024-10").json["month"], "2024-10")
        self.assertEqual(self.c.get("/api/dashboard?month=1999-01").status_code, 400)
        self.assertEqual(self.c.get("/api/dashboard?month=%27%3Bdrop").status_code, 400)

    # ---------------------------------------------------------------- transactions
    def test_add_list_patch_delete(self):
        r = self.c.post("/api/transactions", json={"date": "2024-11-30", "description": "Zxqv Blorp", "amount": -12.5}, headers=H)
        self.assertEqual((r.status_code, r.json["category"], r.json["type"]), (201, "Other", "expense"))
        tid = r.json["id"]
        r = self.c.patch(f"/api/transactions/{tid}", json={"category": "Health"}, headers=H)
        self.assertEqual((r.json["category"], r.json["category_source"]), ("Health", "manual"))
        again = self.c.post("/api/transactions", json={"date": "2024-11-30", "description": "zxqv blorp", "amount": -3}, headers=H)
        self.assertEqual((again.json["category"], again.json["category_source"]), ("Health", "rule"))   # it learned
        self.assertEqual(self.c.delete(f"/api/transactions/{tid}", headers=H).status_code, 200)
        self.assertEqual(self.c.delete(f"/api/transactions/{tid}", headers=H).status_code, 404)
        self.assertEqual(self.c.patch("/api/transactions/99999", json={"category": "Health"}, headers=H).status_code, 404)

    def test_validation_errors_are_400_with_messages(self):
        bad = [{}, {"date": "x", "description": "a", "amount": 1}, {"date": "2024-11-01", "description": "", "amount": 1},
               {"date": "2024-11-01", "description": "a", "amount": "abc"}, {"date": "2024-11-01", "description": "a", "amount": 0},
               {"date": "2024-11-01", "description": "a" * 500, "amount": 1}]
        for payload in bad:
            r = self.c.post("/api/transactions", json=payload, headers=H)
            self.assertEqual(r.status_code, 400, payload)
            self.assertIn("error", r.json)
        self.assertEqual(self.c.post("/api/transactions", data="not json", headers=H).status_code, 400)
        self.assertEqual(self.c.post("/api/transactions", json=[1, 2], headers=H).status_code, 400)
        self.assertEqual(self.c.patch("/api/transactions/1", json={"category": "Nope"}, headers=H).status_code, 400)

    def test_filtering_and_paging(self):
        r = self.c.get("/api/transactions?month=2024-11&category=Groceries").json
        self.assertEqual((r["total"], {t["category"] for t in r["transactions"]}), (3, {"Groceries"}))
        self.assertEqual(self.c.get("/api/transactions?q=netflix").json["total"], 3)
        page = self.c.get("/api/transactions?limit=5&offset=5").json
        self.assertEqual((len(page["transactions"]), page["total"]), (5, 85))
        self.assertEqual(self.c.get("/api/transactions?limit=abc").status_code, 400)
        self.assertEqual(self.c.get("/api/transactions?category=Nope").status_code, 400)
        self.assertEqual(len(self.c.get("/api/transactions?limit=100000").json["transactions"]), 85)

    def test_html_in_description_is_stored_as_plain_text(self):
        payload = "<img src=x onerror=alert(1)>"
        self.c.post("/api/transactions", json={"date": "2024-11-30", "description": payload, "amount": -1}, headers=H)
        r = self.c.get("/api/transactions?q=img").json
        self.assertEqual(r["transactions"][0]["description"], payload)   # kept verbatim; the UI renders text only

    # ------------------------------------------------------------------ import/export
    def upload(self, content, mode="append", name="t.csv"):
        return self.c.post("/api/transactions/import", headers=H, content_type="multipart/form-data",
                           data={"file": (io.BytesIO(content), name), "mode": mode})

    def test_import_append_replace_and_errors(self):
        self.assertEqual(self.upload(b"date,description,amount\n2024-12-01,Salary,100\n").json, {"imported": 1})
        self.assertEqual(self.c.get("/healthz").json["transactions"], 86)
        self.assertEqual(self.upload(b"date,description,amount\n2024-12-01,Salary,100\n", "replace").json, {"imported": 1})
        self.assertEqual(self.c.get("/healthz").json["transactions"], 1)
        r = self.upload(b"date,description,amount\n2024-99-01,x,1\n")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Row 2", r.json["details"][0])
        self.assertEqual(self.upload(b"x", "weird").status_code, 400)
        self.assertEqual(self.c.post("/api/transactions/import", headers=H).status_code, 400)

    def test_import_size_limit(self):
        big = b"date,description,amount\n" + b"2024-11-01,x,-1\n" * 80000
        self.assertEqual(self.upload(big).status_code, 413)

    def test_export(self):
        r = self.c.get("/api/export.csv")
        self.assertEqual((r.status_code, r.mimetype), (200, "text/csv"))
        self.assertIn("attachment", r.headers["Content-Disposition"])
        self.assertEqual(len(r.get_data(as_text=True).strip().splitlines()), 86)

    def test_reset_requires_confirmation(self):
        self.c.post("/api/transactions/import", headers=H, content_type="multipart/form-data",
                    data={"file": (io.BytesIO(b"date,description,amount\n2024-12-01,A,1\n"), "a.csv"), "mode": "replace"})
        self.assertEqual(self.c.post("/api/reset", json={}, headers=H).status_code, 400)
        self.assertEqual(self.c.post("/api/reset", json={"confirm": True}, headers=H).json["transactions"], 85)

    # ----------------------------------------------------------------------- budgets
    def test_budgets(self):
        self.assertEqual(self.c.put("/api/budgets", json={"Groceries": 250}, headers=H).json, {"Groceries": 250.0})
        titles = [a["title"] for a in self.c.get("/api/dashboard").json["alerts"]]
        self.assertIn("Groceries budget exceeded", titles)
        for bad in ({"Nope": 5}, {"Groceries": -1}, {"Groceries": "x"}, {"Groceries": True}, {"Income": 5}):
            self.assertEqual(self.c.put("/api/budgets", json=bad, headers=H).status_code, 400, bad)

    # ------------------------------------------------------------------------ savings
    def test_savings(self):
        r = self.c.post("/api/savings", json={"goal_name": "Trip", "goal_amount": 3000, "months": 6}, headers=H)
        self.assertEqual((r.status_code, r.json["monthly_needed"], r.json["achievable"]), (200, 500.0, True))
        r = self.c.post("/api/savings", json={"goal_amount": 1200, "months": 12, "annual_rate": 5}, headers=H)
        self.assertLess(r.json["monthly_needed"], 100)
        for bad in ({"goal_amount": 0, "months": 6}, {"goal_amount": "x", "months": 6}, {"months": 6}, {"goal_amount": 5, "months": 0},
                    {"goal_amount": 5, "months": 1.5}, {"goal_amount": 5, "months": 6, "annual_rate": 500}, {"goal_amount": True, "months": 6},
                    {"goal_amount": 5, "months": 6, "goal_name": 5}, {"goal_amount": 5, "months": 601}, {"goal_amount": 1e12, "months": 6}):
            r = self.c.post("/api/savings", json=bad, headers=H)
            self.assertEqual(r.status_code, 400, bad)       # the old API crashed with 500 on bad input

    # -------------------------------------------------------------------------- chat
    def test_chat_basic_and_followup_memory(self):
        cid = "conversation-abc123"
        a = self.c.post("/api/chat", json={"query": "How much did I spend on food?", "conversation_id": cid}, headers=H).json
        self.assertEqual((a["engine"], a["intent"]), ("rules", "spend"))
        b = self.c.post("/api/chat", json={"query": "and last month?", "conversation_id": cid}, headers=H).json
        self.assertEqual(b["intent"], "spend")
        c = self.c.post("/api/chat", json={"query": "and last month?"}, headers=H).json      # no id -> no memory
        self.assertEqual(c["intent"], "unknown")

    def test_chat_validation(self):
        for payload in ({}, {"query": ""}, {"query": "   "}, {"query": 5}, {"query": "x" * 501}, {"query": None}):
            self.assertEqual(self.c.post("/api/chat", json=payload, headers=H).status_code, 400, payload)
        self.assertEqual(self.c.post("/api/chat", data="{bad", headers=H).status_code, 400)

    def test_chat_rate_limit(self):
        codes = [self.c.post("/api/chat", json={"query": "hi"}, headers=H).status_code for _ in range(32)]
        self.assertEqual(codes[:30], [200] * 30)
        self.assertEqual(codes[30:], [429, 429])

    # ------------------------------------------------------------------------ read-only
    def test_read_only_mode_blocks_every_write_but_allows_reads_and_chat(self):
        _, c = make_client(read_only=True)
        writes = [("post", "/api/transactions", {"date": "2024-11-01", "description": "x", "amount": 1}),
                  ("delete", "/api/transactions/1", None), ("patch", "/api/transactions/1", {"category": "Health"}),
                  ("put", "/api/budgets", {}), ("post", "/api/reset", {"confirm": True})]
        for method, url, body in writes:
            r = getattr(c, method)(url, json=body, headers=H) if body is not None else getattr(c, method)(url, headers=H)
            self.assertEqual(r.status_code, 403, url)
        self.assertEqual(c.post("/api/transactions/import", headers=H, content_type="multipart/form-data",
                                data={"file": (io.BytesIO(b"a"), "a.csv")}).status_code, 403)
        self.assertEqual(c.get("/api/dashboard").json["meta"]["read_only"], True)
        self.assertEqual(c.post("/api/chat", json={"query": "hi"}, headers=H).status_code, 200)
        self.assertEqual(c.get("/healthz").json["transactions"], 85)

    def test_unexpected_errors_do_not_leak_details(self):
        def boom(*a, **k):
            raise RuntimeError("secret internal detail")
        self.app.extensions["finwise"]["service"].snapshot = boom
        self.app.config["PROPAGATE_EXCEPTIONS"] = False
        r = self.c.get("/api/dashboard")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("secret", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
