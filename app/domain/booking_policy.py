from abc import ABC, abstractmethod


class BookingPolicy(ABC):
    def validate_duration(self, minutes: object) -> bool:
        if type(minutes) is not int:
            return False

        return 30 <= minutes <= self.max_duration()

    @abstractmethod
    def max_duration(self) -> int:
        raise NotImplementedError


class IndividualBookingPolicy(BookingPolicy):
    def max_duration(self) -> int:
        return 120


class GroupBookingPolicy(BookingPolicy):
    def max_duration(self) -> int:
        return 90
