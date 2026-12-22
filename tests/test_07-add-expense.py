"""Tests for Step 07: add expense.

Written from .claude/specs/07-add-expense.md, describing what the feature
should do. The conftest points the app at a temporary database and reseeds it
before every test, so every test starts with the demo user's 8 seeded
expenses and nothing else.

"Today" and "tomorrow" are always computed with date.today().
"""

import html
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import urlparse

import pytest
from flask import url_for

from database.db import CATEGORIES, create_expense, get_db
from database.queries import get_summary_stats


# ------------------------------------------------------------------ #
# Constants                                                           #
# ------------------------------------------------------------------ #

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
EMPTY_EMAIL = "empty@example.com"
EMPTY_PASSWORD = "password123"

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

MISSING = object()  # marker: leave the field out of the POST entirely


def today_iso():
    return date.today().isoformat()


def tomorrow_iso():
    return (date.today() + timedelta(days=1)).isoformat()


def valid_form(**overrides):
    form = {
        "amount": "250.50",
        "category": "Food",
        "date": today_iso(),
        "description": "Lunch",
    }
    form.update(overrides)
    return form


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

class FormParser(HTMLParser):
    """Collect form controls, forms and links from a page."""

    def __init__(self):
        super().__init__()
        self.inputs = {}      # name -> attrs dict
        self.selects = {}     # name -> {"options": [attrs], "selected": value}
        self.forms = []       # attrs dicts
        self.links = []       # (href, text)
        self.labels = []      # label texts
        self._select = None
        self._option = None
        self._link = None
        self._label = None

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
            self._link = [a.get("href"), ""]
        elif tag == "label":
            self._label = ""

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "option":
            self._option = None
        elif tag == "a" and self._link is not None:
            self.links.append((self._link[0], self._link[1].strip()))
            self._link = None
        elif tag == "label" and self._label is not None:
            self.labels.append(" ".join(self._label.split()))
            self._label = None

    def handle_data(self, data):
        if self._option is not None:
            self._option["_text"] += data
        if self._link is not None:
            self._link[1] += data
        if self._label is not None:
            self._label += data


def parse(resp):
    parser = FormParser()
    parser.feed(resp.get_data(as_text=True))
    return parser


def page_text(resp):
    """Response body with HTML entities decoded (e.g. &#39; -> ')."""
    return html.unescape(resp.get_data(as_text=True))


def submitted_values(resp):
    """The values the add-expense form currently shows, keyed by field name."""
    p = parse(resp)
    return {
        "amount": p.inputs.get("amount", {}).get("value", ""),
        "category": (p.selects.get("category") or {}).get("selected"),
        "date": p.inputs.get("date", {}).get("value", ""),
        "description": p.inputs.get("description", {}).get("value", ""),
    }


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


def latest_expense(user_id):
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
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
            "logout": url_for("logout"),
            "edit": url_for("edit_expense", id=1),
            "delete": url_for("delete_expense", id=1),
        }


@pytest.fixture
def empty_client(client, empty_user_id):
    """A client signed in as the user with no expenses."""
    return login(client, EMPTY_EMAIL, EMPTY_PASSWORD)


# ------------------------------------------------------------------ #
# create_expense() unit tests                                         #
# ------------------------------------------------------------------ #

class TestCreateExpense:
    def test_create_expense_inserts_row_and_returns_id(self, empty_user_id):
        before = count_expenses(empty_user_id)
        new_id = create_expense(
            empty_user_id, 99.99, "Transport", "2025-03-04", "Bus pass"
        )
        assert isinstance(new_id, int), "create_expense should return the new id"
        assert count_expenses(empty_user_id) == before + 1, "Exactly one row expected"
        row = expense_by_id(new_id)
        assert row is not None, "Returned id should match the inserted row"
        assert row["user_id"] == empty_user_id
        assert row["amount"] == pytest.approx(99.99)
        assert row["category"] == "Transport"
        assert row["date"] == "2025-03-04"
        assert row["description"] == "Bus pass"

    def test_create_expense_none_description_stored_as_null(self, empty_user_id):
        new_id = create_expense(empty_user_id, 10.0, "Other", "2025-03-04", None)
        assert expense_by_id(new_id)["description"] is None, "None must be stored as NULL"

    def test_create_expense_returns_distinct_ids(self, empty_user_id):
        first = create_expense(empty_user_id, 1.0, "Food", "2025-01-01", None)
        second = create_expense(empty_user_id, 2.0, "Food", "2025-01-02", None)
        assert first != second, "Each insert should get its own id"
        assert count_expenses(empty_user_id) == 2


