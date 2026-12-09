import sqlite3
from contextlib import closing

import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "health-test-only",
        "DATABASE": str(tmp_path / "health.db"),
        "SESSION_COOKIE_SECURE": False,
    })


def test_HEALTH_001_available(app):
    response = app.test_client().get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    assert response.headers["Cache-Control"] == "no-store"


def test_HEALTH_002_missing_database(app, tmp_path):
    missing = tmp_path / "missing.db"
    app.config["DATABASE"] = str(missing)

    response = app.test_client().get("/health")

    assert response.status_code == 503
    assert response.get_json() == {
        "status": "unavailable"
    }
    assert not missing.exists()


def test_HEALTH_003_incomplete_schema(app, tmp_path):
    incomplete = tmp_path / "incomplete.db"

    with closing(sqlite3.connect(incomplete)):
        pass

    app.config["DATABASE"] = str(incomplete)

    response = app.test_client().get("/health")

    assert response.status_code == 503
    assert response.get_json() == {
        "status": "unavailable"
    }
