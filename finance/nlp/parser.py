"""FinWise - natural-language question answering (rule-based engine).

Pipeline: extract entities -> score every intent -> run the best handler.
Unlike a first-keyword-wins if/elif chain, intents compete on weighted
evidence, so "how much did I MAKE" is income while "how much did I SPEND on
food" is a category question. Short follow-ups ("and last month?") reuse the
previous intent through conversation state.
"""
from __future__ import annotations

import difflib
import re

from finance.engine.service import FinanceService
from finance.nlp.entities import (extract_amount, extract_category, extract_duration_months,
                          extract_months, extract_rate)
from finance.nlp.state import ConversationState
from finance.utils.money import fmt

# (regex, weight). The intent with the highest total weight wins.
INTENTS: dict[str, list[tuple[str, int]]] = {
    "greeting": [(r"^\s*(hi|hello|hey|hola|namaste|good (morning|afternoon|evening))\b", 6)],
    "thanks": [(r"\b(thanks|thank you|thx|cheers)\b", 6)],
    "help": [(r"\b(what can you (do|help)|how do you work|capabilities|commands)\b", 6), (r"^\s*(help|\?)\s*$", 6)],
    "afford": [(r"\bafford\b", 6), (r"\b(can|could|should) i (buy|get|purchase)\b", 5),
               (r"\bis it (ok|okay|safe|wise|worth)\b.*\b(buy|spend|purchase)\b", 5)],
    "goal": [(r"\b(savings? goal|my goal)\b", 4),
             (r"\bhow (long|many months|soon)\b.*\b(sav\w*|reach|get to)\b", 6),
             (r"\b(sav(e|ing)|reach)\b.{0,30}\b(in|within|by|over)\b.{0,15}\b(month|year)", 6)],
    "forecast": [(r"\b(forecast|predict\w*|projection|project(ed)?|estimate)\b", 5), (r"\bnext month\b", 5),
                 (r"\bwill i (spend|save|have|need)\b", 5), (r"\bhow much (will|would)\b", 3)],
    "compare": [(r"\b(compare|comparison|versus|vs\.?|compared to|differ(ence|ent)?)\b", 6),
                (r"\bthan (last|previous|prior) month\b", 6), (r"\b(more|less|higher|lower|fewer) than\b", 3)],
    "subscriptions": [(r"\b(subscriptions?|recurring|memberships?|regular (payments|charges|bills)|monthly (bills|charges|payments))\b", 6)],
    "budget": [(r"\b(budgets?|over budget|within budget|under budget)\b", 5)],
    "biggest": [(r"\b(biggest|largest|highest|most expensive|top)\b", 3),
                (r"\b(biggest|largest|highest|most expensive)\b.*\b(expense|purchase|transaction|payment|categor\w*|spend\w*|cost)\b", 6),
                (r"\bwhere (does|did|do) (most of )?my money (go|went)\b", 7),
                (r"\bwhat (do|did) i spend (the )?most\b", 7)],
    "alerts": [(r"\b(alerts?|warnings?|warn|problems?|issues?|concerns?|anomal\w*|unusual|suspicious|duplicates?|strange)\b", 5)],
    "tips": [(r"\b(tips?|advice|suggest\w*|improve|recommend\w*|reduce|cut|lower|economi[sz]e)\b", 5),
             (r"\bhow (can|do|should) i (save|spend less|cut)\b", 6), (r"\bhelp me (save|budget)\b", 6)],
    "status": [(r"\b(status|health|overall|overview|summary|summari[sz]e|situation|how am i doing|how are my finances)\b", 5),
               (r"\bfinancial(ly)?\b", 2)],
    "balance": [(r"\b(balance|left over|leftover|remaining|surplus|savings rate)\b", 5),
                (r"\bhow much (did|do|can|could) i save\b", 6), (r"\bsav(e|ed|ing|ings)\b", 2), (r"\bleft\b", 2)],
    "income": [(r"\b(income|earn(ed|ings|ing)?|salary|paid me|received|revenue)\b", 5),
               (r"\bhow much (did|do) i (make|get|receive)\b", 7), (r"\bmade\b", 2)],
    "spend": [(r"\b(spend|spent|spending|expenses?|costs?|paid|pay|outgoing)\b", 5), (r"\bhow much\b", 1)],
}
PRIORITY = list(INTENTS)
MIN_SCORE = 3
FOLLOWABLE = {"spend", "income", "balance", "status", "biggest", "compare", "tips", "alerts"}

