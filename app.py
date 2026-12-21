import os
import sqlite3
from datetime import datetime

from flask import Flask, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db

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


@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect(url_for("login"))

    # Hardcoded sample data, shaped like the real queries will return it.
    user = {
        "name": session["user_name"],
        "email": "demo@spendly.com",
        "member_since": "January 2026",
    }
    stats = {
        "total_spent": 6389.25,
        "transaction_count": 8,
        "top_category": "Shopping",
    }
    recent_expenses = [
        {"date": "2026-12-21", "description": "Dinner with friends", "category": "Food", "amount": 320.00},
        {"date": "2026-12-18", "description": "Gift wrapping and card", "category": "Other", "amount": 250.75},
        {"date": "2026-12-15", "description": "New pair of shoes", "category": "Shopping", "amount": 2299.00},
        {"date": "2026-12-12", "description": "Movie tickets", "category": "Entertainment", "amount": 499.00},
        {"date": "2026-12-08", "description": "Pharmacy - medicines", "category": "Health", "amount": 600.00},
    ]
    category_breakdown = [
        {"category": "Shopping", "amount": 2299.00, "percent": 36},
        {"category": "Bills", "amount": 1850.50, "percent": 29},
        {"category": "Food", "amount": 770.00, "percent": 12},
        {"category": "Health", "amount": 600.00, "percent": 9},
        {"category": "Entertainment", "amount": 499.00, "percent": 8},
        {"category": "Other", "amount": 250.75, "percent": 4},
        {"category": "Transport", "amount": 120.00, "percent": 2},
    ]
    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        recent_expenses=recent_expenses,
        category_breakdown=category_breakdown,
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
