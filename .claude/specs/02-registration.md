# Spec: Registration

## Overview
Make the existing registration form work. Today `register.html` POSTs to
`/register`, but the route accepts only GET, so submitting returns 405. This
step lets `/register` accept POST, validates the submitted name, email and
password, stores a new row in the `users` table with a werkzeug password hash,
and redirects to the login page on success. On failure it re-renders the form
with an error and the values the user already typed. This is the first feature
that writes user data, and Step 3 (login and logout) depends on it. Logging the
user in, sessions and `secret_key` are out of scope here and belong to Step 3.

## Depends on
- Step 1: Database setup. `get_db()`, `init_db()` and the `users` table
  (`name`, unique `email`, `password_hash`) in `database/db.py`.

## Routes
- `GET /register`: renders the empty registration form. Public. The route
  already exists and its behaviour does not change.
- `POST /register`: validates the form and creates the user. Public.
  - Read `name`, `email` and `password` from `request.form`. Strip whitespace
    from `name` and `email`, and lowercase `email`. Do not strip `password`.
  - Validation, checked in this order, with the first failure shown as `error`:
    1. Any field is empty: "All fields are required."
    2. `email` has no `@`, or nothing after it contains a `.`: "Please enter a valid email address."
    3. `password` is shorter than 8 characters: "Password must be at least 8 characters."
    4. The email already exists in `users`: "An account with that email already exists."
  - On a validation failure, re-render `register.html` with HTTP 400, `error`,
    and the submitted `name` and `email` (never the password).
  - On success, insert the user and `redirect(url_for("login"))` (302).

## Database changes
No database changes. The `users` table in `database/db.py` already has every
needed column, and `email` is already `UNIQUE NOT NULL`.

Add one helper to `database/db.py`:
- `create_user(name, email, password)`: hashes the password with
  `generate_password_hash`, inserts the row using a parameterised query,
  commits, closes the connection in a `finally`, and returns the new user's
  id. It lets `sqlite3.IntegrityError` propagate when the email is taken. The
  route catches that error and shows message 4. The UNIQUE constraint is the
  source of truth, not a separate SELECT before the insert.

## Templates
- **Create:** none.
- **Modify:** `templates/register.html`: add `value="{{ name or '' }}"` to the
  name input and `value="{{ email or '' }}"` to the email input, so that values
  survive a failed submit. The password input keeps no value. The existing
  `{% if error %}` block stays as it is.

## Files to change
- `app.py`: import `request`, `redirect` and `url_for` from flask, import
  `sqlite3`, import `create_user` from `database.db`, and change the
  `register` route to `methods=["GET", "POST"]` with the logic above.
- `database/db.py`: add `create_user()`.
- `templates/register.html`: keep the submitted values, as described above.

## Files to create
- `.claude/specs/02-registration.md` (this file).

## New dependencies
No new dependencies. Flask, werkzeug and `sqlite3` are already available.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only, never f-strings or `%` formatting in SQL
- Passwords hashed with werkzeug (`generate_password_hash`), never stored or logged in plain text
- Use CSS variables, never hardcoded hex values (no CSS changes are expected; reuse the existing `.auth-error` style)
- All templates extend `base.html`
- Keep SQL in `database/db.py`, not in `app.py`
- Do not implement login, sessions, `secret_key`, `/logout` or `/profile`. Those belong to Steps 3 and 4.
- Do not change the other placeholder routes

## Definition of done
- [ ] `venv/bin/python app.py` starts without errors
- [ ] `GET /register` shows the empty form
- [ ] Submitting valid details (e.g. `Test User`, `test@example.com`, `password123`) redirects to `/login` instead of returning 405
- [ ] The new user exists in `expense_tracker.db` with the email stored in lowercase and a `password_hash` that is not the plain password (`sqlite3 expense_tracker.db "SELECT name, email, password_hash FROM users"`)
- [ ] Registering `TEST@example.com` again shows "An account with that email already exists." with no 500 error, and no second row is created
- [ ] Registering with the existing `demo@spendly.com` shows the same duplicate error
- [ ] A password of 7 characters shows "Password must be at least 8 characters."
- [ ] An invalid email such as `abc@xyz`, sent past browser validation (e.g. with curl), shows "Please enter a valid email address."
- [ ] Whitespace-only name, sent with curl, shows "All fields are required."
- [ ] After any validation error, the name and email fields are refilled and the password field is empty
- [ ] Error responses return HTTP 400 (`curl -i -X POST -d ... http://127.0.0.1:5001/register`)
- [ ] All other pages (`/`, `/login`, `/terms`, `/privacy`) still load