# ------------------------------------------------------------------ #
# Auth guards                                                         #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_get_signed_out_redirects_to_login(self, client, urls):
        resp = client.get(urls["add"])
        assert resp.status_code == 302, "Signed-out GET should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]

    def test_post_signed_out_redirects_to_login_and_inserts_nothing(self, client, urls):
        before = count_expenses()
        resp = client.post(urls["add"], data=valid_form())
        assert resp.status_code == 302, "Signed-out POST should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        assert count_expenses() == before, "No row may be inserted when signed out"

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_session_for_deleted_user_is_cleared_and_redirected(
        self, client, urls, empty_user_id, method
    ):
        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        conn = get_db()
        try:
            conn.execute("DELETE FROM users WHERE id = ?", (empty_user_id,))
            conn.commit()
        finally:
            conn.close()
        before = count_expenses()

        if method == "get":
            resp = client.get(urls["add"])
        else:
            resp = client.post(urls["add"], data=valid_form())

        assert resp.status_code == 302, "Stale session should redirect"
        assert path_of(resp.headers["Location"]) == urls["login"]
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "Stale session should be cleared"
        assert count_expenses() == before, "No row may be inserted for a missing user"


# ------------------------------------------------------------------ #
# GET form                                                            #
# ------------------------------------------------------------------ #

