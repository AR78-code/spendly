# Spec: Login and Logout

## Overview
Make the existing sign-in form work and give users a way to sign out. Today
`login.html` POSTs to `/login`, but the route accepts only GET, so submitting
returns 405, and `/logout` returns a placeholder string. This step sets a
`secret_key` on the app, lets `/login` accept POST, checks the submitted email
and password against the `users` table with werkzeug's
`check_password_hash`, and on success stores the user's id and name in
Flask's signed-cookie `session`. `/logout` clears the session. The navbar in
`base.html` changes to show the signed-in user's name and a "Sign out" link
instead of "Sign in" and "Get started". Registration (Step 2) can now be
followed by a real sign-in, and Step 4 (profile) and every expense step
depend on knowing who is signed in. Building the profile page and protecting
routes with a login-required check are out of scope and belong to Step 4 and
later.

## Depends on
- Step 1: Database setup. `get_db()` and the `users` table (`id`, `name`,
  unique `email`, `password_hash`) in `database/db.py`.
- Step 2: Registration. `create_user()` stores lowercased emails and werkzeug
  password hashes, and a successful registration redirects to `/login`.

## Routes
- `GET /login`: renders the empty sign-in form. Public. If the user is
  already signed in (`"user_id" in session`), redirect to `url_for("profile")`
  instead.
- `POST /login`: authenticates the user. Public.
  - Read `email` and `password` from `request.form`. Strip whitespace from
    `email` and lowercase it, to match how Step 2 stores emails. Do not strip
    `password`.
  - Validation, checked in this order, with the first failure shown as `error`:
    1. Either field is empty: "Email and password are required."
    2. No user has that email, or `check_password_hash` fails: "Invalid email
       or password." The same message is used for both cases, so the form
       does not reveal which emails are registered.
  - On failure, re-render `login.html` with HTTP 401, `error`, and the
    submitted `email` (never the password).
  - On success, call `session.clear()`, then set `session["user_id"]` and
    `session["user_name"]`, and `redirect(url_for("profile"))` (302). The
    profile route still returns its Step 4 placeholder string, which is
    expected.
- `GET /logout`: replaces the placeholder. Calls `session.clear()` and
  `redirect(url_for("landing"))`. Works whether or not anyone is signed in.
  It stays GET so the navbar can use a plain link, matching the existing
  placeholder route.
- `GET /register`: if the user is already signed in, redirect to
  `url_for("profile")`. `POST /register` behaviour does not change.

## Database changes
No database changes. The `users` table already has every needed column.

Add one helper to `database/db.py`:
- `get_user_by_email(email)`: runs
  `SELECT id, name, email, password_hash FROM users WHERE email = ?` with a
  parameterised query, closes the connection in a `finally`, and returns the
  `sqlite3.Row` or `None`.

## Templates
- **Create:** none.
- **Modify:**
  - `templates/login.html`: add `value="{{ email or '' }}"` to the email
    input so it survives a failed submit. The password input keeps no value.
    Change the form's `action="/login"` to `action="{{ url_for('login') }}"`.
    The existing `{% if error %}` block stays as it is.
  - `templates/base.html`: in `.nav-links`, when `session.user_id` is set
    show the user's name (`session.user_name`, auto-escaped) and a
    "Sign out" link to `url_for('logout')`; otherwise keep the current
    "Sign in" and "Get started" links.

## Files to change
- `app.py`: import `os` and `session`; set
  `app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")`
  before any route; import `get_user_by_email` from `database.db` and
  `check_password_hash` from `werkzeug.security`; implement `/login` with
  `methods=["GET", "POST"]`, `/logout`, and the signed-in redirect on
  `GET /register`, as described above.
- `database/db.py`: add `get_user_by_email()`.
- `templates/login.html`: keep the submitted email and use `url_for`.
- `templates/base.html`: signed-in navbar.
- `static/css/style.css`: only if the navbar user name needs a style (e.g. a
  `.nav-user` class), using existing CSS variables.
- `CLAUDE.md`: update "Current state" — `/login`, `/register` and `/logout`
  now work, `database/db.py` is implemented, and the app uses a session with
  a `SECRET_KEY` environment variable and a development fallback.

## Files to create
- `.claude/specs/03-login-logout.md` (this file).

## New dependencies
No new dependencies. Flask sessions and `werkzeug.security` are already
available.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only, never f-strings or `%` formatting in SQL
- Passwords hashed with werkzeug: verify with `check_password_hash`, never compare or log plain-text passwords, and never put the password or its hash in the session
- Use CSS variables, never hardcoded hex values
- All templates extend `base.html`
- Keep SQL in `database/db.py`, not in `app.py`
- Use Flask's built-in `session`; no Flask-Login or other auth packages
- Store only `user_id` and `user_name` in the session
- Use one generic error for an unknown email and a wrong password
- Do not implement the profile page, a login-required decorator, or "remember me"; do not change the expense placeholder routes

## Definition of done
- [ ] `venv/bin/python app.py` starts without errors
- [ ] `GET /login` shows the empty form, and the navbar shows "Sign in" and "Get started"
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/profile` (placeholder text) instead of returning 405
- [ ] After signing in, every page's navbar shows "Demo User" and a "Sign out" link, and no "Sign in" / "Get started" links
- [ ] Signing in with `DEMO@Spendly.com ` (uppercase, trailing space) also works
- [ ] A wrong password shows "Invalid email or password.", keeps the email filled in, and leaves the password empty
- [ ] An unregistered email shows the same "Invalid email or password." message
- [ ] Empty fields sent with curl (`curl -i -X POST -d "email=&password=" http://127.0.0.1:5001/login`) show "Email and password are required." with HTTP 401
- [ ] Failed sign-ins return HTTP 401 and never a 500
- [ ] While signed in, visiting `/login` or `/register` redirects to `/profile`
- [ ] Clicking "Sign out" redirects to `/` and the navbar shows "Sign in" and "Get started" again
- [ ] Visiting `/logout` while signed out redirects to `/` without an error
- [ ] Registering a new user and then signing in with those details works end to end
- [ ] All other pages (`/`, `/register`, `/terms`, `/privacy`) still load
