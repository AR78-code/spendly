# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in rupees, ₹) built with Flask, Jinja templates and plain CSS/JS. It is a step-by-step student project: much of the backend is deliberately stubbed, with comments and placeholder strings naming the step that will implement each part. Don't fill in stubs for later steps unless asked.

## Commands

Dependencies live in `venv/` (not committed).

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt   # first-time setup
venv/bin/python app.py                                             # dev server, http://127.0.0.1:5001
venv/bin/python -m pytest                                          # all tests
venv/bin/python -m pytest path/to/test_file.py::test_name          # one test
```

Tests live in `tests/`. `tests/conftest.py` points `database.db.DB_PATH` at a temporary file before importing `app`, and reseeds it for every test, so tests never touch `expense_tracker.db`. Fixtures: `client`, `logged_in_client` (demo user), `demo_user_id`, `empty_user_id`. No linter or build step is configured.

## Current state

- All routes are in `app.py`. The landing, terms and privacy pages render templates. `/expenses/...` still return placeholder strings.
- `/profile` (Steps 4–5) redirects signed-out users to `/login`, clears the session and redirects if the session's user no longer exists, and renders `profile.html` with the signed-in user's real data from `database/queries.py`: `user` (name, email, `member_since` as "Month YYYY"), `stats` (all-time `total_spent`, `transaction_count`, `top_category` by amount, or "—"), `recent_expenses` (10 newest) and `category_breakdown` (`name`, `amount`, `pct`, largest first, pcts summing to exactly 100). A `display_date` template filter formats `YYYY-MM-DD` as "21 Dec 2026". The navbar user name links to `/profile`.
- `/profile` takes an optional date range (Step 6) as `?start=YYYY-MM-DD&end=YYYY-MM-DD`, both inclusive and each optional. It limits the stats, recent expenses and category breakdown, but not the user header. `app.py` validates the dates (`_resolve_date_filter` / `_parse_date`, canonical `YYYY-MM-DD`, years 1900–9999); empty values mean no bound; an invalid value is ignored with "Invalid date ignored."; a start after the end drops the filter with an ordering message; the page always returns 200. The three expense helpers in `queries.py` take keyword-only `start_date` / `end_date` arguments (default `None` = all time). The filter bar (`pf-filter*` classes) has From/To inputs and presets (This month, Last 30 days, All time) built from `date.today()` by `_date_presets`.
- Registration (Step 2), login and logout (Step 3) work. `/register` creates a user and redirects to `/login`. `/login` checks the password with `check_password_hash`, stores `user_id` and `user_name` in Flask's `session`, and redirects to `/profile`. `/logout` clears the session. Signed-in users visiting `/login` or `/register` are redirected to `/profile`. The navbar in `base.html` switches on `session.user_id`.
- `app.secret_key` comes from the `SECRET_KEY` environment variable, with a development-only fallback.
- `database/db.py` implements `get_db()`, `init_db()`, `seed_db()` (demo user `demo@spendly.com` / `demo123` plus sample expenses, only on an empty database), `create_user()` and `get_user_by_email()`. `database/queries.py` holds the read-only profile queries (`get_user_by_id()`, `get_recent_transactions()`, `get_summary_stats()`, `get_category_breakdown()`); it has no Flask imports, and every query filters by `user_id`. All SQL lives in these two files, never in `app.py`. The gitignored database file is `expense_tracker.db`.

## Frontend structure

- Every page extends `templates/base.html`, which holds the navbar and footer and provides the `title`, `head`, `content` and `scripts` blocks. Footer and nav links are edited there, not in `landing.html`.
- `static/css/style.css` loads on every page and defines the theme as CSS variables in `:root` (colors, fonts, radii). Page-specific CSS goes in its own file, loaded through the `head` block, as `landing.html` does with `landing.css`.
- The landing hero and video modal use `lp-*` classes in `landing.css`. The `.hero*` and `.mock-*` rules in `style.css` are left over from the old hero, except `.hero-badge`, which the terms and privacy pages use.
- The terms and privacy pages share the `legal-*` classes in `style.css`.
- The profile page uses `pf-*` classes in `static/css/profile.css`.
- JavaScript is vanilla only, with no frameworks or libraries. `static/js/main.js` loads on every page and is currently empty; page-specific scripts go in the `scripts` block.

## Placeholders to replace

- `templates/privacy.html`: the contact email, shown as "[contact email to be added]".
- `templates/landing.html`: `data-video-url` on the modal's `<dialog>`. It must be a YouTube `/embed/` URL.

The privacy policy names the third-party services the site loads, so update it when adding one. It does not yet mention the YouTube embed.
