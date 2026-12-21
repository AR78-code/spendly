"""Tests for Step 06: date filter on the profile page.

Written from .claude/specs/06-date-filter-profile-page.md. Every range test
uses expenses with fixed dates inserted for the "Empty User" fixture account,
so results never depend on today's date (the demo seed is relative to today).

Fixed dataset (EMPTY USER):

    date        category   amount   description
    2025-01-08  Food        100.00  Before range lunch
    2025-01-10  Transport   200.00  Start boundary cab      <- range start
    2025-01-14  Food        300.00  Mid range groceries
    2025-01-17  Bills       450.00  Mid range internet
    2025-01-20  Shopping    700.00  End boundary jacket     <- range end
    2025-01-25  Health     1000.00  After range dentist

    All time            : total 2750.00, count 6, top Health
    2025-01-10..01-20   : total 1650.00, count 4, top Shopping
    from 2025-01-14     : total 2450.00, count 4, top Health
    up to 2025-01-14    : total  600.00, count 3, top Food
"""

import re
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse

import pytest

from database.db import get_db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
)


# ------------------------------------------------------------------ #
# Test data                                                           #
# ------------------------------------------------------------------ #

EMPTY_EMAIL = "empty@example.com"
EMPTY_PASSWORD = "password123"

RANGE_START = "2025-01-10"
RANGE_END = "2025-01-20"
MID_DATE = "2025-01-14"

EXPENSES = [
    ("2025-01-08", "Food", 100.00, "Before range lunch"),
    ("2025-01-10", "Transport", 200.00, "Start boundary cab"),
    ("2025-01-14", "Food", 300.00, "Mid range groceries"),
    ("2025-01-17", "Bills", 450.00, "Mid range internet"),
    ("2025-01-20", "Shopping", 700.00, "End boundary jacket"),
    ("2025-01-25", "Health", 1000.00, "After range dentist"),
]

ALL_DESCRIPTIONS = {e[3] for e in EXPENSES}
IN_RANGE_DESCRIPTIONS = {
    "Start boundary cab",
    "Mid range groceries",
    "Mid range internet",
    "End boundary jacket",
}
OUT_OF_RANGE_DESCRIPTIONS = ALL_DESCRIPTIONS - IN_RANGE_DESCRIPTIONS

# Marker expense belonging to the demo user, dated inside the test range.
DEMO_LEAK_DESCRIPTION = "Demo user private expense"


def insert_expenses(user_id, rows):
    """Insert (date, category, amount, description) rows for user_id."""
    conn = get_db()
    try:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(user_id, amount, cat, d, desc) for d, cat, amount, desc in rows],
        )
        conn.commit()
    finally:
        conn.close()


