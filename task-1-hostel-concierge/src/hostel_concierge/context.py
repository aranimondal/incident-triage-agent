from dataclasses import dataclass

@dataclass(frozen=True)
class GuestContext:
    guest_id: str
    room: str

    @classmethod
    def from_guest_id(cls, guest_id: str, guests: list[dict]):
        guest = next((g for g in guests if g["guest_id"] == guest_id), None)
        if not guest:
            raise ValueError("Unknown logged-in guest")
        return cls(guest_id=guest["guest_id"], room=str(guest["room"]))
