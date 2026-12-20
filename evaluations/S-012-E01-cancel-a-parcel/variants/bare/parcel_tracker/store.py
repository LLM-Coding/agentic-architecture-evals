"""The event log: what happened to every parcel, in the order it became known."""

from parcel_tracker.model import Event


class EventLog:
    def __init__(self) -> None:
        self._events: list[Event] = []

    def append(self, event: Event) -> None:
        self._events.append(event)

    def has(self, event_id: str) -> bool:
        return any(event.id == event_id for event in self._events)

    def of_parcel(self, parcel_id: str) -> tuple[Event, ...]:
        return tuple(event for event in self._events if event.parcel_id == parcel_id)
