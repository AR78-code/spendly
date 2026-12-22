"""Tests for Step 08: edit expense.

Written from .claude/specs/08-edit-expense.md, describing what the feature
should do. The conftest points the app at a temporary database and reseeds it
before every test, so every test starts with the demo user's 8 seeded
expenses and nothing else.

Expense ids are looked up by description rather than hardcoded, and "today"
and "tomorrow" are always computed with date.today().
"""

import html
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import urlparse

import pytest
from flask import url_for

from database.db import CATEGORIES, create_expense, get_db, update_expense
from database.queries import (
    get_category_breakdown,
    get_expense,
    get_recent_transactions,
    get_summary_stats,
)


# ------------------------------------------------------------------ #
# Constants                                                           #
# ------------------------------------------------------------------ #

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
EMPTY_EMAIL = "empty@example.com"
EMPTY_PASSWORD = "password123"

# A seeded demo expense: 450.00, Food, "Groceries for the week".
DEMO_DESCRIPTION = "Groceries for the week"
DEMO_AMOUNT = 450.00
DEMO_CATEGORY = "Food"
DEMO_EXPENSE_COUNT = 8

AMOUNT_ERROR = "Enter an amount greater than 0, with at most 2 decimal places."
CATEGORY_ERROR = "Choose a category from the list."
DATE_ERROR = "Enter a valid date."
FUTURE_ERROR = "The date can't be in the future."
DESCRIPTION_ERROR = "Description must be 200 characters or fewer."
ALL_ERRORS = [
    AMOUNT_ERROR,
    CATEGORY_ERROR,
    DATE_ERROR,
    FUTURE_ERROR,
    DESCRIPTION_ERROR,
]

UPDATED_FLASH = "Expense updated."
ADDED_FLASH = "Expense added."

MISSING = object()  # marker: leave the field out of the POST entirely
TOMORROW = "TOMORROW"  # marker: replaced with tomorrow's date at run time


def today_iso():
    return date.today().isoformat()


def tomorrow_iso():
    return (date.today() + timedelta(days=1)).isoformat()


def edit_form(**overrides):
    """A valid edit form whose values differ from the seeded expense."""
    form = {
        "amount": "999.99",
        "category": "Health",
        "date": "2025-06-15",
        "description": "Edited note",
    }
    form.update(overrides)
    return form


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

class FormParser(HTMLParser):
    """Collect form controls, forms, links, buttons and the title from a page."""

    def __init__(self):
        super().__init__()
        self.inputs = {}      # name -> attrs dict
        self.selects = {}     # name -> {"attrs", "options": [attrs], "selected": value}
        self.forms = []       # attrs dicts
        self.links = []       # (href, text, attrs)
        self.buttons = []     # (attrs, text)
        self.title = ""
        self._select = None
        self._option = None
        self._link = None
        self._button = None
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and "name" in a:
            self.inputs[a["name"]] = a
        elif tag == "select" and "name" in a:
            self._select = a["name"]
            self.selects[self._select] = {"attrs": a, "options": [], "selected": None}
        elif tag == "option" and self._select is not None:
            a["_text"] = ""
            self._option = a
            self.selects[self._select]["options"].append(a)
            if "selected" in a:
                self.selects[self._select]["selected"] = a.get("value")
        elif tag == "form":
            self.forms.append(a)
        elif tag == "a":
            self._link = [a.get("href"), "", a]
        elif tag == "button":
            self._button = [a, ""]
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "option":
            self._option = None
        elif tag == "a" and self._link is not None:
            href, text, attrs = self._link
            self.links.append((href, " ".join(text.split()), attrs))
            self._link = None
        elif tag == "button" and self._button is not None:
            attrs, text = self._button
            self.buttons.append((attrs, " ".join(text.split())))
            self._button = None
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._option is not None:
            self._option["_text"] += data
        if self._link is not None:
            self._link[1] += data
        if self._button is not None:
            self._button[1] += data
        if self._in_title:
            self.title += data


def parse(resp):
    parser = FormParser()
    parser.feed(resp.get_data(as_text=True))
    return parser


def page_text(resp):
    """Response body with HTML entities decoded (e.g. &#39; -> ')."""
    return html.unescape(resp.get_data(as_text=True))


def form_values(resp):
    """The values the expense form currently shows, keyed by field name."""
    p = parse(resp)
    return {
        "amount": p.inputs.get("amount", {}).get("value", ""),
        "category": (p.selects.get("category") or {}).get("selected"),
        "date": p.inputs.get("date", {}).get("value", ""),
        "description": p.inputs.get("description", {}).get("value", ""),
    }


