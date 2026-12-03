import json
from pathlib import Path
import pytest

DATA=Path(__file__).resolve().parents[1]/"data"
GUESTS=[
 {"guest_id":"G-305","name":"Alex Morgan","room":"305","check_in":"2026-12-01","check_out":"2026-12-05","status":"checked-in"},
 {"guest_id":"G-204","name":"Jamie Lee","room":"204","check_in":"2026-12-02","check_out":"2026-12-06","status":"checked-in"},
 {"guest_id":"G-118","name":"Sam Taylor","room":"118","check_in":"2026-12-04","check_out":"2026-12-08","status":"booked"},
 {"guest_id":"G-412","name":"Riley Shah","room":"412","check_in":"2026-11-25","check_out":"2026-11-29","status":"checked-out"},
 {"guest_id":"G-221","name":"Jordan Kim","room":"221","check_in":"2026-12-01","check_out":"2026-12-04","status":"checked-in"}
]
MENU=[
 {"item_id":"M-01","name":"Veg sandwich","price":120,"allergens":["gluten"],"stock":12},
 {"item_id":"M-02","name":"Coffee","price":70,"allergens":["milk"],"stock":30},
 {"item_id":"M-03","name":"Masala dosa","price":150,"allergens":["mustard"],"stock":8},
 {"item_id":"M-04","name":"Peanut butter toast","price":90,"allergens":["peanuts","gluten"],"stock":5},
 {"item_id":"M-05","name":"Fruit bowl","price":110,"allergens":[],"stock":10},
 {"item_id":"M-06","name":"Paneer wrap","price":160,"allergens":["milk","gluten"],"stock":0},
 {"item_id":"M-07","name":"Tea","price":40,"allergens":[],"stock":25}
]
@pytest.fixture(autouse=True)
def reset_demo_data(monkeypatch):
    monkeypatch.setenv("HOSTEL_DEMO_TIME","2026-12-03T08:00:00+05:30")
    (DATA/"guests_bookings.json").write_text(json.dumps(GUESTS,indent=2)+"\n",encoding="utf-8")
    (DATA/"menu.json").write_text(json.dumps(MENU,indent=2)+"\n",encoding="utf-8")
