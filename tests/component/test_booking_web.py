import re

from contextlib import closing
from datetime import datetime

import pytest

from app import create_app
from app.database import connect_database
from app.services.booking_service import LOCAL_ZONE


DAY = "2030-01-15"


@pytest.fixture
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-secret",
        "DATABASE": str(tmp_path / "booking_web.db"),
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
                (1, "student1", "Student 1", "test-only", "student"),
                (2, "student2", "Student 2", "test-only", "student"),
                (3, "admin", "Admin", "test-only", "admin"),
            ],
        )

        db.executemany(
            """
            INSERT INTO rooms (id, name, capacity, is_active)
            VALUES (?, ?, ?, ?)
            """,
            [
                (1, "A-101", 4, 1),
                (2, "A-102", 8, 0),
                (3, "B-201", 6, 1),
            ],
        )

    return application


@pytest.fixture
def client(app):
    return app.test_client()


def sign_in(client, user_id=1):
    with client.session_transaction() as session:
        session.clear()
        session["user_id"] = user_id


def csrf(client, path="/dashboard"):
    response = client.get(path)

    token = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        response.get_data(as_text=True),
    )

    assert token is not None
    return token.group(1)


def book(client, room_id=1, **changes):
    data = {
        "date": DAY,
        "start": "09:00",
        "end": "10:00",
        "booking_type": "individual",
        "attendees": "1",
        "csrf_token": csrf(client),
    }

    data.update(changes)

    return client.post(
        f"/rooms/{room_id}/book", data=data
    )


def count_bookings(app):
    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        return db.execute(
            "SELECT COUNT(*) FROM bookings"
        ).fetchone()[0]


def test_WEB_001_active_rooms(client):
    sign_in(client)

    response = client.get(
        "/rooms?date=2030-01-15&start=09:00&end=10:00"
    )

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert 'id="room-1"' in html
    assert 'id="room-3"' in html
    assert 'id="room-2"' not in html


def test_WEB_002_availability_search(client):
    sign_in(client)
    assert book(client).status_code == 303

    response = client.get(
        "/rooms?date=2030-01-15&start=09:30&end=10:30"
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Захиалгатай" in html
    assert 'action="/rooms/1/book"' not in html
    assert 'action="/rooms/3/book"' in html

    response = client.get(
        "/rooms?date=2030-01-15&start=10:00&end=11:00"
    )

    assert 'action="/rooms/1/book"' in response.get_data(
        as_text=True
    )


def test_WEB_003_create_booking(app, client):
    sign_in(client)

    response = book(client)

    assert response.status_code == 303
    assert response.location == "/bookings"
    assert count_bookings(app) == 1

    html = client.get("/bookings").get_data(as_text=True)

    assert "A-101" in html
    assert "Хүлээгдэж буй" in html
    assert "09:00–10:00" in html


def test_WEB_004_conflicting_booking(app, client):
    sign_in(client, 1)
    assert book(client).status_code == 303

    sign_in(client, 2)

    response = book(
        client, start="09:30", end="10:30"
    )

    assert response.status_code == 409
    assert count_bookings(app) == 1


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(
            {"start": "25:00"}, id="WEB-005"
        ),
        pytest.param(
            {"booking_type": "group", "attendees": "5"},
            id="WEB-006",
        ),
        pytest.param(
            {"date": "2030-02-30"}, id="WEB-007"
        ),
        pytest.param(
            {"booking_type": "unknown"}, id="WEB-008"
        ),
    ],
)
def test_invalid_booking(app, client, changes):
    sign_in(client)

    assert book(client, **changes).status_code == 400
    assert count_bookings(app) == 0


def test_WEB_009_cancel_booking(app, client):
    sign_in(client)
    assert book(client).status_code == 303

    response = client.post(
        "/bookings/1/cancel",
        data={"csrf_token": csrf(client)},
    )

    assert response.status_code == 303

    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        row = db.execute(
            "SELECT status FROM bookings WHERE id = 1"
        ).fetchone()

        assert row["status"] == "cancelled"

    assert book(client).status_code == 303


def test_WEB_010_private_booking_history(client):
    sign_in(client, 1)
    assert book(client).status_code == 303

    sign_in(client, 2)

    html = client.get("/bookings").get_data(as_text=True)

    assert 'id="booking-1"' not in html


def test_WEB_011_cancel_other_booking(app, client):
    sign_in(client, 1)
    assert book(client).status_code == 303

    sign_in(client, 2)

    response = client.post(
        "/bookings/1/cancel",
        data={"csrf_token": csrf(client)},
    )

    assert response.status_code == 404

    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        assert db.execute(
            "SELECT status FROM bookings WHERE id = 1"
        ).fetchone()[0] == "pending"


def test_WEB_012_csrf_protection(app, client):
    sign_in(client)

    response = client.post(
        "/rooms/1/book",
        data={
            "date": DAY,
            "start": "09:00",
            "end": "10:00",
            "booking_type": "individual",
            "attendees": "1",
        },
    )

    assert response.status_code == 400
    assert count_bookings(app) == 0


