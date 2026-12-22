import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    delete_expense as db_delete_expense,
    get_user_by_email,
    init_db,
    seed_db,
    update_expense,
)
from database.queries import (
    get_category_breakdown,
    get_expense,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")
# Browsers won't send the session cookie on cross-site POSTs, which blocks
# most CSRF attempts until the forms get their own CSRF tokens.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# No form in the app needs more than a few KB; reject anything bigger (413).
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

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


def _current_user():
    """Return the signed-in user's row, or None if nobody is signed in.

    If the session points at a user who no longer exists (e.g. the database
    was reset), the session is cleared and None is returned.
    """
    user_id = session.get("user_id")
    if user_id is None:
        return None
    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
    return user


# ------------------------------------------------------------------ #
# Expense form helpers                                                #
# ------------------------------------------------------------------ #

MAX_AMOUNT = Decimal("10000000")
MAX_DESCRIPTION = 200

# Plain ASCII digits with an optional decimal part: "250", "250.5", "12.300".
# Rejects what Decimal() would otherwise accept, like "1e3", "1_000" or "١٢".
_AMOUNT_FORMAT = re.compile(r"[0-9]+(\.[0-9]+)?")


def _parse_amount(raw):
    """Return the amount as a Decimal, or None if it is not a valid amount.

    Valid means a plain decimal number greater than 0, at most MAX_AMOUNT,
    with at most 2 decimal places.
    """
    raw = (raw or "").strip()
    if not _AMOUNT_FORMAT.fullmatch(raw):
        return None
    amount = Decimal(raw)
    if amount <= 0 or amount > MAX_AMOUNT:
        return None
    # "12.30" and "12.300" are fine; "12.345" is not.
    if amount != amount.quantize(Decimal("0.01")):
        return None
    return amount


def _validate_expense(form, today):
    """Check the add or edit expense form, stopping at the first problem.

    Returns (values, clean, error):
    - `values` holds the submitted strings, for re-filling the form;
    - `clean` is a dict ready for create_expense() / update_expense(),
      or None on error;
    - `error` is None, or a (field, message) pair naming the bad field.
    """
    values = {
        "amount": form.get("amount", "").strip(),
        "category": form.get("category", ""),
        "date": form.get("date", "").strip(),
        "description": form.get("description", "").strip(),
    }

    amount = _parse_amount(values["amount"])
    if amount is None:
        return values, None, (
            "amount",
            "Enter an amount greater than 0, with at most 2 decimal places.",
        )

    if values["category"] not in CATEGORIES:
        return values, None, ("category", "Choose a category from the list.")

    expense_date, _ = _parse_date(values["date"])
    if expense_date is None:
        return values, None, ("date", "Enter a valid date.")
    # Both are canonical YYYY-MM-DD strings, which compare in date order.
    if expense_date > today.isoformat():
        return values, None, ("date", "The date can't be in the future.")

    if len(values["description"]) > MAX_DESCRIPTION:
        return values, None, (
            "description",
            f"Description must be {MAX_DESCRIPTION} characters or fewer.",
        )

    clean = {
        # _parse_amount already allows at most 2 decimal places.
        "amount": float(amount),
        "category": values["category"],
        "date": expense_date,
        "description": values["description"] or None,
    }
    return values, clean, None


def _render_expense_form(values, today, error=None, *, expense_id=None):
    """Render the add form, or the edit form when expense_id is given.

    Status is 400 when the form is re-shown with an error, else 200.
    """
    error_field, error_message = error or (None, None)
    if expense_id is None:
        text = {
            "form_title": "Add expense",
            "form_subtitle": "Record what you spent, and where it went.",
            "form_action": url_for("add_expense"),
            "submit_label": "Add expense",
            "delete_url": None,
        }
    else:
        text = {
            "form_title": "Edit expense",
            "form_subtitle": "Fix the amount, category, date or note.",
            "form_action": url_for("edit_expense", id=expense_id),
            "submit_label": "Save changes",
            "delete_url": url_for("delete_expense", id=expense_id),
        }
    return render_template(
        "expense_form.html",
        **text,
        form=values,
        categories=CATEGORIES,
        today=today.isoformat(),
        max_amount=MAX_AMOUNT,
        max_description=MAX_DESCRIPTION,
        error=error_message,
        error_field=error_field,
    ), 400 if error else 200


@app.route("/profile")
def profile():
    user = _current_user()
    if user is None:
        return redirect(url_for("login"))

    user_id = session["user_id"]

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
# Expenses                                                            #
# ------------------------------------------------------------------ #

@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if _current_user() is None:
        return redirect(url_for("login"))

    today = date.today()

    if request.method == "GET":
        blank = {
            "amount": "",
            "category": "",
            "date": today.isoformat(),
            "description": "",
        }
        return _render_expense_form(blank, today)

    values, clean, error = _validate_expense(request.form, today)
    if error:
        return _render_expense_form(values, today, error)

    create_expense(session["user_id"], **clean)
    flash("Expense added.")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if _current_user() is None:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    # Missing and someone else's expense both give 404, before any
    # validation, so the response never reveals another user's expense ids.
    expense = get_expense(id, user_id)
    if expense is None:
        abort(404)

    today = date.today()

    if request.method == "GET":
        current = {
            "amount": f"{expense['amount']:.2f}",
            "category": expense["category"],
            "date": expense["date"],
            "description": expense["description"] or "",
        }
        return _render_expense_form(current, today, expense_id=id)

    values, clean, error = _validate_expense(request.form, today)
    if error:
        return _render_expense_form(values, today, error, expense_id=id)

    # False if the expense vanished since get_expense() (e.g. deleted in
    # another tab); don't claim an update that didn't happen.
    if not update_expense(id, user_id, **clean):
        abort(404)
    flash("Expense updated.")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])
def delete_expense(id):
    if _current_user() is None:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    # Same 404 for missing and someone else's expense, as in edit_expense.
    expense = get_expense(id, user_id)
    if expense is None:
        abort(404)

    # GET only asks for confirmation; the delete itself needs a POST, since
    # SameSite=Lax still sends the cookie on cross-site GET navigations.
    if request.method == "GET":
        return render_template("delete_expense.html", expense=expense)

    # False if it was deleted since get_expense() (e.g. in another tab, or a
    # resubmitted confirmation); don't claim a delete that didn't happen.
    if not db_delete_expense(id, user_id):
        abort(404)
    flash("Expense deleted.")
    return redirect(url_for("profile"))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5001)
