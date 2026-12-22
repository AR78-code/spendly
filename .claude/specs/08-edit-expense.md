# Spec: Edit Expense

## Overview
Step 8 lets a signed-in user correct an expense they already recorded. Step 7
added expenses, but a typo in the amount, a wrong category or a wrong date can
only be fixed today by editing the database by hand, and `/expenses/<id>/edit`
still returns a placeholder string. This step replaces that placeholder with a
real edit form: the same four fields as the add form (amount, category, date,
description), pre-filled with the expense's current values. Submitting it runs
the same validation as Step 7, updates the row, and redirects to `/profile`
with an "Expense updated." confirmation. Each row in the profile page's recent
transactions gets an "Edit" link as the entry point. A user can only ever see
or change their own expenses. Deleting expenses is Step 9 and is out of scope.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES`, `get_db()`)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 5: Backend routes for profile page (`database/queries.py`,
  `get_recent_transactions()`)
- Step 6: Date filter for profile page (`_parse_date()`)
- Step 7: Add expense (`_validate_expense()`, `_parse_amount()`,
  `_render_expense_form()`, `add_expense.html`, `expense.css`, flash message
  on the profile page)

## Routes
The existing placeholder route `edit_expense` changes to:
- `GET /expenses/<int:id>/edit` — shows the form pre-filled with the
  expense's current values — logged-in
- `POST /expenses/<int:id>/edit` — validates the form; on success updates the
  expense and redirects (302) to `/profile`; on failure re-renders the form
  with an error message and the submitted input kept, with status 400 —
  logged-in

Both methods:
- redirect signed-out users to `/login`
- clear the session and redirect to `/login` if the session's user no longer
  exists (via `_current_user()`, like `/profile` and `/expenses/add`)
- return **404** if the expense doesn't exist **or belongs to another user**.
  The two cases look identical, so the route never reveals whether another
  user's expense id exists. The ownership check happens before validation, so
  an invalid POST to someone else's expense is also a 404, never a 400.

Validation is exactly Step 7's `_validate_expense()`: same fields, same order,
same messages, first error wins, future dates rejected. No second validator.

Pre-filling on GET:
- `amount` is shown with exactly 2 decimals (`250.5` → `"250.50"`), so the
  value passes the form's `step="0.01"` and re-validates unchanged
- `description` stored as `NULL` is shown as an empty field
- `category` and `date` are shown as stored

Saving with no changes is allowed and still flashes "Expense updated."

## Database changes
No database changes. The `expenses` table already has every column needed.

New helpers:
- `database/queries.py`: `get_expense(expense_id, user_id)` returns a dict
  (`id`, `amount`, `category`, `date`, `description`) for that expense **only
  if it belongs to `user_id`** (`WHERE id = ? AND user_id = ?`), else `None`.
- `database/db.py`: `update_expense(expense_id, user_id, amount, category,
  date, description)` runs a parameterised
  `UPDATE expenses SET ... WHERE id = ? AND user_id = ?` and returns `True` if
  a row was updated, `False` otherwise. Writes stay in `db.py`, next to
  `create_expense()`; `queries.py` stays read-only.
- `database/queries.py`: `get_recent_transactions()` also returns each
  expense's `id`, so the profile page can link to its edit form.

## Templates
- **Rename:** `templates/add_expense.html` → `templates/expense_form.html`
  (with `git mv`), and make it serve both forms. `_render_expense_form()`
  passes the parts that differ:
  - `form_title` — "Add expense" / "Edit expense" (also used in `<title>`)
  - `form_subtitle` — "Record what you spent, and where it went." /
    "Fix the amount, category, date or note."
  - `form_action` — `url_for('add_expense')` /
    `url_for('edit_expense', id=...)`
  - `submit_label` — "Add expense" / "Save changes"

  Everything else (fields, `aria-invalid` marking, error box, Cancel link back
  to `/profile`) is unchanged and shared.
- **Modify:** `templates/profile.html` — each row in the recent transactions
  list gets an "Edit" link (`url_for('edit_expense', id=expense.id)`) with an
  accessible label naming the expense (e.g. `aria-label="Edit Groceries for
  the week"`, falling back to the category when the description is empty).

## Files to change
- `app.py` — replace the `edit_expense` placeholder with the GET/POST route;
  extend `_render_expense_form()` with the per-form text and action; import
  `get_expense` and `update_expense`; flash "Expense updated." on success;
  `abort(404)` for missing or foreign expenses