def count_expenses(user_id=None):
    conn = get_db()
    try:
        if user_id is None:
            return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        return conn.execute(
            "SELECT COUNT(*) FROM expenses WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
    finally:
        conn.close()


def snapshot_expenses():
    conn = get_db()
    try:
        return [
            tuple(row)
            for row in conn.execute(
                "SELECT id, user_id, amount, category, date, description "
                "FROM expenses ORDER BY id"
            ).fetchall()
        ]
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# HTML helpers (stdlib only)                                          #
# ------------------------------------------------------------------ #

class _PageParser(HTMLParser):
    """Collects visible text, <input> attributes and <a> links with text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text_parts = []
        self.inputs = []
        self.links = []
        self._open_link = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "input":
            self.inputs.append(attrs)
        elif tag == "a":
            self._open_link = {"attrs": attrs, "text": ""}

    def handle_startendtag(self, tag, attrs):
        if tag == "input":
            self.inputs.append(dict(attrs))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a" and self._open_link is not None:
            self._open_link["text"] = " ".join(self._open_link["text"].split())
            self.links.append(self._open_link)
            self._open_link = None

    def handle_data(self, data):
        if self._skip:
            return
        self.text_parts.append(data)
        if self._open_link is not None:
            self._open_link["text"] += data


def parse_page(response):
    parser = _PageParser()
    parser.feed(response.get_data(as_text=True))
    text = " ".join(" ".join(parser.text_parts).split())
    return text, parser.inputs, parser.links


def input_value(inputs, name):
    for attrs in inputs:
        if attrs.get("name") == name:
            return attrs.get("value") or ""
    raise AssertionError(f"No <input name={name!r}> found on the page")


def find_link(links, label):
    for link in links:
        if link["text"] == label:
            return link
    raise AssertionError(
        f"No link with text {label!r}; found {[l['text'] for l in links]}"
    )


def link_query(link):
    return {k: v[0] for k, v in parse_qs(urlparse(link["attrs"]["href"]).query).items()}


def assert_transaction_count(text, n):
    assert re.search(rf"Transactions\s+{n}\b", text), (
        f"Expected transaction count {n} in stats; page text: {text[:600]}"
    )


def assert_top_category(text, name):
    assert re.search(rf"Top category\s+{re.escape(name)}(?!\w)", text), (
        f"Expected top category {name!r}; page text: {text[:600]}"
    )


# ------------------------------------------------------------------ #
# Fixtures                                                            #
# ------------------------------------------------------------------ #

@pytest.fixture
def seeded_user_id(empty_user_id):
    """The 'Empty User' account loaded with the fixed-date dataset."""
    insert_expenses(empty_user_id, EXPENSES)
    return empty_user_id


@pytest.fixture
def demo_with_marker(demo_user_id):
    """Give the demo user an expense dated inside the test range."""
    insert_expenses(
        demo_user_id, [(MID_DATE, "Food", 9999.00, DEMO_LEAK_DESCRIPTION)]
    )
    return demo_user_id


@pytest.fixture
def seeded_client(client, seeded_user_id):
    """A client signed in as the user who owns the fixed-date dataset."""
    resp = client.post(
        "/login", data={"email": EMPTY_EMAIL, "password": EMPTY_PASSWORD}
    )
    assert resp.status_code == 302, "Login as the seeded test user failed"
    return client


@pytest.fixture
def empty_client(client, empty_user_id):
    """A client signed in as a user with no expenses at all."""
    resp = client.post(
        "/login", data={"email": EMPTY_EMAIL, "password": EMPTY_PASSWORD}
    )
    assert resp.status_code == 302, "Login as the empty test user failed"
    return client


# ------------------------------------------------------------------ #
# Unit tests: query helpers                                           #
# ------------------------------------------------------------------ #

class TestRecentTransactionsFilter:
    def test_range_returns_only_expenses_inside_inclusive_bounds(self, seeded_user_id):
        rows = get_recent_transactions(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        descs = {r["description"] for r in rows}
        assert descs == IN_RANGE_DESCRIPTIONS, f"Unexpected rows: {descs}"
        dates = {r["date"] for r in rows}
        assert RANGE_START in dates, "Start bound must be inclusive"
        assert RANGE_END in dates, "End bound must be inclusive"

    def test_range_results_are_newest_first(self, seeded_user_id):
        rows = get_recent_transactions(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        dates = [r["date"] for r in rows]
        assert dates == sorted(dates, reverse=True), "Expected newest first"

    def test_only_start_date_bounds_lower_side(self, seeded_user_id):
        rows = get_recent_transactions(seeded_user_id, start_date=MID_DATE)
        dates = sorted(r["date"] for r in rows)
        assert dates == ["2025-01-14", "2025-01-17", "2025-01-20", "2025-01-25"]

    def test_only_end_date_bounds_upper_side(self, seeded_user_id):
        rows = get_recent_transactions(seeded_user_id, end_date=MID_DATE)
        dates = sorted(r["date"] for r in rows)
        assert dates == ["2025-01-08", "2025-01-10", "2025-01-14"]

    def test_single_day_range_includes_that_day(self, seeded_user_id):
        rows = get_recent_transactions(
            seeded_user_id, start_date=MID_DATE, end_date=MID_DATE
        )
        assert [r["description"] for r in rows] == ["Mid range groceries"]

    def test_limit_still_applies_within_range(self, seeded_user_id):
        rows = get_recent_transactions(
            seeded_user_id, limit=2, start_date=RANGE_START, end_date=RANGE_END
        )
        assert [r["date"] for r in rows] == ["2025-01-20", "2025-01-17"]

    def test_no_date_args_returns_all_expenses(self, seeded_user_id):
        rows = get_recent_transactions(seeded_user_id)
        assert {r["description"] for r in rows} == ALL_DESCRIPTIONS
        assert rows == get_recent_transactions(
            seeded_user_id, start_date=None, end_date=None
        ), "Explicit None bounds must equal the unfiltered call"

    def test_default_limit_is_still_ten(self, seeded_user_id):
        extra = [(f"2024-06-{d:02d}", "Other", 10.0, f"Extra {d}") for d in range(1, 11)]
        insert_expenses(seeded_user_id, extra)
        assert len(get_recent_transactions(seeded_user_id)) == 10

    def test_empty_range_returns_empty_list(self, seeded_user_id):
        rows = get_recent_transactions(
            seeded_user_id, start_date="2020-01-01", end_date="2020-12-31"
        )
        assert rows == []

    def test_range_never_returns_other_users_expenses(self, seeded_user_id, demo_with_marker):
        rows = get_recent_transactions(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert DEMO_LEAK_DESCRIPTION not in {r["description"] for r in rows}
        assert len(rows) == 4


class TestSummaryStatsFilter:
    def test_range_totals_count_and_top_category(self, seeded_user_id):
        stats = get_summary_stats(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert stats["total_spent"] == pytest.approx(1650.00)
        assert stats["transaction_count"] == 4
        assert stats["top_category"] == "Shopping", (
            "Top category must be computed over the filtered set only"
        )

    def test_only_start_date(self, seeded_user_id):
        stats = get_summary_stats(seeded_user_id, start_date=MID_DATE)
        assert stats["total_spent"] == pytest.approx(2450.00)
        assert stats["transaction_count"] == 4
        assert stats["top_category"] == "Health"

    def test_only_end_date(self, seeded_user_id):
        stats = get_summary_stats(seeded_user_id, end_date=MID_DATE)
        assert stats["total_spent"] == pytest.approx(600.00)
        assert stats["transaction_count"] == 3
        assert stats["top_category"] == "Food"

    def test_no_date_args_is_all_time(self, seeded_user_id):
        stats = get_summary_stats(seeded_user_id)
        assert stats["total_spent"] == pytest.approx(2750.00)
        assert stats["transaction_count"] == 6
        assert stats["top_category"] == "Health"
        assert stats == get_summary_stats(seeded_user_id, start_date=None, end_date=None)

    def test_empty_range_returns_zeroes_and_dash(self, seeded_user_id):
        stats = get_summary_stats(
            seeded_user_id, start_date="2020-01-01", end_date="2020-12-31"
        )
        assert stats["total_spent"] == 0
        assert stats["transaction_count"] == 0
        assert stats["top_category"] == "—"

    def test_range_never_counts_other_users_expenses(self, seeded_user_id, demo_with_marker):
        stats = get_summary_stats(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert stats["total_spent"] == pytest.approx(1650.00)
        assert stats["transaction_count"] == 4


class TestCategoryBreakdownFilter:
    def test_range_only_includes_categories_in_range(self, seeded_user_id):
        rows = get_category_breakdown(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert [r["name"] for r in rows] == ["Shopping", "Bills", "Food", "Transport"]
        amounts = {r["name"]: r["amount"] for r in rows}
        assert amounts["Food"] == pytest.approx(300.00), (
            "Food outside the range (2025-01-08) must not be counted"
        )
        assert amounts["Transport"] == pytest.approx(200.00)
        assert amounts["Shopping"] == pytest.approx(700.00)

    def test_filtered_pct_values_sum_to_exactly_100(self, seeded_user_id):
        rows = get_category_breakdown(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert sum(r["pct"] for r in rows) == 100

    @pytest.mark.parametrize(
        "start,end",
        [(MID_DATE, None), (None, MID_DATE), (RANGE_START, RANGE_END), (MID_DATE, MID_DATE)],
    )
    def test_pct_sums_to_100_for_various_ranges(self, seeded_user_id, start, end):
        rows = get_category_breakdown(seeded_user_id, start_date=start, end_date=end)
        assert rows, "Expected a non-empty breakdown"
        assert sum(r["pct"] for r in rows) == 100

    def test_only_start_date(self, seeded_user_id):
        rows = get_category_breakdown(seeded_user_id, start_date=MID_DATE)
        assert {r["name"] for r in rows} == {"Food", "Bills", "Shopping", "Health"}
        food = next(r for r in rows if r["name"] == "Food")
        assert food["amount"] == pytest.approx(300.00)

    def test_only_end_date(self, seeded_user_id):
        rows = get_category_breakdown(seeded_user_id, end_date=MID_DATE)
        assert [r["name"] for r in rows] == ["Food", "Transport"]
        assert rows[0]["amount"] == pytest.approx(400.00)

    def test_no_date_args_is_all_time(self, seeded_user_id):
        rows = get_category_breakdown(seeded_user_id)
        assert rows[0]["name"] == "Health"
        assert sum(r["amount"] for r in rows) == pytest.approx(2750.00)
        assert sum(r["pct"] for r in rows) == 100
        assert rows == get_category_breakdown(seeded_user_id, start_date=None, end_date=None)

    def test_empty_range_returns_empty_list(self, seeded_user_id):
        assert get_category_breakdown(
            seeded_user_id, start_date="2020-01-01", end_date="2020-12-31"
        ) == []

    def test_range_never_includes_other_users_expenses(self, seeded_user_id, demo_with_marker):
        rows = get_category_breakdown(
            seeded_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert sum(r["amount"] for r in rows) == pytest.approx(1650.00)


class TestQueryHelpersSideEffects:
    def test_filtered_queries_do_not_modify_data(self, seeded_user_id, demo_with_marker):
        before = snapshot_expenses()
        get_recent_transactions(seeded_user_id, start_date=RANGE_START, end_date=RANGE_END)
        get_summary_stats(seeded_user_id, start_date=RANGE_START, end_date=RANGE_END)
        get_category_breakdown(seeded_user_id, start_date=RANGE_START, end_date=RANGE_END)
        assert snapshot_expenses() == before, "Read-only helpers must not change data"

    def test_demo_user_range_excludes_test_user_expenses(self, seeded_user_id, demo_user_id):
        rows = get_recent_transactions(
            demo_user_id, start_date=RANGE_START, end_date=RANGE_END
        )
        assert rows == [], "Demo user has no expenses in Jan 2025"
        stats = get_summary_stats(demo_user_id, start_date=RANGE_START, end_date=RANGE_END)
        assert stats["transaction_count"] == 0


# ------------------------------------------------------------------ #
# Route tests: GET /profile with a date filter                        #
# ------------------------------------------------------------------ #

class TestProfileFilterAuth:
    def test_signed_out_with_range_redirects_to_login(self, client):
        resp = client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_signed_out_with_invalid_dates_still_redirects(self, client):
        resp = client.get("/profile?start=abc&end=2026-02-30")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


class TestProfileFilterValidRange:
    def test_valid_range_shows_filtered_total_and_count(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        assert resp.status_code == 200
        text, _, _ = parse_page(resp)
        assert "₹1,650.00" in text, "Expected filtered total"
        assert "₹2,750.00" not in text, "All-time total must not be shown"
        assert_transaction_count(text, 4)
        assert_top_category(text, "Shopping")

    def test_valid_range_lists_only_in_range_transactions(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        text, _, _ = parse_page(resp)
        for desc in IN_RANGE_DESCRIPTIONS:
            assert desc in text, f"Expected in-range expense {desc!r}"
        for desc in OUT_OF_RANGE_DESCRIPTIONS:
            assert desc not in text, f"Out-of-range expense {desc!r} leaked"

    def test_valid_range_breakdown_excludes_out_of_range_categories(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        text, _, _ = parse_page(resp)
        assert "Health" not in text, "Health is only outside the range"

    def test_valid_range_prefills_date_inputs(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        _, inputs, _ = parse_page(resp)
        assert input_value(inputs, "start") == RANGE_START
        assert input_value(inputs, "end") == RANGE_END
        types = {a.get("name"): a.get("type") for a in inputs}
        assert types.get("start") == "date" and types.get("end") == "date"

    def test_valid_range_shows_range_line(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        text, _, _ = parse_page(resp)
        assert "Showing 10 Jan 2025 – 20 Jan 2025" in text

    def test_only_start_filters_from_that_date(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={MID_DATE}")
        assert resp.status_code == 200
        text, inputs, _ = parse_page(resp)
        assert "₹2,450.00" in text
        assert_transaction_count(text, 4)
        assert "Before range lunch" not in text
        assert "After range dentist" in text
        assert "Showing from 14 Jan 2025" in text
        assert input_value(inputs, "start") == MID_DATE
        assert input_value(inputs, "end") == ""

    def test_only_end_filters_up_to_that_date(self, seeded_client):
        resp = seeded_client.get(f"/profile?end={MID_DATE}")
        assert resp.status_code == 200
        text, inputs, _ = parse_page(resp)
        assert "₹600.00" in text
        assert_transaction_count(text, 3)
        assert "After range dentist" not in text
        assert "Before range lunch" in text
        assert "Showing up to 14 Jan 2025" in text
        assert input_value(inputs, "start") == ""
        assert input_value(inputs, "end") == MID_DATE

    def test_header_card_unaffected_by_filter(self, seeded_client):
        resp = seeded_client.get("/profile?start=2020-01-01&end=2020-01-02")
        text, _, _ = parse_page(resp)
        assert "Empty User" in text
        assert EMPTY_EMAIL in text
        assert "Member since" in text

    def test_filtered_page_does_not_modify_data(self, seeded_client):
        before = snapshot_expenses()
        seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        assert snapshot_expenses() == before

    def test_filtered_page_never_shows_other_users_expenses(self, seeded_client, demo_with_marker):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        text, _, _ = parse_page(resp)
        assert DEMO_LEAK_DESCRIPTION not in text
        assert "₹9,999.00" not in text
        assert "₹1,650.00" in text


class TestProfileFilterNoFilter:
    def test_no_params_shows_all_time(self, seeded_client):
        resp = seeded_client.get("/profile")
        assert resp.status_code == 200
        text, inputs, _ = parse_page(resp)
        assert "₹2,750.00" in text
        assert_transaction_count(text, 6)
        assert_top_category(text, "Health")
        assert "Showing all time" in text
        assert input_value(inputs, "start") == ""
        assert input_value(inputs, "end") == ""

    def test_empty_params_same_as_no_filter(self, seeded_client):
        resp = seeded_client.get("/profile?start=&end=")
        assert resp.status_code == 200
        text, inputs, _ = parse_page(resp)
        assert "₹2,750.00" in text
        assert_transaction_count(text, 6)
        assert "Showing all time" in text
        assert "Invalid date ignored." not in text, "Empty values are not invalid"
        assert input_value(inputs, "start") == ""
        assert input_value(inputs, "end") == ""

    def test_demo_user_unfiltered_page_still_renders_filter_bar(self, logged_in_client, demo_user_id):
        resp = logged_in_client.get("/profile")
        assert resp.status_code == 200
        text, inputs, _ = parse_page(resp)
        stats = get_summary_stats(demo_user_id)
        assert "₹{:,.2f}".format(stats["total_spent"]) in text, (
            "Unfiltered demo total must match the all-time query"
        )
        names = {a.get("name") for a in inputs}
        assert {"start", "end"} <= names
        assert "Apply" in text


class TestProfileFilterInvalidInput:
    @pytest.mark.parametrize(
        "query",
        [
            "start=2026-02-30",
            "start=abc",
            "end=abc",
            "start=2025-13-01",
            "end=2025-02-29",
            "start=2025/01/10",
            # URL-encoded SQL injection attempt: start=2025-01-10' OR '1'='1
            "start=2025-01-10%27%20OR%20%271%27%3D%271",
        ],
    )
    def test_invalid_date_ignored_shows_all_time_and_message(self, seeded_client, query):
        resp = seeded_client.get(f"/profile?{query}")
        assert resp.status_code == 200, "Invalid dates must never cause an error page"
        text, _, _ = parse_page(resp)
        assert "Invalid date ignored." in text
        assert "₹2,750.00" in text, "All-time data expected when the date is ignored"
        assert_transaction_count(text, 6)

    def test_invalid_start_with_valid_end_still_applies_end(self, seeded_client):
        resp = seeded_client.get(f"/profile?start=abc&end={MID_DATE}")
        assert resp.status_code == 200
        text, inputs, _ = parse_page(resp)
        assert "Invalid date ignored." in text
        assert "₹600.00" in text, "Valid end bound should still filter"
        assert input_value(inputs, "start") == ""
        assert input_value(inputs, "end") == MID_DATE

    def test_invalid_date_not_prefilled(self, seeded_client):
        resp = seeded_client.get("/profile?start=2026-02-30")
        _, inputs, _ = parse_page(resp)
        assert input_value(inputs, "start") == "", "Only valid values are pre-filled"

    def test_start_after_end_shows_all_time_and_ordering_message(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_END}&end={RANGE_START}")
        assert resp.status_code == 200
        text, _, _ = parse_page(resp)
        assert "Start date must be on or before end date." in text
        assert "₹2,750.00" in text
        assert_transaction_count(text, 6)
        assert "Showing all time" in text

    def test_start_equal_to_end_is_valid_single_day(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={MID_DATE}&end={MID_DATE}")
        assert resp.status_code == 200
        text, _, _ = parse_page(resp)
        assert "Start date must be on or before end date." not in text
        assert "₹300.00" in text
        assert_transaction_count(text, 1)

    def test_valid_range_shows_no_error_message(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        text, _, _ = parse_page(resp)
        assert "Invalid date ignored." not in text
        assert "Start date must be on or before end date." not in text


class TestProfileFilterEmptyStates:
    def test_range_with_no_matches_shows_period_empty_state(self, seeded_client):
        resp = seeded_client.get("/profile?start=2020-01-01&end=2020-12-31")
        assert resp.status_code == 200
        text, _, _ = parse_page(resp)
        assert text.count("No expenses in this period") >= 2, (
            "Both the transactions and breakdown empty states should say so"
        )
        assert "No expenses yet" not in text
        assert "₹0.00" in text
        assert_transaction_count(text, 0)
        assert_top_category(text, "—")

    def test_user_without_expenses_unfiltered_keeps_original_empty_state(self, empty_client):
        resp = empty_client.get("/profile")
        assert resp.status_code == 200
        text, _, _ = parse_page(resp)
        assert "No expenses yet" in text
        assert "No expenses in this period" not in text


class TestProfileFilterPresets:
    def test_page_contains_three_preset_links(self, seeded_client):
        resp = seeded_client.get("/profile")
        _, _, links = parse_page(resp)
        for label in ("This month", "Last 30 days", "All time"):
            link = find_link(links, label)
            assert urlparse(link["attrs"]["href"]).path == "/profile"

    def test_this_month_preset_range(self, seeded_client):
        today = date.today()
        resp = seeded_client.get("/profile")
        _, _, links = parse_page(resp)
        q = link_query(find_link(links, "This month"))
        assert q.get("start") == today.replace(day=1).isoformat()
        assert q.get("end") == today.isoformat()

    def test_last_30_days_preset_range(self, seeded_client):
        today = date.today()
        resp = seeded_client.get("/profile")
        _, _, links = parse_page(resp)
        q = link_query(find_link(links, "Last 30 days"))
        assert q.get("start") == (today - timedelta(days=29)).isoformat()
        assert q.get("end") == today.isoformat()

    def test_all_time_preset_has_no_date_params(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        _, _, links = parse_page(resp)
        q = link_query(find_link(links, "All time"))
        assert not q.get("start") and not q.get("end")

    def test_all_time_preset_active_when_unfiltered(self, seeded_client):
        resp = seeded_client.get("/profile")
        _, _, links = parse_page(resp)
        assert find_link(links, "All time")["attrs"].get("aria-current") == "true"
        assert find_link(links, "This month")["attrs"].get("aria-current") != "true"
        assert find_link(links, "Last 30 days")["attrs"].get("aria-current") != "true"

    def test_this_month_preset_active_when_its_range_applied(self, seeded_client):
        today = date.today()
        start = today.replace(day=1).isoformat()
        resp = seeded_client.get(f"/profile?start={start}&end={today.isoformat()}")
        _, _, links = parse_page(resp)
        assert find_link(links, "This month")["attrs"].get("aria-current") == "true"
        assert find_link(links, "All time")["attrs"].get("aria-current") != "true"

    def test_last_30_days_preset_active_when_its_range_applied(self, seeded_client):
        today = date.today()
        start = (today - timedelta(days=29)).isoformat()
        resp = seeded_client.get(f"/profile?start={start}&end={today.isoformat()}")
        _, _, links = parse_page(resp)
        assert find_link(links, "Last 30 days")["attrs"].get("aria-current") == "true"
        assert find_link(links, "All time")["attrs"].get("aria-current") != "true"

    def test_no_preset_active_for_custom_range(self, seeded_client):
        resp = seeded_client.get(f"/profile?start={RANGE_START}&end={RANGE_END}")
        _, _, links = parse_page(resp)
        for label in ("This month", "Last 30 days", "All time"):
            assert find_link(links, label)["attrs"].get("aria-current") != "true", (
                f"{label} must not be active for a custom range"
            )

    def test_this_month_preset_link_shows_current_month_demo_expenses(self, logged_in_client, demo_user_id):
        today = date.today()
        start = today.replace(day=1).isoformat()
        resp = logged_in_client.get(f"/profile?start={start}&end={today.isoformat()}")
        assert resp.status_code == 200
        text, _, _ = parse_page(resp)
        stats = get_summary_stats(demo_user_id, start_date=start, end_date=today.isoformat())
        assert stats["transaction_count"] > 0, "Demo seed is within the current month"
        assert "₹{:,.2f}".format(stats["total_spent"]) in text
