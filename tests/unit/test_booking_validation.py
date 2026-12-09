import pytest

from app.domain.booking_policy import (
    IndividualBookingPolicy,
    GroupBookingPolicy,
)
from app.domain.time_slot import overlaps


@pytest.mark.parametrize(
    "policy, minutes",
    [
        pytest.param(
            IndividualBookingPolicy(), 60.5, id="UT-013"
        ),
        pytest.param(
            IndividualBookingPolicy(), "60", id="UT-014"
        ),
        pytest.param(
            IndividualBookingPolicy(), None, id="UT-015"
        ),
        pytest.param(
            IndividualBookingPolicy(), True, id="UT-016"
        ),
        pytest.param(
            GroupBookingPolicy(), 60.5, id="UT-017"
        ),
        pytest.param(
            GroupBookingPolicy(), "60", id="UT-018"
        ),
        pytest.param(
            GroupBookingPolicy(), None, id="UT-019"
        ),
        pytest.param(
            GroupBookingPolicy(), True, id="UT-020"
        ),
    ],
)
def test_invalid_duration_type(policy, minutes):
    assert policy.validate_duration(minutes) is False


@pytest.mark.parametrize(
    "start, end, expected",
    [
        pytest.param(480, 570, True, id="UT-021"),
        pytest.param(630, 720, True, id="UT-022"),
        pytest.param(570, 600, True, id="UT-023"),
        pytest.param(480, 720, True, id="UT-024"),
        pytest.param(540, 660, True, id="UT-025"),
        pytest.param(480, 540, False, id="UT-026"),
        pytest.param(660, 720, False, id="UT-027"),
        pytest.param(420, 480, False, id="UT-028"),
        pytest.param(720, 780, False, id="UT-029"),
    ],
)
def test_booking_overlap(start, end, expected):
    assert overlaps(540, 660, start, end) is expected


@pytest.mark.parametrize(
    "first_start, first_end, second_start, second_end",
    [
        pytest.param(540, 540, 600, 660, id="UT-030"),
        pytest.param(660, 540, 600, 720, id="UT-031"),
        pytest.param(-1, 60, 540, 660, id="UT-032"),
        pytest.param(540, 660, 720, 1441, id="UT-033"),
        pytest.param(540.5, 660, 600, 720, id="UT-034"),
    ],
)
def test_invalid_time_interval(
    first_start, first_end, second_start, second_end
):
    with pytest.raises(ValueError):
        overlaps(
            first_start,
            first_end,
            second_start,
            second_end,
        )
