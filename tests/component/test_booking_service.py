from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from threading import Barrier

import pytest

from app.database import connect_database, initialize_database
from app.repositories.booking_repository import BookingRepository
from app.services.booking_service import (
    BookingError,
    BookingService,
    LOCAL_ZONE,
)


def fixed_now():
    return datetime(
        2030, 1, 15, 8, 0, tzinfo=LOCAL_ZONE
    )


@pytest.fixture
def database_path(tmp_path):
    path = tmp_path / "service.db"
    initialize_database(path)

    with closing(connect_database(path)) as db:
        db.executemany(
            """
            INSERT INTO users
                (id, username, display_name, password_hash, role)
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
            INSERT INTO rooms
                (id, name, capacity, is_active)
            VALUES (?, ?, ?, ?)
            """,
            [
                (1, "A-101", 4, 1),
                (2, "A-102", 8, 0),
            ],
        )

    return path


@pytest.fixture
def service(database_path):
    with closing(connect_database(database_path)) as db:
        yield BookingService(
            BookingRepository(db),
            clock=fixed_now,
        )


def create_booking(service, actor=1, **changes):
    data = {
        "room_id": 1,
        "booking_date": "2030-01-15",
        "start": 540,
        "end": 600,
        "booking_type": "individual",
        "attendees": 1,
    }
    data.update(changes)

    return service.create_booking(actor, **data)


def test_SV_001_create_booking(service):
    booking_id = create_booking(service)

    row = service.repository.get_booking(booking_id)

    assert row["user_id"] == 1
    assert row["status"] == "pending"
    assert row["start_minute"] == 540
    assert row["end_minute"] == 600


@pytest.mark.parametrize(
    "changes, error",
    [
        pytest.param(
            {"attendees": 2},
            "INVALID_ATTENDEES",
            id="SV-002",
        ),
        pytest.param(
            {"booking_date": "2030-02-30"},
            "INVALID_DATE",
            id="SV-003",
        ),
        pytest.param(
            {"booking_date": "2030-01-14"},
            "BOOKING_IN_PAST",
            id="SV-004",
        ),
        pytest.param(
            {"room_id": 2},
            "ROOM_UNAVAILABLE",
            id="SV-005",
        ),
        pytest.param(
            {"room_id": 999},
            "ROOM_UNAVAILABLE",
            id="SV-006",
        ),
    ],
)
def test_invalid_booking(service, changes, error):
    with pytest.raises(BookingError, match=error):
        create_booking(service, **changes)

    count = service.repository.db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0]

    assert count == 0


def test_SV_007_booking_conflict(service):
    create_booking(service)

    with pytest.raises(
        BookingError, match="BOOKING_CONFLICT"
    ):
        create_booking(
            service, actor=2, start=570, end=630
        )

    count = service.repository.db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0]

    assert count == 1


def test_SV_008_adjacent_booking(service):
    first = create_booking(service)

    second = create_booking(
        service, actor=2, start=600, end=660
    )

    assert first != second


def test_SV_009_cancel_other_users_booking(service):
    booking_id = create_booking(service)

    with pytest.raises(BookingError, match="FORBIDDEN"):
        service.change_status(2, booking_id, "cancel")

    assert service.repository.get_booking(
        booking_id
    )["status"] == "pending"


def test_SV_010_student_cannot_approve(service):
    booking_id = create_booking(service)

    with pytest.raises(BookingError, match="FORBIDDEN"):
        service.change_status(1, booking_id, "approve")


def test_SV_011_approve_and_cancel(service):
    booking_id = create_booking(service)

    assert service.change_status(
        3, booking_id, "approve"
    ) == "approved"

    assert service.change_status(
        1, booking_id, "cancel"
    ) == "cancelled"

    assert service.repository.get_booking(
        booking_id
    )["status"] == "cancelled"


def test_SV_012_late_cancellation(service):
    booking_id = create_booking(service)

    service.clock = lambda: datetime(
        2030, 1, 15, 9, 0, tzinfo=LOCAL_ZONE
    )

    with pytest.raises(
        BookingError, match="BOOKING_ALREADY_STARTED"
    ):
        service.change_status(1, booking_id, "cancel")


def test_SV_013_completion_time(service):
    booking_id = create_booking(service)

    service.change_status(3, booking_id, "approve")

    with pytest.raises(
        BookingError, match="BOOKING_NOT_ENDED"
    ):
        service.change_status(3, booking_id, "complete")

    service.clock = lambda: datetime(
        2030, 1, 15, 10, 0, tzinfo=LOCAL_ZONE
    )

    assert service.change_status(
        3, booking_id, "complete"
    ) == "completed"


def test_SV_014_rejected_booking_releases_slot(service):
    first = create_booking(service)

    service.change_status(3, first, "reject")

    second = create_booking(service, actor=2)

    assert first != second


def test_SV_015_concurrent_booking(database_path):
    barrier = Barrier(2, timeout=10)

    def worker(actor):
        with closing(connect_database(database_path)) as db:
            service = BookingService(
                BookingRepository(db),
                clock=fixed_now,
            )

            barrier.wait()

            try:
                create_booking(service, actor=actor)
                return "CREATED"
            except BookingError as exc:
                return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [1, 2]))

    assert sorted(results) == [
        "BOOKING_CONFLICT", "CREATED"
    ]

    with closing(connect_database(database_path)) as db:
        count = db.execute(
            "SELECT COUNT(*) FROM bookings"
        ).fetchone()[0]

        assert count == 1
        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

    print("Concurrent requests: 2")
    print("Created bookings: 1")
    print("Rejected conflicts: 1")
    print("Database bookings: 1")


def test_SV_016_unknown_user(service):
    with pytest.raises(
        BookingError, match="UNAUTHENTICATED"
    ):
        create_booking(service, actor=999)


def test_SV_017_admin_booking_permission(service):
    with pytest.raises(
        BookingError, match="FORBIDDEN"
    ):
        create_booking(service, actor=3)


def test_SV_018_late_rejection(service):
    booking_id = create_booking(service)

    service.clock = lambda: datetime(
        2030, 1, 15, 9, 0, tzinfo=LOCAL_ZONE
    )

    with pytest.raises(
        BookingError, match="BOOKING_ALREADY_STARTED"
    ):
        service.change_status(3, booking_id, "reject")

    assert service.repository.get_booking(
        booking_id
    )["status"] == "pending"
