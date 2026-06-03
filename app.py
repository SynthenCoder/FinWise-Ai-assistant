"""
FinWise — AI Personal Finance Advisor
Main Flask Application
"""

import csv
import json
import os
from flask import Flask, jsonify, request, render_template

from models.classifier import classify_transactions, get_category_summary
from engine.budget     import analyse_budget, get_top_expenses, get_daily_spending
from engine.savings    import calculate_savings_plan, generate_saving_tips
from engine.alerts     import generate_alerts
from nlp.parser        import parse_query

app = Flask(__name__)

DATA_FILE = os.path.join(os.path.dirname(__file__), "data", "transactions.csv")


# ── Load & process data ──────────────────────────────────────────
def load_transactions():
    transactions = []
    with open(DATA_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            transactions.append({
                "id":          int(row["id"]),
                "date":        row["date"],
                "description": row["description"],
                "amount":      float(row["amount"]),
                "type":        row["type"],
            })
    return classify_transactions(transactions)


def get_all_data():
    transactions     = load_transactions()
    category_summary = get_category_summary(transactions)
    budget_summary   = analyse_budget(transactions)
    income           = budget_summary["total_income"]
    tips             = generate_saving_tips(category_summary, income)
    alerts           = generate_alerts(transactions, budget_summary,
                                       category_summary, income)
    return transactions, category_summary, budget_summary, income, tips, alerts


# ── Routes ───────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/dashboard")
def dashboard():
    transactions, cat_summary, budget, income, tips, alerts = get_all_data()
    top_expenses  = get_top_expenses(transactions, 5)
    daily_spend   = get_daily_spending(transactions)
    savings_plan  = calculate_savings_plan(budget["balance"], income,
                                           "Emergency Fund", 2000, 12)
    return jsonify({
        "budget":        budget,
        "categories":    cat_summary,
        "top_expenses":  top_expenses,
        "daily_spend":   daily_spend,
        "savings_plan":  savings_plan,
        "tips":          tips,
        "alerts":        alerts,
    })


@app.route("/api/transactions")
def transactions_route():
    transactions, _, _, _, _, _ = get_all_data()
    return jsonify(transactions)


@app.route("/api/chat", methods=["POST"])
def chat():
    data  = request.get_json()
    query = data.get("query", "")
    if not query:
        return jsonify({"error": "No query provided"}), 400

    _, cat_summary, budget, income, tips, alerts = get_all_data()
    response = parse_query(query, budget, cat_summary, tips, alerts)
    return jsonify({"query": query, "response": response})


@app.route("/api/savings", methods=["POST"])
def savings():
    data         = request.get_json() or {}
    goal_name    = data.get("goal_name", "Custom Goal")
    goal_amount  = float(data.get("goal_amount", 2000))
    months       = int(data.get("months", 12))

    _, _, budget, income, _, _ = get_all_data()
    plan = calculate_savings_plan(budget["balance"], income,
                                  goal_name, goal_amount, months)
    return jsonify(plan)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