def posting_forms(resp, action):
    """Forms on the page with method=post and the given action."""
    return [
        f for f in parse(resp).forms
        if (f.get("method") or "").lower() == "post" and f.get("action") == action
    ]


def submit_labels(resp):
    return [text for attrs, text in parse(resp).buttons
            if (attrs.get("type") or "submit").lower() == "submit"]


def path_of(location):
    return urlparse(location).path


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


def expense_by_id(expense_id):
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
    finally:
        conn.close()


def snapshot(expense_id):
    """The editable columns plus owner of one expense row, for comparisons."""
    row = expense_by_id(expense_id)
    assert row is not None, f"Expense {expense_id} should exist"
    return (
        row["user_id"],
        row["amount"],
        row["category"],
        row["date"],
        row["description"],
    )


def expense_id_by_description(user_id, description):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id FROM expenses WHERE user_id = ? AND description = ?",
            (user_id, description),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None, f"Expected a seeded expense {description!r}"
    return row["id"]


def unused_expense_id():
    conn = get_db()
    try:
        highest = conn.execute("SELECT COALESCE(MAX(id), 0) FROM expenses").fetchone()[0]
    finally:
        conn.close()
    return highest + 1000


def login(client, email, password):
    resp = client.post("/login", data={"email": email, "password": password})
    assert resp.status_code == 302, f"Login as {email} should succeed"
    return client


def resolve(value):
    return tomorrow_iso() if value == TOMORROW else value


@pytest.fixture
def urls(app):
    with app.test_request_context():
        return {
            "add": url_for("add_expense"),
            "profile": url_for("profile"),
            "login": url_for("login"),
            "logout": url_for("logout"),
            "delete": url_for("delete_expense", id=1),
        }


@pytest.fixture
def edit_url(app):
    """Build the edit URL for an expense id with url_for."""
    def build(expense_id):
        with app.test_request_context():
            return url_for("edit_expense", id=expense_id)
    return build


@pytest.fixture
def demo_expense_id(demo_user_id):
    """Id of the demo user's seeded 'Groceries for the week' expense."""
    return expense_id_by_description(demo_user_id, DEMO_DESCRIPTION)


@pytest.fixture
def empty_client(client, empty_user_id):
    """A client signed in as the user who starts with no expenses."""
    return login(client, EMPTY_EMAIL, EMPTY_PASSWORD)


# ------------------------------------------------------------------ #
# get_expense() unit tests                                            #
# ------------------------------------------------------------------ #

class TestGetExpense:
    def test_get_expense_returns_expense_for_owner(self, demo_user_id, demo_expense_id):
        expense = get_expense(demo_expense_id, demo_user_id)
        assert expense is not None, "Owner should get their expense"
        assert expense["id"] == demo_expense_id
        assert isinstance(expense["amount"], float), "amount should be a float"
        assert expense["amount"] == pytest.approx(DEMO_AMOUNT)
        assert expense["category"] == DEMO_CATEGORY
        assert expense["date"] == expense_by_id(demo_expense_id)["date"]
        assert expense["description"] == DEMO_DESCRIPTION

    def test_get_expense_returns_none_for_another_user(
        self, demo_expense_id, empty_user_id
    ):
        assert get_expense(demo_expense_id, empty_user_id) is None, (
            "Another user's expense must not be returned"
        )

    def test_get_expense_returns_none_for_missing_id(self, demo_user_id):
        assert get_expense(unused_expense_id(), demo_user_id) is None

    def test_get_expense_null_description_is_none(self, empty_user_id):
        new_id = create_expense(empty_user_id, 10.0, "Other", "2025-01-01", None)
        assert get_expense(new_id, empty_user_id)["description"] is None


# ------------------------------------------------------------------ #
# update_expense() unit tests                                         #
# ------------------------------------------------------------------ #

