import pytest

from app.domain.booking_policy import (
    IndividualBookingPolicy,
    GroupBookingPolicy,
)


@pytest.mark.parametrize(
    "minutes, expected",
    [
        pytest.param(29, False, id="UT-001"),
        pytest.param(30, True, id="UT-002"),
        pytest.param(31, True, id="UT-003"),
        pytest.param(119, True, id="UT-004"),
        pytest.param(120, True, id="UT-005"),
        pytest.param(121, False, id="UT-006"),
    ],
)
def test_individual_duration(minutes, expected):
    policy = IndividualBookingPolicy()
    assert policy.validate_duration(minutes) == expected


@pytest.mark.parametrize(
    "minutes, expected",
    [
        pytest.param(29, False, id="UT-007"),
        pytest.param(30, True, id="UT-008"),
        pytest.param(31, True, id="UT-009"),
        pytest.param(89, True, id="UT-010"),
        pytest.param(90, True, id="UT-011"),
        pytest.param(91, False, id="UT-012"),
    ],
)
def test_group_duration(minutes, expected):
    policy = GroupBookingPolicy()
    assert policy.validate_duration(minutes) == expected
