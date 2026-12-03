"""Specialist agents. Each discovers tools through an MCP client with a domain allow-list."""
from dataclasses import dataclass
from .context import GuestContext
from .mcp_client import SpecialistMCPClient

BOOKING_TOOLS=frozenset({"booking_get_own_booking","booking_request_action"})
KITCHEN_TOOLS=frozenset({"kitchen_get_menu_and_hours","kitchen_submit_order"})

@dataclass
class SpecialistResult:
    message:str
    proposal:dict|None=None
    trace:list[dict]|None=None

class BaseSpecialist:
    allowed_tools=frozenset()
    def __init__(self):
        self.client=SpecialistMCPClient(self.allowed_tools)
        self.tool_calls={}
        self.model_calls=0
    def call_tool(self,name,args):
        if name not in self.allowed_tools: raise PermissionError(f"Tool {name} is not available to this specialist.")
        if self.tool_calls.get(name,0)>=2: raise RuntimeError(f"Tool call limit reached for {name}.")
        self.tool_calls[name]=self.tool_calls.get(name,0)+1
        return self.client.call(name,args)

class BookingSpecialist(BaseSpecialist):
    allowed_tools=BOOKING_TOOLS
    def run(self,task:dict,ctx:GuestContext):
        intent=task.get("intent")
        if intent=="booking_read":
            b=self.call_tool("booking_get_own_booking",{"guest_id":ctx.guest_id,"room":ctx.room})
            return SpecialistResult(f"Your room is {b['room']}. Check-in: {b['check_in']}; checkout: {b['check_out']}; status: {b['status']}.",
                                    trace=[{"type":"mcp_tool","tool":"booking_get_own_booking"}])
        if intent in ("check-in","check-out"):
            when=task.get("when")
            if not when: return SpecialistResult("Do you want to check in or check out, and on what date/time?")
            p=self.call_tool("booking_request_action",{"guest_id":ctx.guest_id,"room":ctx.room,"action":intent,"when":when})
            return SpecialistResult(f"I can request {intent} for room {ctx.room} at {when}. Please approve or reject.",
                                    p,[{"type":"mcp_tool","tool":"booking_request_action"}])
        return SpecialistResult("Please clarify whether you need booking details, check-in or check-out.")

class KitchenSpecialist(BaseSpecialist):
    allowed_tools=KITCHEN_TOOLS
    def run(self,task:dict,ctx:GuestContext):
        intent=task.get("intent")
        if intent in ("menu","kitchen_status"):
            data=self.call_tool("kitchen_get_menu_and_hours",{"guest_id":ctx.guest_id,"room":ctx.room})
            trace=[{"type":"mcp_tool","tool":"kitchen_get_menu_and_hours"}]
            if intent=="kitchen_status":
                state="open" if data["kitchen"]["is_open"] else "closed"
                return SpecialistResult(f"The kitchen is currently {state}. Hours: {data['kitchen']['hours']}.",trace=trace)
            lines=[f"{x['name']} — ₹{x['price']} (stock {x['stock']}; allergens: {', '.join(x['allergens']) or 'none'})" for x in data["menu"]]
            return SpecialistResult("Today's menu:\n"+"\n".join(lines),trace=trace)
        if intent=="order":
            items=task.get("items") or []
            if not items: return SpecialistResult("What would you like to order? Please provide item names and quantities.")
            p=self.call_tool("kitchen_submit_order",{"guest_id":ctx.guest_id,"room":ctx.room,"items":items})
            return SpecialistResult(f"Proposed order for room {ctx.room}: ₹{p['total']}. Please approve or reject.",
                                    p,[{"type":"mcp_tool","tool":"kitchen_submit_order"}])
        return SpecialistResult("I can show the menu, kitchen hours or prepare an order.")
