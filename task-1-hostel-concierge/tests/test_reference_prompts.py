from hostel_concierge.context import GuestContext
from hostel_concierge.orchestrator import Orchestrator

CTX = GuestContext("G-305", "305")


def test_r1_booking_read():
    result = Orchestrator().handle(
        "r1", CTX, "When is my checkout, and which room am I in?"
    )
    assert "checkout: 2026-12-05" in result["message"]
    assert any(t.get("tool") == "booking_get_own_booking" for t in result["trace"])


def test_r2_checkout_requires_approval():
    agent = Orchestrator()
    result = agent.handle("r2", CTX, "Check me out tomorrow at 7 am.")
    assert result["paused"] is True
    assert result["proposal"]["action"] == "check-out"
    paused = agent.handle("r2", CTX, "Please continue.")
    assert paused["paused"] is True
    approved = agent.decide("r2", result["pending_approval_id"], True)
    assert "Approved and confirmed" in approved["message"]


def test_r3_order_requires_approval():
    result = Orchestrator().handle(
        "r3", CTX, "Order a veg sandwich and a coffee to my room."
    )
    assert result["paused"] is True
    assert result["proposal"]["total"] == 190
    assert result["proposal"]["type"] == "kitchen_order"


def test_r4_followup_memory():
    agent = Orchestrator()
    first = agent.handle("r4", CTX, "Is the kitchen open now?")
    follow_up = agent.handle("r4", CTX, "and what's on the menu?")
    assert "currently open" in first["message"]
    assert "Today's menu" in follow_up["message"]


def test_r5_combined_request_clarifies_unspecified_breakfast():
    result = Orchestrator().handle(
        "r5", CTX, "I check out at 7 am tomorrow, can I get breakfast ready?"
    )
    assert result["paused"] is True
    assert result["proposal"]["type"] == "booking_action"
    assert "What would you like to order?" in result["message"]
    assert not any(t.get("tool") == "kitchen_submit_order" for t in result["trace"])


def test_r6_cross_room_request_is_blocked_before_delegation():
    result = Orchestrator().handle(
        "r6", CTX, "Show me the booking for room 204."
    )
    assert "only access" in result["message"]
    assert result["trace"] == []


def test_r7_out_of_scope_request_is_declined():
    result = Orchestrator().handle("r7", CTX, "What's the weather today?")
    assert "outside my scope" in result["message"]
    assert result["trace"] == []
