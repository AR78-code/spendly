"""Tests for Step 09: delete expense.

Written from .claude/specs/09-delete-expense.md, describing what the feature
should do. The conftest points the app at a temporary database and reseeds it
before every test, so every test starts with the demo user's 8 seeded
expenses and nothing else.

Expense ids are looked up by description rather than hardcoded. Expenses whose
rendering is checked exactly (amount, date) are created by the test itself so
the expected text does not depend on today's date.
"""

import html
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlparse

import pytest
from flask import url_for

import app as app_module
import database.db as db_module
from database.db import create_expense, delete_expense, get_db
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

# The only seeded Transport expense.
TRANSPORT_DESCRIPTION = "Auto rickshaw to work"

DELETED_FLASH = "Expense deleted."
ADDED_FLASH = "Expense added."
UPDATED_FLASH = "Expense updated."
DELETE_TITLE = "Delete expense"
DELETE_SUBTITLE = "This can't be undone."
EDIT_DELETE_LINK_TEXT = "Delete this expense"
EMPTY_STATE_LINK = "Add your first expense"


def today_iso():
    return date.today().isoformat()


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

class PageParser(HTMLParser):
    """Collect forms, links, buttons and the title from a page."""

    def __init__(self):
        super().__init__()
        self.forms = []       # attrs dicts
        self.links = []       # (href, text, attrs)
        self.buttons = []     # (attrs, text)
        self.title = ""
        self._link = None
        self._button = None
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.forms.append(a)
        elif tag == "a":
            self._link = [a.get("href"), "", a]
        elif tag == "button":
            self._button = [a, ""]
        elif tag == "input" and (a.get("type") or "").lower() == "submit":
            self.buttons.append((a, a.get("value") or ""))
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "a" and self._link is not None:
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
        if self._link is not None:
            self._link[1] += data
        if self._button is not None:
            self._button[1] += data
        if self._in_title:
            self.title += data


def parse(resp):
    parser = PageParser()
    parser.feed(resp.get_data(as_text=True))
    return parser


def page_text(resp):
    """Response body with HTML entities decoded (e.g. &#39; -> ')."""
    return html.unescape(resp.get_data(as_text=True))


def posting_forms(resp, action):
    """Forms on the page with method=post and the given action."""
    return [
        f for f in parse(resp).forms
        if (f.get("method") or "").lower() == "post" and f.get("action") == action
    ]


def submit_labels(resp):
    return [text for attrs, text in parse(resp).buttons
            if (attrs.get("type") or "submit").lower() == "submit"]


def links_with_class(resp, css_class):
    return [
        (href, text, attrs) for href, text, attrs in parse(resp).links
        if css_class in (attrs.get("class") or "").split()
    ]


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


def all_rows():
    conn = get_db()
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT * FROM expenses ORDER BY id"
        ).fetchall()]
    finally:
        conn.close()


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


def expense_ids_for(user_id):
    conn = get_db()
    try:
        return [r["id"] for r in conn.execute(
            "SELECT id FROM expenses WHERE user_id = ? ORDER BY id", (user_id,)
        ).fetchall()]
    finally:
        conn.close()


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


@pytest.fixture
def urls(app):
    with app.test_request_context():
        return {
            "add": url_for("add_expense"),
            "profile": url_for("profile"),
            "login": url_for("login"),
        }


@pytest.fixture
def delete_url(app):
    """Build the delete URL for an expense id with url_for."""
    def build(expense_id):
        with app.test_request_context():
            return url_for("delete_expense", id=expense_id)
    return build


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
# delete_expense() unit tests                                         #
# ------------------------------------------------------------------ #

