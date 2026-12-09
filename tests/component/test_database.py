import sqlite3

from contextlib import closing

import pytest

from app.database import connect_database, initialize_database


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    initialize_database(path)
    return path


@pytest.fixture
def db(db_path):
    with closing(connect_database(db_path)) as connection:
        connection.executemany(
            """
            INSERT INTO users
                (id, username, display_name, password_hash, role)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (1, "student1", "Student 1", "test-only", "student"),
                (2, "student2", "Student 2", "test-only", "student"),
            ],
        )

        connection.executemany(
            """
            INSERT INTO rooms (id, name, capacity)
            VALUES (?, ?, ?)
            """,
            [
                (1, "A-101", 4),
                (2, "A-102", 8),
            ],
        )

        yield connection


def add_booking(
    db,
    *,
    user_id=1,
    room_id=1,
    booking_date="2030-01-15",
    start=540,
    end=600,
    status="pending",
):
    cursor = db.execute(
        """
        INSERT INTO bookings (
            user_id, room_id, booking_date,
            start_minute, end_minute,
            booking_type, attendees, status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id, room_id, booking_date,
            start, end, "individual", 1, status,
        ),
    )
    return cursor.lastrowid


def test_DB_001_schema_and_integrity(db, db_path):
    initialize_database(db_path)

    tables = {
        row[0]
        for row in db.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
        """)
    }

    assert tables == {"users", "rooms", "bookings"}
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2


def test_DB_002_persistence(db, db_path):
    booking_id = add_booking(db)

    with closing(connect_database(db_path)) as reopened:
        row = reopened.execute(
            "SELECT * FROM bookings WHERE id = ?",
            (booking_id,),
        ).fetchone()

        assert row is not None
        assert row["status"] == "pending"
        assert row["room_id"] == 1


@pytest.mark.parametrize(
    "sql, params, error",
    [
        pytest.param(
            """
            INSERT INTO users
                (username, display_name, password_hash)
            VALUES (?, ?, ?)
            """,
            ("STUDENT1", "Duplicate", "test-only"),
            "UNIQUE constraint failed",
            id="DB-003",
        ),
        pytest.param(
            "INSERT INTO rooms (name, capacity) VALUES (?, ?)",
            ("Invalid room", 0),
            "CHECK constraint failed",
            id="DB-004",
        ),
        pytest.param(
            "UPDATE users SET role = ? WHERE id = 1",
            ("unknown",),
            "CHECK constraint failed",
            id="DB-005",
        ),
        pytest.param(
            """
            INSERT INTO bookings (
                user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (999, 1, "2030-01-15", 540, 600, "individual", 1),
            "FOREIGN KEY constraint failed",
            id="DB-006",
        ),
        pytest.param(
            """
            INSERT INTO bookings (
                user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (1, 999, "2030-01-15", 540, 600, "individual", 1),
            "FOREIGN KEY constraint failed",
            id="DB-007",
        ),
        pytest.param(
            """
            INSERT INTO bookings (
                user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (1, 1, "2030-01-15", 600, 540, "individual", 1),
            "CHECK constraint failed",
            id="DB-008",
        ),
        pytest.param(
            """
            INSERT INTO bookings (
                user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (1, 1, "2030-01-15", 540, 600,
             "individual", 1, "unknown"),
            "CHECK constraint failed",
            id="DB-009",
        ),
    ],
)
def test_database_constraints(db, sql, params, error):
    with pytest.raises(sqlite3.IntegrityError, match=error):
        db.execute(sql, params)


@pytest.mark.parametrize(
    "status, conflict",
    [
        pytest.param("pending", True, id="DB-010"),
        pytest.param("approved", True, id="DB-011"),
        pytest.param("rejected", False, id="DB-012"),
        pytest.param("cancelled", False, id="DB-013"),
        pytest.param("completed", False, id="DB-014"),
    ],
)
def test_overlap_by_status(db, status, conflict):
    add_booking(db, status=status)

    if conflict:
        with pytest.raises(
            sqlite3.IntegrityError,
            match="BOOKING_CONFLICT",
        ):
            add_booking(db, user_id=2, start=570, end=630)

        assert db.execute(
            "SELECT COUNT(*) FROM bookings"
        ).fetchone()[0] == 1

    else:
        add_booking(db, user_id=2, start=570, end=630)

        assert db.execute(
            "SELECT COUNT(*) FROM bookings"
        ).fetchone()[0] == 2


def test_DB_015_adjacent_booking(db):
    add_booking(db, start=540, end=600)
    add_booking(db, user_id=2, start=600, end=660)

    assert db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0] == 2


@pytest.mark.parametrize(
    "room_id, booking_date",
    [
        pytest.param(2, "2030-01-15", id="DB-016"),
        pytest.param(1, "2030-01-16", id="DB-017"),
    ],
)
def test_independent_booking(db, room_id, booking_date):
    add_booking(db)

    add_booking(
        db,
        user_id=2,
        room_id=room_id,
        booking_date=booking_date,
    )

    assert db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0] == 2


def test_DB_018_update_conflict(db):
    add_booking(db)

    booking_id = add_booking(
        db,
        user_id=2,
        status="cancelled",
    )

    with pytest.raises(
        sqlite3.IntegrityError,
        match="BOOKING_CONFLICT",
    ):
        db.execute(
            "UPDATE bookings SET status = ? WHERE id = ?",
            ("approved", booking_id),
        )

    status = db.execute(
        "SELECT status FROM bookings WHERE id = ?",
        (booking_id,),
    ).fetchone()[0]

    assert status == "cancelled"


def test_DB_019_transaction_rollback(db):
    db.execute("BEGIN")

    add_booking(db)

    assert db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0] == 1

    db.execute("ROLLBACK")

    assert db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0] == 0
