# Spec: Add Expense

## Overview
Step 7 lets a signed-in user record a new expense. Until now the only expenses
in the database are the demo user's seeded rows, and `/expenses/add` returns a
placeholder string. This step replaces that placeholder with a real form:
amount, category, date and an optional description. Submitting it validates the
input, inserts one row into `expenses` for the signed-in user, and redirects to
`/profile`. There, the new expense shows up in the stats, recent transactions
and category breakdown, along with a short "Expense added." confirmation. An
"Add expense" button on the profile page is the entry point. Editing and
deleting expenses are Steps 8 and 9 and are out of scope.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES` list, `get_db()`)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 4: Profile page design (`profile.html`, `pf-*` classes)
- Step 5: Backend routes for profile page (profile reads expenses from the database)
- Step 6: Date filter for profile page (`_parse_date()` in `app.py`, reused here)

## Routes
The existing placeholder route `add_expense` changes to:
- `GET /expenses/add` — shows the empty form, with the date defaulting to
  today — logged-in
- `POST /expenses/add` — validates the form; on success inserts the expense
  and redirects (302) to `/profile`; on failure re-renders the form with an
  error message and the user's input kept, with status 400 — logged-in

Both methods:
- redirect signed-out users to `/login`
- clear the session and redirect to `/login` if the session's user no longer
  exists, the same way `/profile` does

Validation, in this order, stopping at the first error:
- **Amount** (`amount`): required; a number greater than 0 and at most
  10,000,000, with at most 2 decimal places. `nan`, `inf`, negative numbers,
  `0` and text are rejected. Error: "Enter an amount greater than 0, with at most 2 decimal places."
- **Category** (`category`): required; must be exactly one of
  `database.db.CATEGORIES`. Error: "Choose a category from the list."
- **Date** (`date`): required; a real date in `YYYY-MM-DD` form, validated
  with the existing `_parse_date()`; not later than today. Errors:
  "Enter a valid date." / "The date can't be in the future."
- **Description** (`description`): optional; surrounding whitespace is
  trimmed; at most 200 characters. An empty description is stored as
  `NULL`. Error: "Description must be 200 characters or fewer."

## Database changes
No database changes. The `expenses` table in `database/db.py` already has
`user_id`, `amount` (REAL), `category`, `date` (`YYYY-MM-DD` text),
`description` (nullable) and `created_at`.

A new write helper is added to `database/db.py`:
- `create_expense(user_id, amount, category, date, description)` inserts one
  row with a parameterised `INSERT` and returns the new id. Writes live in
  `db.py`, next to `create_user()`; `queries.py` stays read-only.

## Templates
- **Create:** `templates/add_expense.html` — extends `base.html`; a card with
  the title "Add expense", an error box when `error` is set, and a
  `<form method="post" action="{{ url_for('add_expense') }}">` with:
  - `amount`: `<input type="number" step="0.01" min="0.01" max="10000000">`
    with a visible "Amount (₹)" label
  - `category`: `<select>` built from the `categories` list passed by the
    route, with a disabled "Choose a category" placeholder option
  - `date`: `<input type="date" max="{{ today }}">`, pre-filled with today
  - `description`: `<input type="text" maxlength="200">`, marked optional
  - an "Add expense" submit button and a "Cancel" link back to `/profile`

  After a failed POST, every field keeps the submitted value.
- **Modify:** `templates/profile.html`
  - Add an "Add expense" link (`url_for('add_expense')`) in the header card
  - Show the flashed "Expense added." message above the stats
  - In the "No expenses yet" empty state (no filter active), add a link to
    add the first expense

## Files to change
- `app.py` — replace the `add_expense` placeholder with the GET/POST route
  above; add a small `_parse_amount(raw)` helper next to `_parse_date()`;
  import `flash`, `CATEGORIES` and `create_expense`; flash "Expense added."
  on success
- `database/db.py` — add `create_expense()`
- `templates/profile.html` — "Add expense" link, flash message, empty-state link
- `static/css/profile.css` — styles for the header link and the flash message
  (`pf-*` classes)
- `CLAUDE.md` — update "Current state": `/expenses/add` works, add
  `create_expense()` to the `db.py` list, and note the new template and CSS file

## Files to create
- `templates/add_expense.html` — the add-expense form
- `static/css/expense.css` — page styles under an `ex-*` prefix, loaded through
  the `head` block (Step 8's edit form can reuse them)
- `tests/test_07-add-expense.py` — tests for this step (see below)

## New dependencies
No new dependencies. Flask's built-in `flash()` is used for the confirmation.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` via `get_db()` only
- Parameterised queries only — every value is bound as `?`, never formatted
  into the SQL string
