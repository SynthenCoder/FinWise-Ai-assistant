import json
import re
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from finance import views
from finance.store import UserStore
from finance.tests.helpers import PASSWORD, make_store, make_user

NO_LLM = {**settings.FINWISE, "LLM_MODE": "off"}
READ_ONLY = {**NO_LLM, "READ_ONLY": True}


class ApiTestCase(TestCase):
    """Signs in a user with the 85 sample transactions before every test."""

    def setUp(self):
        views.limiter._hits.clear()
        views.states._items.clear()
        self.user = make_user()
        make_store(user=self.user)
        self.c = Client()
        self.c.login(username=self.user.username, password=PASSWORD)

    def call(self, method, url, payload=None, client=None):
        client = client or self.c
        kwargs = {} if payload is None else {"data": json.dumps(payload), "content_type": "application/json"}
        return getattr(client, method)(url, **kwargs)

    def upload(self, content, mode="append", name="t.csv", client=None):
        return (client or self.c).post("/api/transactions/import",
                                       {"file": SimpleUploadedFile(name, content), "mode": mode})


@override_settings(FINWISE=NO_LLM)
class TestApi(ApiTestCase):
    # ------------------------------------------------------------- basics/security
    def test_page_and_health(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"FinWise", r.content)
        self.assertEqual(self.c.get("/healthz").json(), {"status": "ok"})

    def test_security_headers_and_strict_csp(self):
        r = self.c.get("/")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["X-Frame-Options"], "DENY")
        csp = r["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(self.c.get("/api/dashboard")["Cache-Control"], "no-store")

    def test_template_has_no_inline_scripts_handlers_or_external_resources(self):
        html = self.c.get("/").content.decode()
        self.assertEqual(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html), [])
        self.assertNotRegex(html, r"\son\w+\s*=")
        self.assertNotRegex(html, r"https?://(?!www\.w3\.org)")

    def test_front_end_never_uses_innerhtml(self):
        path = Path(settings.BASE_DIR) / "finance" / "static" / "finance" / "js" / "app.js"
        code = path.read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)          # ignore comments
        code = re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", code)
        for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertFalse(banned in code, f"front-end uses {banned}")

    def test_mutations_require_a_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.login(username=self.user.username, password=PASSWORD)
        for method, url in (("post", "/api/transactions"), ("delete", "/api/transactions/1"), ("put", "/api/budgets"),
                            ("patch", "/api/transactions/1"), ("post", "/api/chat"), ("post", "/api/savings"),
                            ("post", "/api/reset")):
            r = self.call(method, url, {}, client=strict)
            self.assertEqual(r.status_code, 403, url)
            self.assertIn("error", r.json())
        # with the token from the page's cookie the same kind of request goes through
        strict.get("/")
        token = strict.cookies["csrftoken"].value
        r = strict.post("/api/chat", data=json.dumps({"query": "hi"}), content_type="application/json",
                        headers={"X-CSRFToken": token})
        self.assertEqual(r.status_code, 200)

    def test_anonymous_users_are_turned_away(self):
        anon = Client()
        self.assertEqual(anon.get("/").status_code, 302)
        self.assertIn("/login/", anon.get("/")["Location"])
        for method, url in (("get", "/api/dashboard"), ("get", "/api/transactions"), ("get", "/api/export.csv"),
                            ("get", "/api/budgets")):
            r = getattr(anon, method)(url)
            self.assertEqual(r.status_code, 401, url)
            self.assertEqual(r.json(), {"error": "Please sign in."})

    def test_wrong_method_is_json_405(self):
        r = self.c.put("/api/dashboard")
        self.assertEqual((r.status_code, r.json()), (405, {"error": "Method not allowed."}))

    def test_not_in_debug_mode(self):
        self.assertFalse(settings.DEBUG)

    # ------------------------------------------------------------------- dashboard
    def test_dashboard(self):
        d = self.c.get("/api/dashboard").json()
        self.assertEqual((d["month"], d["budget"]["total_income"], d["meta"]["engine"], d["meta"]["read_only"]),
                         ("2024-11", 4300.0, "rules", False))
        self.assertEqual(self.c.get("/api/dashboard?month=2024-10").json()["month"], "2024-10")
        self.assertEqual(self.c.get("/api/dashboard?month=1999-01").status_code, 400)
        self.assertEqual(self.c.get("/api/dashboard?month=%27%3Bdrop").status_code, 400)

    # ---------------------------------------------------------------- transactions
    def test_add_list_patch_delete(self):
        r = self.call("post", "/api/transactions", {"date": "2024-11-30", "description": "Zxqv Blorp", "amount": -12.5})
        self.assertEqual((r.status_code, r.json()["category"], r.json()["type"]), (201, "Other", "expense"))
        tid = r.json()["id"]
        r = self.call("patch", f"/api/transactions/{tid}", {"category": "Health"})
        self.assertEqual((r.json()["category"], r.json()["category_source"]), ("Health", "manual"))
        again = self.call("post", "/api/transactions", {"date": "2024-11-30", "description": "zxqv blorp", "amount": -3})
        self.assertEqual((again.json()["category"], again.json()["category_source"]), ("Health", "rule"))   # it learned
        self.assertEqual(self.c.delete(f"/api/transactions/{tid}").status_code, 200)
        self.assertEqual(self.c.delete(f"/api/transactions/{tid}").status_code, 404)
        self.assertEqual(self.call("patch", "/api/transactions/99999", {"category": "Health"}).status_code, 404)

    def test_validation_errors_are_400_with_messages(self):
        bad = [{}, {"date": "x", "description": "a", "amount": 1}, {"date": "2024-11-01", "description": "", "amount": 1},
               {"date": "2024-11-01", "description": "a", "amount": "abc"}, {"date": "2024-11-01", "description": "a", "amount": 0},
               {"date": "2024-11-01", "description": "a" * 500, "amount": 1}]
        for payload in bad:
            r = self.call("post", "/api/transactions", payload)
            self.assertEqual(r.status_code, 400, payload)
            self.assertIn("error", r.json())
        self.assertEqual(self.c.post("/api/transactions", data="not json", content_type="application/json").status_code, 400)
        self.assertEqual(self.call("post", "/api/transactions", [1, 2]).status_code, 400)
        self.assertEqual(self.call("patch", "/api/transactions/1", {"category": "Nope"}).status_code, 400)

    def test_filtering_and_paging(self):
        r = self.c.get("/api/transactions?month=2024-11&category=Groceries").json()
        self.assertEqual((r["total"], {t["category"] for t in r["transactions"]}), (3, {"Groceries"}))
        self.assertEqual(self.c.get("/api/transactions?q=netflix").json()["total"], 3)
        page = self.c.get("/api/transactions?limit=5&offset=5").json()
        self.assertEqual((len(page["transactions"]), page["total"]), (5, 85))
        self.assertEqual(self.c.get("/api/transactions?limit=abc").status_code, 400)
        self.assertEqual(self.c.get("/api/transactions?category=Nope").status_code, 400)
        self.assertEqual(len(self.c.get("/api/transactions?limit=100000").json()["transactions"]), 85)

    def test_html_in_description_is_stored_as_plain_text(self):
        payload = "<img src=x onerror=alert(1)>"
        self.call("post", "/api/transactions", {"date": "2024-11-30", "description": payload, "amount": -1})
        r = self.c.get("/api/transactions?q=img").json()
        self.assertEqual(r["transactions"][0]["description"], payload)   # kept verbatim; the UI renders text only

    # ------------------------------------------------------------------ import/export
    def count(self):
        return UserStore(self.user).count()

    def test_import_append_replace_and_errors(self):
        self.assertEqual(self.upload(b"date,description,amount\n2024-12-01,Salary,100\n").json(), {"imported": 1})
        self.assertEqual(self.count(), 86)
        self.assertEqual(self.upload(b"date,description,amount\n2024-12-01,Salary,100\n", "replace").json(), {"imported": 1})
        self.assertEqual(self.count(), 1)
        r = self.upload(b"date,description,amount\n2024-99-01,x,1\n")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Row 2", r.json()["details"][0])
        self.assertEqual(self.upload(b"x", "weird").status_code, 400)
        self.assertEqual(self.c.post("/api/transactions/import").status_code, 400)

    def test_import_size_limit(self):
        big = b"date,description,amount\n" + b"2024-11-01,x,-1\n" * 80000
        self.assertEqual(self.upload(big).status_code, 413)

    def test_export(self):
        r = self.c.get("/api/export.csv")
        self.assertEqual((r.status_code, r["Content-Type"].split(";")[0]), (200, "text/csv"))
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(len(r.content.decode().strip().splitlines()), 86)

    def test_reset_requires_confirmation(self):
        self.upload(b"date,description,amount\n2024-12-01,A,1\n", "replace")
        self.assertEqual(self.call("post", "/api/reset", {}).status_code, 400)
        self.assertEqual(self.call("post", "/api/reset", {"confirm": True}).json()["transactions"], 85)

    # ----------------------------------------------------------------------- budgets
    def test_budgets(self):
        self.assertEqual(self.call("put", "/api/budgets", {"Groceries": 250}).json(), {"Groceries": 250.0})
        titles = [a["title"] for a in self.c.get("/api/dashboard").json()["alerts"]]
        self.assertIn("Groceries budget exceeded", titles)
        for bad in ({"Nope": 5}, {"Groceries": -1}, {"Groceries": "x"}, {"Groceries": True}, {"Income": 5}):
            self.assertEqual(self.call("put", "/api/budgets", bad).status_code, 400, bad)

    # ------------------------------------------------------------------------ savings
    def test_savings(self):
        r = self.call("post", "/api/savings", {"goal_name": "Trip", "goal_amount": 3000, "months": 6})
        self.assertEqual((r.status_code, r.json()["monthly_needed"], r.json()["achievable"]), (200, 500.0, True))
        r = self.call("post", "/api/savings", {"goal_amount": 1200, "months": 12, "annual_rate": 5})
        self.assertLess(r.json()["monthly_needed"], 100)
        for bad in ({"goal_amount": 0, "months": 6}, {"goal_amount": "x", "months": 6}, {"months": 6}, {"goal_amount": 5, "months": 0},
                    {"goal_amount": 5, "months": 1.5}, {"goal_amount": 5, "months": 6, "annual_rate": 500}, {"goal_amount": True, "months": 6},
                    {"goal_amount": 5, "months": 6, "goal_name": 5}, {"goal_amount": 5, "months": 601}, {"goal_amount": 1e12, "months": 6}):
            self.assertEqual(self.call("post", "/api/savings", bad).status_code, 400, bad)

    # -------------------------------------------------------------------------- chat
    def test_chat_basic_and_followup_memory(self):
        cid = "conversation-abc123"
        a = self.call("post", "/api/chat", {"query": "How much did I spend on food?", "conversation_id": cid}).json()
        self.assertEqual((a["engine"], a["intent"]), ("rules", "spend"))
        b = self.call("post", "/api/chat", {"query": "and last month?", "conversation_id": cid}).json()
        self.assertEqual(b["intent"], "spend")
        c = self.call("post", "/api/chat", {"query": "and last month?"}).json()      # no id -> no memory
        self.assertEqual(c["intent"], "unknown")

    def test_chat_validation(self):
        for payload in ({}, {"query": ""}, {"query": "   "}, {"query": 5}, {"query": "x" * 501}, {"query": None}):
            self.assertEqual(self.call("post", "/api/chat", payload).status_code, 400, payload)
        self.assertEqual(self.c.post("/api/chat", data="{bad", content_type="application/json").status_code, 400)

    def test_chat_rate_limit(self):
        codes = [self.call("post", "/api/chat", {"query": "hi"}).status_code for _ in range(32)]
        self.assertEqual(codes[:30], [200] * 30)
        self.assertEqual(codes[30:], [429, 429])

    def test_unexpected_errors_do_not_leak_details(self):
        with mock.patch("finance.views.FinanceService.snapshot", side_effect=RuntimeError("secret internal detail")):
            with self.assertLogs("finwise", level="ERROR"):
                r = self.c.get("/api/dashboard")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("secret", r.content.decode())

    # ------------------------------------------------------------ accounts and isolation
    def test_register_creates_an_account_with_sample_data(self):
        c = Client()
        r = c.post("/register/", {"username": "newperson", "password1": "a-Strong-pass-77", "password2": "a-Strong-pass-77"})
        self.assertEqual((r.status_code, r["Location"]), (302, "/"))
        self.assertEqual(c.get("/api/transactions").json()["total"], 85)
        weak = Client().post("/register/", {"username": "weak", "password1": "123", "password2": "123"})
        self.assertEqual(weak.status_code, 200)   # form re-shown with errors

    def test_users_cannot_see_or_change_each_others_data(self):
        other = make_user()
        make_store(user=other)
        theirs = UserStore(other).all_transactions()[0]["id"]
        self.assertEqual(self.c.delete(f"/api/transactions/{theirs}").status_code, 404)
        self.assertEqual(self.call("patch", f"/api/transactions/{theirs}", {"category": "Health"}).status_code, 404)
        self.assertEqual(UserStore(other).count(), 85)
        self.call("put", "/api/budgets", {"Groceries": 250})
        c2 = Client()
        c2.login(username=other.username, password=PASSWORD)
        self.assertEqual(c2.get("/api/budgets").json(), {})

    def test_chat_memory_is_not_shared_between_users(self):
        cid = "shared-conversation-id"
        self.call("post", "/api/chat", {"query": "How much did I spend on food?", "conversation_id": cid})
        other = make_user()
        make_store(user=other)
        c2 = Client()
        c2.login(username=other.username, password=PASSWORD)
        r = self.call("post", "/api/chat", {"query": "and last month?", "conversation_id": cid}, client=c2).json()
        self.assertEqual(r["intent"], "unknown")


@override_settings(FINWISE=READ_ONLY)
class TestReadOnlyMode(ApiTestCase):
    def test_read_only_mode_blocks_every_write_but_allows_reads_and_chat(self):
        writes = [("post", "/api/transactions", {"date": "2024-11-01", "description": "x", "amount": 1}),
                  ("delete", "/api/transactions/1", None), ("patch", "/api/transactions/1", {"category": "Health"}),
                  ("put", "/api/budgets", {}), ("post", "/api/reset", {"confirm": True})]
        for method, url, body in writes:
            self.assertEqual(self.call(method, url, body).status_code, 403, url)
        self.assertEqual(self.upload(b"a").status_code, 403)
        self.assertEqual(self.c.get("/api/dashboard").json()["meta"]["read_only"], True)
        self.assertEqual(self.call("post", "/api/chat", {"query": "hi"}).status_code, 200)
        self.assertEqual(UserStore(self.user).count(), 85)
