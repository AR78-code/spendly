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

- All routes are in `app.py`. The landing, login, register, terms and privacy pages render templates. `/logout`, `/profile` and `/expenses/...` return placeholder strings.
- `login.html` and `register.html` POST to `/login` and `/register`, but those routes accept only GET, so submitting returns 405. Both templates already display an `error` variable if the route passes one.
- `database/db.py` contains only comments specifying what to write: `get_db()` (SQLite connection with `row_factory` and foreign keys enabled), `init_db()` (`CREATE TABLE IF NOT EXISTS`) and `seed_db()` (development sample data). The gitignored database file is `expense_tracker.db`.

## Frontend structure

- Every page extends `templates/base.html`, which holds the navbar and footer and provides the `title`, `head`, `content` and `scripts` blocks. Footer and nav links are edited there, not in `landing.html`.
- `static/css/style.css` loads on every page and defines the theme as CSS variables in `:root` (colors, fonts, radii). Page-specific CSS goes in its own file, loaded through the `head` block, as `landing.html` does with `landing.css`.
- The landing hero and video modal use `lp-*` classes in `landing.css`. The `.hero*` and `.mock-*` rules in `style.css` are left over from the old hero, except `.hero-badge`, which the terms and privacy pages use.
- The terms and privacy pages share the `legal-*` classes in `style.css`.
- JavaScript is vanilla only, with no frameworks or libraries. `static/js/main.js` loads on every page and is currently empty; page-specific scripts go in the `scripts` block.

## Placeholders to replace

- `templates/privacy.html`: the contact email, shown as "[contact email to be added]".
- `templates/landing.html`: `data-video-url` on the modal's `<dialog>`. It must be a YouTube `/embed/` URL.

The privacy policy names the third-party services the site loads, so update it when adding one. It does not yet mention the YouTube embed.