- `database/db.py` — add `update_expense()`
- `database/queries.py` — add `get_expense()`; add `id` to
  `get_recent_transactions()`
- `templates/add_expense.html` → `templates/expense_form.html` — rename and
  parameterise as above
- `templates/profile.html` — "Edit" link on each transaction
- `static/css/profile.css` — style for the edit link (`pf-tx-edit`)
- `CLAUDE.md` — update "Current state": `/expenses/<id>/edit` works, the
  shared `expense_form.html`, the new helpers, and that only
  `/expenses/<id>/delete` is still a placeholder

## Files to create
- `tests/test_08-edit-expense.py` — tests for this step (see below)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` via `get_db()` only
- Parameterised queries only — every value is bound as `?`, never formatted
  into the SQL string
- Passwords hashed with werkzeug (unchanged by this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/db.py` / `database/queries.py`; no SQL in `app.py`
- Every query and update on an expense filters by **both** `id` and
  `user_id`; `user_id` always comes from `session["user_id"]`, never from the
  form or URL
- A `user_id` or `id` field in the POST body is ignored
- Reuse `_validate_expense()`, `_parse_amount()` and `_parse_date()`; don't
  duplicate validation
- One shared form template for add and edit; don't copy the markup into a
  second template
- `CATEGORIES` stays the single source of the category list
- HTML attributes are a convenience only; the server validates every field
- No JavaScript is needed. Vanilla JS only if any is added.
- No inline styles
- Leave `/expenses/<id>/delete` as a placeholder (Step 9)
- Don't edit the navbar in `base.html` (the unmerged
  `feature/analytics-coming-soon` branch also edits it)

## Tests to write
File: `tests/test_08-edit-expense.py`, using the fixtures in
`tests/conftest.py`.

### Unit tests
- `get_expense()` returns the expense for its owner, `None` for another user,
  `None` for a missing id
- `update_expense()` changes the row and returns `True`; for another user's
  expense it returns `False` and leaves the row unchanged
- `update_expense()` with a `None` description stores `NULL`
- `get_recent_transactions()` includes each expense's `id`

### Route tests
- `GET` and `POST /expenses/<id>/edit` signed out → 302 to `/login`; the row
  is unchanged
- Signed in, `GET` own expense → 200; the form shows the current amount with
  2 decimals, category selected, date and description; title "Edit expense",
  button "Save changes", form posts to the same URL
- `GET` an expense with a `NULL` description → empty description field
- `GET`/`POST` a non-existent id → 404
- `GET`/`POST` another user's expense → 404, and the row is unchanged (also
  for an invalid POST body)
- Valid `POST` → 302 to `/profile`; the row has the new values; the profile
  shows "Expense updated." and the new values; total and count are correct
  (count unchanged)
- Description trimmed; empty description → `NULL`
- Each invalid input (a sample from Step 7's list: amount `0`, `abc`,
  `12.345`; category `Groceries`; date tomorrow and `2026-02-30`; 201-char
  description) → 400, the matching error, the row unchanged, the submitted
  values kept, and the form still posts to the edit URL
- A `user_id` field in the POST body is ignored
- The profile page shows an edit link for each recent transaction
- `/expenses/add` still works and still shows "Add expense" (regression for
  the template rename)
- `/expenses/<id>/delete` still returns its placeholder string

## Definition of done
- [ ] Signed out, visiting `/expenses/1/edit` redirects to `/login`
- [ ] Signed in as the demo user, every row in recent transactions has an
      "Edit" link that opens a pre-filled form for that expense
- [ ] The form shows the current amount (2 decimals), category, date and
      description, under the title "Edit expense" with a "Save changes" button
- [ ] Changing an expense's amount and category, then saving, redirects to
      `/profile`, shows "Expense updated.", and the stats, recent transactions
      and category breakdown reflect the change; the transaction count is
      unchanged
- [ ] Clearing the description saves it as empty and shows correctly on the
      profile page
- [ ] Submitting an invalid amount, a future date or an edited-out category
      shows the error, keeps the input, and leaves the expense unchanged
- [ ] Signed in as another user, opening the demo user's `/expenses/<id>/edit`
      URL gives a 404, and POSTing to it changes nothing
- [ ] A non-existent id gives a 404
- [ ] `/expenses/add` still works exactly as in Step 7
- [ ] The edit form and edit links look right on desktop and mobile widths,
      with no hardcoded colours
- [ ] `/expenses/<id>/delete` still returns its placeholder string
- [ ] `venv/bin/python -m pytest` passes, including the Step 5–7 tests