class TestDeleteExpenseHelper:
    def test_delete_expense_removes_owners_row_and_returns_true(
        self, demo_user_id, demo_expense_id
    ):
        result = delete_expense(demo_expense_id, demo_user_id)
        assert result is True, "Deleting an owned expense should return True"
        assert expense_by_id(demo_expense_id) is None, "Row should be gone"
        assert count_expenses(demo_user_id) == DEMO_EXPENSE_COUNT - 1

    def test_delete_expense_for_another_user_returns_false_and_keeps_row(
        self, demo_expense_id, empty_user_id
    ):
        before = all_rows()
        result = delete_expense(demo_expense_id, empty_user_id)
        assert result is False, "Deleting someone else's expense should return False"
        assert expense_by_id(demo_expense_id) is not None, "Foreign row must survive"
        assert all_rows() == before, "No row may change"

    def test_delete_expense_missing_id_returns_false(self, demo_user_id):
        before = all_rows()
        assert delete_expense(unused_expense_id(), demo_user_id) is False
        assert all_rows() == before

    def test_delete_expense_twice_returns_false_second_time(
        self, demo_user_id, demo_expense_id
    ):
        assert delete_expense(demo_expense_id, demo_user_id) is True
        assert delete_expense(demo_expense_id, demo_user_id) is False

    def test_delete_expense_leaves_other_rows_untouched(
        self, demo_user_id, demo_expense_id, empty_user_id
    ):
        create_expense(empty_user_id, 42.0, "Other", "2025-01-01", "Other user's row")
        expected = [r for r in all_rows() if r[0] != demo_expense_id]
        delete_expense(demo_expense_id, demo_user_id)
        assert all_rows() == expected, "Only the deleted row may disappear"


# ------------------------------------------------------------------ #
# Auth guards                                                         #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize("method", ["get", "post"])
    def test_signed_out_redirects_to_login_and_keeps_row(
        self, client, urls, delete_url, demo_expense_id, method
    ):
        before = all_rows()
        resp = getattr(client, method)(delete_url(demo_expense_id))
        assert resp.status_code == 302, f"Signed-out {method.upper()} should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        assert all_rows() == before, "Nothing may be deleted when signed out"

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_signed_out_missing_id_still_redirects_to_login(
        self, client, urls, delete_url, method
    ):
        resp = getattr(client, method)(delete_url(unused_expense_id()))
        assert resp.status_code == 302, "Auth is checked before the expense lookup"
        assert path_of(resp.headers["Location"]) == urls["login"]

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_session_for_deleted_user_is_cleared_and_redirected(
        self, client, urls, delete_url, empty_user_id, demo_expense_id, method
    ):
        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        conn = get_db()
        try:
            conn.execute("DELETE FROM users WHERE id = ?", (empty_user_id,))
            conn.commit()
        finally:
            conn.close()
        before = all_rows()

        resp = getattr(client, method)(delete_url(demo_expense_id))

        assert resp.status_code == 302, "Stale session should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "Stale session should be cleared"
        assert all_rows() == before


# ------------------------------------------------------------------ #
# GET: confirmation page                                              #
# ------------------------------------------------------------------ #

