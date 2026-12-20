"""The event ingest: takes in the events of carriers and of the system itself."""

from parcel_tracker.model import Event
from parcel_tracker.store import EventLog


class EventIngest:
    def __init__(self, log: EventLog) -> None:
        self._log = log

    def accept(self, event: Event) -> bool:
        """Take an event in. Return False for an event that is already known."""
        if self._log.has(event.id):
            return False
        self._log.append(event)
        return True
