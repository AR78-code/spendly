import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import database.db as db  # noqa: E402

# Point the app at a throwaway database *before* app.py is imported, because
# app.py runs init_db() and seed_db() at import time. get_db() reads
# db.DB_PATH on every call, so this redirects every connection.
_tmpdir = tempfile.mkdtemp(prefix="spendly-tests-")
db.DB_PATH = os.path.join(_tmpdir, "test.db")

from app import app as flask_app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    """Give every test an empty, freshly seeded database."""
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    db.init_db()
    db.seed_db()
    yield


@pytest.fixture
def app():
    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def demo_user_id():
    return db.get_user_by_email("demo@spendly.com")["id"]


@pytest.fixture
def empty_user_id():
    """A registered user with no expenses."""
    return db.create_user("Empty User", "empty@example.com", "password123")


@pytest.fixture
def logged_in_client(client):
    resp = client.post(
        "/login", data={"email": "demo@spendly.com", "password": "demo123"}
    )
    assert resp.status_code == 302
    return client
