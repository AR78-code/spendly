# Spendly

A simple personal expense tracker for everyday spending in rupees (₹). Sign up, log what you spend, and see where your money goes, by category and over any date range.

**Live demo:** https://spendly-production-7393a14d.up.railway.app

Sign in with the demo account:

```
Email:    demo@spendly.com
Password: demo123
```

The demo account is shared, so anyone can change its data. Register your own account to keep your expenses to yourself.

## Features

- **Accounts:** register, log in and log out. Passwords are hashed with Werkzeug and never stored in plain text.
- **Profile dashboard:** total spent, number of transactions, top category, your 10 most recent expenses, and a spending-by-category breakdown.
- **Date filter:** limit the dashboard to any date range, or use the presets: This month, Last 30 days, All time.
- **Add, edit and delete expenses:** each expense has an amount, category, date and optional note. The server checks every field, and deleting asks you to confirm first.
- **Private by design:** every query is scoped to the signed-in user. Opening another user's expense gives the same "not found" page as an expense that doesn't exist.

## Tech stack

- **Backend:** Python, Flask
- **Database:** SQLite, through the standard `sqlite3` module (no ORM)
- **Frontend:** Jinja templates, plain CSS with custom properties, and vanilla JavaScript
- **Tests:** pytest
- **Hosting:** Railway, served by gunicorn, with the SQLite file on a persistent volume

## Getting started

You need Python 3.10 or newer.

```bash
git clone https://github.com/AR78-code/spendly.git
cd spendly
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python app.py
```

Then open http://127.0.0.1:5001.

On first run the app creates `expense_tracker.db` in the project folder. It adds the demo account and some sample expenses.

To run with Flask's debugger and auto-reload:

```bash
FLASK_DEBUG=1 venv/bin/python app.py
```

## Configuration

All settings are optional when running locally.

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Signs the session cookie. **Set this to a long random value in production.** | A development-only placeholder |
| `DATABASE_PATH` | Where the SQLite database file is stored | `expense_tracker.db` in the project root |
| `FLASK_DEBUG` | Set to `1` to turn on debug mode (local only) | Off |
| `PORT` | Port gunicorn listens on in production | Set by the host |

Generate a secret key with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Running the tests

```bash
venv/bin/python -m pytest                                   # all tests
venv/bin/python -m pytest tests/test_09-delete-expense.py   # one file
```

The tests use a temporary database that is reset for every test, so they never touch your local `expense_tracker.db`.

## Deploying to Railway

The repo includes a `Procfile`, so Railway knows how to start the app:

```
web: gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4
```

It runs one worker because SQLite works best with a single writer process.

1. Install the [Railway CLI](https://docs.railway.com/guides/cli) and run `railway up` from the project folder.
2. Attach a volume to the service, mounted at `/data`. Without it, the database is wiped on every deploy.
3. Set these variables on the service:
   - `SECRET_KEY`: a long random value
   - `DATABASE_PATH`: `/data/expense_tracker.db`
4. Generate a public domain: `railway domain`.

Your local database is not uploaded. The deployed app starts with a fresh database containing only the demo account.

## Project structure

```
.
├── app.py                 # Flask app: routes, validation, template filters
├── database/
│   ├── db.py              # Connection, schema, seed data and write helpers
│   └── queries.py         # Read-only queries for the dashboard and forms
├── templates/             # Jinja templates (all extend base.html)
├── static/
│   ├── css/               # style.css (theme) plus per-page stylesheets
│   └── js/main.js
├── tests/                 # pytest suite and fixtures (conftest.py)
├── Procfile               # Production start command (gunicorn)
└── requirements.txt
```

## Roadmap

Spendly is built step by step. Coming next:

- CSRF tokens on all forms
- Spending analytics and charts
- A better layout for the transaction list on small phones

## Acknowledgements

Built as a step-by-step learning project, with help from [Claude Code](https://claude.com/claude-code).
