# Spec: Date Filter for Profile Page

## Overview
Step 6 lets a signed-in user narrow the profile page to a date range. Right now
the summary stats, recent transactions and category breakdown on `/profile`
always cover every expense the user has ever recorded. This step adds a small
filter bar above the stats, with "From" and "To" date inputs, an Apply button
and quick presets (This month, Last 30 days, All time). The range travels as
query-string parameters on the existing `GET /profile` route, so a filtered view
can be bookmarked or reloaded. The three expense queries in
`database/queries.py` gain optional date bounds; the user card (name, email,
member since) is not affected by the filter.

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 4: Profile page design (`profile.html`, `pf-*` classes)
- Step 5: Backend routes for profile page (`database/queries.py` helpers)

## Routes
No new routes. The existing route changes:
- `GET /profile?start=YYYY-MM-DD&end=YYYY-MM-DD` — renders the profile with
  stats, recent transactions and category breakdown limited to expenses whose
  `date` falls between `start` and `end`, both inclusive — logged-in
  - Both parameters are optional. Only `start` means "from that date onward";
    only `end` means "up to and including that date"; neither means all time
    (the current behaviour).
  - An empty value (`?start=&end=`, which the form submits when an input is
    left blank) is treated the same as a missing one.
  - A value that is not a real calendar date in `YYYY-MM-DD` form (e.g.
    `2026-02-30`, `abc`) is ignored, and the page shows an inline message:
    "Invalid date ignored."
  - If both dates are valid but `start` is after `end`, the filter is not
    applied (all time is shown) and the page shows: "Start date must be on or
    before end date."
  - Errors never produce a 4xx/5xx; the page still renders with status 200.

## Database changes
No database changes. `expenses.date` is already `TEXT NOT NULL` in
`YYYY-MM-DD` form, so ISO strings compare correctly with `>=` / `<=`.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter bar between the header card and the stats row: a
    `<form method="get" action="{{ url_for('profile') }}">` with two
    `<input type="date">` fields named `start` and `end` (with visible
    `<label>`s), pre-filled with the active valid values, and an Apply button.
  - Add preset links next to the form: "This month", "Last 30 days" and
    "All time". Each is a plain link to `/profile` with the right query string;
    the preset matching the active range gets an active style and
    `aria-current="true"`.
  - Show a short line describing the active range, e.g.
    "Showing 1 Dec 2026 – 21 Dec 2026" (using the `display_date` filter),
    "Showing from 1 Dec 2026", "Showing up to 21 Dec 2026", or "Showing all time".
  - Show the validation message (if any) near the filter bar.
  - When a filter is active and matches no expenses, the empty states say so:
    "No expenses in this period" instead of "No expenses yet".

## Files to change
- `app.py` — in `profile()`, read `start` / `end` from `request.args`,
  validate them with `datetime.strptime(..., "%Y-%m-%d")`, build the preset
  ranges from `date.today()`, pass the bounds to the query helpers, and pass
  `filter_start`, `filter_end`, `filter_error` and `presets` to the template
- `database/queries.py` — add optional `start_date=None, end_date=None`
  parameters to `get_recent_transactions()`, `get_summary_stats()` and
  `get_category_breakdown()`. When given, add `AND date >= ?` / `AND date <= ?`
  to every query, including the top-category query. `get_user_by_id()` is
  unchanged.
- `templates/profile.html` — filter bar, presets, range line, messages, empty
  state wording
- `static/css/profile.css` — styles for the filter bar (`pf-filter*` classes)
- `CLAUDE.md` — update "Current state" to describe the date filter

## Files to create
- `tests/test_date_filter.py` — tests for this step (see below)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` via `get_db()` only
- Parameterised queries only — the dates are bound as `?` parameters, never
  formatted into the SQL string
- Passwords hashed with werkzeug (unchanged by this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All SQL stays in `database/queries.py`; no SQL in `app.py`
- `database/queries.py` keeps no Flask imports, and every query still filters
  by `user_id`
- Validate dates in `app.py` before they reach the query layer; the helpers
  receive either a valid `YYYY-MM-DD` string or `None`
- Existing calls with no date arguments must behave exactly as in Step 5
  (all Step 5 tests keep passing)
- Category breakdown `pct` values must still sum to exactly 100 for the
  filtered set
- Presets are computed from `date.today()` in the route, not hardcoded:
  - This month: first day of the current month → today
  - Last 30 days: today − 29 days → today
  - All time: no parameters
- No JavaScript is required; the filter works as a plain GET form. Vanilla JS
  only if any is added.
- No inline styles, except the existing category bar width

## Tests to write
File: `tests/test_date_filter.py`. Insert expenses with fixed dates directly
for the test user, so results don't depend on today's date.

### Unit tests (query helpers)
- Each of the three helpers with `start_date` and `end_date` returns only
  expenses inside the range, with both bounds inclusive
- Only `start_date`, and only `end_date`, each bound one side
- No date arguments returns the same result as Step 5
- A range containing no expenses → `total_spent` 0, `transaction_count` 0,
  `top_category` "—", `[]` transactions and `[]` breakdown
- Filtered breakdown `pct` values sum to 100
- A range filter never returns another user's expenses

### Route tests
- `GET /profile?start=...&end=...` signed out → 302 to `/login`
- Signed in with a valid range → 200, filtered total and count shown, inputs
  pre-filled with the range
- `?start=&end=` → same as no filter
- `?start=2026-02-30` → 200, all-time data, "Invalid date ignored."
- `start` after `end` → 200, all-time data, the ordering message
- Range with no matches → 200, "No expenses in this period"
- The page contains the three preset links

## Definition of done
- [ ] Signed in as the demo user, `/profile` with no parameters looks and
      totals exactly as before (all time), with the filter bar above the stats
- [ ] Choosing From/To dates and clicking Apply reloads `/profile?start=…&end=…`
      and the total, count, top category, transaction list and category
      breakdown all change to cover only that range
- [ ] The date inputs keep the chosen values after the reload, and the range
      line reads e.g. "Showing 1 Dec 2026 – 21 Dec 2026"
- [ ] A range with only From, or only To, filters one side only
- [ ] "This month" shows the current month's expenses; "Last 30 days" shows the
      last 30 days; "All time" removes the filter; the active preset is
      highlighted
- [ ] A range before any demo expense shows ₹0.00, 0 transactions, "—", and
      "No expenses in this period" in both empty states
- [ ] Editing the URL to `?start=2026-02-30` or `?start=abc` shows all-time
      data and "Invalid date ignored." — no error page
- [ ] A From date after the To date shows all-time data and "Start date must be
      on or before end date."
- [ ] The name, email and "Member since" in the header never change with the filter
- [ ] The filter bar looks right in the existing theme on desktop and mobile
      widths, with no hardcoded colours
- [ ] `venv/bin/python -m pytest` passes, including the Step 5 tests
