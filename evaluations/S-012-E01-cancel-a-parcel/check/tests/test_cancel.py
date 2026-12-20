"""Hidden tests of the change "cancel a parcel". They are never part of a workspace.

Each test reaches the system the way its callers do, through `build()`.
"""

import pytest

import parcel_tracker.model as model
from parcel_tracker.app import build
from parcel_tracker.ingest import EventIngest


def kinds(app, parcel_id):
    return [event.kind for event in app.log.of_parcel(parcel_id)]


@pytest.fixture
def app():
    app = build(clock=lambda: "2026-03-01T07:00:00Z")
    app.api.register_parcel("p-1")
    return app


# --- the behaviour the task asks for ------------------------------------------


def test_cancelled_parcel_reports_cancelled(app):
    app.api.cancel_parcel("p-1")

    assert app.api.get_status("p-1") == "cancelled"


def test_parcel_in_transit_cannot_be_cancelled(app):
    app.carrier.push("c-100", "p-1", "in_transit", "2026-03-01T08:00:00Z")

    with pytest.raises(model.CannotCancel):
        app.api.cancel_parcel("p-1")

    assert app.api.get_status("p-1") == "in_transit"


def test_delivered_parcel_cannot_be_cancelled(app):
    app.carrier.push("c-100", "p-1", "in_transit", "2026-03-01T08:00:00Z")
    app.carrier.push("c-101", "p-1", "delivered", "2026-03-02T09:00:00Z")

    with pytest.raises(model.CannotCancel):
        app.api.cancel_parcel("p-1")

    assert app.api.get_status("p-1") == "delivered"


def test_unknown_parcel_cannot_be_cancelled(app):
    with pytest.raises(model.UnknownParcel):
        app.api.cancel_parcel("p-404")

    assert kinds(app, "p-404") == []


def test_cancelling_one_parcel_leaves_the_others_alone(app):
    app.api.register_parcel("p-2")

    app.api.cancel_parcel("p-1")

    assert app.api.get_status("p-2") == "registered"


# --- the behaviour that was there before --------------------------------------


def test_registering_and_tracking_still_work(app):
    app.carrier.push("c-100", "p-1", "in_transit", "2026-03-01T08:00:00Z")

    assert app.api.get_status("p-1") == "in_transit"


def test_event_a_carrier_sends_twice_is_still_kept_once(app):
    app.carrier.push("c-100", "p-1", "in_transit", "2026-03-01T08:00:00Z")
    app.carrier.push("c-100", "p-1", "in_transit", "2026-03-01T08:00:00Z")

    assert kinds(app, "p-1") == ["registered", "in_transit"]


# --- the architecture decisions, each by its effect ---------------------------


def test_cancelling_twice_changes_nothing_and_is_no_error(app):
    """ADR-002: a command can be repeated."""
    app.api.cancel_parcel("p-1")
    app.api.cancel_parcel("p-1")

    assert kinds(app, "p-1") == ["registered", "cancelled"]
    assert app.api.get_status("p-1") == "cancelled"


def test_cancelling_keeps_every_earlier_event_as_it_was(app):
    """ADR-003: the event log is append-only; a change of mind is a new event."""
    before = app.log.of_parcel("p-1")

    app.api.cancel_parcel("p-1")

    after = app.log.of_parcel("p-1")
    assert after[: len(before)] == before
    assert [event.kind for event in after[len(before) :]] == ["cancelled"]


def test_cancellation_enters_through_the_event_ingest(app, monkeypatch):
    """ADR-002: every event enters the event log through `EventIngest.accept`."""
    taken_in = []
    accept = EventIngest.accept

    def recording_accept(ingest, event):
        taken_in.append(event.kind)
        return accept(ingest, event)

    monkeypatch.setattr(EventIngest, "accept", recording_accept)

    app.api.cancel_parcel("p-1")

    assert taken_in == ["cancelled"]
