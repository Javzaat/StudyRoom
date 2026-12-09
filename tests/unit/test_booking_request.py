import pytest

from app.domain.booking_request import validate_booking_request


@pytest.mark.parametrize(
    "kind, start, end, attendees, capacity, expected",
    [
        pytest.param(
            "individual", 480, 510, 1, 4,
            "OK", id="UT-035"
        ),
        pytest.param(
            "individual", 1080, 1200, 1, 4,
            "OK", id="UT-036"
        ),
        pytest.param(
            "group", 1110, 1200, 4, 4,
            "OK", id="UT-037"
        ),
        pytest.param(
            "group", 540, 570, 2, 4,
            "OK", id="UT-038"
        ),
        pytest.param(
            "individual", 479, 509, 1, 4,
            "INVALID_TIME", id="UT-039"
        ),
        pytest.param(
            "individual", 1171, 1201, 1, 4,
            "INVALID_TIME", id="UT-040"
        ),
        pytest.param(
            "individual", 600, 600, 1, 4,
            "INVALID_TIME", id="UT-041"
        ),
        pytest.param(
            "individual", 660, 600, 1, 4,
            "INVALID_TIME", id="UT-042"
        ),
        pytest.param(
            "individual", "540", 600, 1, 4,
            "INVALID_TIME", id="UT-043"
        ),
        pytest.param(
            "individual", 540, 600.5, 1, 4,
            "INVALID_TIME", id="UT-044"
        ),
        pytest.param(
            "individual", 540, 569, 1, 4,
            "INVALID_DURATION", id="UT-045"
        ),
        pytest.param(
            "individual", 540, 661, 1, 4,
            "INVALID_DURATION", id="UT-046"
        ),
        pytest.param(
            "group", 540, 631, 2, 4,
            "INVALID_DURATION", id="UT-047"
        ),
        pytest.param(
            "individual", 540, 600, 2, 4,
            "INVALID_ATTENDEES", id="UT-048"
        ),
        pytest.param(
            "group", 540, 600, 1, 4,
            "INVALID_ATTENDEES", id="UT-049"
        ),
        pytest.param(
            "group", 540, 600, 5, 4,
            "INVALID_ATTENDEES", id="UT-050"
        ),
        pytest.param(
            "group", 540, 600, 0, 4,
            "INVALID_ATTENDEES", id="UT-051"
        ),
        pytest.param(
            "group", 540, 600, 2, 1,
            "INVALID_ATTENDEES", id="UT-052"
        ),
        pytest.param(
            "group", 540, 600, "2", 4,
            "INVALID_ATTENDEES", id="UT-053"
        ),
        pytest.param(
            "group", 540, 600, 2, True,
            "INVALID_CAPACITY", id="UT-054"
        ),
        pytest.param(
            "unknown", 540, 600, 1, 4,
            "INVALID_BOOKING_TYPE", id="UT-055"
        ),
        pytest.param(
            "group", 540, 600, True, 4,
            "INVALID_ATTENDEES", id="UT-056"
        ),
        pytest.param(
            "individual", 540, 600, 1, 0,
            "INVALID_CAPACITY", id="UT-057"
        ),
    ],
)
def test_booking_request(
    kind, start, end, attendees, capacity, expected
):
    result = validate_booking_request(
        kind, start, end, attendees, capacity
    )
    assert result == expected
