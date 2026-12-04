"""FinWise - Flask application (JSON API + single-page dashboard)."""
from __future__ import annotations

import logging
import math
import os

from flask import Flask, Response, jsonify, render_template, request

from config import Config
from engine.service import FinanceService
from llm.agent import AgentError, ClaudeAgent
from models.classifier import ALL_CATEGORIES, EXPENSE_CATEGORIES
from nlp.parser import parse_query
from nlp.state import StateStore
from storage.store import ImportError_, Store
from utils.ratelimit import RateLimiter

log = logging.getLogger("finwise")

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


def create_app(config: Config | None = None, agent: ClaudeAgent | None = None) -> Flask:
    cfg = config or Config.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_upload_bytes
    app.json.sort_keys = False

    store = Store(cfg.db_path, cfg.seed_csv)
    service = FinanceService(store, cfg.currency)
    states = StateStore()
    limiter = RateLimiter()
    if agent is None and cfg.llm_mode != "off" and ClaudeAgent.is_available():
        agent = ClaudeAgent(service, cfg.llm_model)
    app.extensions["finwise"] = {"store": store, "service": service, "agent": agent, "config": cfg}

    # ------------------------------------------------------------------ helpers
    def body() -> dict:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("Send a JSON object in the request body.")
        return data

    def number(data: dict, key: str, *, default=None, minimum=None, maximum=None, integer=False):
        value = data.get(key, default)
        if value is None:
            raise ApiError(f"'{key}' is required.")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ApiError(f"'{key}' must be a number.")
        if integer and int(value) != value:
            raise ApiError(f"'{key}' must be a whole number.")
        if minimum is not None and value < minimum:
            raise ApiError(f"'{key}' must be at least {minimum}.")
        if maximum is not None and value > maximum:
            raise ApiError(f"'{key}' must be at most {maximum}.")
        return int(value) if integer else float(value)

    def writable():
        if cfg.read_only:
            raise ApiError("This is a read-only demo: changes are disabled.", 403)

    def ip() -> str:
        return request.remote_addr or "unknown"

    def present(tx: dict) -> dict:
        return {k: tx[k] for k in ("id", "date", "description", "amount", "type", "category",
                                    "category_source", "confidence")}

    # --------------------------------------------------------- request lifecycle
    @app.before_request
    def csrf_guard():
        # Browsers cannot add a custom header to a cross-site request without a CORS
        # preflight (which we never allow), so this blocks CSRF against the API.
        if request.path.startswith("/api/") and request.method in MUTATING:
            if request.headers.get("X-FinWise-Client") != "web":
                raise ApiError("Missing X-FinWise-Client header.", 403)

    @app.after_request
    def headers(resp):
        h = resp.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if resp.mimetype == "text/html":
            h["Content-Security-Policy"] = CSP
        if request.path.startswith("/api/"):
            h["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(ApiError)
    def api_error(err: ApiError):
        return jsonify({"error": err.message, **err.extra}), err.status

    def generic(status: int, message: str):
        if request.path.startswith("/api/"):
            return jsonify({"error": message}), status
        return Response(message, status=status, mimetype="text/plain")

    @app.errorhandler(404)
    def not_found(_e):
        return generic(404, "Not found.")

    @app.errorhandler(405)
    def bad_method(_e):
        return generic(405, "Method not allowed.")

    @app.errorhandler(413)
    def too_large(_e):
        return generic(413, f"File too large (max {cfg.max_upload_bytes // 1000} KB).")

    @app.errorhandler(Exception)
    def crash(exc):
        from werkzeug.exceptions import HTTPException
        if isinstance(exc, HTTPException):
            return generic(exc.code or 500, exc.description or "Error.")
        log.exception("Unhandled error")
        return generic(500, "Something went wrong on our side.")

    # -------------------------------------------------------------------- pages
    @app.route("/")
    def index():
        return render_template("index.html", currency=cfg.currency)

    @app.route("/healthz")
    def healthz():
        return jsonify(status="ok", transactions=store.count())

    # ---------------------------------------------------------------- dashboard
    @app.route("/api/dashboard")
    def dashboard():
        try:
            snap = service.snapshot(request.args.get("month"))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        snap["meta"] = {
            "read_only": cfg.read_only, "engine": "claude" if agent else "rules",
            "categories": ALL_CATEGORIES, "expense_categories": EXPENSE_CATEGORIES,
        }
        return jsonify(snap)

    # ------------------------------------------------------------- transactions
    @app.route("/api/transactions", methods=["GET"])
    def list_transactions():
        month = request.args.get("month")
        category = request.args.get("category")
        search = (request.args.get("q") or "").strip().lower()[:60]
        try:
            limit = max(1, min(int(request.args.get("limit", 50)), 200))
            offset = max(0, int(request.args.get("offset", 0)))
        except ValueError:
            raise ApiError("limit and offset must be whole numbers.") from None
        if category and category not in ALL_CATEGORIES:
            raise ApiError("Unknown category.")
        rows = [t for t in service.transactions()
                if (not month or t["date"].startswith(month)) and (not category or t["category"] == category)
                and (not search or search in t["description"].lower())]
        rows.sort(key=lambda t: (t["date"], t["id"]), reverse=True)
        return jsonify({"total": len(rows), "transactions": [present(t) for t in rows[offset:offset + limit]]})

    @app.route("/api/transactions", methods=["POST"])
    def add_transaction():
        writable()
        data = body()
        try:
            tx_id = store.add(data.get("date"), data.get("description"), data.get("amount"))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        created = next(t for t in service.transactions() if t["id"] == tx_id)
        return jsonify(present(created)), 201

    @app.route("/api/transactions/<int:tx_id>", methods=["DELETE"])
    def delete_transaction(tx_id: int):
        writable()
        if not store.delete(tx_id):
            raise ApiError("Transaction not found.", 404)
        return jsonify(deleted=tx_id)

    @app.route("/api/transactions/<int:tx_id>", methods=["PATCH"])
    def recategorise(tx_id: int):
        writable()
        category = body().get("category")
        if category is not None and category not in ALL_CATEGORIES:
            raise ApiError("Unknown category.")
        if not service.recategorise(tx_id, category):
            raise ApiError("Transaction not found.", 404)
        return jsonify(present(next(t for t in service.transactions() if t["id"] == tx_id)))

    @app.route("/api/transactions/import", methods=["POST"])
    def import_csv():
        writable()
        if not limiter.allow(f"import:{ip()}", 10, 3600):
            raise ApiError("Too many imports. Try again later.", 429)
        file = request.files.get("file")
        if file is None or not file.filename:
            raise ApiError("Choose a CSV file.")
        mode = request.form.get("mode", "append")
        if mode not in ("append", "replace"):
            raise ApiError("mode must be 'append' or 'replace'.")
        try:
            added = store.import_csv(file.read(cfg.max_upload_bytes + 1), replace=(mode == "replace"))
        except ImportError_ as exc:
            raise ApiError("The CSV could not be imported.", 400, details=exc.errors[:10]) from exc
        return jsonify(imported=added)

    @app.route("/api/export.csv")
    def export_csv():
        return Response(store.export_csv(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=finwise-transactions.csv"})

    @app.route("/api/reset", methods=["POST"])
    def reset():
        writable()
        if body().get("confirm") is not True:
            raise ApiError("Send {\"confirm\": true} to restore the sample data.")
        with open(cfg.seed_csv, "rb") as fh:
            store.import_csv(fh.read(), replace=True)
        return jsonify(status="reset", transactions=store.count())

    # ------------------------------------------------------------------ budgets
    @app.route("/api/budgets", methods=["GET"])
    def get_budgets():
        return jsonify(store.get_budgets())

    @app.route("/api/budgets", methods=["PUT"])
    def put_budgets():
        writable()
        data = body()
        for category, amount in data.items():
            if category not in EXPENSE_CATEGORIES:
                raise ApiError(f"Unknown category: {category}")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount < 0:
                raise ApiError(f"Budget for {category} must be a positive number (or 0 to remove).")
        try:
            store.set_budgets(data)
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        return jsonify(store.get_budgets())

    # ------------------------------------------------------------------ savings
    @app.route("/api/savings", methods=["POST"])
    def savings():
        data = body()
        goal = data.get("goal_name", "Savings goal")
        if not isinstance(goal, str):
            raise ApiError("'goal_name' must be text.")
        try:
            plan = service.plan_goal(
                goal, number(data, "goal_amount", minimum=0.01, maximum=1e9),
                number(data, "months", default=12, minimum=1, maximum=600, integer=True),
                number(data, "annual_rate", default=0, minimum=0, maximum=100),
                number(data, "current_savings", default=0, minimum=0, maximum=1e9))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        return jsonify(plan)

    # --------------------------------------------------------------------- chat
    @app.route("/api/chat", methods=["POST"])
    def chat():
        data = body()
        query = data.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ApiError("Please type a question.")
        query = " ".join(query.split())
        if len(query) > 500:
            raise ApiError("Questions are limited to 500 characters.")
        if not limiter.allow(f"chat:{ip()}", 30, 60):
            raise ApiError("You're asking too fast. Please wait a moment.", 429)

        state = states.get(data.get("conversation_id") if isinstance(data.get("conversation_id"), str) else None)
        reply = None
        if agent is not None:
            try:
                text = agent.answer(query, list(state.history))
                reply = {"response": text, "intent": "claude", "confidence": 1.0, "entities": {},
                         "suggestions": [], "engine": "claude"}
            except AgentError as exc:
                log.warning("Claude agent failed (%s); using the rule-based engine.", exc)
        if reply is None:
            reply = parse_query(query, service, state)
        state.remember("user", query)
        state.remember("assistant", reply["response"])
        return jsonify(reply)

    return app


app = create_app() if os.environ.get("FINWISE_NO_AUTOCREATE") != "1" else None

if __name__ == "__main__":
    cfg = Config.from_env()
    app.run(host=cfg.host, port=cfg.port, debug=cfg.debug)
