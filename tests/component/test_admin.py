import re

from contextlib import closing
from datetime import datetime

import pytest

from app import create_app
from app.database import connect_database
from app.services.booking_service import LOCAL_ZONE


@pytest.fixture
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-secret",
        "DATABASE": str(tmp_path / "admin.db"),
        "SESSION_COOKIE_SECURE": False,
        "BOOKING_CLOCK": lambda: datetime(
            2030, 1, 15, 8, 0, tzinfo=LOCAL_ZONE
        ),
    })

    with closing(
        connect_database(application.config["DATABASE"])
    ) as db:
        db.executemany(
            """
            INSERT INTO users (
                id, username, display_name, password_hash, role
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (1, "student", "Student", "test-only", "student"),
                (2, "admin", "Admin", "test-only", "admin"),
            ],
        )

        db.executemany(
            "INSERT INTO rooms (id, name, capacity) VALUES (?, ?, ?)",
            [(1, "A-101", 4), (2, "A-102", 8)],
        )

        db.execute("""
            INSERT INTO bookings (
                id, user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees
            )
            VALUES (
                1, 1, 1, '2030-01-15',
                540, 600, 'individual', 1
            )
        """)

    return application


@pytest.fixture
def client(app):
    client = app.test_client()

    with client.session_transaction() as session:
        session["user_id"] = 2

    return client


def csrf(client):
    html = client.get("/dashboard").get_data(as_text=True)

    token = re.search(
        r'name="csrf_token"\s+value="([^"]+)"', html
    )

    assert token is not None
    return token.group(1)


def post(client, path, **data):
    data["csrf_token"] = csrf(client)
    return client.post(path, data=data)


def query(app, sql, params=()):
    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        return db.execute(sql, params).fetchone()


def edit_room(client, room_id=1, **changes):
    data = {
        "name": "A-101",
        "capacity": "4",
        "is_active": "1",
    }

    data.update(changes)

    return post(
        client,
        f"/admin/rooms/{room_id}/update",
        **data,
    )


def test_AD_001_admin_dashboard(client):
    response = client.get("/admin")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert 'id="admin-booking-1"' in html
    assert 'id="admin-room-1"' in html


def test_AD_002_create_room(app, client):
    response = post(
        client, "/admin/rooms/create",
        name="B-201", capacity="6"
    )

    assert response.status_code == 303

    room = query(
        app, "SELECT * FROM rooms WHERE name = ?", ("B-201",)
    )

    assert room["capacity"] == 6
    assert room["is_active"] == 1


def test_AD_003_duplicate_room(app, client):
    response = post(
        client, "/admin/rooms/create",
        name="a-101", capacity="6"
    )

    assert response.status_code == 409
    assert query(app, "SELECT COUNT(*) FROM rooms")[0] == 2


def test_AD_004_invalid_capacity(client):
    response = post(
        client, "/admin/rooms/create",
        name="B-201", capacity="0"
    )

    assert response.status_code == 400


def test_AD_005_rename_room_with_booking(app, client):
    assert edit_room(
        client, name="Study A-101"
    ).status_code == 303

    assert query(
        app, "SELECT name FROM rooms WHERE id = 1"
    )[0] == "Study A-101"


def test_AD_006_active_booking_blocks_capacity_change(app, client):
    assert edit_room(
        client, capacity="2"
    ).status_code == 409

    assert query(
        app, "SELECT capacity FROM rooms WHERE id = 1"
    )[0] == 4


def test_AD_007_active_booking_blocks_deactivation(app, client):
    assert edit_room(
        client, is_active="0"
    ).status_code == 409

    assert query(
        app, "SELECT is_active FROM rooms WHERE id = 1"
    )[0] == 1


def test_AD_008_update_free_room(app, client):
    response = edit_room(
        client, room_id=2,
        name="A-102", capacity="10", is_active="0"
    )

    assert response.status_code == 303

    room = query(app, "SELECT * FROM rooms WHERE id = 2")

    assert room["capacity"] == 10
    assert room["is_active"] == 0


@pytest.mark.parametrize(
    "action, expected",
    [
        pytest.param("approve", "approved", id="AD-009"),
        pytest.param("reject", "rejected", id="AD-010"),
    ],
)
def test_admin_booking_decision(app, client, action, expected):
    response = post(
        client, f"/admin/bookings/1/{action}"
    )

    assert response.status_code == 303

    assert query(
        app, "SELECT status FROM bookings WHERE id = 1"
    )[0] == expected


def test_AD_011_completion_time(app, client):
    assert post(
        client, "/admin/bookings/1/approve"
    ).status_code == 303

    assert post(
        client, "/admin/bookings/1/complete"
    ).status_code == 400

    assert query(
        app, "SELECT status FROM bookings WHERE id = 1"
    )[0] == "approved"

    app.config["BOOKING_CLOCK"] = lambda: datetime(
        2030, 1, 15, 10, 0, tzinfo=LOCAL_ZONE
    )

    assert post(
        client, "/admin/bookings/1/complete"
    ).status_code == 303

    assert query(
        app, "SELECT status FROM bookings WHERE id = 1"
    )[0] == "completed"


def test_AD_012_student_permission(app, client):
    with client.session_transaction() as session:
        session.clear()
        session["user_id"] = 1

    assert client.get("/admin").status_code == 403

    assert post(
        client, "/admin/rooms/create",
        name="B-201", capacity="6"
    ).status_code == 403

    assert edit_room(
        client, capacity="10"
    ).status_code == 403

    assert post(
        client, "/admin/bookings/1/approve"
    ).status_code == 403

    assert query(
        app, "SELECT COUNT(*) FROM rooms"
    )[0] == 2

    assert query(
        app, "SELECT status FROM bookings WHERE id = 1"
    )[0] == "pending"


def test_AD_013_csrf_protection(app, client):
    response = client.post(
        "/admin/bookings/1/approve"
    )

    assert response.status_code == 400

    assert query(
        app, "SELECT status FROM bookings WHERE id = 1"
    )[0] == "pending"


def test_AD_014_unknown_booking(client):
    assert post(
        client, "/admin/bookings/999/approve"
    ).status_code == 404