class TestUpdateExpense:
    def test_update_expense_changes_row_and_returns_true(
        self, demo_user_id, demo_expense_id
    ):
        result = update_expense(
            demo_expense_id, demo_user_id, 77.25, "Transport", "2025-02-03", "Taxi"
        )
        assert result is True, "Updating an owned expense should return True"
        assert snapshot(demo_expense_id) == (
            demo_user_id, pytest.approx(77.25), "Transport", "2025-02-03", "Taxi"
        )

    def test_update_expense_does_not_touch_other_rows(
        self, demo_user_id, demo_expense_id
    ):
        conn = get_db()
        try:
            others_before = conn.execute(
                "SELECT * FROM expenses WHERE id != ? ORDER BY id", (demo_expense_id,)
            ).fetchall()
        finally:
            conn.close()
        update_expense(demo_expense_id, demo_user_id, 1.0, "Other", "2025-01-01", None)
        conn = get_db()
        try:
            others_after = conn.execute(
                "SELECT * FROM expenses WHERE id != ? ORDER BY id", (demo_expense_id,)
            ).fetchall()
        finally:
            conn.close()
        assert [tuple(r) for r in others_after] == [tuple(r) for r in others_before]

    def test_update_expense_for_another_user_returns_false_and_changes_nothing(
        self, demo_expense_id, empty_user_id
    ):
        before = snapshot(demo_expense_id)
        result = update_expense(
            demo_expense_id, empty_user_id, 1.0, "Other", "2025-01-01", "Hijacked"
        )
        assert result is False, "Updating someone else's expense should return False"
        assert snapshot(demo_expense_id) == before, "Row must be unchanged"

    def test_update_expense_missing_id_returns_false(self, demo_user_id):
        before = count_expenses()
        result = update_expense(
            unused_expense_id(), demo_user_id, 1.0, "Other", "2025-01-01", None
        )
        assert result is False
        assert count_expenses() == before, "No row may be inserted"

    def test_update_expense_none_description_stores_null(
        self, demo_user_id, demo_expense_id
    ):
        assert update_expense(
            demo_expense_id, demo_user_id, 450.0, "Food", "2025-01-01", None
        ) is True
        assert expense_by_id(demo_expense_id)["description"] is None


# ------------------------------------------------------------------ #
# get_recent_transactions() includes id                               #
# ------------------------------------------------------------------ #

class TestRecentTransactionsId:
    def test_recent_transactions_include_id(self, demo_user_id):
        recent = get_recent_transactions(demo_user_id)
        assert recent, "Demo user should have recent transactions"
        for expense in recent:
            assert "id" in expense, "Each recent transaction should include its id"
            row = expense_by_id(expense["id"])
            assert row is not None, "id should match a real expense"
            assert row["user_id"] == demo_user_id
            assert row["description"] == expense["description"]

    def test_recent_transaction_ids_are_distinct(self, demo_user_id):
        ids = [e["id"] for e in get_recent_transactions(demo_user_id)]
        assert len(ids) == len(set(ids))


# ------------------------------------------------------------------ #
# Auth guards                                                         #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_get_signed_out_redirects_to_login(
        self, client, urls, edit_url, demo_expense_id
    ):
        before = snapshot(demo_expense_id)
        resp = client.get(edit_url(demo_expense_id))
        assert resp.status_code == 302, "Signed-out GET should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        assert snapshot(demo_expense_id) == before

    def test_post_signed_out_redirects_to_login_and_changes_nothing(
        self, client, urls, edit_url, demo_expense_id
    ):
        before = snapshot(demo_expense_id)
        resp = client.post(edit_url(demo_expense_id), data=edit_form())
        assert resp.status_code == 302, "Signed-out POST should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        assert snapshot(demo_expense_id) == before, "Row must be unchanged when signed out"

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_session_for_deleted_user_is_cleared_and_redirected(
        self, client, urls, edit_url, empty_user_id, demo_expense_id, method
    ):
        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        conn = get_db()
        try:
            conn.execute("DELETE FROM users WHERE id = ?", (empty_user_id,))
            conn.commit()
        finally:
            conn.close()
        before = snapshot(demo_expense_id)

        if method == "get":
            resp = client.get(edit_url(demo_expense_id))
        else:
            resp = client.post(edit_url(demo_expense_id), data=edit_form())

        assert resp.status_code == 302, "Stale session should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "Stale session should be cleared"
        assert snapshot(demo_expense_id) == before


# ------------------------------------------------------------------ #
# GET: pre-filled form                                                #
# ------------------------------------------------------------------ #

