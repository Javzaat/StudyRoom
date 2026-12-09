import re

from contextlib import closing

import pytest
from werkzeug.security import (
    check_password_hash,
    generate_password_hash,
)

from app import create_app
from app.database import connect_database


PASSWORD = "StudyRoom-Test-Password"


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-secret",
        "DATABASE": str(tmp_path / "auth.db"),
        "SESSION_COOKIE_SECURE": False,
    })


@pytest.fixture
def client(app):
    return app.test_client()


def csrf_token(client, path):
    response = client.get(path)

    token = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        response.get_data(as_text=True),
    )

    assert token is not None

    return token.group(1)


def register(client, **changes):
    data = {
        "username": "student1",
        "display_name": "Оюутан",
        "password": PASSWORD,
        "csrf_token": csrf_token(client, "/register"),
    }

    data.update(changes)

    return client.post("/register", data=data)


def login(client, username="student1", password=PASSWORD):
    return client.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": csrf_token(client, "/login"),
        },
    )


def test_AU_001_registration_and_password_hash(app, client):
    response = register(client, role="admin")

    assert response.status_code == 302

    with closing(connect_database(app.config["DATABASE"])) as db:
        user = db.execute(
            "SELECT * FROM users WHERE username = ?",
            ("student1",),
        ).fetchone()

        assert user["role"] == "student"
        assert user["password_hash"] != PASSWORD
        assert check_password_hash(
            user["password_hash"], PASSWORD
        )


def test_AU_002_duplicate_username(client):
    assert register(client).status_code == 302
    assert register(
        client, username="STUDENT1"
    ).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"username": "ab"}, id="AU-003"),
        pytest.param({"username": "bad name"}, id="AU-004"),
        pytest.param({"display_name": ""}, id="AU-005"),
        pytest.param({"password": "short"}, id="AU-006"),
    ],
)
def test_invalid_registration(app, client, changes):
    assert register(client, **changes).status_code == 400

    with closing(connect_database(app.config["DATABASE"])) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0] == 0


def test_AU_007_valid_login(client):
    register(client)

    response = login(client)

    assert response.status_code == 302

    with client.session_transaction() as session:
        assert session["user_id"] == 1

    cookie = response.headers["Set-Cookie"]

    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie

    assert client.get("/dashboard").status_code == 200


@pytest.mark.parametrize(
    "username, password",
    [
        pytest.param("student1", "incorrect-password", id="AU-008"),
        pytest.param("unknown", PASSWORD, id="AU-009"),
    ],
)
def test_invalid_login(client, username, password):
    register(client)

    response = login(client, username, password)

    assert response.status_code == 401

    with client.session_transaction() as session:
        assert "user_id" not in session


def test_AU_010_logout(client):
    register(client)
    login(client)

    response = client.post(
        "/logout",
        data={"csrf_token": csrf_token(client, "/dashboard")},
    )

    assert response.status_code == 302

    with client.session_transaction() as session:
        assert "user_id" not in session

    assert client.get("/dashboard").status_code == 302


def test_AU_011_anonymous_access(client):
    response = client.get("/dashboard")

    assert response.status_code == 302
    assert response.location == "/login"


def test_AU_012_student_admin_access(client):
    register(client)
    login(client)

    assert client.get("/admin").status_code == 403


def test_AU_013_admin_access(app, client):
    with closing(connect_database(app.config["DATABASE"])) as db:
        db.execute(
            """
            INSERT INTO users (
                username, display_name, password_hash, role
            )
            VALUES (?, ?, ?, ?)
            """,
            ("admin", "Admin",
             generate_password_hash(PASSWORD), "admin"),
        )

    assert login(client, "admin").status_code == 302
    assert client.get("/admin").status_code == 200


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(None, id="AU-014"),
        pytest.param("invalid-token", id="AU-015"),
    ],
)
def test_csrf_rejection(client, token):
    data = {
        "username": "student1",
        "display_name": "Student",
        "password": PASSWORD,
    }

    if token is not None:
        data["csrf_token"] = token

    assert client.post(
        "/register", data=data
    ).status_code == 400


def test_AU_016_logout_requires_post(client):
    register(client)
    login(client)

    assert client.get("/logout").status_code == 405
    assert client.get("/dashboard").status_code == 200


def test_AU_017_create_admin_cli(app):
    runner = app.test_cli_runner()

    result = runner.invoke(
        args=[
            "create-admin",
            "--username", "admin",
            "--display-name", "Administrator",
        ],
        input=f"{PASSWORD}\n{PASSWORD}\n",
    )

    assert result.exit_code == 0, result.output

    with closing(connect_database(app.config["DATABASE"])) as db:
        user = db.execute(
            "SELECT * FROM users WHERE username = 'admin'"
        ).fetchone()

        assert user["role"] == "admin"
        assert check_password_hash(
            user["password_hash"], PASSWORD
        )


@pytest.mark.parametrize(
    "length,expected",
    [
        pytest.param(14, 400, id="AU-018"),
        pytest.param(15, 302, id="AU-019"),
        pytest.param(128, 302, id="AU-020"),
        pytest.param(129, 400, id="AU-021"),
    ],
)
def test_password_length_boundaries(app, client, length, expected):
    password = "x" * length
    response = register(client, password=password)
    assert response.status_code == expected
    with closing(connect_database(app.config["DATABASE"])) as db:
        users = db.execute("SELECT password_hash FROM users").fetchall()
        assert len(users) == (1 if expected == 302 else 0)
        if users:
            assert users[0]["password_hash"] != password
            assert check_password_hash(users[0]["password_hash"], password)
