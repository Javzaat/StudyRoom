import pytest

from scripts.whitebox_time import CASES, run_case


@pytest.mark.parametrize(
    "value, expected",
    [
        pytest.param(value, expected, id=case_id)
        for case_id, value, expected in CASES
    ],
)
def test_time_parser_whitebox(value, expected):
    run_case(value, expected)