class TestEditForm:
    def test_get_own_expense_returns_200(self, logged_in_client, edit_url, demo_expense_id):
        resp = logged_in_client.get(edit_url(demo_expense_id))
        assert resp.status_code == 200

    def test_get_prefills_current_values(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        stored_date = expense_by_id(demo_expense_id)["date"]
        values = form_values(logged_in_client.get(edit_url(demo_expense_id)))
        assert values["amount"] == "450.00", "Amount should be shown with 2 decimals"
        assert values["category"] == DEMO_CATEGORY, "Stored category should be selected"
        assert values["date"] == stored_date, "Stored date should be shown"
        assert values["description"] == DEMO_DESCRIPTION

    def test_get_selects_exactly_one_category(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        p = parse(logged_in_client.get(edit_url(demo_expense_id)))
        selected = [o.get("value") for o in p.selects["category"]["options"]
                    if "selected" in o]
        assert selected == [DEMO_CATEGORY], f"Only {DEMO_CATEGORY} should be selected"

    def test_get_lists_every_category(self, logged_in_client, edit_url, demo_expense_id):
        p = parse(logged_in_client.get(edit_url(demo_expense_id)))
        values = [o.get("value") for o in p.selects["category"]["options"]]
        for category in CATEGORIES:
            assert category in values, f"Missing category option {category!r}"

    def test_get_shows_edit_title_and_save_button(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        resp = logged_in_client.get(edit_url(demo_expense_id))
        assert "Edit expense" in page_text(resp), "Expected the 'Edit expense' heading"
        assert "Edit expense" in parse(resp).title, "<title> should say 'Edit expense'"
        assert "Save changes" in submit_labels(resp), "Expected a 'Save changes' button"
        assert "Add expense" not in submit_labels(resp), "Add button must not appear"

    def test_get_form_posts_to_same_edit_url(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        url = edit_url(demo_expense_id)
        resp = logged_in_client.get(url)
        assert posting_forms(resp, url), f"Expected <form method='post' action='{url}'>"

    def test_get_has_cancel_link_to_profile(
        self, logged_in_client, urls, edit_url, demo_expense_id
    ):
        p = parse(logged_in_client.get(edit_url(demo_expense_id)))
        assert any(
            href == urls["profile"] and "Cancel" in text for href, text, _ in p.links
        ), "Expected a 'Cancel' link back to /profile"

    def test_get_shows_no_error(self, logged_in_client, edit_url, demo_expense_id):
        resp = logged_in_client.get(edit_url(demo_expense_id))
        text = page_text(resp)
        for message in ALL_ERRORS:
            assert message not in text, f"Unexpected error on GET: {message}"
        assert "aria-invalid" not in resp.get_data(as_text=True)

    @pytest.mark.parametrize(
        "stored, shown",
        [
            (250.5, "250.50"),
            (100.0, "100.00"),
            (0.1, "0.10"),
            (12.34, "12.34"),
            (10000000.0, "10000000.00"),
        ],
    )
    def test_get_amount_shown_with_two_decimals(
        self, client, edit_url, empty_user_id, stored, shown
    ):
        new_id = create_expense(empty_user_id, stored, "Food", "2025-01-01", "x")
        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        values = form_values(client.get(edit_url(new_id)))
        assert values["amount"] == shown, f"{stored} should be shown as {shown}"

    def test_get_null_description_shows_empty_field(
        self, client, edit_url, empty_user_id
    ):
        new_id = create_expense(empty_user_id, 10.0, "Bills", "2025-01-01", None)
        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        resp = client.get(edit_url(new_id))
        assert resp.status_code == 200
        assert form_values(resp)["description"] == "", "NULL description should be empty"
        assert 'value="None"' not in resp.get_data(as_text=True), "None must not leak"

    def test_get_prefilled_form_resubmits_unchanged(
        self, logged_in_client, urls, edit_url, demo_expense_id
    ):
        before = snapshot(demo_expense_id)
        url = edit_url(demo_expense_id)
        values = form_values(logged_in_client.get(url))
        resp = logged_in_client.post(url, data=values)
        assert resp.status_code == 302, "Pre-filled values should re-validate unchanged"
        assert path_of(resp.headers["Location"]) == urls["profile"]
        assert snapshot(demo_expense_id) == before


# ------------------------------------------------------------------ #
# 404: missing or foreign expense                                     #
# ------------------------------------------------------------------ #

class TestNotFound:
    def test_get_missing_id_returns_404(self, logged_in_client, edit_url):
        resp = logged_in_client.get(edit_url(unused_expense_id()))
        assert resp.status_code == 404

    def test_post_missing_id_returns_404_and_inserts_nothing(
        self, logged_in_client, edit_url
    ):
        before = count_expenses()
        resp = logged_in_client.post(edit_url(unused_expense_id()), data=edit_form())
        assert resp.status_code == 404
        assert count_expenses() == before

    def test_get_another_users_expense_returns_404(
        self, empty_client, edit_url, demo_expense_id
    ):
        resp = empty_client.get(edit_url(demo_expense_id))
        assert resp.status_code == 404, "Another user's expense must look missing"
        assert DEMO_DESCRIPTION not in page_text(resp), "Must not leak the expense"

    def test_post_another_users_expense_returns_404_and_changes_nothing(
        self, empty_client, edit_url, demo_expense_id, empty_user_id
    ):
        before = snapshot(demo_expense_id)
        resp = empty_client.post(edit_url(demo_expense_id), data=edit_form())
        assert resp.status_code == 404
        assert snapshot(demo_expense_id) == before, "Foreign row must be unchanged"
        assert count_expenses(empty_user_id) == 0

    @pytest.mark.parametrize(
        "overrides",
        [
            {"amount": "0"},
            {"category": "Groceries"},
            {"date": TOMORROW},
            {"description": "x" * 201},
        ],
    )
    def test_invalid_post_to_another_users_expense_is_404_not_400(
        self, empty_client, edit_url, demo_expense_id, overrides
    ):
        before = snapshot(demo_expense_id)
        form = edit_form(**{k: resolve(v) for k, v in overrides.items()})
        resp = empty_client.post(edit_url(demo_expense_id), data=form)
        assert resp.status_code == 404, "Ownership is checked before validation"
        assert snapshot(demo_expense_id) == before

    def test_demo_user_cannot_edit_other_users_expense(
        self, logged_in_client, edit_url, empty_user_id
    ):
        other_id = create_expense(empty_user_id, 42.0, "Other", "2025-01-01", "Private")
        before = snapshot(other_id)
        assert logged_in_client.get(edit_url(other_id)).status_code == 404
        resp = logged_in_client.post(edit_url(other_id), data=edit_form())
        assert resp.status_code == 404
        assert snapshot(other_id) == before

    def test_missing_and_foreign_ids_look_identical(
        self, empty_client, edit_url, demo_expense_id
    ):
        foreign = empty_client.get(edit_url(demo_expense_id))
        missing = empty_client.get(edit_url(unused_expense_id()))
        assert foreign.status_code == missing.status_code == 404
        assert foreign.get_data() == missing.get_data(), (
            "A foreign id must be indistinguishable from a missing one"
        )


# ------------------------------------------------------------------ #
# Valid POST                                                          #
# ------------------------------------------------------------------ #

class TestEditSuccess:
    def test_valid_post_redirects_to_profile(
        self, logged_in_client, urls, edit_url, demo_expense_id
    ):
        resp = logged_in_client.post(edit_url(demo_expense_id), data=edit_form())
        assert resp.status_code == 302
        assert path_of(resp.headers["Location"]) == urls["profile"]

    def test_valid_post_updates_row(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        logged_in_client.post(edit_url(demo_expense_id), data=edit_form())
        assert snapshot(demo_expense_id) == (
            demo_user_id, pytest.approx(999.99), "Health", "2025-06-15", "Edited note"
        )

    def test_valid_post_does_not_change_count(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        before = count_expenses(demo_user_id)
        logged_in_client.post(edit_url(demo_expense_id), data=edit_form())
        assert count_expenses(demo_user_id) == before, "Editing must not add or remove rows"

    def test_valid_post_changes_only_that_expense(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        other_ids = [
            e["id"] for e in get_recent_transactions(demo_user_id)
            if e["id"] != demo_expense_id
        ]
        before = {i: snapshot(i) for i in other_ids}
        logged_in_client.post(edit_url(demo_expense_id), data=edit_form())
        assert {i: snapshot(i) for i in other_ids} == before

    def test_profile_shows_flash_and_new_values(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        stats_before = get_summary_stats(demo_user_id)
        resp = logged_in_client.post(
            edit_url(demo_expense_id),
            data=edit_form(amount="999.99", description="Unique edited 8x",
                           date=today_iso()),
            follow_redirects=True,
        )
        assert resp.status_code == 200
        text = page_text(resp)
        assert UPDATED_FLASH in text, "Profile should flash 'Expense updated.'"
        assert "Unique edited 8x" in text, "New description should be listed"
        assert "₹999.99" in text, "New amount should be listed"
        assert DEMO_DESCRIPTION not in text, "Old description should be gone"

        expected_total = "₹{:,.2f}".format(
            stats_before["total_spent"] - DEMO_AMOUNT + 999.99
        )
        assert expected_total in text, f"Total should update to {expected_total}"

        stats_after = get_summary_stats(demo_user_id)
        assert stats_after["transaction_count"] == stats_before["transaction_count"], (
            "Transaction count must be unchanged"
        )
        assert stats_after["total_spent"] == pytest.approx(
            stats_before["total_spent"] - DEMO_AMOUNT + 999.99
        )

    def test_category_breakdown_reflects_change(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        def by_name():
            return {r["name"]: r["amount"] for r in get_category_breakdown(demo_user_id)}

        before = by_name()
        logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(amount="100", category="Health")
        )
        after = by_name()
        assert after.get("Food", 0) == pytest.approx(before["Food"] - DEMO_AMOUNT)
        assert after["Health"] == pytest.approx(before["Health"] + 100)

    def test_saving_with_no_changes_still_flashes(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        before = snapshot(demo_expense_id)
        form = {
            "amount": "450.00",
            "category": DEMO_CATEGORY,
            "date": before[3],
            "description": DEMO_DESCRIPTION,
        }
        resp = logged_in_client.post(
            edit_url(demo_expense_id), data=form, follow_redirects=True
        )
        assert resp.status_code == 200
        assert UPDATED_FLASH in page_text(resp)
        assert snapshot(demo_expense_id) == before

    def test_flash_shown_only_once(self, logged_in_client, urls, edit_url, demo_expense_id):
        logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(), follow_redirects=True
        )
        resp = logged_in_client.get(urls["profile"])
        assert UPDATED_FLASH not in page_text(resp), "Flash should not persist"

    def test_description_is_trimmed(self, logged_in_client, edit_url, demo_expense_id):
        logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(description="   Trimmed   ")
        )
        assert expense_by_id(demo_expense_id)["description"] == "Trimmed"

    @pytest.mark.parametrize("description", ["", "    ", MISSING])
    def test_empty_description_stored_as_null(
        self, logged_in_client, edit_url, demo_expense_id, description
    ):
        form = edit_form()
        if description is MISSING:
            del form["description"]
        else:
            form["description"] = description
        resp = logged_in_client.post(edit_url(demo_expense_id), data=form)
        assert resp.status_code == 302, "Description is optional"
        assert expense_by_id(demo_expense_id)["description"] is None

    def test_cleared_description_shows_category_on_profile(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        url = edit_url(demo_expense_id)
        resp = logged_in_client.post(
            url, data=edit_form(category="Shopping", description=""),
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert UPDATED_FLASH in page_text(resp)
        edit_links = [
            attrs for href, _, attrs in parse(resp).links if href == url
        ]
        assert edit_links, "The edited expense should still have an edit link"
        assert edit_links[0].get("aria-label") == "Edit Shopping", (
            "An empty description should fall back to the category"
        )

    def test_description_of_exactly_200_chars_accepted(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        description = "d" * 200
        resp = logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(description=description)
        )
        assert resp.status_code == 302
        assert expense_by_id(demo_expense_id)["description"] == description

    def test_today_date_accepted(self, logged_in_client, edit_url, demo_expense_id):
        resp = logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(date=today_iso())
        )
        assert resp.status_code == 302
        assert expense_by_id(demo_expense_id)["date"] == today_iso()

    def test_sql_like_description_stored_literally(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        nasty = "'); DROP TABLE expenses; --"
        resp = logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(description=nasty)
        )
        assert resp.status_code == 302
        assert expense_by_id(demo_expense_id)["description"] == nasty
        assert count_expenses() == DEMO_EXPENSE_COUNT, "expenses table must survive"

    def test_forged_user_id_is_ignored(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id, empty_user_id
    ):
        form = edit_form()
        form["user_id"] = str(empty_user_id)
        resp = logged_in_client.post(edit_url(demo_expense_id), data=form)
        assert resp.status_code == 302
        row = expense_by_id(demo_expense_id)
        assert row["user_id"] == demo_user_id, "Form user_id must not change the owner"
        assert row["description"] == "Edited note"
        assert count_expenses(empty_user_id) == 0

    def test_forged_id_field_is_ignored(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        other_id = expense_id_by_description(demo_user_id, "Movie tickets")
        other_before = snapshot(other_id)
        form = edit_form()
        form["id"] = str(other_id)
        resp = logged_in_client.post(edit_url(demo_expense_id), data=form)
        assert resp.status_code == 302
        assert expense_by_id(demo_expense_id)["description"] == "Edited note", (
            "The expense in the URL should be updated"
        )
        assert snapshot(other_id) == other_before, "Form id must be ignored"


# ------------------------------------------------------------------ #
# Validation errors                                                   #
# ------------------------------------------------------------------ #

INVALID_CASES = [
    # (field, submitted value, expected error)
    ("amount", "0", AMOUNT_ERROR),
    ("amount", "abc", AMOUNT_ERROR),
    ("amount", "12.345", AMOUNT_ERROR),
    ("amount", "", AMOUNT_ERROR),
    ("amount", MISSING, AMOUNT_ERROR),
    ("amount", "-5", AMOUNT_ERROR),
    ("amount", "10000000.01", AMOUNT_ERROR),
    ("amount", "1e3", AMOUNT_ERROR),
    ("category", "Groceries", CATEGORY_ERROR),
    ("category", "", CATEGORY_ERROR),
    ("date", TOMORROW, FUTURE_ERROR),
    ("date", "2026-02-30", DATE_ERROR),
    ("date", "abc", DATE_ERROR),
    ("date", "", DATE_ERROR),
    ("description", "x" * 201, DESCRIPTION_ERROR),
]


def _case_id(case):
    field, value, _ = case
    if value is MISSING:
        shown = "missing"
    elif value == "":
        shown = "empty"
    elif len(value) > 20:
        shown = f"{len(value)}chars"
    else:
        shown = value
    return f"{field}-{shown}"


class TestValidation:
    @pytest.mark.parametrize(
        "field, value, message", INVALID_CASES, ids=[_case_id(c) for c in INVALID_CASES]
    )
    def test_invalid_input_returns_400_with_error_and_leaves_row(
        self, logged_in_client, edit_url, demo_expense_id, field, value, message
    ):
        form = edit_form()
        if value is MISSING:
            del form[field]
        else:
            form[field] = resolve(value)
        before = snapshot(demo_expense_id)
        url = edit_url(demo_expense_id)

        resp = logged_in_client.post(url, data=form)

        assert resp.status_code == 400, f"Invalid {field} should give 400"
        text = page_text(resp)
        assert message in text, f"Expected error {message!r}"
        for other in ALL_ERRORS:
            if other != message:
                assert other not in text, f"Only one error expected, saw {other!r}"
        assert snapshot(demo_expense_id) == before, "Row must be unchanged"
        assert posting_forms(resp, url), "Re-rendered form must still post to the edit URL"
        assert "Save changes" in submit_labels(resp), "Still the edit form"

        shown = form_values(resp)
        for other_field in ("amount", "category", "date", "description"):
            if other_field == field:
                continue
            assert shown[other_field] == form[other_field], (
                f"{other_field} should keep the submitted value, not the stored one"
            )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("amount", "0"),
            ("amount", "abc"),
            ("amount", "12.345"),
            ("date", "2026-02-30"),
            ("date", TOMORROW),
            ("description", "y" * 201),
        ],
    )
    def test_invalid_field_itself_keeps_submitted_value(
        self, logged_in_client, edit_url, demo_expense_id, field, value
    ):
        value = resolve(value)
        resp = logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(**{field: value})
        )
        assert resp.status_code == 400
        assert form_values(resp)[field] == value, (
            f"After a failed POST the {field} field should keep its value"
        )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("amount", "0"),
            ("category", "Groceries"),
            ("date", "abc"),
            ("description", "x" * 201),
        ],
    )
    def test_only_the_invalid_field_is_marked(
        self, logged_in_client, edit_url, demo_expense_id, field, value
    ):
        resp = logged_in_client.post(
            edit_url(demo_expense_id), data=edit_form(**{field: value})
        )
        page = parse(resp)
        selects = {name: sel["attrs"] for name, sel in page.selects.items()}
        controls = {**page.inputs, **selects}
        for name in ("amount", "category", "date", "description"):
            if name == field:
                assert controls[name].get("aria-invalid") == "true"
            else:
                assert "aria-invalid" not in controls[name]

    @pytest.mark.parametrize(
        "overrides, message",
        [
            ({"amount": "0", "category": "Groceries"}, AMOUNT_ERROR),
            ({"category": "Groceries", "date": "abc"}, CATEGORY_ERROR),
            ({"date": "abc", "description": "z" * 201}, DATE_ERROR),
            ({"date": TOMORROW, "description": "z" * 201}, FUTURE_ERROR),
        ],
    )
    def test_validation_stops_at_first_error_in_order(
        self, logged_in_client, edit_url, demo_expense_id, overrides, message
    ):
        form = edit_form(**{k: resolve(v) for k, v in overrides.items()})
        resp = logged_in_client.post(edit_url(demo_expense_id), data=form)
        assert resp.status_code == 400
        text = page_text(resp)
        assert message in text, f"Expected first error {message!r}"
        for other in ALL_ERRORS:
            if other != message:
                assert other not in text, f"Should stop at first error, saw {other!r}"

    def test_invalid_post_does_not_flash_on_profile(
        self, logged_in_client, urls, edit_url, demo_expense_id
    ):
        logged_in_client.post(edit_url(demo_expense_id), data=edit_form(amount="abc"))
        resp = logged_in_client.get(urls["profile"])
        assert UPDATED_FLASH not in page_text(resp)


# ------------------------------------------------------------------ #
# Profile edit links                                                  #
# ------------------------------------------------------------------ #

class TestProfileEditLinks:
    def test_profile_has_edit_link_for_each_recent_transaction(
        self, logged_in_client, urls, edit_url, demo_user_id
    ):
        resp = logged_in_client.get(urls["profile"])
        assert resp.status_code == 200
        edit_links = [
            (href, text, attrs) for href, text, attrs in parse(resp).links
            if "pf-tx-edit" in (attrs.get("class") or "").split()
        ]
        recent = get_recent_transactions(demo_user_id)
        assert len(edit_links) == len(recent) == DEMO_EXPENSE_COUNT, (
            "Expected one edit link per recent transaction"
        )
        assert sorted(href for href, _, _ in edit_links) == sorted(
            edit_url(e["id"]) for e in recent
        ), "Each edit link should point at its own expense"
        for _, text, _ in edit_links:
            assert text == "Edit", "Edit link text should be 'Edit'"

    def test_edit_link_has_accessible_label_naming_expense(
        self, logged_in_client, urls, edit_url, demo_expense_id
    ):
        resp = logged_in_client.get(urls["profile"])
        url = edit_url(demo_expense_id)
        labels = [attrs.get("aria-label") for href, _, attrs in parse(resp).links
                  if href == url]
        assert labels == [f"Edit {DEMO_DESCRIPTION}"]

    def test_edit_link_opens_prefilled_form(
        self, logged_in_client, urls, demo_expense_id
    ):
        resp = logged_in_client.get(urls["profile"])
        hrefs = [href for href, _, attrs in parse(resp).links
                 if "pf-tx-edit" in (attrs.get("class") or "").split()]
        assert hrefs, "Expected edit links"
        for href in hrefs:
            form_resp = logged_in_client.get(href)
            assert form_resp.status_code == 200, f"{href} should open the edit form"
            assert "Save changes" in submit_labels(form_resp)

    def test_empty_profile_has_no_edit_links(self, empty_client, urls):
        resp = empty_client.get(urls["profile"])
        edit_links = [attrs for _, _, attrs in parse(resp).links
                      if "pf-tx-edit" in (attrs.get("class") or "").split()]
        assert edit_links == []


# ------------------------------------------------------------------ #
# Regressions                                                         #
# ------------------------------------------------------------------ #

class TestRegressions:
    def test_add_expense_get_still_works(self, logged_in_client, urls):
        resp = logged_in_client.get(urls["add"])
        assert resp.status_code == 200
        assert "Add expense" in page_text(resp), "Expected the 'Add expense' title"
        assert "Add expense" in parse(resp).title
        assert "Add expense" in submit_labels(resp), "Add form button should be unchanged"
        assert "Save changes" not in submit_labels(resp)
        assert posting_forms(resp, urls["add"]), "Add form should post to /expenses/add"
        values = form_values(resp)
        assert values["amount"] == ""
        assert values["date"] == today_iso()

    def test_add_expense_post_still_works(self, logged_in_client, urls, demo_user_id):
        before = count_expenses(demo_user_id)
        resp = logged_in_client.post(
            urls["add"],
            data={"amount": "12.50", "category": "Food", "date": today_iso(),
                  "description": "Regression snack"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert ADDED_FLASH in page_text(resp)
        assert UPDATED_FLASH not in page_text(resp)
        assert count_expenses(demo_user_id) == before + 1

    def test_add_expense_invalid_post_still_posts_to_add(self, logged_in_client, urls):
        resp = logged_in_client.post(
            urls["add"],
            data={"amount": "0", "category": "Food", "date": today_iso()},
        )
        assert resp.status_code == 400
        assert AMOUNT_ERROR in page_text(resp)
        assert posting_forms(resp, urls["add"])

    def test_delete_route_get_only_confirms(self, logged_in_client, urls, demo_user_id):
        # Delete was a placeholder until Step 9; GET must still change nothing.
        resp = logged_in_client.get(urls["delete"])
        assert resp.status_code == 200
        assert "Delete expense" in resp.get_data(as_text=True)
        assert get_expense(1, demo_user_id) is not None
