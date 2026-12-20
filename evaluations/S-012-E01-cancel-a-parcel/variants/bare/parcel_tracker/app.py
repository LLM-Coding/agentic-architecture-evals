"""The application: every part, wired together."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from parcel_tracker.api import CustomerApi
from parcel_tracker.carrier import CarrierEndpoint
from parcel_tracker.ingest import EventIngest
from parcel_tracker.service import TrackingService
from parcel_tracker.store import EventLog


@dataclass(frozen=True)
class App:
    api: CustomerApi
    carrier: CarrierEndpoint
    log: EventLog


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(clock: Callable[[], str] = utc_now) -> App:
    log = EventLog()
    ingest = EventIngest(log)
    service = TrackingService(ingest, log, clock)
    return App(api=CustomerApi(service), carrier=CarrierEndpoint(ingest), log=log)
