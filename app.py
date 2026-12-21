import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import Flask, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_user_by_email, init_db, seed_db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

with app.app_context():
    init_db()
    seed_db()


@app.after_request
def no_store_auth_pages(response):
    # Stop the browser caching the auth pages, so Back after signing in asks
    # the server again and gets redirected instead of showing a stale form.
    if request.endpoint in ("login", "register"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = None
    if not name or not email or not password:
        error = "All fields are required."
    elif "@" not in email or "." not in email.split("@", 1)[1]:
        error = "Please enter a valid email address."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    else:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            error = "An account with that email already exists."

    if error:
        return render_template(
            "register.html", error=error, name=name, email=email
        ), 400

    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = None
    if not email or not password:
        error = "Email and password are required."
    else:
        user = get_user_by_email(email)
        if user is None or not check_password_hash(user["password_hash"], password):
            error = "Invalid email or password."

    if error:
        return render_template("login.html", error=error, email=email), 401

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.template_filter("display_date")
def display_date(value):
    """Format a YYYY-MM-DD string as e.g. '21 Dec 2026'."""
    return datetime.strptime(value, "%Y-%m-%d").strftime("%d %b %Y")


def _parse_date(raw):
    """Return (value, invalid) for a YYYY-MM-DD query parameter.

    Missing or empty -> (None, False); a real calendar date in years
    1900-9999 -> (raw, False); anything else -> (None, True).
    """
    raw = (raw or "").strip()
    if not raw:
        return None, False
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        return None, True
    # strptime accepts e.g. "2026-1-5"; require the canonical form.
    if parsed.strftime("%Y-%m-%d") != raw:
        return None, True
    if not 1900 <= parsed.year <= 9999:
        return None, True
    return raw, False


def _resolve_date_filter(args):
    """Return (start, end, error) for the profile page's date filter.

    Invalid values are dropped; a start after the end drops both.
    """
    start, start_invalid = _parse_date(args.get("start"))
    end, end_invalid = _parse_date(args.get("end"))
    if start and end and start > end:
        return None, None, "Start date must be on or before end date."
    if start_invalid or end_invalid:
        return start, end, "Invalid date ignored."
    return start, end, None


def _date_presets(start, end):
    """Quick-range links for the profile filter, computed from today."""
    today = date.today()
    today_iso = today.isoformat()
    month_start = today.replace(day=1).isoformat()
    thirty_days_ago = (today - timedelta(days=29)).isoformat()
    ranges = [
        ("This month", month_start, today_iso),
        ("Last 30 days", thirty_days_ago, today_iso),
        ("All time", None, None),
    ]
    presets = []
    for label, p_start, p_end in ranges:
        params = {"start": p_start, "end": p_end} if p_start else {}
        presets.append({
            "label": label,
            "url": url_for("profile", **params),
            "active": (p_start, p_end) == (start, end),
        })
    return presets


@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    user = get_user_by_id(user_id)
    if user is None:
        # The session outlived its user (e.g. the database was reset).
        session.clear()
        return redirect(url_for("login"))

    start, end, filter_error = _resolve_date_filter(request.args)

    recent_expenses = get_recent_transactions(
        user_id, start_date=start, end_date=end
    )
    stats = get_summary_stats(user_id, start_date=start, end_date=end)
    category_breakdown = get_category_breakdown(
        user_id, start_date=start, end_date=end
    )

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        recent_expenses=recent_expenses,
        category_breakdown=category_breakdown,
        filter_start=start,
        filter_end=end,
        is_filtered=bool(start or end),
        filter_error=filter_error,
        presets=_date_presets(start, end),
    )


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
