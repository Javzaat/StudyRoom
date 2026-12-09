import re

from contextlib import closing

import pytest

from markupsafe import escape
from app import create_app
from app.database import connect_database


PASSWORD = "StudyRoom-Test-Password-2030"


@pytest.fixture
def security_app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "security-testing-only-secret",
        "DATABASE": str(tmp_path / "security.db"),
        "SESSION_COOKIE_SECURE": False,
    })


@pytest.fixture
def security_client(security_app):
    return security_app.test_client()


def csrf(client, path="/login"):
    response = client.get(path)

    assert response.status_code == 200

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        response.get_data(as_text=True),
    )

    assert match is not None
    return match.group(1)


def register(client, **changes):
    data = {
        "username": "security_student",
        "display_name": "Тестийн оюутан",
        "password": PASSWORD,
    }

    data.update(changes)
    data["csrf_token"] = csrf(client, "/register")

    return client.post("/register", data=data)


def login(client, username="security_student",
          password=PASSWORD):

    return client.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": csrf(client),
        },
    )


def query(app, sql, params=()):
    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        return db.execute(sql, params).fetchone()


def test_SEC_001_sql_injection(
    security_app, security_client
):
    client = security_client

    assert register(client).status_code == 302

    response = login(
        client,
        username="' OR 1=1 --",
        password="invalid-password",
    )

    assert response.status_code == 401

    with client.session_transaction() as session:
        assert "user_id" not in session

    assert query(
        security_app,
        "SELECT COUNT(*) FROM users",
    )[0] == 1


def test_SEC_002_html_escaping(
    security_app, security_client
):
    client = security_client

    marker = '<b id="security-marker">Test</b>'

    assert register(
        client,
        display_name=marker,
    ).status_code == 302

    assert login(client).status_code == 302

    response = client.get("/dashboard")
    html = response.get_data(as_text=True)

    assert response.status_code == 200

    assert marker not in html
    assert str(escape(marker)) in html

    stored = query(
        security_app,
        "SELECT display_name FROM users "
        "WHERE username = ?",
        ("security_student",),
    )

    assert stored[0] == marker


def test_SEC_003_role_assignment(
    security_app, security_client
):
    client = security_client

    assert register(
        client,
        role="admin",
    ).status_code == 302

    user = query(
        security_app,
        "SELECT role FROM users WHERE username = ?",
        ("security_student",),
    )

    assert user[0] == "student"

    assert login(client).status_code == 302
    assert client.get("/admin").status_code == 403


def test_SEC_004_cross_session_csrf(security_app):
    first = security_app.test_client()
    second = security_app.test_client()

    assert register(first).status_code == 302

    first_token = csrf(first)
    second_token = csrf(second)

    assert first_token != second_token

    response = second.post(
        "/login",
        data={
            "username": "security_student",
            "password": PASSWORD,
            "csrf_token": first_token,
        },
    )

    assert response.status_code == 400

    with second.session_transaction() as session:
        assert "user_id" not in session


def test_SEC_005_security_headers(security_client):
    response = security_client.get("/login")

    assert response.status_code == 200

    expected = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Cache-Control": "no-store",
    }

    for name, value in expected.items():
        assert response.headers.get(name) == value
        print(f"{name}: {value}")

    assert login(
        security_client,
        username="unknown",
        password=PASSWORD,
    ).status_code == 401


def test_SEC_006_secure_cookie(security_app):
    security_app.config["SESSION_COOKIE_SECURE"] = True

    client = security_app.test_client()

    response = client.get(
        "/login",
        base_url="https://localhost",
    )

    assert response.status_code == 200

    cookies = response.headers.getlist("Set-Cookie")

    session_cookie = next(
        value for value in cookies
        if value.startswith(
            security_app.config["SESSION_COOKIE_NAME"]
            + "="
        )
    )

    attributes = {
        part.strip().lower()
        for part in session_cookie.split(";")[1:]
    }

    assert "secure" in attributes
    assert "httponly" in attributes
    assert "samesite=lax" in attributes

    print("Secure: True")
    print("HttpOnly: True")
    print("SameSite: Lax")


def test_SEC_007_request_size(security_client):
    token = csrf(security_client)

    response = security_client.post(
        "/login",
        data={
            "username": "security_student",
            "password": "x" * (70 * 1024),
            "csrf_token": token,
        },
    )

    assert response.status_code == 413

    with security_client.session_transaction() as session:
        assert "user_id" not in session