EXAMPLES = [
    "How much did I spend on food?", "What is my financial status?", "Can I afford 500?",
    "Give me a saving tip", "What is my biggest expense?", "How much did I make last month?",
    "Compare this month to last month", "Predict my spending next month", "Show my subscriptions",
    "I want to save 5000 in 10 months", "Any alerts or unusual charges?", "How are my budgets doing?",
]


def _score_intents(q: str) -> dict[str, int]:
    scores = {}
    for intent, patterns in INTENTS.items():
        total = sum(w for rx, w in patterns if re.search(rx, q))
        if total:
            scores[intent] = total
    return scores


def parse_query(query: str, service: FinanceService, state: ConversationState | None = None) -> dict:
    state = state or ConversationState()
    q = query.lower().strip()
    cur = service.currency
    months = service.months()

    cat = extract_category(q)
    mon = extract_months(q, months)
    amount = extract_amount(q)

    scores = _score_intents(q)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], PRIORITY.index(kv[0])))
    intent, score = (ranked[0] if ranked else (None, 0))

    followup = False
    if (intent is None or score < MIN_SCORE) and state.last_intent in FOLLOWABLE and (cat or mon["months"]):
        intent, score, followup = state.last_intent, MIN_SCORE, True
    if intent is None or score < MIN_SCORE:
        return _reply(*_fallback(q), intent="unknown", confidence=0.0)

    if not months:
        return _reply("There is no transaction data yet. Add a transaction or import a CSV first.",
                      intent=intent, confidence=0.5)

    if mon["unavailable"] and not mon["months"]:
        return _reply(f"I don't have data for {', '.join(mon['unavailable'])}. "
                      f"I have: {', '.join(months)}.", intent=intent, confidence=0.6)

    chosen_month = mon["months"][0] if mon["months"] else (state.last_month if followup else None)
    if followup and cat is None and intent == "spend":
        cat = state.last_category

    handler = HANDLERS[intent]
    ctx = {
        "service": service, "cur": cur, "category": cat, "months": mon["months"],
        "month": chosen_month, "amount": amount, "query": q,
        "duration": extract_duration_months(q), "rate": extract_rate(q),
    }
    text, suggestions = handler(ctx)

    state.last_intent, state.last_category = intent, cat or state.last_category
    state.last_month = chosen_month or state.last_month
    return _reply(text, suggestions, intent=intent, confidence=min(1.0, score / 8),
                  entities={"category": cat, "months": mon["months"], "amount": amount})


def _reply(text: str, suggestions: list[str] | None = None, *, intent: str, confidence: float,
           entities: dict | None = None) -> dict:
    return {"response": text, "intent": intent, "confidence": round(confidence, 2),
            "entities": entities or {}, "suggestions": suggestions or [], "engine": "rules"}


def _fallback(q: str) -> tuple[str, list[str]]:
    close = difflib.get_close_matches(q, [e.lower() for e in EXAMPLES], n=2, cutoff=0.35)
    pool = [e for e in EXAMPLES if e.lower() in close] or EXAMPLES[:3]
    return ("I'm not sure I understood that. I can answer questions about spending, income, balance, "
            "forecasts, subscriptions, budgets, alerts and savings goals. Did you mean one of these?"), pool


# ------------------------------------------------------------------------ handlers
def _snap(ctx, month=None):
    return ctx["service"].snapshot(month if month is not None else ctx["month"])


def _h_greeting(ctx):
    return "Hi! I'm FinWise 👋 Ask me about your spending, savings, forecasts or goals.", EXAMPLES[:3]


def _h_thanks(ctx):
    return "You're welcome! Ask me anything else about your money.", []


def _h_help(ctx):
    return ("I can tell you how much you spent (in total or per category), your income and balance, "
            "your financial health, saving tips, alerts, subscriptions, budgets, a forecast for next month, "
            "month-to-month comparisons, whether you can afford a purchase, and how long a savings goal takes."), EXAMPLES[:4]


def _h_spend(ctx):
    cur, cat = ctx["cur"], ctx["category"]
    s = _snap(ctx)
    month = s["month"]
    if cat and cat != "Income":
        spent = s["categories"].get(cat, 0.0)
        total = s["budget"]["total_expense"] or 1
        text = f"You spent **{fmt(spent, cur)}** on **{cat}** in **{month}**"
        text += f" ({spent / total * 100:.1f}% of your spending)." if spent else ". Nothing in that category this month."
        mom = s["month_over_month"]
        if mom and spent:
            prev = ctx["service"].snapshot(mom["previous_month"])["categories"].get(cat, 0.0)
            diff = spent - prev
            if abs(diff) >= 0.005:
                text += f" That is {fmt(abs(diff), cur)} {'more' if diff > 0 else 'less'} than in {mom['previous_month']}."
        return text, ["What is my biggest expense?", "Give me a saving tip"]
    total = s["budget"]["total_expense"]
    text = f"Your total spending in **{month}** was **{fmt(total, cur)}**."
    if s["categories"]:
        top, amt = next(iter(s["categories"].items()))
        text += f" The biggest category was **{top}** at {fmt(amt, cur)}."
    return text, ["How much did I spend on food?", "Compare this month to last month"]


