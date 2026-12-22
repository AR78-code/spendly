from datetime import datetime, timezone

import pytest

from database.db import get_db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)


# ------------------------------------------------------------------ #
# get_user_by_id                                                      #
# ------------------------------------------------------------------ #

def test_get_user_by_id_returns_user(demo_user_id):
    user = get_user_by_id(demo_user_id)
    assert user["name"] == "Demo User"
    assert user["email"] == "demo@spendly.com"
    # created_at is set by SQLite when the seed runs, so it is this month (UTC).
    assert user["member_since"] == datetime.now(timezone.utc).strftime("%B %Y")


def test_get_user_by_id_unknown_id_returns_none():
    assert get_user_by_id(99999) is None


def test_get_user_by_id_does_not_expose_password_hash(demo_user_id):
    assert "password_hash" not in get_user_by_id(demo_user_id)


# ------------------------------------------------------------------ #
# Route basics                                                        #
# ------------------------------------------------------------------ #

def test_profile_redirects_when_logged_out(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_profile_with_stale_session_redirects_to_login(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
        sess["user_name"] = "Ghost"
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    with client.session_transaction() as sess:
        assert "user_id" not in sess


# ------------------------------------------------------------------ #
# get_recent_transactions                                             #
# ------------------------------------------------------------------ #


_TX_KEYS = {"id", "date", "description", "category", "amount"}


def test_recent_transactions_returns_all_demo_rows(demo_user_id):
    rows = get_recent_transactions(demo_user_id)
    assert len(rows) == 8
    for row in rows:
        assert set(row) == _TX_KEYS
        assert isinstance(row["amount"], float)


def test_recent_transactions_newest_first(demo_user_id):
    dates = [row["date"] for row in get_recent_transactions(demo_user_id)]
    assert dates == sorted(dates, reverse=True)


def test_recent_transactions_respects_limit(demo_user_id):
    assert len(get_recent_transactions(demo_user_id, limit=3)) == 3


def test_recent_transactions_empty_user_returns_empty_list(empty_user_id):
    assert get_recent_transactions(empty_user_id) == []


def test_recent_transactions_scoped_to_user(demo_user_id, empty_user_id):
    conn = get_db()
    try:
        cursor = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (empty_user_id, 42.5, "Other", "2026-01-01", "Other user's expense"),
        )
        other_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    demo_rows = get_recent_transactions(demo_user_id)
    assert len(demo_rows) == 8
    assert all(r["description"] != "Other user's expense" for r in demo_rows)

    assert get_recent_transactions(empty_user_id) == [
        {
            "id": other_id,
            "date": "2026-01-01",
            "description": "Other user's expense",
            "category": "Other",
            "amount": 42.5,
        }
    ]


def test_profile_route_shows_recent_transactions(logged_in_client):
    resp = logged_in_client.get("/profile")
    assert resp.status_code == 200
    assert b"Dinner with friends" in resp.data


# ------------------------------------------------------------------ #
# get_summary_stats                                                 #
# ------------------------------------------------------------------ #


def test_summary_stats_demo_user(demo_user_id):
    stats = get_summary_stats(demo_user_id)
    assert stats["total_spent"] == 6389.25
    assert stats["transaction_count"] == 8
    assert stats["top_category"] == "Shopping"


def test_summary_stats_empty_user(empty_user_id):
    assert get_summary_stats(empty_user_id) == {
        "total_spent": 0,
        "transaction_count": 0,
        "top_category": "—",
    }


def test_summary_stats_isolated_per_user(demo_user_id, empty_user_id):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (empty_user_id, 99.5, "Food", "2026-12-01", "Lunch"),
        )
        conn.commit()
    finally:
        conn.close()

    assert get_summary_stats(empty_user_id) == {
        "total_spent": 99.5,
        "transaction_count": 1,
        "top_category": "Food",
    }
    demo = get_summary_stats(demo_user_id)
    assert demo["total_spent"] == 6389.25
    assert demo["transaction_count"] == 8
    assert demo["top_category"] == "Shopping"


def test_profile_route_shows_summary_stats(logged_in_client):
    html = logged_in_client.get("/profile").get_data(as_text=True)
    assert "₹6,389.25" in html
    assert "Shopping" in html


