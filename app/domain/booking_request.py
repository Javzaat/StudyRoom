from app.domain.booking_policy import (
    IndividualBookingPolicy,
    GroupBookingPolicy,
)


OPENING_TIME = 8 * 60
CLOSING_TIME = 20 * 60


def validate_booking_request(
    booking_type: str,
    start: int,
    end: int,
    attendees: int,
    capacity: int,
) -> str:
    if booking_type == "individual":
        policy = IndividualBookingPolicy()
        minimum_attendees = 1
        maximum_attendees = 1
    elif booking_type == "group":
        policy = GroupBookingPolicy()
        minimum_attendees = 2
        maximum_attendees = capacity
    else:
        return "INVALID_BOOKING_TYPE"

    if type(capacity) is not int or capacity < 1:
        return "INVALID_CAPACITY"

    if type(start) is not int or type(end) is not int:
        return "INVALID_TIME"

    if not OPENING_TIME <= start < end <= CLOSING_TIME:
        return "INVALID_TIME"

    if not policy.validate_duration(end - start):
        return "INVALID_DURATION"

    if type(attendees) is not int:
        return "INVALID_ATTENDEES"

    if not minimum_attendees <= attendees <= maximum_attendees:
        return "INVALID_ATTENDEES"

    return "OK"