def _h_income(ctx):
    s = _snap(ctx)
    return f"Your income in **{s['month']}** was **{fmt(s['budget']['total_income'], ctx['cur'])}**.", ["What is my balance?"]


def _h_balance(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    b = s["budget"]
    text = (f"For **{s['month']}** you have **{fmt(b['balance'], cur)}** left, a savings rate of **{b['savings_rate']}%**. "
            + ("Great savings rate! 🎉" if b["savings_rate"] >= 20 else "Try to save at least 20% of your income."))
    surplus = ctx["service"].average_monthly_surplus()
    text += f" Across all months your average surplus is {fmt(surplus, cur)}."
    return text, ["Can I afford 500?", "I want to save 5000 in 10 months"]


def _h_status(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    b = s["budget"]
    emoji = {"healthy": "🟢", "warning": "🟡", "critical": "🔴"}[b["status"]]
    text = (f"Your financial health in **{s['month']}** is **{b['status'].upper()}** {emoji}. "
            f"Income {fmt(b['total_income'], cur)} | Expenses {fmt(b['total_expense'], cur)} | "
            f"Balance {fmt(b['balance'], cur)} | Savings rate {b['savings_rate']}%.")
    return text, ["Any alerts?", "Give me a saving tip"]


def _h_tips(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    lines = [f"💡 **{t['category']}:** {t['tip']}" + (f" (potential saving {fmt(t['potential_saving'], cur)}/month)" if t["potential_saving"] else "")
             for t in s["tips"][:3]]
    return "\n".join(lines), ["Any alerts?", "Show my subscriptions"]


def _h_alerts(ctx):
    s = _snap(ctx)
    items = [a for a in s["alerts"] if a["type"] != "success"]
    if not items:
        return "✅ No problems detected. Your finances look stable.", ["Predict my spending next month"]
    return "\n".join(f"{a['icon']} **{a['title']}:** {a['message']}" for a in items[:4]), ["Give me a saving tip"]


def _h_afford(ctx):
    cur, amount = ctx["cur"], ctx["amount"]
    if not amount:
        return "What amount are you considering? For example: *Can I afford 500?*", ["Can I afford 500?"]
    s = _snap(ctx)
    bal = s["budget"]["balance"]
    surplus = ctx["service"].average_monthly_surplus()
    if amount <= bal * 0.5:
        verdict = (f"✅ Yes, comfortably. It costs **{fmt(amount, cur)}** and would leave **{fmt(bal - amount, cur)}** "
                   f"of this month's balance ({fmt(bal, cur)}).")
    elif amount <= bal:
        verdict = (f"⚠️ You can, but it uses {amount / bal * 100:.0f}% of what is left this month. "
                   f"It costs **{fmt(amount, cur)}** and would leave **{fmt(bal - amount, cur)}**.")
    elif surplus > 0:
        months = -(-amount // surplus)
        verdict = (f"❌ Not from this month's balance ({fmt(bal, cur)}). At your average surplus of {fmt(surplus, cur)} "
                   f"you could save **{fmt(amount, cur)}** in about **{int(months)} months**.")
    else:
        verdict = f"❌ Not right now: it costs **{fmt(amount, cur)}** and you have no monthly surplus."
    return verdict + " (A simple check, not financial advice.)", ["I want to save 5000 in 10 months"]


def _h_goal(ctx):
    cur, amount = ctx["cur"], ctx["amount"]
    if not amount:
        return "How much do you want to save? For example: *I want to save 5000 in 10 months*.", ["I want to save 5000 in 10 months"]
    months = ctx["duration"]
    try:
        plan = ctx["service"].plan_goal("Your goal", amount, months or 12, ctx["rate"] or 0.0)
    except ValueError as exc:
        return f"I couldn't plan that: {exc}", []
    if months:
        return "🎯 " + plan["message"], ["Can I afford 500?"]
    if plan["months_to_goal"] is None:
        return "🎯 " + plan["message"], []
    return (f"🎯 At your average surplus of **{fmt(plan['available'], cur)}** per month you would reach "
            f"**{fmt(amount, cur)}** in about **{plan['months_to_goal']} months**."), ["Give me a saving tip"]


def _h_forecast(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    f = s["forecast"]
    if not f:
        return "I need at least two months of transactions to make a forecast.", []
    t = f["total"]
    top = ", ".join(f"{c} {fmt(a, cur)}" for c, a in list(f["categories"].items())[:3])
    return (f"📈 I expect you to spend about **{fmt(t['predicted'], cur)}** in **{f['month']}** "
            f"(likely between {fmt(t['low'], cur)} and {fmt(t['high'], cur)}), based on {t['months_used']} months. "
            f"Biggest expected categories: {top}. {f['disclaimer']}"), ["Show my subscriptions", "Any alerts?"]


def _h_compare(ctx):
    cur, service = ctx["cur"], ctx["service"]
    ms = ctx["months"]
    all_months = service.months()
    if len(ms) >= 2:
        a, b = sorted(ms[:2])
    elif len(all_months) >= 2:
        b = ms[0] if ms else all_months[-1]
        idx = all_months.index(b)
        if idx == 0:
            return f"There is no earlier month to compare with {b}.", []
        a = all_months[idx - 1]
    else:
        return "I need at least two months of data to compare.", []
    sa, sb = service.snapshot(a), service.snapshot(b)
    de = sb["budget"]["total_expense"] - sa["budget"]["total_expense"]
    di = sb["budget"]["total_income"] - sa["budget"]["total_income"]
    text = (f"**{b}** vs **{a}**: spending {fmt(sb['budget']['total_expense'], cur)} vs {fmt(sa['budget']['total_expense'], cur)} "
            f"({'+' if de >= 0 else '-'}{fmt(abs(de), cur)}); income {fmt(sb['budget']['total_income'], cur)} vs "
            f"{fmt(sa['budget']['total_income'], cur)} ({'+' if di >= 0 else '-'}{fmt(abs(di), cur)}).")
    cats = set(sa["categories"]) | set(sb["categories"])
    moves = sorted(((sb["categories"].get(c, 0) - sa["categories"].get(c, 0), c) for c in cats), key=lambda x: -abs(x[0]))
    if moves and abs(moves[0][0]) >= 0.5:
        d, c = moves[0]
        text += f" The biggest change was **{c}** ({'+' if d >= 0 else '-'}{fmt(abs(d), cur)})."
    return text, ["Predict my spending next month"]


def _h_subscriptions(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    items = s["recurring"]
    if not items:
        return "I haven't found any recurring payments yet. I need a charge to repeat in at least two months.", []
    total = sum(i["monthly_cost"] for i in items)
    lines = "; ".join(f"{i['description']} {fmt(i['monthly_cost'], cur)}" for i in items[:6])
    return f"🔁 I found **{len(items)}** recurring payments, about **{fmt(total, cur)}** per month: {lines}.", ["Give me a saving tip"]


def _h_budget(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    rows = s["budgets_usage"]
    if not rows:
        return "You haven't set any category budgets yet. Use the Budgets panel on the dashboard to set one.", []
    lines = [f"{'🔴' if r['status'] == 'over' else '🟡' if r['status'] == 'near' else '🟢'} **{r['category']}**: "
             f"{fmt(r['spent'], cur)} of {fmt(r['budget'], cur)} ({r['used_pct']}%)" for r in rows]
    return "\n".join(lines), ["Any alerts?"]


def _h_biggest(ctx):
    s, cur = _snap(ctx), ctx["cur"]
    if not s["categories"]:
        return f"There are no expenses in {s['month']}.", []
    cat, amt = next(iter(s["categories"].items()))
    top = ", ".join(f"{t['description']} {fmt(-t['amount'], cur)}" for t in s["top_expenses"][:3])
    return (f"In **{s['month']}** your biggest category is **{cat}** at **{fmt(amt, cur)}**. "
            f"Your largest single expenses were: {top}."), ["How much did I spend on food?"]


HANDLERS = {
    "greeting": _h_greeting, "thanks": _h_thanks, "help": _h_help, "spend": _h_spend, "income": _h_income,
    "balance": _h_balance, "status": _h_status, "tips": _h_tips, "alerts": _h_alerts, "afford": _h_afford,
    "goal": _h_goal, "forecast": _h_forecast, "compare": _h_compare, "subscriptions": _h_subscriptions,
    "budget": _h_budget, "biggest": _h_biggest,
}