# ------------------------------------------------------------------ #
# get_category_breakdown                                            #
# ------------------------------------------------------------------ #


# Seed totals per category, largest first (grand total 6389.25).
SEED_BREAKDOWN = [
    ("Shopping", 2299.00),
    ("Bills", 1850.50),
    ("Food", 770.00),
    ("Health", 600.00),
    ("Entertainment", 499.00),
    ("Other", 250.75),
    ("Transport", 120.00),
]


def _breakdown_add_expenses(user_id, items):
    """Insert (amount, category) expenses for user_id."""
    conn = get_db()
    try:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(user_id, amt, cat, "2026-12-01", "test") for amt, cat in items],
        )
        conn.commit()
    finally:
        conn.close()


def test_breakdown_demo_user_order_amounts_and_pcts(demo_user_id):
    rows = get_category_breakdown(demo_user_id)
    assert [r["name"] for r in rows] == [name for name, _ in SEED_BREAKDOWN]
    for row, (_, amount) in zip(rows, SEED_BREAKDOWN):
        assert row["amount"] == pytest.approx(amount)
        assert isinstance(row["pct"], int)
    assert sum(r["pct"] for r in rows) == 100
    assert [r["pct"] for r in rows] == [36, 29, 12, 9, 8, 4, 2]


def test_breakdown_remainder_goes_to_largest(empty_user_id):
    # 33.33% each rounds to 33 -> 99; the first row absorbs the extra 1.
    _breakdown_add_expenses(
        empty_user_id, [(100, "Food"), (100, "Bills"), (100, "Transport")]
    )
    rows = get_category_breakdown(empty_user_id)
    # Equal totals tie-break by category name.
    assert [r["name"] for r in rows] == ["Bills", "Food", "Transport"]
    assert [r["pct"] for r in rows] == [34, 33, 33]
    assert sum(r["pct"] for r in rows) == 100


def test_breakdown_empty_user_returns_empty_list(empty_user_id):
    assert get_category_breakdown(empty_user_id) == []


def test_breakdown_isolated_per_user(demo_user_id, empty_user_id):
    _breakdown_add_expenses(empty_user_id, [(9999, "Travel"), (500, "Food")])
    rows = get_category_breakdown(demo_user_id)
    assert "Travel" not in [r["name"] for r in rows]
    food = next(r for r in rows if r["name"] == "Food")
    assert food["amount"] == pytest.approx(770.00)
    assert sum(r["amount"] for r in rows) == pytest.approx(6389.25)


def test_breakdown_rendered_on_profile(logged_in_client):
    resp = logged_in_client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    for name, _ in SEED_BREAKDOWN:
        assert name in html
    assert "36%" in html
    assert "width: 36%" in html


# ------------------------------------------------------------------ #
# GET /profile end to end                                             #
# ------------------------------------------------------------------ #

def test_profile_shows_demo_user_identity(logged_in_client):
    html = logged_in_client.get("/profile").get_data(as_text=True)
    assert "Demo User" in html
    assert "demo@spendly.com" in html
    assert "Member since " + datetime.now(timezone.utc).strftime("%B %Y") in html


def test_profile_lists_transactions_newest_first(logged_in_client, demo_user_id):
    html = logged_in_client.get("/profile").get_data(as_text=True)
    assert html.count('class="pf-tx"') == 8
    descriptions = [t["description"] for t in get_recent_transactions(demo_user_id)]
    positions = [html.index(d) for d in descriptions]
    assert positions == sorted(positions)


def test_profile_amounts_use_rupee_symbol(logged_in_client):
    html = logged_in_client.get("/profile").get_data(as_text=True)
    assert "₹" in html
    assert "£" not in html and "$" not in html


def test_profile_for_user_without_expenses(client, empty_user_id):
    client.post("/login", data={"email": "empty@example.com", "password": "password123"})
    resp = client.get("/profile")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Empty User" in html and "empty@example.com" in html
    assert "₹0.00" in html
    assert "—" in html
    assert "No expenses yet" in html
    assert "Nothing to break down yet" in html
    assert "Demo User" not in html
