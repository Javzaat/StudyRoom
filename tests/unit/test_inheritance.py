import pytest

from app.domain.booking_policy import (
    BookingPolicy,
    IndividualBookingPolicy,
    GroupBookingPolicy,
)

from app.domain.booking_request import (
    validate_booking_request,
)


@pytest.mark.parametrize(
    "policy_class",
    [
        pytest.param(
            IndividualBookingPolicy, id="INH-001"
        ),
        pytest.param(
            GroupBookingPolicy, id="INH-002"
        ),
    ],
)
def test_inherited_validation(policy_class):
    policy = policy_class()

    assert issubclass(policy_class, BookingPolicy)
    assert isinstance(policy, BookingPolicy)

    assert policy.validate_duration(60) is True
    assert policy.validate_duration(0) is False
    assert policy.validate_duration("60") is False
    assert policy.validate_duration(None) is False


@pytest.mark.parametrize(
    "policy_class, expected",
    [
        pytest.param(
            IndividualBookingPolicy, True,
            id="INH-003"
        ),
        pytest.param(
            GroupBookingPolicy, False,
            id="INH-004"
        ),
    ],
)
def test_polymorphic_duration(policy_class, expected):
    policy: BookingPolicy = policy_class()

    assert policy.validate_duration(100) is expected


@pytest.mark.parametrize(
    "policy_class, booking_type, attendees",
    [
        pytest.param(
            IndividualBookingPolicy,
            "individual", 1, id="INH-005"
        ),
        pytest.param(
            GroupBookingPolicy,
            "group", 2, id="INH-006"
        ),
    ],
)
def test_policy_used_by_booking_request(
    monkeypatch,
    policy_class,
    booking_type,
    attendees,
):
    calls = []
    original = policy_class.validate_duration

    def tracked_validation(self, minutes):
        calls.append((type(self), minutes))
        return original(self, minutes)

    monkeypatch.setattr(
        policy_class,
        "validate_duration",
        tracked_validation,
    )

    result = validate_booking_request(
        booking_type,
        540,
        600,
        attendees,
        4,
    )

    assert result == "OK"
    assert calls == [(policy_class, 60)]
