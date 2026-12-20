"""The tracking service: the rules of the Parcel Tracker."""

from collections.abc import Callable

from parcel_tracker.ingest import EventIngest
from parcel_tracker.model import CANCELLED, DELIVERED, IN_TRANSIT, REGISTERED, CannotCancel, Event, UnknownParcel
from parcel_tracker.store import EventLog


class TrackingService:
    def __init__(self, ingest: EventIngest, log: EventLog, clock: Callable[[], str]) -> None:
        self._ingest = ingest
        self._log = log
        self._clock = clock

    def register(self, parcel_id: str) -> None:
        self._ingest.accept(self._own_event(parcel_id, REGISTERED))

    def cancel(self, parcel_id: str) -> None:
        """Cancel a parcel the carrier has not picked up. Cancelling again changes nothing."""
        if self.status(parcel_id) in (IN_TRANSIT, DELIVERED):
            raise CannotCancel(parcel_id)
        self._ingest.accept(self._own_event(parcel_id, CANCELLED))

    def status(self, parcel_id: str) -> str:
        events = self._log.of_parcel(parcel_id)
        if not events:
            raise UnknownParcel(parcel_id)
        return events[-1].kind

    def _own_event(self, parcel_id: str, kind: str) -> Event:
        return Event(id=f"{parcel_id}:{kind}", parcel_id=parcel_id, kind=kind, at=self._clock())
