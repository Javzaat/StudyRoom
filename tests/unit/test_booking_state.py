import pytest

from app.domain.booking_state import transition_booking


@pytest.mark.parametrize(
    "status, action, expected",
    [
        pytest.param("pending", "approve", "approved", id="UT-058"),
        pytest.param("pending", "reject", "rejected", id="UT-059"),
        pytest.param("pending", "cancel", "cancelled", id="UT-060"),
        pytest.param("pending", "complete", None, id="UT-061"),

        pytest.param("approved", "approve", None, id="UT-062"),
        pytest.param("approved", "reject", None, id="UT-063"),
        pytest.param("approved", "cancel", "cancelled", id="UT-064"),
        pytest.param("approved", "complete", "completed", id="UT-065"),

        pytest.param("rejected", "approve", None, id="UT-066"),
        pytest.param("rejected", "reject", None, id="UT-067"),
        pytest.param("rejected", "cancel", None, id="UT-068"),
        pytest.param("rejected", "complete", None, id="UT-069"),

        pytest.param("cancelled", "approve", None, id="UT-070"),
        pytest.param("cancelled", "reject", None, id="UT-071"),
        pytest.param("cancelled", "cancel", None, id="UT-072"),
        pytest.param("cancelled", "complete", None, id="UT-073"),

        pytest.param("completed", "approve", None, id="UT-074"),
        pytest.param("completed", "reject", None, id="UT-075"),
        pytest.param("completed", "cancel", None, id="UT-076"),
        pytest.param("completed", "complete", None, id="UT-077"),

        pytest.param("unknown", "approve", None, id="UT-078"),
        pytest.param("pending", "unknown", None, id="UT-079"),
    ],
)
def test_booking_state_transition(status, action, expected):
    if expected is None:
        with pytest.raises(ValueError, match="INVALID_TRANSITION"):
            transition_booking(status, action)
    else:
        assert transition_booking(status, action) == expected
