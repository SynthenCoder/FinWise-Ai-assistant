"""FinWise views: the dashboard page, sign-up, and the JSON API the page talks to.

Every API view works on the *signed-in user's* data only (see `UserStore`).
"""
from __future__ import annotations

import json
import logging
import math
from functools import wraps

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.csrf import csrf_failure as default_csrf_failure
from django.views.decorators.csrf import ensure_csrf_cookie

from finance.engine.service import FinanceService
from finance.llm.agent import AgentError, ClaudeAgent
from finance.ml.classifier import ALL_CATEGORIES, EXPENSE_CATEGORIES
from finance.nlp.parser import parse_query
from finance.nlp.state import ID_RE, StateStore
from finance.store import ImportError_, UserStore
from finance.utils.ratelimit import RateLimiter

log = logging.getLogger("finwise")

states = StateStore()
limiter = RateLimiter()


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


# ------------------------------------------------------------------ helpers
def api(*methods: str):
    """Wrap a JSON endpoint: allowed methods, login required (401 JSON), uniform error responses."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            try:
                if request.method not in methods:
                    raise ApiError("Method not allowed.", 405)
                if not request.user.is_authenticated:
                    raise ApiError("Please sign in.", 401)
                return view(request, *args, **kwargs)
            except ApiError as err:
                return JsonResponse({"error": err.message, **err.extra}, status=err.status)
            except Exception:  # noqa: BLE001 - never leak internals to the browser
                log.exception("Unhandled error")
                return JsonResponse({"error": "Something went wrong on our side."}, status=500)
        return wrapper
    return decorator


def csrf_failure(request, reason=""):
    if request.path.startswith("/api/"):
        return JsonResponse({"error": "Security check failed. Reload the page and try again."}, status=403)
    return default_csrf_failure(request, reason=reason)


def body(request) -> dict:
    try:
        data = json.loads(request.body or b"null")
    except (ValueError, UnicodeDecodeError):
        data = None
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
    if settings.FINWISE["READ_ONLY"]:
        raise ApiError("This is a read-only demo: changes are disabled.", 403)


def present(tx: dict) -> dict:
    return {k: tx[k] for k in ("id", "date", "description", "amount", "type", "category",
                                "category_source", "confidence")}


def service_for(request) -> FinanceService:
    return FinanceService(UserStore(request.user), settings.FINWISE["CURRENCY"])


def get_agent(service: FinanceService):
    """The optional Claude agent, or None (rule-based engine only). Tests patch this."""
    cfg = settings.FINWISE
    if cfg["LLM_MODE"] != "off" and ClaudeAgent.is_available():
        return ClaudeAgent(service, cfg["LLM_MODEL"])
    return None


def load_sample_data(user, replace: bool = False) -> int:
    with open(settings.FINWISE["SEED_CSV"], "rb") as fh:
        return UserStore(user).import_csv(fh.read(), replace=replace)


# -------------------------------------------------------------------- pages
@login_required
@ensure_csrf_cookie
def index(request):
    return render(request, "finance/index.html", {"currency": settings.FINWISE["CURRENCY"]})


def healthz(request):
    return JsonResponse({"status": "ok"})


def register(request):
    if request.user.is_authenticated:
        return redirect("index")
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        load_sample_data(user)  # so the dashboard isn't empty on first visit
        login(request, user)
        return redirect("index")
    return render(request, "registration/register.html", {"form": form})


# ---------------------------------------------------------------- dashboard
@api("GET")
def dashboard(request):
    service = service_for(request)
    try:
        snap = service.snapshot(request.GET.get("month"))
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    snap["meta"] = {
        "read_only": settings.FINWISE["READ_ONLY"], "engine": "claude" if get_agent(service) else "rules",
        "categories": ALL_CATEGORIES, "expense_categories": EXPENSE_CATEGORIES,
    }
    return JsonResponse(snap)


# ------------------------------------------------------------- transactions
@api("GET", "POST")
def transactions(request):
    service = service_for(request)
    if request.method == "POST":
        writable()
        data = body(request)
        try:
            tx_id = service.store.add(data.get("date"), data.get("description"), data.get("amount"))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        created = next(t for t in service.transactions() if t["id"] == tx_id)
        return JsonResponse(present(created), status=201)

    month = request.GET.get("month")
    category = request.GET.get("category")
    search = (request.GET.get("q") or "").strip().lower()[:60]
    try:
        limit = max(1, min(int(request.GET.get("limit", 50)), 200))
        offset = max(0, int(request.GET.get("offset", 0)))
    except ValueError:
        raise ApiError("limit and offset must be whole numbers.") from None
    if category and category not in ALL_CATEGORIES:
        raise ApiError("Unknown category.")
    rows = [t for t in service.transactions()
            if (not month or t["date"].startswith(month)) and (not category or t["category"] == category)
            and (not search or search in t["description"].lower())]
    rows.sort(key=lambda t: (t["date"], t["id"]), reverse=True)
    return JsonResponse({"total": len(rows), "transactions": [present(t) for t in rows[offset:offset + limit]]})


@api("DELETE", "PATCH")
def transaction_detail(request, tx_id: int):
    service = service_for(request)
    writable()
    if request.method == "DELETE":
        if not service.store.delete(tx_id):
            raise ApiError("Transaction not found.", 404)
        return JsonResponse({"deleted": tx_id})
    category = body(request).get("category")
    if category is not None and category not in ALL_CATEGORIES:
        raise ApiError("Unknown category.")
    if not service.recategorise(tx_id, category):
        raise ApiError("Transaction not found.", 404)
    return JsonResponse(present(next(t for t in service.transactions() if t["id"] == tx_id)))


@api("POST")
def import_csv(request):
    writable()
    if not limiter.allow(f"import:{request.user.pk}", 10, 3600):
        raise ApiError("Too many imports. Try again later.", 429)
    file = request.FILES.get("file")
    if file is None or not file.name:
        raise ApiError("Choose a CSV file.")
    max_bytes = settings.FINWISE["MAX_UPLOAD_BYTES"]
    if file.size > max_bytes:
        raise ApiError(f"File too large (max {max_bytes // 1000} KB).", 413)
    mode = request.POST.get("mode", "append")
    if mode not in ("append", "replace"):
        raise ApiError("mode must be 'append' or 'replace'.")
    try:
        added = service_for(request).store.import_csv(file.read(max_bytes + 1), replace=(mode == "replace"))
    except ImportError_ as exc:
        raise ApiError("The CSV could not be imported.", 400, details=exc.errors[:10]) from exc
    return JsonResponse({"imported": added})


@api("GET")
def export_csv(request):
    resp = HttpResponse(service_for(request).store.export_csv(), content_type="text/csv")
    resp["Content-Disposition"] = "attachment; filename=finwise-transactions.csv"
    return resp


@api("POST")
def reset(request):
    writable()
    if body(request).get("confirm") is not True:
        raise ApiError('Send {"confirm": true} to restore the sample data.')
    load_sample_data(request.user, replace=True)
    return JsonResponse({"status": "reset", "transactions": UserStore(request.user).count()})


# ------------------------------------------------------------------ budgets
@api("GET", "PUT")
def budgets(request):
    store = UserStore(request.user)
    if request.method == "GET":
        return JsonResponse(store.get_budgets())
    writable()
    data = body(request)
    for category, amount in data.items():
        if category not in EXPENSE_CATEGORIES:
            raise ApiError(f"Unknown category: {category}")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount < 0:
            raise ApiError(f"Budget for {category} must be a positive number (or 0 to remove).")
    try:
        store.set_budgets(data)
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    return JsonResponse(store.get_budgets())


# ------------------------------------------------------------------ savings
@api("POST")
def savings(request):
    data = body(request)
    goal = data.get("goal_name", "Savings goal")
    if not isinstance(goal, str):
        raise ApiError("'goal_name' must be text.")
    try:
        plan = service_for(request).plan_goal(
            goal, number(data, "goal_amount", minimum=0.01, maximum=1e9),
            number(data, "months", default=12, minimum=1, maximum=600, integer=True),
            number(data, "annual_rate", default=0, minimum=0, maximum=100),
            number(data, "current_savings", default=0, minimum=0, maximum=1e9))
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    return JsonResponse(plan)


# --------------------------------------------------------------------- chat
@api("POST")
def chat(request):
    data = body(request)
    query = data.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ApiError("Please type a question.")
    query = " ".join(query.split())
    if len(query) > 500:
        raise ApiError("Questions are limited to 500 characters.")
    if not limiter.allow(f"chat:{request.user.pk}", 30, 60):
        raise ApiError("You're asking too fast. Please wait a moment.", 429)

    service = service_for(request)
    cid = data.get("conversation_id")
    # conversation memory is scoped to the signed-in user, so users can never share a conversation
    state = states.get(f"u{request.user.pk}-{cid}" if isinstance(cid, str) and ID_RE.match(cid) else None)
    agent = get_agent(service)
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
    return JsonResponse(reply)