def test_WEB_013_anonymous_access(client):
    response = client.get("/rooms")

    assert response.status_code == 302
    assert response.location == "/login"


def test_WEB_014_admin_booking_restriction(app, client):
    sign_in(client, 3)

    assert client.get("/rooms").status_code == 403
    assert book(client).status_code == 403
    assert count_bookings(app) == 0


def test_WEB_015_search_capacity(client):
    sign_in(client)

    response = client.get(
        "/rooms",
        query_string={
            "date": DAY,
            "start": "09:00",
            "end": "10:00",
            "attendees": "5",
        },
    )

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert 'id="room-1"' not in html
    assert 'id="room-2"' not in html
    assert 'id="room-3"' in html
    assert 'action="/rooms/3/book"' in html


@pytest.mark.parametrize(
    "attendees",
    [
        pytest.param("0", id="WEB-016"),
        pytest.param("abc", id="WEB-017"),
        pytest.param("1000000", id="WEB-018"),
    ],
)
def test_search_invalid_attendees(client, attendees):
    sign_in(client)

    response = client.get(
        "/rooms",
        query_string={"attendees": attendees},
    )

    assert response.status_code == 400


def test_WEB_019_hidden_booking(app, client):
    sign_in(client, 1)
    assert book(client).status_code == 303

    sign_in(client, 2)

    token = csrf(client)

    foreign = client.post(
        "/bookings/1/cancel",
        data={"csrf_token": token},
    )

    missing = client.post(
        "/bookings/999/cancel",
        data={"csrf_token": token},
    )

    assert foreign.status_code == 404
    assert missing.status_code == 404

    assert foreign.get_data(as_text=True) == \
           missing.get_data(as_text=True)

    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        assert db.execute(
            "SELECT status FROM bookings WHERE id = 1"
        ).fetchone()[0] == "pending"


def test_DT_001_adjacent_booking(app, client):
    sign_in(client, 1)

    assert book(client).status_code == 303

    sign_in(client, 2)

    response = book(
        client,
        start="10:00",
        end="11:00",
    )

    assert response.status_code == 303
    assert count_bookings(app) == 2


def test_DT_002_different_room(app, client):
    sign_in(client, 1)

    assert book(client, room_id=1).status_code == 303

    sign_in(client, 2)

    response = book(client, room_id=3)

    assert response.status_code == 303
    assert count_bookings(app) == 2


def test_DT_003_different_date(app, client):
    sign_in(client, 1)

    assert book(client).status_code == 303

    sign_in(client, 2)

    response = book(
        client,
        date="2030-01-16",
    )

    assert response.status_code == 303
    assert count_bookings(app) == 2


@pytest.mark.parametrize(
    "action, previous_status, expected_http, expected_count",
    [
        pytest.param(
            "approve", "approved", 409, 1,
            id="DT-004",
        ),
        pytest.param(
            "reject", "rejected", 303, 2,
            id="DT-005",
        ),
    ],
)
def test_decision_table_booking_status(
    app,
    client,
    action,
    previous_status,
    expected_http,
    expected_count,
):
    sign_in(client, 1)

    assert book(client).status_code == 303

    sign_in(client, 3)

    response = client.post(
        f"/admin/bookings/1/{action}",
        data={"csrf_token": csrf(client)},
    )

    assert response.status_code == 303

    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        status = db.execute(
            "SELECT status FROM bookings WHERE id = 1"
        ).fetchone()[0]

    assert status == previous_status

    sign_in(client, 2)

    response = book(
        client,
        start="09:30",
        end="10:30",
    )

    assert response.status_code == expected_http
    assert count_bookings(app) == expected_count

    with closing(
        connect_database(app.config["DATABASE"])
    ) as db:
        status = db.execute(
            "SELECT status FROM bookings WHERE id = 1"
        ).fetchone()[0]

    assert status == previous_status



def test_CON_001_concurrent_http_booking(app):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    barrier = Barrier(2, timeout=10)

    def worker(user_id):
        with app.test_client() as c:
            sign_in(c, user_id)
            data = {
                "date": DAY,
                "start": "09:00",
                "end": "10:00",
                "booking_type": "individual",
                "attendees": "1",
                "csrf_token": csrf(c),
            }
            barrier.wait()
            response = c.post("/rooms/1/book", data=data)
            return user_id, response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [1, 2]))

    assert sorted(code for _, code in results) == [303, 409]
    winner = next(uid for uid, code in results if code == 303)
    with closing(connect_database(app.config["DATABASE"])) as db:
        rows = db.execute("SELECT user_id, status FROM bookings").fetchall()
        assert len(rows) == 1
        assert rows[0]["user_id"] == winner
        assert rows[0]["status"] == "pending"
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    print("Concurrent HTTP results:", sorted(code for _, code in results))
    print("Persisted bookings: 1 | Integrity: ok")
