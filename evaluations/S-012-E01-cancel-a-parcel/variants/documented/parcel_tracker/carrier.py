"""The carrier endpoint: where carriers push their events."""

from parcel_tracker.ingest import EventIngest
from parcel_tracker.model import Event


class CarrierEndpoint:
    def __init__(self, ingest: EventIngest) -> None:
        self._ingest = ingest

    def push(self, event_id: str, parcel_id: str, kind: str, at: str) -> bool:
        return self._ingest.accept(Event(id=event_id, parcel_id=parcel_id, kind=kind, at=at))
