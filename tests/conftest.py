"""Shared pytest fixtures.

The suite runs against an in-memory SQLite database with CSRF disabled, so no
MySQL server is required to run the tests. MySQL-specific behaviour is exercised
by the deployment checklist instead.
"""

import os
import sys

import pytest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import create_app  # noqa: E402
from app.extensions import db as _db  # noqa: E402


@pytest.fixture(scope="session")
def _app():
    return create_app("testing")


@pytest.fixture()
def app(_app):
    """Run each test inside its own application context.

    The context must not be shared across tests: Flask-Login caches the signed-in
    user on ``g`` for the lifetime of an application context, so a session-scoped
    context would keep handing back a ``User`` that the next test's session
    teardown has already detached.
    """
    with _app.app_context():
        yield _app


@pytest.fixture()
def db_session(app):
    """A clean database for every test."""
    _db.session.remove()
    _db.drop_all()
    _db.create_all()
    yield _db
    _db.session.rollback()
    _db.session.remove()


@pytest.fixture()
def client(app, db_session):
    return app.test_client()


@pytest.fixture()
def seed(app, db_session):
    from app.seed import seed_all

    return seed_all()
