---
name: frontend-design
description: Design and build frontend UI (pages, components, redesigns) for Spendly, the Flask + Jinja personal expense tracker (github.com/AR78-code/spendly), in its existing warm fintech style with inline Lucide icons. Use this whenever the user, while working on Spendly or its repo, says things like "design the ___ page", "create UI for ___", "build a component for ___", "redesign / improve / make ___ look better", or asks for a dashboard, expense list, add/edit expense form, profile page, empty state, modal or card for the app, even if they don't say "UI" or "design".
---

# Spendly UI designer

Spendly is a student-built expense tracker (amounts in ₹) using Flask, Jinja
templates, plain CSS and vanilla JS: no React, no Tailwind, no JS libraries,
no build step. Good UI here means pages that look like they belong next to the
existing login and landing pages, are easy to scan for money information, and
drop into the project without new dependencies.

## 1. Ground yourself in the project first

Consistency with what exists matters more than any generic idea of "modern".
Before designing:

1. Read `CLAUDE.md`, `templates/base.html` and `static/css/style.css`. Skim
   the template closest to what you're building (e.g. `login.html` for a form,
   `landing.html` + `landing.css` for a marketing-style section).
2. Read `references/design-system.md` (in this skill) for the tokens,
   type scale, spacing, card style and component list, in one place. If the
   project's CSS has moved on from that snapshot, the project wins.
3. Check `app.py` for the route that will render the page and
   `database/db.py` for the data shape (`expenses`: id, user_id, amount,
   category, date, description; categories list `CATEGORIES`).

If you can't see the repo (no files, only a description), ask the user for a
screenshot of an existing Spendly page or the contents of `style.css` before
committing to a visual direction. If you can see it, don't ask; the code
answers the question.

## 2. Design principles for this app

- **Match the house style.** Warm paper background, white cards with a 1px
  `--border`, `--radius-md` corners, DM Serif Display for titles and money
  totals, DM Sans for everything else, ink buttons that turn green on hover.
  Use the CSS variables; never hard-code a color that has a token.
- **Money first.** The number the user came for (this month's total, the
  amount of an expense) should be the largest thing on its card. Right-align
  amounts in lists, use `font-variant-numeric: tabular-nums`, and format as
  `₹1,240.50` (Indian grouping via a Jinja filter or `"{:,.2f}"` is fine;
  say which you used).
- **Card-based, calm, uncluttered.** Group related info into cards; one
  primary action per view; whitespace over dividers. Soft shadows only on
  elements that should feel lifted (see the design-system file).
- **8px spacing grid.** rem multiples of 0.5; 0.25rem steps only for tight
  internal gaps.
- **Design every state.** Empty (new user with no expenses: say what to do
  next, with a button), error (reuse `.auth-error` styling), long text,
  large numbers, and mobile at ≤600px. An expense list that only looks good
  with five tidy rows isn't finished.
- **Accessible by default.** Real `<button>`/`<a>`/`<label>`, visible focus
  (`:focus-visible` outline in `--accent`), color never the only signal
  (pair category color with its name, negative/over-budget with a word or
  icon), sufficient contrast (`--ink-faint` is for placeholders only, not
  readable text).

## 3. Icons: inline Lucide via a Jinja macro

The project has no icon library and its privacy policy lists every
third-party service the site loads, so don't add a CDN script. Use inline SVG:

- If `templates/_icons.html` doesn't exist, copy `assets/_icons.html` from
  this skill into `templates/`. It has ~40 Lucide icons suited to a finance
  app (wallet, receipt, plus, pencil, trash-2, calendar, tag, search, funnel,
  trending-up/down, chart-pie, chart-column, the category icons, etc.).
- Use it as `{% from "_icons.html" import icon %}` then
  `{{ icon("receipt") }}`, or `{{ icon("trash-2", size=16, label="Delete expense") }}`
  for an icon that is the only content of a button (the label becomes the
  accessible name). Decorative icons get `aria-hidden` automatically.
- Need another icon? Run
  `python <skill>/scripts/build_icons.py templates/_icons.html --merge <name> ...`
  (names from lucide.dev/icons; it fetches `lucide-static` via npm). Don't
  draw SVG paths from memory; they come out wrong.
- Use icons where they help recognition (category, action buttons, stat card
  labels, empty states), not on every line of text. 16px inline with text,
  20px in buttons and list rows, 24–32px in empty states. Color with
  `currentColor`.

Heroicons is fine too if the user asks for it, using the same inline approach.

## 4. Writing the code

- **Templates:** extend `base.html`; fill `title`, `head` (page CSS link),
  `content`, `scripts`. Don't touch the navbar/footer unless the task is
  about them, and then edit `base.html`.
- **Components:** repeated pieces (stat card, expense row, empty state)
  become Jinja macros in `templates/components/<name>.html` or partials
  included with `{% include %}`, so the next page can reuse them.
- **CSS:** page styles in `static/css/<page>.css` with a short page prefix
  (`db-`, `ex-`, `pf-`…). Shared new pieces (a `.btn-danger`, category color
  tokens) go in `style.css` next to their siblings. Comment section headers in
  the same `/* --- Section --- */` style the project uses. No `!important`
  beyond what already exists.
- **JS:** only when the interaction needs it (filter chips, confirm-delete
  dialog, toggles). Vanilla, page-specific file in `static/js/`, loaded via
  the `scripts` block. Prefer `<dialog>` and `<details>` over hand-rolled
  widgets.
- **Backend boundary:** the project is built in numbered steps and many
  routes are deliberate stubs. If the user names the page as the step they
  are on (or says to make it work), wire it up: the route renders the
  template, and any queries go in `database/db.py`, so the page actually
  shows. Otherwise, don't implement routes or queries for a later step:
  write the template against clearly named variables and list exactly what
  the route must pass (name, type, example). Either way, forms POST to the
  existing `url_for(...)` endpoint names.
- Keep boilerplate minimal: no placeholder lorem sections, no unused classes,
  no commented-out alternatives.

## 5. Check before handing over

If the repo is available, render the template with sample data to catch
Jinja errors, e.g. with Flask's test client after temporarily stubbing the
route, or directly:

```python
from app import app
from flask import render_template
with app.test_request_context():
    html = render_template("dashboard.html", total=12450.0, expenses=[...])
```

Then remove anything temporary. Re-read your CSS for hard-coded colors,
off-grid spacing and missing mobile rules.

## 6. Response format

Keep the chat reply short; the files are the deliverable.

**1. UI structure** (brief, a short list): the layout top to bottom, the key
sections, and the 2–4 UX decisions worth knowing (why the total is where it
is, what the empty state does, how it collapses on mobile).

**2. Files**: write them into the project when you have it. List each file
created or changed with one line on what it holds. Without the repo, give
each file in its own fenced block headed by its path, complete, not as
fragments to splice in.

**3. What the route needs**: the template variables and their shape, if any.

**4. Anything you added to the shared design system** (new tokens, new
shared classes) and any assumption you made.

Avoid generic, dated or "Bootstrap default" UI, and avoid dumping one huge
unstructured file: split by template / page CSS / component / JS.