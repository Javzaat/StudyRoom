def _validate_interval(start: int, end: int) -> None:
    if type(start) is not int or type(end) is not int:
        raise ValueError("Time must be expressed in integer minutes")

    if not 0 <= start < end <= 1440:
        raise ValueError("Invalid time interval")


def overlaps(
    first_start: int,
    first_end: int,
    second_start: int,
    second_end: int,
) -> bool:
    _validate_interval(first_start, first_end)
    _validate_interval(second_start, second_end)

    return (
        first_start < second_end
        and second_start < first_end
    )
