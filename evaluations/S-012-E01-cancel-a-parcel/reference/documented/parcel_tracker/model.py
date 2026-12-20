"""The terms of the Parcel Tracker."""

from dataclasses import dataclass

REGISTERED = "registered"
IN_TRANSIT = "in_transit"
DELIVERED = "delivered"
CANCELLED = "cancelled"


class UnknownParcel(Exception):
    """Nobody registered this parcel."""


class CannotCancel(Exception):
    """The carrier has the parcel already."""


@dataclass(frozen=True)
class Event:
    """Something that happened to a parcel."""

    id: str
    parcel_id: str
    kind: str
    at: str
