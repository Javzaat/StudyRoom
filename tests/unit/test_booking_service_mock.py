from contextlib import nullcontext
from datetime import datetime
from unittest.mock import create_autospec

import pytest

from app.repositories.booking_repository import BookingRepository
from app.services.booking_service import (
    BookingError,
    BookingService,
    LOCAL_ZONE,
)


@pytest.fixture
def mock_repository():
    repo = create_autospec(
        BookingRepository,
        instance=True,
        spec_set=True,
    )

    repo.transaction.return_value = nullcontext()
    repo.get_user.return_value = {"role": "student"}
    repo.get_room.return_value = {
        "capacity": 4,
        "is_active": 1,
    }
    repo.active_intervals.return_value = []
    repo.insert_booking.return_value = 101

    return repo


@pytest.fixture
def service(mock_repository):
    return BookingService(
        mock_repository,
        clock=lambda: datetime(
            2030, 1, 15, 8, 0, tzinfo=LOCAL_ZONE
        ),
    )


def request_booking(service, attendees=1):
    return service.create_booking(
        1,
        room_id=1,
        booking_date="2030-01-15",
        start=540,
        end=600,
        booking_type="individual",
        attendees=attendees,
    )


def test_MS_001_successful_booking(
    service, mock_repository
):
    assert request_booking(service) == 101

    mock_repository.insert_booking.assert_called_once_with(
        user_id=1,
        room_id=1,
        booking_date="2030-01-15",
        start=540,
        end=600,
        booking_type="individual",
        attendees=1,
    )


def test_MS_002_conflict_prevents_insert(
    service, mock_repository
):
    mock_repository.active_intervals.return_value = [
        {"start_minute": 570, "end_minute": 630}
    ]

    with pytest.raises(
        BookingError, match="BOOKING_CONFLICT"
    ):
        request_booking(service)

    mock_repository.insert_booking.assert_not_called()


def test_MS_003_invalid_request_prevents_insert(
    service, mock_repository
):
    with pytest.raises(
        BookingError, match="INVALID_ATTENDEES"
    ):
        request_booking(service, attendees=2)

    mock_repository.active_intervals.assert_not_called()
    mock_repository.insert_booking.assert_not_called()
