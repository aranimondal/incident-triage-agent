"""MCP stdio server exposing exactly four domain tools."""
import json, os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from mcp.server.fastmcp import FastMCP

DATA = Path(__file__).resolve().parents[2] / "data"
mcp = FastMCP("sunrise-hostel-tools")


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def save(name, value):
    (DATA / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def get_timezone(name):
    """Resolve IANA zones, with a Windows-safe fallback for the fixed IST offset."""
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        # India does not observe daylight-saving time. This fallback keeps the
        # demo functional on Windows installations without an IANA tz database.
        if name == "Asia/Kolkata":
            return timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")
        raise


def current_time():
    pinned = os.getenv("HOSTEL_DEMO_TIME")
    return datetime.fromisoformat(pinned) if pinned else datetime.now(get_timezone("Asia/Kolkata"))


def get_own_booking(guest_id: str, room: str):
    """Read the logged-in guest's booking."""
    guest = next((g for g in load("guests_bookings.json") if g["guest_id"] == guest_id), None)
    if not guest:
        raise ValueError("No booking found for the logged-in guest.")
    if str(guest["room"]) != str(room):
        raise PermissionError("Guest context does not match booking record.")
    return {k: guest[k] for k in ("name", "room", "check_in", "check_out", "status")}


def kitchen_status():
    cfg = load("kitchen_hours.json")
    now = current_time().astimezone(get_timezone(cfg["timezone"]))
    clock = now.strftime("%H:%M")
    meal = next((n for n, h in cfg["meals"].items() if h["opens"] <= clock < h["closes"]), None)
    return {"is_open": meal is not None, "current_meal": meal, "checked_at": now.isoformat(), "hours": cfg["meals"]}


def get_menu_and_hours(guest_id: str, room: str):
    """Read menu, stock, allergens and kitchen hours."""
    return {"menu": load("menu.json"), "kitchen": kitchen_status(), "room": room}


def request_booking_action(guest_id: str, room: str, action: str, when: str):
    """Prepare a check-in/checkout proposal; does not execute before approval."""
    guest = next((g for g in load("guests_bookings.json") if g["guest_id"] == guest_id), None)
    if not guest or str(guest["room"]) != str(room):
        raise PermissionError("Booking is not available for this guest context.")
    if action == "check-in" and guest["status"] != "booked":
        raise ValueError("Check-in is only available for a booked guest who has not arrived.")
    if action == "check-out" and guest["status"] != "checked-in":
        raise ValueError("Check-out is only available for a checked-in guest.")
    if action not in ("check-in", "check-out"):
        raise ValueError("Action must be check-in or check-out.")
    return {"type": "booking_action", "guest_id": guest_id, "room": room, "action": action, "when": when}


def submit_order(guest_id: str, room: str, items: list[dict]):
    """Prepare an order proposal; does not place it before approval."""
    status = kitchen_status()
    if not status["is_open"]:
        raise ValueError("The kitchen is currently closed. Please order during an opening period.")
    menu = {x["name"].casefold(): x for x in load("menu.json")}
    normalized = []
    for req in items:
        name = str(req.get("name", "")).strip()
        qty = int(req.get("quantity", 1))
        if qty < 1 or name.casefold() not in menu:
            raise ValueError(f"{name or 'Requested item'} is not available on the menu.")
        item = menu[name.casefold()]
        if item["stock"] < qty:
            raise ValueError(f"{name} is out of stock or requested quantity is unavailable.")
        normalized.append({"item_id": item["item_id"], "name": item["name"], "quantity": qty,
                           "unit_price": item["price"], "allergens": item["allergens"]})
    return {"type": "kitchen_order", "guest_id": guest_id, "room": room, "items": normalized,
            "total": sum(x["quantity"] * x["unit_price"] for x in normalized)}


def execute_approved_action(action: dict):
    """Apply a mock booking/order mutation only after the approval broker authorizes it."""
    if action["type"] == "booking_action":
        rows = load("guests_bookings.json")
        guest = next(g for g in rows if g["guest_id"] == action["guest_id"])
        guest["status"] = "checked-in" if action["action"] == "check-in" else "checked-out"
        save("guests_bookings.json", rows)
        return {"status": guest["status"]}
    if action["type"] == "kitchen_order":
        rows = load("menu.json")
        for requested in action["items"]:
            item = next(x for x in rows if x["item_id"] == requested["item_id"])
            if item["stock"] < requested["quantity"]:
                raise ValueError("Stock changed before approval; please submit the order again.")
            item["stock"] -= requested["quantity"]
        save("menu.json", rows)
        return {"status": "placed", "total": action["total"]}
    raise ValueError("Unsupported approved action.")


@mcp.tool()
def booking_get_own_booking(guest_id: str, room: str) -> str:
    """Return own room, stay dates and booking status."""
    return json.dumps(get_own_booking(guest_id, room))


@mcp.tool()
def booking_request_action(guest_id: str, room: str, action: str, when: str) -> str:
    """Prepare a check-in or checkout proposal; approval is required before execution."""
    return json.dumps(request_booking_action(guest_id, room, action, when))


@mcp.tool()
def kitchen_get_menu_and_hours(guest_id: str, room: str) -> str:
    """Return menu, stock, allergens and current kitchen opening status."""
    return json.dumps(get_menu_and_hours(guest_id, room))


@mcp.tool()
def kitchen_submit_order(guest_id: str, room: str, items: list[dict]) -> str:
    """Prepare an order proposal; approval is required before placement."""
    return json.dumps(submit_order(guest_id, room, items))


if __name__ == "__main__":
    mcp.run()
