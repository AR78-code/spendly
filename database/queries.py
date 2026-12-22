"""Read-only query helpers for the profile and expense pages.

Each helper opens its own connection with get_db(), closes it before
returning, and filters every query by user_id. No Flask imports here.
"""

from datetime import datetime

from database.db import get_db


def _date_clause(start_date, end_date):
    """Return (sql, params) bounding expenses.date, both ends inclusive.

    Dates are validated YYYY-MM-DD strings or None; they are bound as
    parameters, never formatted into the SQL.
    """
    sql, params = "", []
    if start_date:
        sql += " AND date >= ?"
        params.append(start_date)
    if end_date:
        sql += " AND date <= ?"
        params.append(end_date)
    return sql, params


def get_user_by_id(user_id):
    """Return a dict with name, email and member_since ("Month YYYY"), or None."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None
    created = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S")
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": created.strftime("%B %Y"),
    }


def get_expense(expense_id, user_id):
    """Return one expense as a dict (id, amount, category, date, description).

    Returns None if there is no such expense or it belongs to another user,
    so callers can't tell the two cases apart.
    """
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None
    return {
        "id": row["id"],
        "amount": float(row["amount"]),
        "category": row["category"],
        "date": row["date"],
        "description": row["description"],
    }


def get_recent_transactions(user_id, limit=10, *, start_date=None, end_date=None):
    """Return the user's newest expenses as dicts (id, date, description, category, amount)."""
    date_sql, date_params = _date_clause(start_date, end_date)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            f"WHERE user_id = ?{date_sql} ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, *date_params, limit),
        ).fetchall()
    finally:
        conn.close()

    return [
        {
            "id": row["id"],
            "date": row["date"],
            "description": row["description"],
            "category": row["category"],
            "amount": float(row["amount"]),
        }
        for row in rows
    ]


def get_summary_stats(user_id, *, start_date=None, end_date=None):
    """Return a dict with total_spent, transaction_count and top_category."""
    date_sql, date_params = _date_clause(start_date, end_date)
    conn = get_db()
    try:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            f"FROM expenses WHERE user_id = ?{date_sql}",
            (user_id, *date_params),
        ).fetchone()
        top = conn.execute(
            f"SELECT category FROM expenses WHERE user_id = ?{date_sql} "
            "GROUP BY category ORDER BY SUM(amount) DESC, category LIMIT 1",
            (user_id, *date_params),
        ).fetchone()
    finally:
        conn.close()

    return {
        "total_spent": round(float(totals["total"]), 2),
        "transaction_count": totals["count"],
        "top_category": top["category"] if top else "—",
    }


def get_category_breakdown(user_id, *, start_date=None, end_date=None):
    """Return [{name, amount, pct}] per category, largest first.

    pct values are whole numbers that sum to exactly 100: any rounding
    remainder goes to the largest category. No expenses -> [].
    """
    date_sql, date_params = _date_clause(start_date, end_date)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            f"WHERE user_id = ?{date_sql} "
            "GROUP BY category ORDER BY total DESC, category",
            (user_id, *date_params),
        ).fetchall()
    finally:
        conn.close()

    grand_total = sum(row["total"] for row in rows)
    if not rows or grand_total <= 0:
        return []

    breakdown = [
        {
            "name": row["category"],
            "amount": float(row["total"]),
            "pct": int(round(row["total"] / grand_total * 100)),
        }
        for row in rows
    ]
    breakdown[0]["pct"] += 100 - sum(item["pct"] for item in breakdown)
    return breakdown