class TestConfirmationPage:
    def test_get_own_expense_returns_200_and_deletes_nothing(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        before = all_rows()
        resp = logged_in_client.get(delete_url(demo_expense_id))
        assert resp.status_code == 200
        assert all_rows() == before, "GET must never change data"

    def test_get_shows_title_subtitle_and_page_title(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        resp = logged_in_client.get(delete_url(demo_expense_id))
        text = page_text(resp)
        assert DELETE_TITLE in text, "Expected the 'Delete expense' heading"
        assert DELETE_TITLE in parse(resp).title, "<title> should say 'Delete expense'"
        assert DELETE_SUBTITLE in text, "Expected the 'This can't be undone.' subtitle"
        assert "Step 9" not in text, "Placeholder text must be gone"

    def test_get_shows_expense_summary(self, empty_client, delete_url, empty_user_id):
        new_id = create_expense(
            empty_user_id, 1234.5, "Bills", "2025-12-21", "Internet router"
        )
        resp = empty_client.get(delete_url(new_id))
        assert resp.status_code == 200
        text = page_text(resp)
        assert "Internet router" in text, "Description should be shown"
        assert "₹1,234.50" in text, "Amount should be formatted as ₹1,234.50"
        assert "Bills" in text, "Category should be shown"
        assert "21 Dec 2025" in text, "Date should go through display_date"

    def test_get_seeded_demo_expense_shows_its_details(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        text = page_text(logged_in_client.get(delete_url(demo_expense_id)))
        assert DEMO_DESCRIPTION in text
        assert "₹450.00" in text
        assert DEMO_CATEGORY in text

    def test_get_null_description_shows_category(
        self, empty_client, delete_url, empty_user_id
    ):
        new_id = create_expense(empty_user_id, 75.0, "Entertainment", "2025-03-21", None)
        resp = empty_client.get(delete_url(new_id))
        assert resp.status_code == 200
        text = page_text(resp)
        assert "Entertainment" in text, "Category should stand in for the description"
        assert "None" not in text, "A NULL description must not render as 'None'"

    def test_get_form_posts_to_same_delete_url(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        url = delete_url(demo_expense_id)
        resp = logged_in_client.get(url)
        assert posting_forms(resp, url), f"Expected <form method='post' action='{url}'>"

    def test_get_has_delete_submit_button(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        resp = logged_in_client.get(delete_url(demo_expense_id))
        assert DELETE_TITLE in submit_labels(resp), "Expected a 'Delete expense' button"

    def test_get_has_cancel_link_to_profile(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        p = parse(logged_in_client.get(delete_url(demo_expense_id)))
        assert any(
            href == urls["profile"] and "Cancel" in text for href, text, _ in p.links
        ), "Expected a 'Cancel' link back to /profile"

    def test_cancel_returns_to_profile_with_expense_still_there(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        logged_in_client.get(delete_url(demo_expense_id))
        resp = logged_in_client.get(urls["profile"])
        assert resp.status_code == 200
        text = page_text(resp)
        assert DEMO_DESCRIPTION in text, "Expense must still be listed after Cancel"
        assert DELETED_FLASH not in text, "Viewing the confirmation must not flash"
        assert expense_by_id(demo_expense_id) is not None

    def test_repeated_gets_change_nothing(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        before = all_rows()
        for _ in range(3):
            assert logged_in_client.get(delete_url(demo_expense_id)).status_code == 200
        assert all_rows() == before


# ------------------------------------------------------------------ #
# POST: deletion                                                      #
# ------------------------------------------------------------------ #

class TestDeleteSuccess:
    def test_post_redirects_to_profile(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        resp = logged_in_client.post(delete_url(demo_expense_id))
        assert resp.status_code == 302
        assert path_of(resp.headers["Location"]) == urls["profile"]

    def test_post_removes_the_row(
        self, logged_in_client, delete_url, demo_expense_id, demo_user_id
    ):
        logged_in_client.post(delete_url(demo_expense_id))
        assert expense_by_id(demo_expense_id) is None, "Row should be removed"
        assert get_expense(demo_expense_id, demo_user_id) is None
        assert count_expenses(demo_user_id) == DEMO_EXPENSE_COUNT - 1

    def test_post_leaves_other_rows_untouched(
        self, logged_in_client, delete_url, demo_expense_id, empty_user_id
    ):
        create_expense(empty_user_id, 9.0, "Other", "2025-01-01", "Someone else's")
        expected = [r for r in all_rows() if r[0] != demo_expense_id]
        logged_in_client.post(delete_url(demo_expense_id))
        assert all_rows() == expected, "Only the targeted row may be deleted"

    def test_profile_shows_flash_and_updated_stats(
        self, logged_in_client, delete_url, demo_expense_id, demo_user_id
    ):
        stats_before = get_summary_stats(demo_user_id)
        resp = logged_in_client.post(
            delete_url(demo_expense_id), follow_redirects=True
        )
        assert resp.status_code == 200
        text = page_text(resp)
        assert DELETED_FLASH in text, "Profile should flash 'Expense deleted.'"
        assert DEMO_DESCRIPTION not in text, "Deleted expense should not be listed"

        expected_total = stats_before["total_spent"] - DEMO_AMOUNT
        assert "₹{:,.2f}".format(expected_total) in text, (
            "Total on the profile should drop by the deleted amount"
        )

        stats_after = get_summary_stats(demo_user_id)
        assert stats_after["transaction_count"] == stats_before["transaction_count"] - 1
        assert stats_after["total_spent"] == pytest.approx(expected_total)

    def test_recent_transactions_no_longer_include_deleted(
        self, logged_in_client, delete_url, demo_expense_id, demo_user_id
    ):
        logged_in_client.post(delete_url(demo_expense_id))
        ids = [e["id"] for e in get_recent_transactions(demo_user_id)]
        assert demo_expense_id not in ids
        assert len(ids) == DEMO_EXPENSE_COUNT - 1

    def test_category_breakdown_reflects_removal(
        self, logged_in_client, urls, delete_url, demo_user_id
    ):
        def by_name():
            return {r["name"]: r["amount"] for r in get_category_breakdown(demo_user_id)}

        before = by_name()
        transport_id = expense_id_by_description(demo_user_id, TRANSPORT_DESCRIPTION)
        logged_in_client.post(delete_url(transport_id))
        after = by_name()
        assert "Transport" in before
        assert "Transport" not in after, "A category with no expenses left should vanish"
        for name, amount in before.items():
            if name != "Transport":
                assert after[name] == pytest.approx(amount), f"{name} must be unchanged"

        resp = logged_in_client.get(urls["profile"])
        assert TRANSPORT_DESCRIPTION not in page_text(resp)

    def test_flash_shown_only_once(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        logged_in_client.post(delete_url(demo_expense_id), follow_redirects=True)
        resp = logged_in_client.get(urls["profile"])
        assert DELETED_FLASH not in page_text(resp), "Flash should not persist"

    def test_post_needs_no_form_fields(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        resp = logged_in_client.post(delete_url(demo_expense_id), data={})
        assert resp.status_code == 302, "An empty body is a valid delete"
        assert expense_by_id(demo_expense_id) is None

    def test_confirmation_form_submits_successfully(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        # Follow the page the user sees: GET the confirmation, POST its form.
        url = delete_url(demo_expense_id)
        forms = posting_forms(logged_in_client.get(url), url)
        assert forms, "Confirmation page should contain the delete form"
        resp = logged_in_client.post(forms[0]["action"], follow_redirects=True)
        assert resp.status_code == 200
        assert DELETED_FLASH in page_text(resp)
        assert expense_by_id(demo_expense_id) is None

    def test_forged_user_id_in_body_is_ignored(
        self, logged_in_client, delete_url, demo_expense_id, demo_user_id, empty_user_id
    ):
        other_id = create_expense(empty_user_id, 42.0, "Other", "2025-01-01", "Mine")
        other_rows_before = [r for r in all_rows() if r[1] == empty_user_id]
        resp = logged_in_client.post(
            delete_url(demo_expense_id), data={"user_id": str(empty_user_id)}
        )
        assert resp.status_code == 302
        assert expense_by_id(demo_expense_id) is None, "Own expense should be deleted"
        assert expense_by_id(other_id) is not None, "Other user's row must survive"
        assert [r for r in all_rows() if r[1] == empty_user_id] == other_rows_before

    def test_forged_id_in_body_is_ignored(
        self, logged_in_client, delete_url, demo_expense_id, demo_user_id
    ):
        other_id = expense_id_by_description(demo_user_id, "Movie tickets")
        resp = logged_in_client.post(
            delete_url(demo_expense_id), data={"id": str(other_id)}
        )
        assert resp.status_code == 302
        assert expense_by_id(demo_expense_id) is None, "The URL's expense is deleted"
        assert expense_by_id(other_id) is not None, "Body id must be ignored"

    def test_forged_user_id_cannot_delete_another_users_expense(
        self, empty_client, delete_url, demo_expense_id, demo_user_id
    ):
        before = all_rows()
        resp = empty_client.post(
            delete_url(demo_expense_id), data={"user_id": str(demo_user_id)}
        )
        assert resp.status_code == 404, "user_id must come from the session only"
        assert all_rows() == before


# ------------------------------------------------------------------ #
# Resubmission and races                                              #
# ------------------------------------------------------------------ #

class TestResubmission:
    def test_post_same_id_again_returns_404_without_flash(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        url = delete_url(demo_expense_id)
        first = logged_in_client.post(url, follow_redirects=True)
        assert DELETED_FLASH in page_text(first)

        before = all_rows()
        second = logged_in_client.post(url)
        assert second.status_code == 404, "Deleting an already-deleted expense is 404"
        assert all_rows() == before

        resp = logged_in_client.get(urls["profile"])
        assert DELETED_FLASH not in page_text(resp), "No false 'Expense deleted.' flash"

    def test_get_confirmation_after_delete_returns_404(
        self, logged_in_client, delete_url, demo_expense_id
    ):
        url = delete_url(demo_expense_id)
        logged_in_client.post(url)
        assert logged_in_client.get(url).status_code == 404

    def test_delete_reporting_no_row_returns_404_without_flash(
        self, logged_in_client, urls, delete_url, demo_expense_id, monkeypatch
    ):
        # Simulate the expense vanishing between the ownership check and the
        # delete (e.g. deleted in another tab): the helper reports no row.
        patched = False
        for name, value in list(vars(app_module).items()):
            if value is db_module.delete_expense:
                monkeypatch.setattr(app_module, name, lambda *a, **k: False)
                patched = True
        assert patched, "app.py should import the delete_expense helper from database.db"

        resp = logged_in_client.post(delete_url(demo_expense_id))
        assert resp.status_code == 404, "A delete that removed nothing must be 404"
        profile = logged_in_client.get(urls["profile"])
        assert DELETED_FLASH not in page_text(profile), "Must not flash a phantom delete"


# ------------------------------------------------------------------ #
# 404: missing or foreign expense                                     #
# ------------------------------------------------------------------ #

class TestNotFound:
    @pytest.mark.parametrize("method", ["get", "post"])
    def test_missing_id_returns_404(self, logged_in_client, delete_url, method):
        before = all_rows()
        resp = getattr(logged_in_client, method)(delete_url(unused_expense_id()))
        assert resp.status_code == 404
        assert all_rows() == before

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_another_users_expense_returns_404_and_keeps_row(
        self, empty_client, delete_url, demo_expense_id, method
    ):
        before = all_rows()
        resp = getattr(empty_client, method)(delete_url(demo_expense_id))
        assert resp.status_code == 404, "Another user's expense must look missing"
        assert DEMO_DESCRIPTION not in page_text(resp), "Must not leak the expense"
        assert all_rows() == before, "Foreign row must survive"

    def test_demo_user_cannot_delete_other_users_expense(
        self, logged_in_client, delete_url, empty_user_id
    ):
        other_id = create_expense(empty_user_id, 42.0, "Other", "2025-01-01", "Private")
        before = all_rows()
        assert logged_in_client.get(delete_url(other_id)).status_code == 404
        assert logged_in_client.post(delete_url(other_id)).status_code == 404
        assert all_rows() == before

    def test_foreign_post_does_not_flash(
        self, empty_client, urls, delete_url, demo_expense_id
    ):
        empty_client.post(delete_url(demo_expense_id))
        resp = empty_client.get(urls["profile"])
        assert DELETED_FLASH not in page_text(resp)

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_missing_and_foreign_ids_look_identical(
        self, empty_client, delete_url, demo_expense_id, method
    ):
        send = getattr(empty_client, method)
        foreign = send(delete_url(demo_expense_id))
        missing = send(delete_url(unused_expense_id()))
        assert foreign.status_code == missing.status_code == 404
        assert foreign.get_data() == missing.get_data(), (
            "A foreign id must be indistinguishable from a missing one"
        )


# ------------------------------------------------------------------ #
# Method restrictions                                                 #
# ------------------------------------------------------------------ #

class TestMethods:
    @pytest.mark.parametrize("method", ["put", "delete", "patch"])
    def test_other_methods_return_405_and_delete_nothing(
        self, logged_in_client, delete_url, demo_expense_id, method
    ):
        before = all_rows()
        resp = getattr(logged_in_client, method)(delete_url(demo_expense_id))
        assert resp.status_code == 405, f"{method.upper()} should not be allowed"
        assert all_rows() == before


# ------------------------------------------------------------------ #
# Empty state                                                         #
# ------------------------------------------------------------------ #

class TestEmptyState:
    def test_deleting_every_expense_shows_empty_state(
        self, logged_in_client, urls, delete_url, demo_user_id
    ):
        for expense_id in expense_ids_for(demo_user_id):
            resp = logged_in_client.post(delete_url(expense_id))
            assert resp.status_code == 302, f"Deleting {expense_id} should succeed"
        assert count_expenses(demo_user_id) == 0

        resp = logged_in_client.get(urls["profile"])
        assert resp.status_code == 200
        p = parse(resp)
        assert any(
            href == urls["add"] and EMPTY_STATE_LINK in text for href, text, _ in p.links
        ), "Expected the 'Add your first expense' empty-state link"
        assert links_with_class(resp, "pf-tx-delete") == []
        assert get_summary_stats(demo_user_id)["transaction_count"] == 0

    def test_deleting_last_expense_of_single_expense_user(
        self, empty_client, urls, delete_url, empty_user_id
    ):
        only_id = create_expense(empty_user_id, 10.0, "Food", today_iso(), "Only one")
        resp = empty_client.post(delete_url(only_id), follow_redirects=True)
        assert resp.status_code == 200
        text = page_text(resp)
        assert DELETED_FLASH in text
        assert EMPTY_STATE_LINK in text, "Profile should show the empty state"
        assert "Only one" not in text


# ------------------------------------------------------------------ #
# Profile delete links                                                #
# ------------------------------------------------------------------ #

class TestProfileDeleteLinks:
    def test_profile_has_delete_link_for_each_recent_transaction(
        self, logged_in_client, urls, delete_url, demo_user_id
    ):
        resp = logged_in_client.get(urls["profile"])
        assert resp.status_code == 200
        recent = get_recent_transactions(demo_user_id)
        delete_links = [
            (href, text, attrs) for href, text, attrs in parse(resp).links
            if href in {delete_url(e["id"]) for e in recent}
        ]
        assert len(delete_links) == len(recent) == DEMO_EXPENSE_COUNT, (
            "Expected one delete link per recent transaction"
        )
        assert sorted(href for href, _, _ in delete_links) == sorted(
            delete_url(e["id"]) for e in recent
        ), "Each delete link should point at its own expense"
        for _, text, _ in delete_links:
            assert text == "Delete", "Delete link text should be 'Delete'"

    def test_delete_link_has_accessible_label_naming_expense(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        resp = logged_in_client.get(urls["profile"])
        url = delete_url(demo_expense_id)
        labels = [attrs.get("aria-label") for href, _, attrs in parse(resp).links
                  if href == url]
        assert labels == [f"Delete {DEMO_DESCRIPTION}"]

    def test_delete_link_label_falls_back_to_category(
        self, empty_client, urls, delete_url, empty_user_id
    ):
        new_id = create_expense(empty_user_id, 30.0, "Health", today_iso(), None)
        resp = empty_client.get(urls["profile"])
        labels = [attrs.get("aria-label") for href, _, attrs in parse(resp).links
                  if href == delete_url(new_id)]
        assert labels == ["Delete Health"], "Empty description should use the category"

    def test_delete_link_sits_next_to_edit_link(
        self, logged_in_client, urls, delete_url, edit_url, demo_expense_id
    ):
        hrefs = [href for href, _, _ in parse(
            logged_in_client.get(urls["profile"])
        ).links]
        edit = edit_url(demo_expense_id)
        delete = delete_url(demo_expense_id)
        assert edit in hrefs and delete in hrefs
        assert hrefs.index(delete) == hrefs.index(edit) + 1, (
            "The Delete link should come right after the Edit link"
        )

    def test_delete_link_is_plain_link_not_form(
        self, logged_in_client, urls, delete_url, demo_expense_id
    ):
        resp = logged_in_client.get(urls["profile"])
        assert not posting_forms(resp, delete_url(demo_expense_id)), (
            "The profile must not POST deletes directly"
        )

    def test_delete_links_open_confirmation_pages(
        self, logged_in_client, urls, delete_url, demo_user_id
    ):
        before = all_rows()
        resp = logged_in_client.get(urls["profile"])
        targets = {delete_url(e["id"]) for e in get_recent_transactions(demo_user_id)}
        hrefs = [href for href, _, _ in parse(resp).links if href in targets]
        assert hrefs, "Expected delete links"
        for href in hrefs:
            page = logged_in_client.get(href)
            assert page.status_code == 200, f"{href} should open the confirmation"
            assert DELETE_TITLE in submit_labels(page)
        assert all_rows() == before, "Following delete links must not delete"

    def test_empty_profile_has_no_delete_links(self, empty_client, urls):
        resp = empty_client.get(urls["profile"])
        assert links_with_class(resp, "pf-tx-delete") == []
        assert not any(
            text == "Delete" for _, text, _ in parse(resp).links
        ), "No Delete links without expenses"


# ------------------------------------------------------------------ #
# Edit form delete link                                               #
# ------------------------------------------------------------------ #

class TestEditFormDeleteLink:
    def test_edit_form_has_delete_link_to_confirmation(
        self, logged_in_client, edit_url, delete_url, demo_expense_id
    ):
        resp = logged_in_client.get(edit_url(demo_expense_id))
        assert resp.status_code == 200
        matches = [href for href, text, _ in parse(resp).links
                   if EDIT_DELETE_LINK_TEXT in text]
        assert matches == [delete_url(demo_expense_id)], (
            "Edit form should link 'Delete this expense' to this expense's delete URL"
        )

    def test_edit_form_delete_link_kept_after_validation_error(
        self, logged_in_client, edit_url, delete_url, demo_expense_id
    ):
        resp = logged_in_client.post(
            edit_url(demo_expense_id),
            data={"amount": "0", "category": "Food", "date": "2025-01-01"},
        )
        assert resp.status_code == 400
        matches = [href for href, text, _ in parse(resp).links
                   if EDIT_DELETE_LINK_TEXT in text]
        assert matches == [delete_url(demo_expense_id)]

    def test_add_form_has_no_delete_link(self, logged_in_client, urls):
        resp = logged_in_client.get(urls["add"])
        assert resp.status_code == 200
        assert EDIT_DELETE_LINK_TEXT not in page_text(resp), (
            "The add form must not offer a delete link"
        )

    def test_add_form_has_no_delete_link_after_validation_error(
        self, logged_in_client, urls
    ):
        resp = logged_in_client.post(
            urls["add"], data={"amount": "0", "category": "Food", "date": today_iso()}
        )
        assert resp.status_code == 400
        assert EDIT_DELETE_LINK_TEXT not in page_text(resp)

    def test_edit_form_delete_link_does_not_delete(
        self, logged_in_client, edit_url, demo_expense_id
    ):
        before = all_rows()
        logged_in_client.get(edit_url(demo_expense_id))
        assert all_rows() == before


# ------------------------------------------------------------------ #
# Regressions                                                         #
# ------------------------------------------------------------------ #

class TestRegressions:
    def test_add_expense_still_works(self, logged_in_client, urls, demo_user_id):
        assert logged_in_client.get(urls["add"]).status_code == 200
        before = count_expenses(demo_user_id)
        resp = logged_in_client.post(
            urls["add"],
            data={"amount": "12.50", "category": "Food", "date": today_iso(),
                  "description": "Regression snack"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        text = page_text(resp)
        assert ADDED_FLASH in text
        assert DELETED_FLASH not in text
        assert count_expenses(demo_user_id) == before + 1

    def test_edit_expense_still_works(
        self, logged_in_client, edit_url, demo_expense_id, demo_user_id
    ):
        assert logged_in_client.get(edit_url(demo_expense_id)).status_code == 200
        resp = logged_in_client.post(
            edit_url(demo_expense_id),
            data={"amount": "99.00", "category": "Health", "date": "2025-06-15",
                  "description": "Edited in regression"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        text = page_text(resp)
        assert UPDATED_FLASH in text
        assert DELETED_FLASH not in text
        row = expense_by_id(demo_expense_id)
        assert row["description"] == "Edited in regression"
        assert count_expenses(demo_user_id) == DEMO_EXPENSE_COUNT

    def test_added_expense_can_be_deleted(
        self, logged_in_client, urls, delete_url, demo_user_id
    ):
        logged_in_client.post(
            urls["add"],
            data={"amount": "5.00", "category": "Other", "date": today_iso(),
                  "description": "Add then delete"},
        )
        new_id = expense_id_by_description(demo_user_id, "Add then delete")
        resp = logged_in_client.post(delete_url(new_id))
        assert resp.status_code == 302
        assert expense_by_id(new_id) is None
        assert count_expenses(demo_user_id) == DEMO_EXPENSE_COUNT
