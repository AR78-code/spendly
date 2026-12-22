# Spec: Delete Expense

## Overview
Step 9 lets a signed-in user remove an expense they recorded by mistake.
Steps 7 and 8 added and edited expenses, but a duplicate or a mistaken entry
can still be removed only by hand in the database, and
`/expenses/<id>/delete` still returns a placeholder string. This step replaces
that placeholder with a two-step delete. `GET` shows a confirmation page that
names the expense (description or category, amount, category, date). A
`POST` from that page deletes the row and redirects to `/profile` with an
"Expense deleted." message. Each row in the profile page's recent
transactions gets a "Delete" link next to "Edit", and the edit form gets a
"Delete this expense" link, as entry points. A user can only ever see or
delete their own expenses. Deletion happens only on `POST`. Because the
session cookie is `SameSite=Lax`, browsers still send it on cross-site
top-level `GET` navigations, so a deleting `GET` would let any link or
redirect delete expenses.

## Depends on
- Step 1: Database setup (`expenses` table, `get_db()`)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 5: Backend routes for profile page (`get_recent_transactions()` with
  each expense's `id`, `display_date` filter)
- Step 7: Add expense (flash message on the profile page, `expense.css`,
  the shared `form-*` classes)
- Step 8: Edit expense (`get_expense(id, user_id)`, the `pf-tx-edit` link,
  `expense_form.html`, the 404-for-missing-or-foreign pattern)

## Routes
The existing placeholder route `delete_expense` changes to accept both
methods:
- `GET /expenses/<int:id>/delete`: shows a confirmation page for the
  expense. Changes nothing. Logged-in.
- `POST /expenses/<int:id>/delete`: deletes the expense and redirects
  (302) to `/profile`, flashing "Expense deleted.". Logged-in.

Both methods:
- redirect signed-out users to `/login`
- clear the session and redirect to `/login` if the session's user no longer
  exists (via `_current_user()`, like the other signed-in routes)
- return **404** if the expense doesn't exist **or belongs to another user**,
  checked with `get_expense(id, session user)`. The two cases look identical,
  so the route never reveals whether another user's expense id exists
- `POST` also returns 404 when `delete_expense()` reports no row deleted. This
  happens when the expense was deleted after the check, for example in
  another tab. The route must not flash a delete that didn't happen

The `POST` needs no form fields. Any body fields (such as `user_id` or `id`)
are ignored.

Other methods (e.g. `PUT`, `DELETE`) are not added and get Flask's 405.

The Python view function can't keep the name `delete_expense` if the new
database helper uses that name too. Rename the helper's import instead
(e.g. `from database.db import delete_expense as db_delete_expense`), or name
the helper `remove_expense()`. Either way, keep the endpoint name
`delete_expense` so that `url_for("delete_expense", id=...)` keeps working
(the Step 7 and 8 tests use it).

## Database changes
No database changes. No schema change, no cascade, and no soft delete: the
row is removed.

New helper:
- `database/db.py`: `delete_expense(expense_id, user_id)` runs a parameterised
  `DELETE FROM expenses WHERE id = ? AND user_id = ?` and returns `True` if a
  row was deleted, `False` otherwise. It sits next to `create_expense()` and
  `update_expense()`, because writes stay in `db.py` and `queries.py` stays
  read-only.

The confirmation page reuses `get_expense()` from `database/queries.py`.

## Templates
- **Create:** `templates/delete_expense.html` extends `base.html` and loads
  `expense.css`. It uses the shared `form-page` / `form-container` /
  `form-header` / `form-title` / `form-subtitle` / `form-card` layout:
  - title "Delete expense" (also in `<title>`), subtitle "This can't be
    undone."
  - a summary of the expense: description (or the category when the
    description is empty), amount as `₹1,234.50`, category, and date through
    the `display_date` filter
  - a `<form method="post" action="{{ url_for('delete_expense', id=...) }}">`
    with a single "Delete expense" submit button styled as destructive
  - a "Cancel" link back to `/profile` (same `ex-cancel` style as the
    expense form)
- **Modify:** `templates/profile.html`: each recent transaction gets a
  "Delete" link (`url_for('delete_expense', id=expense.id)`) next to "Edit",
  with an accessible label naming the expense (`aria-label="Delete Groceries
  for the week"`, falling back to the category). It is a plain link to the
  confirmation page, not a form.
- **Modify:** `templates/expense_form.html`: on the edit form only (when an
  `expense_id` is given), add a "Delete this expense" link to the
  confirmation page below the actions. The add form doesn't show it.
  `_render_expense_form()` passes what the template needs (e.g. a
  `delete_url`, `None` on the add form).

## Files to change
- `app.py`: replace the `delete_expense` placeholder with the GET/POST
  route; import the new helper; pass the delete link to the edit form; remove
  the "Placeholder routes" section header now that it is empty; update the
  "once Step 9 lands" comment in `edit_expense`
- `database/db.py`: add `delete_expense()`
- `templates/profile.html`: "Delete" link on each transaction
- `templates/expense_form.html`: "Delete this expense" link in edit mode
- `static/css/profile.css`: style for the delete link (e.g. `pf-tx-delete`,
  muted like `pf-tx-edit`, turning `var(--danger)` on hover and focus). The
  two links must sit side by side without breaking the row on mobile widths
- `static/css/expense.css`: `ex-*` styles for the confirmation summary, the
  destructive button (e.g. `ex-btn-danger`, built on `btn-submit` with
  `var(--danger)`), and the edit form's delete link. Update the file's header
  comment
- `tests/test_07-add-expense.py` and `tests/test_08-edit-expense.py`: replace
  `test_delete_route_still_placeholder` (it asserts "Step 9" in the response,
  which will no longer be true). Remove it, or change it to check that the
  route now shows the confirmation page
- `CLAUDE.md`: update "Current state": `/expenses/<id>/delete` works (GET
  confirms, POST deletes), the new `delete_expense()` helper, the new
  template and links, and that no placeholder routes remain

## Files to create
- `templates/delete_expense.html`: the confirmation page
- `tests/test_09-delete-expense.py`: tests for this step (see below)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs: raw `sqlite3` via `get_db()` only
- Parameterised queries only: every value is bound as `?`, never formatted
  into the SQL string
- Passwords hashed with werkzeug (unchanged by this step)
- Use CSS variables and never hardcode hex values. Use `var(--danger)` (and `--danger-light` / `--danger-border`) for the
  destructive colour
- All templates extend `base.html`
- All SQL stays in `database/db.py` / `database/queries.py`, with no SQL in
  `app.py`
- **Deletion only on `POST`**: `GET` never changes data
- Every query and delete on an expense filters by **both** `id` and
  `user_id`. `user_id` always comes from `session["user_id"]`, never from the
  form or URL
- The ownership check (`get_expense`) runs before anything else, for both
  methods
- Keep the endpoint name `delete_expense`
- No JavaScript `confirm()` dialog: confirmation is the server-rendered page,
  so it works without JS
- No inline styles
- Don't edit the navbar in `base.html` (the unmerged
  `feature/analytics-coming-soon` branch also edits it)