- Passwords hashed with werkzeug (unchanged by this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py` / `database/queries.py`; no SQL in `app.py`
- The expense's `user_id` always comes from `session["user_id"]`, never from
  the form
- Validate everything in `app.py` before calling `create_expense()`; the
  helper receives a float amount, a category from `CATEGORIES`, a valid
  `YYYY-MM-DD` date and a description string or `None`
- `CATEGORIES` in `database/db.py` is the single source of the category list;
  the template's `<select>` is built from it, not hardcoded
- Reuse `_parse_date()` for the date; don't write a second date parser
- Parse the amount with `decimal.Decimal` so "12.345", "1e3", "nan" and "inf"
  are judged exactly, then store it as a float rounded to 2 places
- HTML attributes (`required`, `min`, `max`, `maxlength`) are a convenience
  only; the server validates every field on its own
- Use the shared `form-group`, `form-input` and `btn-submit` classes from
  `style.css` for the form controls; page layout goes in `expense.css`
- No JavaScript is needed. Vanilla JS only if any is added.
- No inline styles
- Leave `/expenses/<id>/edit` and `/expenses/<id>/delete` as placeholders
  (Steps 8–9)
- Don't add the link to the navbar in `base.html` (the unmerged
  `feature/analytics-coming-soon` branch also edits the navbar)

## Tests to write
File: `tests/test_07-add-expense.py`, using the fixtures in `tests/conftest.py`.

### Unit tests (`create_expense`)
- Inserts one row with the given values and returns its id
- A `None` description is stored as `NULL`

### Route tests
- `GET /expenses/add` signed out → 302 to `/login`
- `POST /expenses/add` signed out → 302 to `/login`, and no row is inserted
- Signed in, `GET` → 200; the form has every category from `CATEGORIES` and
  today's date as the default
- Valid `POST` → 302 to `/profile`; the row exists for the demo user with the
  right values; the profile shows "Expense added." and a higher transaction count
- Description with surrounding spaces is stored trimmed; empty → `NULL`
- Each invalid input → 400, the matching error message, no row inserted, and
  the other fields keep their values:
  - amount missing, `0`, `-5`, `abc`, `nan`, `inf`, `12.345`, `10000000.01`
  - category missing or `Groceries` (not in the list)
  - date missing, `2026-02-30`, `abc`, tomorrow
  - description of 201 characters
- An expense added by one user never appears on another user's profile
- A `user_id` field in the form is ignored; the row belongs to the session user

## Definition of done
- [ ] Signed out, visiting `/expenses/add` redirects to `/login`
- [ ] Signed in as the demo user, the profile page shows an "Add expense"
      button that opens the form
- [ ] The form shows Amount, Category (all 7 categories), Date (today by
      default) and an optional Description, styled like the rest of Spendly
- [ ] Submitting ₹250.50 / Food / today / "Lunch" redirects to `/profile`,
      shows "Expense added.", and the expense appears at the top of recent
      transactions; the total, count and Food share update to match
- [ ] Submitting with no amount, a zero or negative amount, a future date, or a
      category edited to something not in the list shows an error, keeps the
      other values, and saves nothing
- [ ] An expense with an empty description saves and shows correctly on the
      profile page
- [ ] A new user with no expenses sees a link to add their first expense in
      the empty state
- [ ] The form looks right on desktop and mobile widths, with no hardcoded
      colours
- [ ] `/expenses/<id>/edit` and `/expenses/<id>/delete` still return their
      placeholder strings
- [ ] `venv/bin/python -m pytest` passes, including the Step 5 and Step 6 tests
