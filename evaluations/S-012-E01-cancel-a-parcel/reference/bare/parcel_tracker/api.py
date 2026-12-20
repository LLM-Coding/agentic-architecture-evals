"""The customer API: what customers call."""

from parcel_tracker.service import TrackingService


class CustomerApi:
    def __init__(self, service: TrackingService) -> None:
        self._service = service

    def register_parcel(self, parcel_id: str) -> None:
        self._service.register(parcel_id)

    def get_status(self, parcel_id: str) -> str:
        return self._service.status(parcel_id)

    def cancel_parcel(self, parcel_id: str) -> None:
        self._service.cancel(parcel_id)