- No CSRF tokens in this step: `SameSite=Lax` plus POST-only deletion is the
  same stopgap the other forms use

## Tests to write
File: `tests/test_09-delete-expense.py`, using the fixtures in
`tests/conftest.py`.

### Unit tests
- `delete_expense()` removes the owner's row and returns `True`
- For another user's expense it returns `False` and the row still exists
- For a missing id it returns `False`
- Deleting one expense leaves the user's other expenses untouched

### Route tests
- `GET` and `POST /expenses/<id>/delete` signed out → 302 to `/login`, row
  still exists
- Session for a deleted user → session cleared, redirected to `/login`
- Signed in, `GET` own expense → 200; the page shows "Delete expense", the
  description, `₹` amount, category and display date; it has a form posting to
  the same URL and a Cancel link to `/profile`; the row still exists
- `GET` an expense with a `NULL` description shows the category instead
- `POST` own expense → 302 to `/profile`; the row is gone; the profile shows
  "Expense deleted."; the transaction count drops by one and the total by the
  amount
- `POST` the same id again → 404, and no "Expense deleted." flash
- `GET`/`POST` a non-existent id → 404
- `GET`/`POST` another user's expense → 404, and the row still exists
- A `user_id` field in the POST body is ignored: posting to your own expense
  with another user's id still deletes only your expense, and the other
  user's rows are untouched
- Deleting the user's last expense → the profile shows the empty state
- `PUT` / `DELETE` methods → 405
- The profile page shows a delete link for each recent transaction, with an
  `aria-label` naming it
- The edit form shows a "Delete this expense" link to the right URL; the add
  form doesn't
- Regression: `/expenses/add` and `/expenses/<id>/edit` still work

## Definition of done
- [ ] Signed out, visiting `/expenses/1/delete` redirects to `/login`
- [ ] Signed in as the demo user, every row in recent transactions has a
      "Delete" link next to "Edit"
- [ ] Clicking "Delete" opens a confirmation page naming the expense, with
      its amount, category and date; nothing is deleted yet
- [ ] Clicking "Cancel" returns to `/profile` with the expense still there
- [ ] Confirming deletes the expense, redirects to `/profile`, and shows
      "Expense deleted."; stats, recent transactions and category breakdown
      all reflect the removal
- [ ] The edit form has a "Delete this expense" link; the add form doesn't
- [ ] Deleting every expense shows the profile's "Add your first expense"
      empty state
- [ ] Signed in as another user, opening the demo user's
      `/expenses/<id>/delete` gives a 404, and POSTing to it deletes nothing
- [ ] A non-existent id gives a 404
- [ ] Pressing Back to a confirmation page for an already-deleted expense
      and submitting it again gives a 404, not a false "Expense deleted."
- [ ] The confirmation page and the links look right on desktop and mobile
      widths, with no hardcoded colours
- [ ] `venv/bin/python -m pytest` passes, including the updated Step 7 and
      Step 8 tests
