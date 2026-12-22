# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in rupees, ₹) built with Flask, Jinja templates and plain CSS/JS. It is a step-by-step student project: much of the backend is deliberately stubbed, with comments and placeholder strings naming the step that will implement each part. Don't fill in stubs for later steps unless asked.

## Commands

Dependencies live in `venv/` (not committed).

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt   # first-time setup
venv/bin/python app.py                                             # dev server, http://127.0.0.1:5001
FLASK_DEBUG=1 venv/bin/python app.py                               # same, with the debugger and auto-reload
venv/bin/python -m pytest                                          # all tests
venv/bin/python -m pytest path/to/test_file.py::test_name          # one test
```

Production runs on Railway with gunicorn, using the start command in `Procfile` (one worker, because SQLite and the `init_db()`/`seed_db()` calls at import shouldn't run in parallel processes). `DATABASE_PATH` overrides the database location; on Railway it points at a volume mounted at `/data`, and `SECRET_KEY` is set there. `railway up` deploys the current directory to the linked project. The local `expense_tracker.db` is never uploaded, so the live database is separate. `README.md` is the public description of the project; keep it in step with features and setup.

Tests live in `tests/`. `tests/conftest.py` points `database.db.DB_PATH` at a temporary file before importing `app`, and reseeds it for every test, so tests never touch `expense_tracker.db`. Fixtures: `client`, `logged_in_client` (demo user), `demo_user_id`, `empty_user_id`. No linter or build step is configured.

## Current state

- All routes are in `app.py`. The landing, terms and privacy pages render templates. No placeholder routes remain.
- `/profile` (Steps 4–5) redirects signed-out users to `/login`, clears the session and redirects if the session's user no longer exists, and renders `profile.html` with the signed-in user's real data from `database/queries.py`: `user` (name, email, `member_since` as "Month YYYY"), `stats` (all-time `total_spent`, `transaction_count`, `top_category` by amount, or "—"), `recent_expenses` (10 newest, each with its `id` and "Edit" and "Delete" links; an empty description shows the category) and `category_breakdown` (`name`, `amount`, `pct`, largest first, pcts summing to exactly 100). A `display_date` template filter formats `YYYY-MM-DD` as "21 Dec 2026". The navbar user name links to `/profile`.
- `/profile` takes an optional date range (Step 6) as `?start=YYYY-MM-DD&end=YYYY-MM-DD`, both inclusive and each optional. It limits the stats, recent expenses and category breakdown, but not the user header. `app.py` validates the dates (`_resolve_date_filter` / `_parse_date`, canonical `YYYY-MM-DD`, years 1900–9999); empty values mean no bound; an invalid value is ignored with "Invalid date ignored."; a start after the end drops the filter with an ordering message; the page always returns 200. The three expense helpers in `queries.py` take keyword-only `start_date` / `end_date` arguments (default `None` = all time). The filter bar (`pf-filter*` classes) has From/To inputs and presets (This month, Last 30 days, All time) built from `date.today()` by `_date_presets`.
- `/expenses/add` (Step 7) is signed-in only, with the same redirects as `/profile`. GET shows the add form with the date defaulting to today. POST validates in `app.py` (`_validate_expense` / `_parse_amount`, first error wins, returning the bad field so the template can mark it `aria-invalid`). Amount must be plain ASCII digits with an optional decimal part (no `1e3`, `1_000` or `+5`), more than 0, at most `MAX_AMOUNT` (10,000,000), at most 2 decimal places. `_render_expense_form` renders `expense_form.html` (shared by add and edit) and passes `MAX_AMOUNT` / `MAX_DESCRIPTION`, plus the title, subtitle, form action and button text, which depend on whether an `expense_id` is given. Category must be in `CATEGORIES`. Date goes through `_parse_date` and can't be in the future. Description is optional, trimmed, at most 200 characters, and stored as NULL when empty. An invalid POST re-renders with status 400 and keeps the input. A valid one calls `create_expense()`, flashes "Expense added." and redirects to `/profile`, which shows the flash, an "Add expense" button in the header, and an "Add your first expense" link in the unfiltered empty state.
- `/expenses/<id>/edit` (Step 8) has the same signed-in redirects. It loads the expense with `get_expense(id, session user)` and returns 404 if it is missing or belongs to someone else, before any validation, so the two cases look the same. GET pre-fills the form (amount with 2 decimals, a `NULL` description as empty). POST reuses `_validate_expense` (400 with the input kept on error), then calls `update_expense()`, flashes "Expense updated." and redirects to `/profile`. The edit form (not the add form) shows a "Delete this expense" link, passed by `_render_expense_form` as `delete_url`.
- `/expenses/<id>/delete` (Step 9) has the same signed-in redirects and the same 404 for a missing or foreign expense, checked with `get_expense()` before anything else. GET only renders the confirmation page `delete_expense.html` (description or category, amount, category, date) and changes nothing. POST calls `delete_expense()` (imported in `app.py` as `db_delete_expense`, so the view keeps the `delete_expense` endpoint name), returns 404 if no row was deleted (e.g. a resubmitted confirmation), else flashes "Expense deleted." and redirects to `/profile`. Deleting only on POST matters because `SameSite=Lax` still sends the cookie on cross-site GET navigations. Other methods get 405.
- Registration (Step 2), login and logout (Step 3) work. `/register` creates a user and redirects to `/login`. `/login` checks the password with `check_password_hash`, stores `user_id` and `user_name` in Flask's `session`, and redirects to `/profile`. `/logout` clears the session. Signed-in users visiting `/login` or `/register` are redirected to `/profile`. The navbar in `base.html` switches on `session.user_id`.
- Signed-in routes start with `_current_user()`, which returns the user or `None` (clearing a session whose user no longer exists); on `None` they redirect to `/login`.
- `app.secret_key` comes from the `SECRET_KEY` environment variable, with a development-only fallback. The session cookie is `SameSite=Lax`, a stopgap until the forms get CSRF tokens. `MAX_CONTENT_LENGTH` is 16 KB, so bigger requests get a 413. Debug mode is on only with `FLASK_DEBUG=1`.
- `database/db.py` implements `get_db()`, `init_db()`, `seed_db()` (demo user `demo@spendly.com` / `demo123` plus sample expenses, only on an empty database), `create_user()`, `create_expense()`, `update_expense()` and `delete_expense()` (both match on expense id and `user_id`, and return whether a row changed) and `get_user_by_email()`. `CATEGORIES` in `db.py` is the single list of categories. `database/queries.py` holds the read-only queries (`get_user_by_id()`, `get_expense()`, `get_recent_transactions()`, `get_summary_stats()`, `get_category_breakdown()`); it has no Flask imports, and every query filters by `user_id`. All SQL lives in these two files, never in `app.py`. The gitignored database file is `expense_tracker.db`.

## Frontend structure

- Every page extends `templates/base.html`, which holds the navbar and footer and provides the `title`, `head`, `content` and `scripts` blocks. Footer and nav links are edited there, not in `landing.html`.
- `static/css/style.css` loads on every page and defines the theme as CSS variables in `:root` (colors, fonts, radii). Page-specific CSS goes in its own file, loaded through the `head` block, as `landing.html` does with `landing.css`.
- The landing hero and video modal use `lp-*` classes in `landing.css`. The `.hero*` and `.mock-*` rules in `style.css` are left over from the old hero, except `.hero-badge`, which the terms and privacy pages use.
- The terms and privacy pages share the `legal-*` classes in `style.css`.
- The profile page uses `pf-*` classes in `static/css/profile.css`, including `pf-tx-actions`, `pf-tx-edit` and `pf-tx-delete` for each transaction's Edit and Delete links.
- The add and edit expense form (`expense_form.html`) uses the `form-page`, `form-container`, `form-header`, `form-title`, `form-subtitle`, `form-card` and `form-error` classes, which share their rules with the `auth-*` classes in `style.css`. It also uses the shared `form-group`, `form-input` and `btn-submit` classes. Its own extras are `ex-*` classes in `static/css/expense.css`. The delete confirmation page (`delete_expense.html`) uses the same layout classes plus `ex-summary*`, `ex-btn-danger` (on `btn-submit`) and `ex-cancel`; the edit form's delete link is `ex-delete` / `ex-delete-link`.
- JavaScript is vanilla only, with no frameworks or libraries. `static/js/main.js` loads on every page and is currently empty; page-specific scripts go in the `scripts` block.

## Placeholders to replace

- `templates/privacy.html`: the contact email, shown as "[contact email to be added]".
- `templates/landing.html`: `data-video-url` on the modal's `<dialog>`. It must be a YouTube `/embed/` URL.

The privacy policy names the third-party services the site loads, so update it when adding one. It does not yet mention the YouTube embed.
