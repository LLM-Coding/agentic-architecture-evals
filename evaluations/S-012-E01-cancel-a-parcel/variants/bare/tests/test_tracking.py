import pytest

from parcel_tracker.app import build
from parcel_tracker.model import UnknownParcel


def test_registered_parcel_reports_registered():
    app = build()

    app.api.register_parcel("p-1")

    assert app.api.get_status("p-1") == "registered"


def test_status_follows_the_events_of_the_carrier():
    app = build()
    app.api.register_parcel("p-1")

    app.carrier.push("c-100", "p-1", "in_transit", "2026-03-01T08:00:00Z")

    assert app.api.get_status("p-1") == "in_transit"


def test_unknown_parcel_has_no_status():
    app = build()

    with pytest.raises(UnknownParcel):
        app.api.get_status("p-404")
