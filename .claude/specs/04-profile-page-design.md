# Spec: Profile Page Design

## Overview
Replace the `/profile` placeholder string with a designed page that signed-in
users land on after login. Today `/profile` returns "Profile page — coming in
Step 4", even though login (Step 3) redirects there. This step builds the
page's look and layout: a header with the user's name and account details, a
row of summary stat cards, a recent-transactions list, and a spending-by-category
breakdown. The route is protected, so signed-out visitors are sent to
`/login`. The data is hardcoded in the route for now, shaped exactly as the
real queries will return it, so a later step can swap in database queries
without touching the template. Reading real expenses from the database,
adding or editing expenses, and editing the profile are out of scope.

## Depends on
- Step 1: Database setup. The `expenses` columns (`id`, `amount`, `category`,
  `date`, `description`) and `CATEGORIES` in `database/db.py` define the
  shape of the sample data.
- Step 3: Login and logout. `session["user_id"]` and `session["user_name"]`
  are set on sign-in, and `/login` redirects to `/profile`.

## Routes
- `GET /profile`: renders `profile.html`. Logged-in only.
  - If `"user_id" not in session`, `redirect(url_for("login"))`.
  - Otherwise render `profile.html` with these hardcoded variables:
    - `user`: dict with `name` (from `session["user_name"]`), `email`
      (`"demo@spendly.com"`), and `member_since` (a display string such as
      `"January 2026"`).
    - `stats`: dict with `total_spent` (float), `transaction_count` (int) and
      `top_category` (str, one of `CATEGORIES`).
    - `recent_expenses`: list of 5 dicts, newest first, each with `date`
      (`YYYY-MM-DD` string), `description` (str), `category` (str) and
      `amount` (float).
    - `category_breakdown`: list of dicts, largest first, each with
      `category`, `amount` (float) and `percent` (int, 0–100, summing to
      about 100).
  - Use values consistent with the demo seed data in `seed_db()` (same
    categories, rupee amounts of the same scale).

No other new routes.

## Database changes
No database changes. No new functions in `database/db.py` for this step.

## Templates
- **Create:** `templates/profile.html`, extending `base.html`:
  - `title` block: "Profile — Spendly".
  - `head` block: link `static/css/profile.css`.
  - Profile header card: an avatar circle with the user's initial, the name
    in DM Serif Display, the email, and "Member since …".
  - Stats row: three cards for Total spent (the largest number, formatted
    `₹1,234.50`), Transactions, and Top category.
  - Recent transactions: a card listing `recent_expenses` with date,
    description, a category badge (colour paired with the category name),
    and the amount right-aligned with tabular numbers. Include an empty
    state ("No expenses yet") shown when the list is empty.
  - Spending by category: a card listing each category with its amount,
    percentage and a horizontal bar whose width is the percentage.
  - Amounts formatted with `"₹{:,.2f}".format(amount)`; dates shown as
    e.g. "21 Dec 2026" or left as `YYYY-MM-DD` (pick one and use it
    consistently).
- **Modify:** `templates/base.html`: when signed in, make the navbar user
  name a link to `url_for('profile')`. Nothing else in the navbar changes.

## Files to change
- `app.py`: replace the `profile()` placeholder with the login check and the
  `render_template("profile.html", ...)` call described above.
- `templates/base.html`: navbar user name links to the profile page.
- `CLAUDE.md`: update "Current state" — `/profile` renders a designed page
  with hardcoded data and redirects signed-out users to `/login`; mention
  `profile.css` under "Frontend structure".

## Files to create
- `templates/profile.html`
- `static/css/profile.css` (page styles, all classes prefixed `pf-`)
- `.claude/specs/04-profile-page-design.md` (this file)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only (no SQL is expected in this step)
- Passwords hashed with werkzeug (no password handling is expected in this step)
- Use CSS variables — never hardcode hex values. Category badge colours use
  existing tokens (`--accent`, `--accent-light`, `--accent-2`,
  `--accent-2-light`, `--danger-light`, `--paper-warm`, …); add new tokens to
  `:root` in `style.css` only if needed
- All templates extend `base.html`
- Follow `.claude/skills/frontend-design/SKILL.md`: house style (white cards,
  1px `--border`, `--radius-md`), money as the largest element on its card,
  8px spacing grid, visible `:focus-visible` outlines, mobile layout at
  ≤600px with the stat cards stacking
- Icons are optional. The skill's `_icons.html` is not in the repo: don't
  add an icon CDN and don't draw SVG paths from memory
- No JavaScript is needed; don't add any
- Keep the hardcoded data in `app.py` only; the template must not contain
  sample values
- Don't implement real expense queries, expense add/edit/delete, profile
  editing, or a login-required decorator; don't change the expense
  placeholder routes

## Definition of done
- [ ] `venv/bin/python app.py` starts without errors
- [ ] Visiting `/profile` while signed out redirects to `/login`
- [ ] Signing in as `demo@spendly.com` / `demo123` lands on the designed profile page, not the placeholder string
- [ ] The header shows "Demo User", the avatar initial "D", the email and "Member since …"
- [ ] Signing in as a newly registered user shows that user's name and initial in the header
- [ ] Three stat cards show total spent (formatted like `₹6,389.25`), transaction count and top category
- [ ] Recent transactions lists 5 rows with date, description, category badge and right-aligned amount
- [ ] Spending by category shows each category with amount, percentage and a bar of matching width
- [ ] Temporarily passing `recent_expenses=[]` shows the "No expenses yet" empty state
- [ ] At a browser width of 375px, the stat cards stack and nothing overflows horizontally
- [ ] The navbar user name links to `/profile` while signed in
- [ ] `grep -nE "#[0-9a-fA-F]{3,6}\b" static/css/profile.css` finds no hex colours
- [ ] Signing out from the profile page returns to `/`, and `/profile` then redirects to `/login`
- [ ] All other pages (`/`, `/login`, `/register`, `/terms`, `/privacy`) still load
