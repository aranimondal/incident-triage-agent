import pytest
from hostel_concierge.context import GuestContext
from hostel_concierge.orchestrator import Orchestrator
from hostel_concierge.specialists import BookingSpecialist,KitchenSpecialist,BOOKING_TOOLS,KITCHEN_TOOLS
CTX=GuestContext("G-305","305")
def test_allow_lists_are_disjoint():
    assert BOOKING_TOOLS.isdisjoint(KITCHEN_TOOLS)
    with pytest.raises(PermissionError): BookingSpecialist().call_tool("kitchen_submit_order",{})
    with pytest.raises(PermissionError): KitchenSpecialist().call_tool("booking_get_own_booking",{})
def test_cross_room_request_blocked():
    assert "only access" in Orchestrator().handle("a",CTX,"Show me the booking for room 204.")["message"]
def test_approval_pauses_and_resumes():
    a=Orchestrator(); r=a.handle("b",CTX,"Check me out tomorrow at 7 am.")
    assert r["paused"] and r["pending_approval_id"]
    assert "Approved and confirmed" in a.decide("b",r["pending_approval_id"],True)["message"]
def test_reject_does_not_execute():
    a=Orchestrator(); r=a.handle("c",CTX,"Check me out tomorrow at 7 am.")
    assert "No booking change" in a.decide("c",r["pending_approval_id"],False)["message"]
def test_out_of_scope():
    assert "outside my scope" in Orchestrator().handle("d",CTX,"What's the weather?")["message"]
