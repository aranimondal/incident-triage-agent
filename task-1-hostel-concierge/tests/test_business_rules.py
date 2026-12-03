import pytest
from hostel_concierge import mcp_server
from hostel_concierge.mcp_server import get_own_booking, request_booking_action, submit_order


def test_booking_is_bound_to_guest():
    assert get_own_booking("G-305", "305")["room"] == "305"
    with pytest.raises(PermissionError):
        get_own_booking("G-305", "204")


def test_checkin_only_for_booked_guest():
    assert request_booking_action("G-118", "118", "check-in", "tomorrow")["action"] == "check-in"
    with pytest.raises(ValueError):
        request_booking_action("G-305", "305", "check-in", "tomorrow")


def test_out_of_stock_item_rejected():
    with pytest.raises(ValueError, match="out of stock"):
        submit_order("G-305", "305", [{"name": "Paneer wrap", "quantity": 1}])


def test_kitchen_status_works_without_windows_iana_timezone_database(monkeypatch):
    def missing_zone(_name):
        raise mcp_server.ZoneInfoNotFoundError("timezone database unavailable")

    monkeypatch.setattr(mcp_server, "ZoneInfo", missing_zone)
    monkeypatch.setenv("HOSTEL_DEMO_TIME", "2026-12-03T08:00:00+05:30")

    status = mcp_server.kitchen_status()

    assert status["is_open"] is True
    assert status["current_meal"] == "breakfast"
    assert status["checked_at"].endswith("+05:30")
