from dataclasses import dataclass
from uuid import uuid4

@dataclass
class PendingApproval:
    approval_id: str
    session_id: str
    guest_id: str
    room: str
    action: dict
    status: str = "pending"

class ApprovalBroker:
    def __init__(self):
        self.pending: dict[str, PendingApproval] = {}

    def request(self, session_id: str, guest_id: str, room: str, action: dict):
        item = PendingApproval(str(uuid4()), session_id, guest_id, room, action)
        self.pending[item.approval_id] = item
        return item

    def decide(self, approval_id: str, session_id: str, approved: bool):
        item = self.pending.get(approval_id)
        if not item or item.session_id != session_id or item.status != "pending":
            raise ValueError("Approval is missing, expired or already decided")
        item.status = "approved" if approved else "rejected"
        return item

    def consume_approved(self, approval_id: str, session_id: str):
        item = self.pending.get(approval_id)
        if not item or item.session_id != session_id or item.status != "approved":
            raise PermissionError("Action cannot execute without explicit approval")
        item.status = "executed"
        return item
