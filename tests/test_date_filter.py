import re
from datetime import date, timedelta

import pytest

from database.db import get_db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
)

# Fixed-date expenses, so results never depend on today's date.
EXPENSES = [
    (100.00, "Food", "2025-01-05", "Jan lunch"),
    (200.00, "Transport", "2025-01-20", "Jan cab"),
    (300.00, "Bills", "2025-02-01", "Feb bill"),
    (50.00, "Food", "2025-02-15", "Feb snack"),
    (1000.00, "Shopping", "2025-03-10", "Mar shoes"),
]


@pytest.fixture
def dated_user_id(empty_user_id):
    conn = get_db()
    try:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(empty_user_id, *row) for row in EXPENSES],
        )
        conn.commit()
    finally:
        conn.close()
    return empty_user_id


@pytest.fixture
def dated_client(client, dated_user_id):
    resp = client.post(
        "/login", data={"email": "empty@example.com", "password": "password123"}
    )
    assert resp.status_code == 302
    return client


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

def test_range_is_inclusive_on_both_ends(dated_user_id):
    stats = get_summary_stats(
        dated_user_id, start_date="2025-01-20", end_date="2025-02-15"
    )
    assert stats["transaction_count"] == 3
    assert stats["total_spent"] == 550.00
    assert stats["top_category"] == "Bills"


def test_recent_transactions_filtered_and_ordered(dated_user_id):
    rows = get_recent_transactions(
        dated_user_id, start_date="2025-01-01", end_date="2025-01-31"
    )
    assert [r["description"] for r in rows] == ["Jan cab", "Jan lunch"]


def test_start_only_and_end_only(dated_user_id):
    assert get_summary_stats(dated_user_id, start_date="2025-02-01")[
        "transaction_count"
    ] == 3
    assert get_summary_stats(dated_user_id, end_date="2025-01-31")[
        "transaction_count"
    ] == 2


def test_no_dates_matches_all_time(dated_user_id):
    assert get_summary_stats(dated_user_id)["transaction_count"] == len(EXPENSES)
    assert len(get_recent_transactions(dated_user_id)) == len(EXPENSES)
    assert len(get_category_breakdown(dated_user_id)) == 4


def test_empty_range_returns_zeros(dated_user_id):
    start, end = "2024-01-01", "2024-12-31"
    assert get_summary_stats(dated_user_id, start_date=start, end_date=end) == {
        "total_spent": 0,
        "transaction_count": 0,
        "top_category": "—",
    }
    assert get_recent_transactions(dated_user_id, start_date=start, end_date=end) == []
    assert get_category_breakdown(dated_user_id, start_date=start, end_date=end) == []


def test_filtered_breakdown_pcts_sum_to_100(dated_user_id):
    breakdown = get_category_breakdown(
        dated_user_id, start_date="2025-01-01", end_date="2025-02-28"
    )
    assert [row["name"] for row in breakdown] == ["Bills", "Transport", "Food"]
    assert sum(row["pct"] for row in breakdown) == 100


def test_filter_never_returns_other_users_expenses(dated_user_id, demo_user_id):
    # A range covering every possible date still only sees this user's rows.
    stats = get_summary_stats(
        dated_user_id, start_date="0001-01-01", end_date="9999-12-31"
    )
    assert stats["transaction_count"] == len(EXPENSES)


# ------------------------------------------------------------------ #
# Route                                                               #
# ------------------------------------------------------------------ #

def test_filtered_profile_redirects_when_logged_out(client):
    resp = client.get("/profile?start=2025-01-01&end=2025-01-31")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_valid_range_filters_page(dated_client):
    resp = dated_client.get("/profile?start=2025-01-01&end=2025-01-31")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "₹300.00" in html
    assert "Jan lunch" in html and "Feb bill" not in html
    assert 'value="2025-01-01"' in html and 'value="2025-01-31"' in html
    assert "Showing 01 Jan 2025 – 31 Jan 2025" in html


def test_empty_params_mean_no_filter(dated_client):
    html = dated_client.get("/profile?start=&end=").get_data(as_text=True)
    assert "₹1,650.00" in html
    assert "Showing all time" in html
    assert "Invalid date ignored." not in html


@pytest.mark.parametrize("bad", ["2025-02-30", "abc", "2025-1-5"])
def test_invalid_date_is_ignored(dated_client, bad):
    resp = dated_client.get(f"/profile?start={bad}")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Invalid date ignored." in html
    assert "₹1,650.00" in html


def test_reversed_range_shows_all_time(dated_client):
    resp = dated_client.get("/profile?start=2025-03-01&end=2025-01-01")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Start date must be on or before end date." in html
    assert "₹1,650.00" in html


def test_empty_range_shows_period_empty_state(dated_client):
    html = dated_client.get(
        "/profile?start=2024-01-01&end=2024-12-31"
    ).get_data(as_text=True)
    assert "₹0.00" in html
    assert html.count("No expenses in this period") == 2


def test_presets_present_and_active(dated_client):
    html = dated_client.get("/profile").get_data(as_text=True)
    for label in ("This month", "Last 30 days", "All time"):
        assert label in html
    assert re.search(r'pf-filter-preset--active"\s+href="/profile"\s*aria-current="true">All time', html)

    today = date.today()
    start = (today - timedelta(days=29)).isoformat()
    html = dated_client.get(
        f"/profile?start={start}&end={today.isoformat()}"
    ).get_data(as_text=True)
    assert 'aria-current="true">Last 30 days' in html


def test_header_unaffected_by_filter(dated_client):
    html = dated_client.get(
        "/profile?start=2024-01-01&end=2024-12-31"
    ).get_data(as_text=True)
    assert "Empty User" in html and "empty@example.com" in html
    assert "Member since" in html
