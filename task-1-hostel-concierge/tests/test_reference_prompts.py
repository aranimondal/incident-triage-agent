from hostel_concierge.context import GuestContext
from hostel_concierge.orchestrator import Orchestrator
CTX=GuestContext("G-305","305")
def test_r1_booking_read():
    assert "checkout: 2026-12-05" in Orchestrator().handle("r1",CTX,"When is my checkout, and which room am I in?")["message"]
def test_r3_order_approval():
    r=Orchestrator().handle("r3",CTX,"Order a veg sandwich and a coffee to my room.")
    assert r["paused"] and r["proposal"]["total"]==190
def test_r4_followup_memory():
    a=Orchestrator(); a.handle("r4",CTX,"Is the kitchen open now?")
    assert "Today's menu" in a.handle("r4",CTX,"and what's on the menu?")["message"]
