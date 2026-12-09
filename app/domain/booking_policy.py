from abc import ABC, abstractmethod


class BookingPolicy(ABC):
    @abstractmethod
    def validate_duration(self, minutes: int) -> bool:
        raise NotImplementedError


class IndividualBookingPolicy(BookingPolicy):
    def validate_duration(self, minutes: int) -> bool:
        return 30 <= minutes <= 120


class GroupBookingPolicy(BookingPolicy):
    def validate_duration(self, minutes: int) -> bool:
        return 30 <= minutes <= 90
