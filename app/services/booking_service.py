import sqlite3

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.booking_request import validate_booking_request
from app.domain.booking_state import transition_booking
from app.domain.time_slot import overlaps


LOCAL_ZONE = ZoneInfo("Asia/Ulaanbaatar")


class BookingError(Exception):
    pass


def local_now():
    return datetime.now(LOCAL_ZONE)


def parse_booking_date(value):
    if type(value) is not str:
        raise BookingError("INVALID_DATE")

    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise BookingError("INVALID_DATE") from exc

    if day.isoformat() != value:
        raise BookingError("INVALID_DATE")

    return day


def booking_datetime(day, minute):
    return (
        datetime.combine(day, time.min, tzinfo=LOCAL_ZONE)
        + timedelta(minutes=minute)
    )


class BookingService:
    def __init__(self, repository, clock=local_now):
        self.repository = repository
        self.clock = clock

    def create_booking(
        self,
        actor_id,
        *,
        room_id,
        booking_date,
        start,
        end,
        booking_type,
        attendees,
    ):
        repo = self.repository

        with repo.transaction():
            actor = repo.get_user(actor_id)

            if actor is None:
                raise BookingError("UNAUTHENTICATED")

            if actor["role"] != "student":
                raise BookingError("FORBIDDEN")

            room = repo.get_room(room_id)

            if room is None or not room["is_active"]:
                raise BookingError("ROOM_UNAVAILABLE")

            result = validate_booking_request(
                booking_type,
                start,
                end,
                attendees,
                room["capacity"],
            )

            if result != "OK":
                raise BookingError(result)

            day = parse_booking_date(booking_date)

            if booking_datetime(day, start) <= self.clock():
                raise BookingError("BOOKING_IN_PAST")

            for interval in repo.active_intervals(
                room_id, booking_date
            ):
                if overlaps(
                    start,
                    end,
                    interval["start_minute"],
                    interval["end_minute"],
                ):
                    raise BookingError("BOOKING_CONFLICT")

            try:
                return repo.insert_booking(
                    user_id=actor_id,
                    room_id=room_id,
                    booking_date=booking_date,
                    start=start,
                    end=end,
                    booking_type=booking_type,
                    attendees=attendees,
                )
            except sqlite3.IntegrityError as exc:
                if str(exc) == "BOOKING_CONFLICT":
                    raise BookingError("BOOKING_CONFLICT") from exc
                raise

    def change_status(self, actor_id, booking_id, action):
        repo = self.repository

        with repo.transaction():
            actor = repo.get_user(actor_id)

            if actor is None:
                raise BookingError("UNAUTHENTICATED")

            booking = repo.get_booking(booking_id)

            if booking is None:
                raise BookingError("BOOKING_NOT_FOUND")

            if action == "cancel":
                if booking["user_id"] != actor_id:
                    raise BookingError("FORBIDDEN")

            elif action in ("approve", "reject", "complete"):
                if actor["role"] != "admin":
                    raise BookingError("FORBIDDEN")

            else:
                raise BookingError("INVALID_TRANSITION")

            try:
                next_status = transition_booking(
                    booking["status"], action
                )
            except ValueError as exc:
                raise BookingError("INVALID_TRANSITION") from exc

            day = parse_booking_date(booking["booking_date"])

            start = booking_datetime(
                day, booking["start_minute"]
            )
            end = booking_datetime(
                day, booking["end_minute"]
            )
            now = self.clock()

            if action in ("approve", "reject", "cancel") and now >= start:
                raise BookingError("BOOKING_ALREADY_STARTED")

            if action == "complete" and now < end:
                raise BookingError("BOOKING_NOT_ENDED")

            repo.update_status(booking_id, next_status)

            return next_status
