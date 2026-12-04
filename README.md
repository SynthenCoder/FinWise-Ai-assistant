# 💰 FinWise — AI Personal Finance Assistant

[![Tests](https://github.com/SynthenCoder/FinWise-Ai-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/SynthenCoder/FinWise-Ai-assistant/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Flask](https://img.shields.io/badge/Flask-3.x-lightgrey)

FinWise turns a list of transactions into answers. It categorises spending, spots unusual charges and
subscriptions, forecasts next month, plans savings goals, and lets you **chat** with your own data, either with a
built-in rule-based assistant that works offline or, optionally, with Claude using your numbers as tools.

| Light | Dark | Mobile |
|---|---|---|
| ![Dashboard](docs/screenshots/dashboard-light.png) | ![Insights, dark mode](docs/screenshots/insights-dark.png) | ![Mobile](docs/screenshots/mobile.png) |

> The sample data in `data/transactions.csv` is **synthetic** (three months of made-up transactions).

---

## ✨ Features

| | |
|---|---|
| 🏷️ **Smart categorisation** | Whole-word, longest-phrase matching with typo tolerance. It respects the sign of the amount and **learns from your corrections**. |
| 💬 **Chat with your data** | "How much did I spend on food?" · "and last month?" · "Can I afford 500?" · "Compare October and November" · "I want to save 5000 in 10 months" |
| 📈 **Forecast** | Next month's spending with a range, from a transparent trend + average model. It refuses to guess with under two months of data. |
| 🔁 **Subscriptions & bills** | Finds charges that repeat monthly and totals them. |
| 🚨 **Alerts** | Overspending, budget limits, **unusual charges** (robust z-score per merchant) and possible duplicate charges. |
| 🎯 **Savings planner** | Required monthly deposit or time-to-goal, with interest and existing savings, using the proper annuity formula. |
| 🗂️ **Your data** | Add, delete and recategorise transactions. Import and export CSV. Per-category budgets. Stored in SQLite as integer cents. |
| 🤖 **Optional Claude mode** | Tool-use agent grounded in your data; falls back to the rule-based assistant on any error. |
| 🌗 **Polished UI** | Responsive, dark mode, keyboard and screen-reader friendly, no external fonts or CDNs. |

## 🧠 How it works

![Architecture](docs/architecture.png)

* **Classifier** (`models/classifier.py`): normalises text (`McDonald's` → `mcdonalds`), matches **whole words** (so
  `store` no longer matches inside `bookstore`), prefers the **longest phrase** (`phone bill` beats `bill`,
  `uber eats` beats `uber`), uses the amount's sign (a payment *out* is never income), falls back to fuzzy matching
  for typos, and always lets your own corrections win.
* **Chat** (`nlp/`): every intent competes on weighted evidence, entities (category, month, amount, duration, rate)
  are extracted, and a small per-conversation memory handles follow-ups such as "and last month?".
* **Forecast** (`engine/forecast.py`): least-squares trend blended with the average, clamped so it cannot run away.
  It is a simple estimate, not a prediction to rely on.
* **Anomalies** (`engine/anomaly.py`): a charge is compared with **its own merchant's** history using the robust
  modified z-score (median and MAD), so one huge purchase cannot hide by inflating the average.
* **Claude agent** (`llm/agent.py`): the model never sees raw data or does arithmetic from memory. It calls eight
  read-only tools backed by the same `FinanceService` the dashboard uses, so its numbers always match the screen.
  Transaction text is treated as data, not instructions.

## 📊 Measured classifier accuracy

Run `python scripts/evaluate_classifier.py` to reproduce. The script keeps the **original** keyword classifier
as a baseline:

| Labelled set | Original classifier | New classifier |
|---|---|---|
| Development set (108 transactions) | 65.7% | **100%** |
| Held-out set (76 transactions, different merchants and wording) | 48.7% | **97.4%** |

**Please read these numbers honestly:** both sets were written by the author and are small. The development set was
used while tuning keywords, so only the held-out number is meaningful, and real-world accuracy on your own bank
statements will be lower. The two held-out misses are an unknown brand (*Chipotle*) and a vague *"Mystery charge"*;
fix those in the UI and the classifier remembers.

## 🚀 Quick start

```bash
git clone https://github.com/SynthenCoder/FinWise-Ai-assistant.git
cd FinWise-Ai-assistant

python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

python3 app.py                      # http://127.0.0.1:5000
```

The first start creates `instance/finwise.db` and loads the sample data. Use **Import CSV** to bring in your own
(`date,description,amount`; negative = expense) or **Restore sample data** via `POST /api/reset`.

### Optional: use Claude

```bash
pip install -r requirements-llm.txt
# For a direct Anthropic key, set ANTHROPIC_API_KEY and omit ANTHROPIC_BASE_URL.
# For a FreeModel fm_ key, use the local .env settings shown below.
python3 app.py                      # the badge in the header now says "AI: Claude"
```

For a FreeModel key, put these values in a local `.env` file (the app loads it automatically):

```dotenv
ANTHROPIC_API_KEY=your_fm_key
ANTHROPIC_BASE_URL=https://freemodel.in
FINWISE_MODEL=claude-haiku-5-5
FINWISE_LLM=auto
```

Without a key (or if the API errors) FinWise silently uses the rule-based assistant.

## ⚙️ Configuration

All settings are environment variables (see `.env.example`).

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | – | Enables the Claude assistant (needs `requirements-llm.txt`) |
| `FINWISE_LLM` | `auto` | `off` forces the rule-based assistant |
| `FINWISE_MODEL` | `claude-haiku-5-5` | Model used by the Claude assistant |
| `FINWISE_CURRENCY` | `$` | Currency symbol shown in the UI |
| `FINWISE_DB` | `instance/finwise.db` | SQLite file |
| `FINWISE_READ_ONLY` | `0` | `1` blocks every write, for a public demo |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Where `python app.py` listens |
| `FLASK_DEBUG` | `0` | Never enable this on a public server |

## 🔌 API

All responses are JSON. Writes (`POST/PUT/PATCH/DELETE`) must send the header `X-FinWise-Client: web`, which blocks
cross-site request forgery.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/dashboard?month=YYYY-MM` | Everything for one month plus trends, alerts, tips, forecast |
| GET / POST | `/api/transactions` | List (filters: `month`, `category`, `q`, `limit`, `offset`) / add |
| PATCH / DELETE | `/api/transactions/<id>` | Recategorise (teaches the classifier) / delete |
| POST | `/api/transactions/import` | Upload CSV (`file`, `mode=append\|replace`), all-or-nothing, max 1 MB |
| GET | `/api/export.csv` | Download all transactions |
| GET / PUT | `/api/budgets` | Per-category monthly budgets |
| POST | `/api/savings` | Savings plan |
| POST | `/api/chat` | Ask a question (`query`, optional `conversation_id`) |
| POST | `/api/reset` | Restore the sample data (`{"confirm": true}`) |

## 🔒 Security and privacy

* Debug mode is off by default (the original hard-coded `debug=True`).
* Every query is parameterised. Input is validated and capped. Money is handled as integer cents.
* The UI never uses `innerHTML`; user text is always inserted as text. A strict Content-Security-Policy (no inline
  script or style, no external resources) is enforced and tested.
* CSV exports neutralise spreadsheet formula injection.
* In-memory rate limits on chat and import; request size limits; JSON errors that never leak internals.
* Secrets (the API key) come only from the environment.
* If you ask the Claude assistant a question, **tool results (your transaction data) are sent to Anthropic's API**. Use
  the rule-based mode if you do not want that.

## 🧪 Tests

```bash
python3 -m unittest discover -s tests -v
```

121 tests cover the classifier (including regressions for the original bugs), money handling, all engines, the chat
parser, the HTTP API (CSRF, validation, limits, read-only mode), the Claude agent (against a fake client **and** the
real Anthropic SDK with a stubbed transport), and the front-end safety rules. GitHub Actions runs them on Python 3.10
and 3.12.

## 📂 Project structure

```
app.py                 Flask app factory + JSON API
config.py              Settings from environment variables
engine/                service, budget, savings, forecast, recurring, anomaly, alerts
models/classifier.py   Transaction classifier
nlp/                   Chat: entities, intent scoring, conversation memory
llm/agent.py           Optional Claude tool-use agent
storage/               SQLite store and validation
utils/                 Money helpers, rate limiter
templates/, static/    Dashboard (plain JS, self-hosted Chart.js)
data/transactions.csv  Synthetic sample data
scripts/               Classifier evaluation
tests/                 Test suite and labelled data
docs/                  Architecture diagram and screenshots
```

## ⚠️ Limitations

* **Single-user, no login.** Run it on your own machine, or use `FINWISE_READ_ONLY=1` for a public demo. Do not host
  it publicly with writes enabled.
* The classifier is keyword-based, not a trained model. The forecast is a simple statistical estimate.
* Rate limits and conversation memory live in process memory, so run a single worker.
* Not financial advice. The tips and forecasts are educational.

## 🗺️ Ideas for next steps

Multi-currency support, user accounts, a trained text classifier on real statements, bank-file import formats (OFX),
and streaming Claude responses.

## 📄 License and author

[MIT](LICENSE). Built by **Sarthak Bhattarai** ([@SynthenCoder](https://github.com/SynthenCoder)).
