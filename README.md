# FinWise — Personal Finance Analysis and Planning

FinWise is a personal-finance web application built with **Django, Python, JavaScript, and SQLite**. It helps an individual understand their income and spending, organise transactions, set category budgets, identify unusual or repeated payments, estimate future expenses, and plan savings goals. A conversational assistant lets users ask questions about the financial information stored in their own account. The assistant works with a built-in rule-based parser; an optional Claude integration can be enabled with an API key.

The application is designed around each person's own financial records rather than a shared demonstration dataset. Users can register and sign in, review a dashboard, add or edit transactions, import and export CSV files, correct transaction categories, create budgets, and explore financial insights. New accounts are supplied with synthetic sample transactions so the dashboard is populated on first use. The sample records can be replaced, imported over, or reset.

## Distinctiveness and Complexity

FinWise is distinct from the earlier CS50W projects because its central purpose is personal financial analysis and planning, not a social network, an online store, or a discussion or listing website. Although it stores and displays user-entered records, transaction storage is only the foundation of the application. The main functionality is the analysis performed on those records and the way the results are presented as interactive financial information. It is not based on the CS50W Pizza project.

The application combines several related but separate areas of functionality. The transaction workflow supports creating, updating, deleting, categorising, importing, exporting, and resetting financial records. A category classifier analyses transaction descriptions using normalisation, phrase matching, weighted keyword scores, fuzzy matching, and the sign of the transaction amount. When a user manually corrects a category, FinWise can save a personal category rule so that the user's correction takes priority for matching transactions in the future. This makes categorisation responsive to an individual account rather than relying only on one fixed set of labels. The classifier's confidence value is a heuristic score, not a calibrated probability or a claim of guaranteed accuracy.

FinWise also includes a finance analysis layer. It calculates income, expenses, balances, category summaries, daily spending, monthly trends, and month-to-month comparisons. Separate modules handle budget usage, spending forecasts, recurring-payment detection, unusual-transaction detection, duplicate detection, alerts, and savings calculations. These features use the same service layer and account data, so the dashboard and conversational assistant can work from consistent financial calculations. Users can set monthly limits by category and create savings plans using a goal amount, time period, interest rate, and current savings amount.

The conversational interface adds another layer beyond ordinary forms and charts. The natural-language processing modules identify likely intents and extract details such as categories, months, durations, rates, and amounts. The built-in assistant can answer supported questions using the user's financial data and conversation state. An optional Claude tool-use agent can be enabled separately; the application remains usable without an external language-model API key. This optional integration is not required for the core application to run.

The project is also more complex than a simple single-user database application because it uses Django's authentication system and scopes financial records to the signed-in user. Transactions, category rules, and budgets each have a relationship to a user. The storage adapter applies that user scope to database operations, while the API requires authentication for the financial endpoints. The front end communicates with the Django JSON API using JavaScript Fetch requests and Django's CSRF protection. The dashboard uses Chart.js for interactive visualisations and CSS for responsive layouts. Together, the data model, account isolation, analysis modules, API, conversational interface, and interactive front end form a multi-part application with distinct responsibilities.

## Running the Application

Use Python 3.10 or newer. From the project's root directory, create and activate a virtual environment, then install the required packages:

```bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Create a local environment file and enable Django debug mode for local development:

```bash
cp .env.example .env
```

On Windows, copy `.env.example` to `.env` using File Explorer or `Copy-Item .env.example .env` in PowerShell. The example file sets `DJANGO_DEBUG=1` for local use. Apply the database migrations and start the development server:

```bash
python manage.py migrate
python manage.py runserver
```

Open **http://127.0.0.1:8000/** in a browser. Register a new account or sign in. New accounts receive synthetic sample transactions. To create a separate demo account with sample data, run the following optional command before starting the server:

```bash
python manage.py seed_demo
```

The demo account credentials created by this command are `demo` / `demo-pass-1234`. Use this account only for local demonstration; change or remove demo credentials before any public deployment.

### Optional Claude assistant

The built-in rule-based assistant does not require an API key. To enable the optional Claude-powered assistant, install its additional dependency:

```bash
pip install -r requirements-llm.txt
```

Then add a valid `ANTHROPIC_API_KEY` to the local `.env` file. The optional settings `FINWISE_LLM` and `FINWISE_MODEL` are documented in `.env.example`. Do not commit `.env` or expose an API key in source control.

### Tests and classifier evaluation

Run the Django test suite with:

```bash
python manage.py test finance
```

Run the classifier evaluation script against the included labelled development and holdout datasets with:

```bash
python -m finance.ml.evaluate finance/tests/data/labelled_dev.csv finance/tests/data/labelled_holdout.csv
```

A GitHub Actions workflow in `.github/workflows/tests.yml` installs the optional dependency set, runs the Django tests, and executes the classifier evaluation for its configured Python versions.

## Project File Guide

- `manage.py` — Django command-line entry point for migrations, the development server, tests, and management commands.
- `requirements.txt` — Required Python dependencies: Django and `python-dotenv`.
- `requirements-llm.txt` — Includes the base requirements and the optional Anthropic client package.
- `.env.example` — Documents environment variables for Django, the optional assistant, currency, database location, and read-only mode. Copy it to `.env` for local configuration.
- `.gitignore` — Excludes local environments, Python cache files, the SQLite database, collected static files, and `.env` from Git.
- `LICENSE` — Project license information.
- `finwise_site/__init__.py` — Marks the Django project directory as a Python package.
- `finwise_site/settings.py` — Django settings, installed apps, middleware, database configuration, authentication redirects, static files, security settings, and FinWise environment configuration.
- `finwise_site/urls.py` — Root URL configuration that includes the finance application's routes.
- `finwise_site/asgi.py` and `finwise_site/wsgi.py` — ASGI and WSGI application-server entry points.
- `finance/__init__.py`, `finance/engine/__init__.py`, `finance/nlp/__init__.py`, `finance/ml/__init__.py`, `finance/llm/__init__.py`, `finance/utils/__init__.py`, and `finance/tests/__init__.py` — Python package markers for the application and its modules.
- `finance/apps.py` — Django application configuration.
- `finance/admin.py` — Registers the application's database models with Django admin.
- `finance/models.py` — Defines the `Transaction`, `CategoryRule`, and `Budget` models. Monetary values are stored as integer cents.
- `finance/migrations/__init__.py` and `0001_initial.py` — Migration package marker and initial database schema migration.
- `finance/urls.py` — Routes for the dashboard, registration, authentication, health check, and JSON API endpoints.
- `finance/views.py` — Handles page rendering, registration, authentication-related flows, validation, and API requests for dashboard data, transactions, CSV operations, budgets, savings, reset, and chat.
- `finance/store.py` — User-scoped storage adapter, transaction access, category rules, and CSV parsing/import/export helpers.
- `finance/validation.py` — Validates and normalises transaction dates, descriptions, and monetary amounts.
- `finance/middleware.py` — Adds the application's Content Security Policy and related security headers.
- `finance/management/__init__.py` — Marks the management directory as a Python package for Django custom management commands.
- `finance/management/commands/__init__.py` — Marks the commands directory as a Python package so Django can discover custom management commands.
- `finance/management/commands/seed_demo.py` — Optional management command that creates a demo user and loads sample transactions.
- `finance/engine/service.py` — Coordinates storage, classification, and the analysis functions into a shared finance service.
- `finance/engine/budget.py` — Calculates budget summaries, category totals, top expenses, daily spending, monthly summaries, comparisons, and budget usage.
- `finance/engine/forecast.py` — Estimates next-month spending from historical monthly totals and category trends.
- `finance/engine/anomaly.py` — Identifies unusual transactions and possible duplicate transactions.
- `finance/engine/recurring.py` — Detects likely recurring payments from transaction history.
- `finance/engine/alerts.py` — Generates financial alerts from budget, spending, and anomaly information.
- `finance/engine/savings.py` — Calculates savings plans and generates saving suggestions.

- `finance/nlp/parser.py` — Recognises supported assistant intents and produces responses using the finance service.
- `finance/nlp/entities.py` — Extracts categories, months, durations, interest rates, and amounts from user questions.
- `finance/nlp/state.py` — Maintains conversation state for follow-up questions.

- `finance/ml/classifier.py` — Implements transaction-description classification, confidence heuristics, and learning category patterns from manual corrections.
- `finance/ml/evaluate.py` — Evaluates classifier predictions against labelled CSV datasets.

- `finance/llm/agent.py` — Implements the optional Claude tool-use agent and its interaction with the finance service.

- `finance/utils/money.py` — Converts and formats monetary values, including conversion to and from cents.
- `finance/utils/ratelimit.py` — Provides rate-limiting support used by the application.
- `finance/templates/finance/index.html` — Main authenticated dashboard page and its interface structure.
- `finance/templates/registration/base_auth.html` — Shared layout for authentication pages.
- `finance/templates/registration/login.html` and `register.html` — Login and registration page templates.
- `finance/static/finance/js/app.js` — Front-end behaviour, API calls, dashboard updates, transaction interactions, charts, budgets, chat, CSV actions, and theme controls.
- `finance/static/finance/css/style.css` — Application styling, layout, theme styles, and responsive breakpoints.
- `finance/static/finance/vendor/chart.umd.js` and `chart.js.LICENSE.md` — Vendored Chart.js library and license notice.

- `finance/tests/helpers.py` — Shared helpers and test setup utilities.
- `finance/tests/test_api.py` — Tests API endpoints and request behaviour.
- `finance/tests/test_store.py` — Tests storage operations and CSV handling.
- `finance/tests/test_engine.py` — Tests financial analysis and service behaviour.
- `finance/tests/test_nlp.py` — Tests natural-language intent and entity handling.
- `finance/tests/test_classifier.py` — Tests transaction classification.
- `finance/tests/test_agent.py` — Tests the optional assistant agent behaviour.
- `finance/tests/data/labelled_dev.csv` and `labelled_holdout.csv` — Labelled classifier-evaluation datasets.
- `data/transactions.csv` — Synthetic transaction data used to populate sample accounts.
- `.github/workflows/tests.yml` — GitHub Actions workflow for running tests and classifier evaluation.
- `docs/architecture.png` — Architecture diagram for the project.
- `docs/screenshots/dashboard-light.png`, `insights-dark.png`, and `mobile.png` — Dashboard, insights, and mobile screenshots.

## Security, Data, and Limitations

Django sessions and CSRF protection are used for authenticated requests. Financial API views require a signed-in user, and the storage layer scopes transaction, budget, and category-rule operations to that user. Monetary values are stored as integer cents to avoid floating-point rounding drift in the database. CSV export sanitises cells that could otherwise be interpreted as spreadsheet formulas. The application also sets security headers, including a Content Security Policy.

The included transactions are synthetic demonstration data, not real financial records. Forecasts, anomaly flags, recurring-payment matches, and category predictions are estimates based on the available transaction history; they should be checked by the user. FinWise is an educational organisation and analysis tool, not a bank, accounting service, or source of professional financial advice. The optional assistant's responses are also informational and should not be treated as personalised professional advice.

For deployment, do not use the development secret key or `DEBUG` setting. Configure a strong `DJANGO_SECRET_KEY`, appropriate `DJANGO_ALLOWED_HOSTS`, and `DJANGO_CSRF_TRUSTED_ORIGINS`; serve the site over HTTPS and keep API keys private. The example configuration is intended for local development and must be reviewed before production use.