class TestAddExpenseForm:
    def test_get_signed_in_returns_200_with_title(self, logged_in_client, urls):
        resp = logged_in_client.get(urls["add"])
        assert resp.status_code == 200
        assert "Add expense" in page_text(resp), "Expected the 'Add expense' title"

    def test_get_form_lists_every_category(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        assert "category" in p.selects, "Expected a category <select>"
        values = [o.get("value") for o in p.selects["category"]["options"]]
        for category in CATEGORIES:
            assert category in values, f"Missing category option {category!r}"

    def test_get_form_has_disabled_placeholder_option(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        placeholders = [
            o for o in p.selects["category"]["options"]
            if "Choose a category" in o["_text"]
        ]
        assert placeholders, "Expected a 'Choose a category' option"
        assert "disabled" in placeholders[0], "Placeholder option should be disabled"
        assert placeholders[0].get("value", "") not in CATEGORIES

    def test_get_form_date_defaults_to_today(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        date_input = p.inputs.get("date")
        assert date_input is not None, "Expected a date input"
        assert date_input.get("type") == "date"
        assert date_input.get("value") == today_iso(), "Date should default to today"
        assert date_input.get("max") == today_iso(), "Date max should be today"

    def test_get_form_other_fields_start_empty(self, logged_in_client, urls):
        values = submitted_values(logged_in_client.get(urls["add"]))
        assert values["amount"] == ""
        assert values["description"] == ""
        assert values["category"] not in CATEGORIES, "No real category preselected"

    def test_get_form_field_attributes(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        amount = p.inputs["amount"]
        assert amount.get("type") == "number"
        assert amount.get("step") == "0.01"
        assert amount.get("min") == "0.01"
        assert amount.get("max") == "10000000"
        description = p.inputs["description"]
        assert description.get("type") == "text"
        assert description.get("maxlength") == "200"

    def test_get_form_posts_to_add_expense(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        posting = [
            f for f in p.forms
            if (f.get("method") or "").lower() == "post" and f.get("action") == urls["add"]
        ]
        assert posting, "Expected <form method='post' action='/expenses/add'>"

    def test_get_form_has_amount_label_and_optional_description(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        assert any("Amount (₹)" in label for label in p.labels), "Expected 'Amount (₹)' label"
        assert any(
            "Description" in label and "optional" in label.lower() for label in p.labels
        ), "Description should be marked optional"

    def test_get_form_has_cancel_link_to_profile(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["add"]))
        assert any(
            href == urls["profile"] and "Cancel" in text for href, text in p.links
        ), "Expected a 'Cancel' link back to /profile"

    def test_get_form_shows_no_error(self, logged_in_client, urls):
        text = page_text(logged_in_client.get(urls["add"]))
        for message in ALL_ERRORS:
            assert message not in text, f"Unexpected error on GET: {message}"


# ------------------------------------------------------------------ #
# Valid POST                                                          #
# ------------------------------------------------------------------ #

class TestAddExpenseSuccess:
    def test_valid_post_redirects_to_profile(self, logged_in_client, urls):
        resp = logged_in_client.post(urls["add"], data=valid_form())
        assert resp.status_code == 302
        assert path_of(resp.headers["Location"]) == urls["profile"]

    def test_valid_post_inserts_row_for_session_user(
        self, logged_in_client, urls, demo_user_id
    ):
        before = count_expenses(demo_user_id)
        logged_in_client.post(urls["add"], data=valid_form())
        assert count_expenses(demo_user_id) == before + 1, "Exactly one row expected"
        row = latest_expense(demo_user_id)
        assert row["amount"] == pytest.approx(250.50)
        assert row["category"] == "Food"
        assert row["date"] == today_iso()
        assert row["description"] == "Lunch"

    def test_profile_shows_flash_and_updated_stats(
        self, logged_in_client, urls, demo_user_id
    ):
        stats_before = get_summary_stats(demo_user_id)
        resp = logged_in_client.post(
            urls["add"], data=valid_form(description="Unique lunch 7x"),
            follow_redirects=True,
        )
        assert resp.status_code == 200
        text = page_text(resp)
        assert "Expense added." in text, "Profile should flash 'Expense added.'"
        assert "Unique lunch 7x" in text, "New expense should be in recent transactions"
        expected_total = "₹{:,.2f}".format(stats_before["total_spent"] + 250.50)
        assert expected_total in text, f"Total should update to {expected_total}"
        stats_after = get_summary_stats(demo_user_id)
        assert stats_after["transaction_count"] == stats_before["transaction_count"] + 1
        assert str(stats_after["transaction_count"]) in text

    def test_flash_appears_above_stats(self, logged_in_client, urls):
        resp = logged_in_client.post(urls["add"], data=valid_form(), follow_redirects=True)
        text = page_text(resp)
        assert text.index("Expense added.") < text.index("Total spent"), (
            "Flash message should be shown above the stats"
        )

    def test_flash_shown_only_once(self, logged_in_client, urls):
        logged_in_client.post(urls["add"], data=valid_form(), follow_redirects=True)
        resp = logged_in_client.get(urls["profile"])
        assert "Expense added." not in page_text(resp), "Flash should not persist"

    def test_profile_without_add_has_no_flash(self, logged_in_client, urls):
        resp = logged_in_client.get(urls["profile"])
        assert "Expense added." not in page_text(resp)

    def test_description_is_trimmed(self, logged_in_client, urls, demo_user_id):
        logged_in_client.post(urls["add"], data=valid_form(description="   Lunch   "))
        assert latest_expense(demo_user_id)["description"] == "Lunch"

    @pytest.mark.parametrize("description", ["", "    ", MISSING])
    def test_empty_description_stored_as_null(
        self, logged_in_client, urls, demo_user_id, description
    ):
        form = valid_form()
        if description is MISSING:
            del form["description"]
        else:
            form["description"] = description
        before = count_expenses(demo_user_id)
        resp = logged_in_client.post(urls["add"], data=form)
        assert resp.status_code == 302, "Description is optional"
        assert count_expenses(demo_user_id) == before + 1
        assert latest_expense(demo_user_id)["description"] is None

    def test_empty_description_expense_renders_on_profile(self, logged_in_client, urls):
        resp = logged_in_client.post(
            urls["add"], data=valid_form(description=""), follow_redirects=True
        )
        assert resp.status_code == 200, "Profile should render with a NULL description"
        assert "Expense added." in page_text(resp)

    def test_description_of_exactly_200_chars_accepted(
        self, logged_in_client, urls, demo_user_id
    ):
        description = "d" * 200
        resp = logged_in_client.post(urls["add"], data=valid_form(description=description))
        assert resp.status_code == 302
        assert latest_expense(demo_user_id)["description"] == description

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("0.01", 0.01),
            ("10000000", 10000000.0),
            ("10000000.00", 10000000.0),
            ("1", 1.0),
            ("12.3", 12.3),
            ("12.30", 12.3),
            ("12.300", 12.3),
            (" 99 ", 99.0),
        ],
    )
    def test_boundary_amounts_accepted(
        self, logged_in_client, urls, demo_user_id, raw, expected
    ):
        resp = logged_in_client.post(urls["add"], data=valid_form(amount=raw))
        assert resp.status_code == 302, f"Amount {raw!r} should be accepted"
        assert latest_expense(demo_user_id)["amount"] == pytest.approx(expected)

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_every_category_accepted(self, logged_in_client, urls, demo_user_id, category):
        resp = logged_in_client.post(urls["add"], data=valid_form(category=category))
        assert resp.status_code == 302
        assert latest_expense(demo_user_id)["category"] == category

    def test_past_date_accepted(self, logged_in_client, urls, demo_user_id):
        resp = logged_in_client.post(urls["add"], data=valid_form(date="2020-02-29"))
        assert resp.status_code == 302
        assert latest_expense(demo_user_id)["date"] == "2020-02-29"

    def test_sql_like_description_stored_literally(
        self, logged_in_client, urls, demo_user_id
    ):
        nasty = "'); DROP TABLE expenses; --"
        resp = logged_in_client.post(urls["add"], data=valid_form(description=nasty))
        assert resp.status_code == 302
        assert latest_expense(demo_user_id)["description"] == nasty
        assert count_expenses() > 0, "expenses table must survive"

    def test_forged_user_id_is_ignored(
        self, logged_in_client, urls, demo_user_id, empty_user_id
    ):
        before_demo = count_expenses(demo_user_id)
        form = valid_form(description="Forged owner")
        form["user_id"] = str(empty_user_id)
        resp = logged_in_client.post(urls["add"], data=form)
        assert resp.status_code == 302
        assert count_expenses(empty_user_id) == 0, "Form user_id must be ignored"
        assert count_expenses(demo_user_id) == before_demo + 1
        assert latest_expense(demo_user_id)["description"] == "Forged owner"


# ------------------------------------------------------------------ #
# Validation errors                                                   #
# ------------------------------------------------------------------ #

INVALID_CASES = [
    # (field, submitted value, expected error)
    ("amount", MISSING, AMOUNT_ERROR),
    ("amount", "", AMOUNT_ERROR),
    ("amount", "0", AMOUNT_ERROR),
    ("amount", "-5", AMOUNT_ERROR),
    ("amount", "abc", AMOUNT_ERROR),
    ("amount", "nan", AMOUNT_ERROR),
    ("amount", "inf", AMOUNT_ERROR),
    ("amount", "-inf", AMOUNT_ERROR),
    ("amount", "12.345", AMOUNT_ERROR),
    ("amount", "10000000.01", AMOUNT_ERROR),
    ("amount", "1e3", AMOUNT_ERROR),
    ("amount", "1_000", AMOUNT_ERROR),
    ("amount", "\u0661\u0662", AMOUNT_ERROR),  # Arabic-Indic digits "١٢"
    ("amount", "+5", AMOUNT_ERROR),
    ("category", MISSING, CATEGORY_ERROR),
    ("category", "", CATEGORY_ERROR),
    ("category", "Groceries", CATEGORY_ERROR),
    ("category", "food", CATEGORY_ERROR),
    ("date", MISSING, DATE_ERROR),
    ("date", "", DATE_ERROR),
    ("date", "2026-02-30", DATE_ERROR),
    ("date", "abc", DATE_ERROR),
    ("date", "TOMORROW", FUTURE_ERROR),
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
    def test_invalid_input_returns_400_with_error_and_keeps_values(
        self, logged_in_client, urls, field, value, message
    ):
        if value == "TOMORROW":
            value = tomorrow_iso()
        form = valid_form()
        if value is MISSING:
            del form[field]
        else:
            form[field] = value
        before = count_expenses()

        resp = logged_in_client.post(urls["add"], data=form)

        assert resp.status_code == 400, f"Invalid {field} should give 400"
        assert message in page_text(resp), f"Expected error {message!r}"
        for other in ALL_ERRORS:
            if other != message:
                assert other not in page_text(resp), f"Only one error expected, saw {other!r}"
        assert count_expenses() == before, "No row may be inserted on invalid input"

        shown = submitted_values(resp)
        for other_field in ("amount", "category", "date", "description"):
            if other_field == field:
                continue
            assert shown[other_field] == form[other_field], (
                f"{other_field} should keep the submitted value"
            )

    @pytest.mark.parametrize(
        "field, value",
        [
            ("amount", "12.345"),
            ("amount", "-5"),
            ("date", "2026-02-30"),
            ("date", "TOMORROW"),
            ("description", "y" * 201),
        ],
    )
    def test_invalid_field_itself_keeps_submitted_value(
        self, logged_in_client, urls, field, value
    ):
        if value == "TOMORROW":
            value = tomorrow_iso()
        resp = logged_in_client.post(urls["add"], data=valid_form(**{field: value}))
        assert resp.status_code == 400
        assert submitted_values(resp)[field] == value, (
            f"After a failed POST the {field} field should keep its value"
        )

    def test_future_error_rendered_with_escaped_apostrophe(self, logged_in_client, urls):
        resp = logged_in_client.post(urls["add"], data=valid_form(date=tomorrow_iso()))
        assert resp.status_code == 400
        raw = resp.get_data(as_text=True)
        assert "The date can&#39;t be in the future." in raw, (
            "Jinja should autoescape the apostrophe in the error"
        )

    def test_invalid_post_rerenders_form(self, logged_in_client, urls):
        resp = logged_in_client.post(urls["add"], data=valid_form(amount="0"))
        p = parse(resp)
        assert {"amount", "date", "description"} <= set(p.inputs), "Form should re-render"
        values = [o.get("value") for o in p.selects["category"]["options"]]
        assert all(c in values for c in CATEGORIES), "Categories still listed"
        assert "Expense added." not in page_text(resp)

    def test_invalid_post_does_not_flash_on_profile(self, logged_in_client, urls):
        logged_in_client.post(urls["add"], data=valid_form(amount="abc"))
        resp = logged_in_client.get(urls["profile"])
        assert "Expense added." not in page_text(resp)

    @pytest.mark.parametrize(
        "overrides, message",
        [
            ({"amount": "0", "category": "Groceries"}, AMOUNT_ERROR),
            ({"amount": "abc", "date": "abc", "description": "z" * 201}, AMOUNT_ERROR),
            ({"category": "Groceries", "date": "abc"}, CATEGORY_ERROR),
            ({"category": "Groceries", "description": "z" * 201}, CATEGORY_ERROR),
            ({"date": "abc", "description": "z" * 201}, DATE_ERROR),
            ({"date": "TOMORROW", "description": "z" * 201}, FUTURE_ERROR),
        ],
    )
    def test_validation_stops_at_first_error_in_order(
        self, logged_in_client, urls, overrides, message
    ):
        overrides = {
            k: (tomorrow_iso() if v == "TOMORROW" else v) for k, v in overrides.items()
        }
        resp = logged_in_client.post(urls["add"], data=valid_form(**overrides))
        assert resp.status_code == 400
        text = page_text(resp)
        assert message in text, f"Expected first error {message!r}"
        for other in ALL_ERRORS:
            if other != message:
                assert other not in text, f"Should stop at first error, saw {other!r}"


# ------------------------------------------------------------------ #
# User isolation                                                      #
# ------------------------------------------------------------------ #

class TestUserIsolation:
    def test_expense_added_by_one_user_not_on_another_profile(
        self, client, urls, demo_user_id, empty_user_id
    ):
        login(client, DEMO_EMAIL, DEMO_PASSWORD)
        resp = client.post(urls["add"], data=valid_form(description="Demo only secret"))
        assert resp.status_code == 302
        client.get(urls["logout"])

        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        resp = client.get(urls["profile"])
        assert resp.status_code == 200
        assert "Demo only secret" not in page_text(resp), "Other user's expense leaked"
        assert count_expenses(empty_user_id) == 0

    def test_expense_added_by_new_user_not_on_demo_profile(
        self, client, urls, demo_user_id, empty_user_id
    ):
        demo_before = count_expenses(demo_user_id)
        login(client, EMPTY_EMAIL, EMPTY_PASSWORD)
        resp = client.post(urls["add"], data=valid_form(description="Empty user taxi"))
        assert resp.status_code == 302
        assert count_expenses(empty_user_id) == 1
        assert latest_expense(empty_user_id)["description"] == "Empty user taxi"
        client.get(urls["logout"])

        login(client, DEMO_EMAIL, DEMO_PASSWORD)
        resp = client.get(urls["profile"])
        assert "Empty user taxi" not in page_text(resp)
        assert count_expenses(demo_user_id) == demo_before


# ------------------------------------------------------------------ #
# Profile entry points                                                #
# ------------------------------------------------------------------ #

class TestProfileLinks:
    def test_profile_has_add_expense_link(self, logged_in_client, urls):
        p = parse(logged_in_client.get(urls["profile"]))
        assert any(
            href == urls["add"] and "Add expense" in text for href, text in p.links
        ), "Profile header should link to the add-expense form"

    def test_empty_state_has_add_first_expense_link(self, empty_client, urls):
        resp = empty_client.get(urls["profile"])
        text = page_text(resp)
        assert "No expenses yet" in text, "Expected the empty state"
        p = parse(resp)
        add_links = [href for href, _ in p.links if href == urls["add"]]
        assert len(add_links) >= 2, (
            "Expected the header link plus an empty-state link to add the first expense"
        )

    def test_demo_profile_has_no_empty_state_link(self, logged_in_client, urls):
        resp = logged_in_client.get(urls["profile"])
        assert "No expenses yet" not in page_text(resp)

    def test_new_user_first_expense_replaces_empty_state(self, empty_client, urls):
        resp = empty_client.post(
            urls["add"], data=valid_form(description="First ever"), follow_redirects=True
        )
        text = page_text(resp)
        assert "First ever" in text
        assert "No expenses yet" not in text
        assert "Expense added." in text

    def test_add_expense_not_linked_in_navbar(self, logged_in_client, urls):
        # Spec: don't add the link to the navbar in base.html. The landing
        # page uses only the base layout, so no link to the form should be there.
        p = parse(logged_in_client.get("/"))
        assert urls["add"] not in [href for href, _ in p.links], (
            "Add expense link must not be in the navbar"
        )


# ------------------------------------------------------------------ #
# Later steps' routes                                                 #
# ------------------------------------------------------------------ #

class TestLaterRoutes:
    # Edit (Step 8) and delete (Step 9) were placeholders when this step
    # landed; their own test files cover them now.

    def test_delete_route_get_only_confirms(self, logged_in_client, urls, demo_user_id):
        resp = logged_in_client.get(urls["delete"])
        assert resp.status_code == 200
        assert "Delete expense" in resp.get_data(as_text=True)
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT id FROM expenses WHERE id = 1 AND user_id = ?", (demo_user_id,)
            ).fetchone()
        finally:
            conn.close()
        assert row is not None, "GET on the delete route must not delete"


# ------------------------------------------------------------------ #
# Code review follow-ups                                              #
# ------------------------------------------------------------------ #

class TestReviewFollowUps:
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
        self, logged_in_client, urls, field, value
    ):
        resp = logged_in_client.post(urls["add"], data=valid_form(**{field: value}))
        page = parse(resp)

        selects = {name: sel["attrs"] for name, sel in page.selects.items()}
        controls = {**page.inputs, **selects}
        for name in ("amount", "category", "date", "description"):
            attrs = controls[name]
            if name == field:
                assert attrs.get("aria-invalid") == "true"
                assert attrs.get("aria-describedby") == "ex-error"
            else:
                assert "aria-invalid" not in attrs

    def test_error_box_has_the_id_fields_point_to(self, logged_in_client, urls):
        resp = logged_in_client.post(urls["add"], data=valid_form(amount="0"))

        assert 'id="ex-error"' in resp.get_data(as_text=True)

    def test_no_field_marked_invalid_on_get(self, logged_in_client, urls):
        resp = logged_in_client.get(urls["add"])

        assert "aria-invalid" not in resp.get_data(as_text=True)

    def test_form_limits_come_from_server(self, logged_in_client, urls):
        page = parse(logged_in_client.get(urls["add"]))

        assert page.inputs["amount"]["max"] == "10000000"
        assert page.inputs["description"]["maxlength"] == "200"

    def test_session_cookie_is_samesite_lax(self, app):
        assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"

        resp = app.test_client().post(
            "/login", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
        )
        cookie = resp.headers.get("Set-Cookie", "")
        assert "SameSite=Lax" in cookie

    def test_oversized_request_is_rejected(self, logged_in_client, urls):
        before = count_expenses()

        resp = logged_in_client.post(
            urls["add"], data=valid_form(description="x" * (20 * 1024))
        )

        assert resp.status_code == 413
        assert count_expenses() == before

    def test_add_button_plus_is_hidden_from_screen_readers(self, logged_in_client, urls):
        html_text = logged_in_client.get(urls["profile"]).get_data(as_text=True)

        assert '<span aria-hidden="true">+</span> Add expense' in html_text
