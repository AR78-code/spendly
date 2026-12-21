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

pytest and pytest-flask are in `requirements.txt`, but no tests exist yet. No linter or build step is configured.

## Current state

- All routes are in `app.py`. The landing, terms and privacy pages render templates. `/expenses/...` still return placeholder strings.
- `/profile` (Step 4) redirects signed-out users to `/login` and renders `profile.html` with hardcoded sample data (`user`, `stats`, `recent_expenses`, `category_breakdown`) built in the route, shaped like the future queries. A `display_date` template filter formats `YYYY-MM-DD` as "21 Dec 2026". The navbar user name links to `/profile`.
- Registration (Step 2), login and logout (Step 3) work. `/register` creates a user and redirects to `/login`. `/login` checks the password with `check_password_hash`, stores `user_id` and `user_name` in Flask's `session`, and redirects to `/profile`. `/logout` clears the session. Signed-in users visiting `/login` or `/register` are redirected to `/profile`. The navbar in `base.html` switches on `session.user_id`.
- `app.secret_key` comes from the `SECRET_KEY` environment variable, with a development-only fallback.
- `database/db.py` implements `get_db()`, `init_db()`, `seed_db()` (demo user `demo@spendly.com` / `demo123` plus sample expenses, only on an empty database), `create_user()` and `get_user_by_email()`. All SQL lives there. The gitignored database file is `expense_tracker.db`.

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
