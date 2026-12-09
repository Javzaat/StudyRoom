class BookingPolicy:
    def validate_duration(self, minutes: int) -> bool:
        return False


class IndividualBookingPolicy(BookingPolicy):
    pass


class GroupBookingPolicy(BookingPolicy):
    pass
