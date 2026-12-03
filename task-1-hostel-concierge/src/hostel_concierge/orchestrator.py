"""Orchestrator agent: session memory, LLM-assisted planning and specialist-tool delegation."""
import re
from dataclasses import dataclass,field
from .approval import ApprovalBroker
from .context import GuestContext
from .mcp_server import execute_approved_action
from .planner import AgentPlanner
from .specialist_tools import SpecialistToolRegistry
@dataclass
class Session:
    session_id:str
    context:GuestContext
    history:list[dict]=field(default_factory=list)
    pending_approval_id:str|None=None
    traces:list[dict]=field(default_factory=list)
class Orchestrator:
    MAX_MODEL_CALLS=3
    MAX_SPECIALIST_CALLS=2
    MAX_TOOL_CALLS_PER_TOOL=2
    def __init__(self,approval=None):
        self.approval=approval or ApprovalBroker(); self.sessions={}
        self.specialist_tools=SpecialistToolRegistry(); self.planner=AgentPlanner()
    def session(self,sid,ctx):
        if sid not in self.sessions: self.sessions[sid]=Session(sid,ctx)
        elif self.sessions[sid].context!=ctx: raise PermissionError("Session identity cannot change after login.")
        return self.sessions[sid]
    def handle(self,sid,ctx,text):
        s=self.session(sid,ctx)
        if s.pending_approval_id:
            return {"message":"This conversation is paused until you approve or reject the pending action.","paused":True,"pending_approval_id":s.pending_approval_id,"trace":s.traces[-10:]}
        self.specialist_tools.reset_request_budget(); self.planner.calls=0
        low=text.casefold()
        room_match=re.search(r"\broom\s*(?:number\s*)?(\d+)\b",low)
        if (room_match and room_match.group(1)!=ctx.room) or "another room" in low:
            s.history.append({"role":"user","content":text})
            msg="I can only access the booking and orders associated with your logged-in room. I cannot look up another guest's room."
            s.history.append({"role":"assistant","content":msg}); return self.response(s,msg)
        s.history.append({"role":"user","content":text})
        plan=self.planner.plan(text,s.history[:-1])
        if plan and plan.get("out_of_scope"):
            msg="I can help with your hostel booking and kitchen orders, but that request is outside my scope."
            s.history.append({"role":"assistant","content":msg}); return self.response(s,msg)
        if plan and plan.get("clarification"):
            msg=str(plan["clarification"]); s.history.append({"role":"assistant","content":msg}); return self.response(s,msg)
        booking_task=plan.get("booking_task") if plan else None
        kitchen_task=plan.get("kitchen_task") if plan else None
        if not plan:
            booking=any(k in low for k in ("booking","checkout","check out","check me out","check-in","check in","check me in","room"))
            kitchen=any(k in low for k in ("kitchen","menu","order","breakfast","lunch","dinner","coffee","sandwich"))
            if not booking and not kitchen:
                msg="I can help with your hostel booking and kitchen orders, but that request is outside my scope."
                s.history.append({"role":"assistant","content":msg}); return self.response(s,msg)
            if booking:
                intent="booking_read"
                # A read question about the checkout date is not a request to check out.
                action_request=bool(re.search(r"\b(check me out|check out)\b",low))
                if action_request: intent="check-out"
                elif "check me in" in low or "check in" in low: intent="check-in"
                booking_task={"intent":intent,"when":self.extract_when(text)}
            if kitchen:
                if "order" in low or any(k in low for k in ("coffee","sandwich","breakfast","lunch","dinner")):
                    kitchen_task={"intent":"order","items":self.extract_items(low)}
                elif "menu" in low: kitchen_task={"intent":"menu"}
                else: kitchen_task={"intent":"kitchen_status"}
        results=[]; proposals=[]
        if booking_task:
            if booking_task.get("intent") not in ("booking_read","check-in","check-out"): booking_task={"intent":"booking_read"}
            result=self.specialist_tools.call("booking_specialist",booking_task,ctx)
            results.append(result); s.traces.extend(result.trace or [])
            if result.proposal: proposals.append(result.proposal)
        if kitchen_task:
            if kitchen_task.get("intent") not in ("menu","kitchen_status","order"): kitchen_task={"intent":"menu"}
            if kitchen_task.get("intent")=="order":
                items=kitchen_task.get("items") or []
                kitchen_task={"intent":"order","items":[{"name":str(x.get("name","")),"quantity":int(x.get("quantity",1))} for x in items if isinstance(x,dict)]}
            result=self.specialist_tools.call("kitchen_specialist",kitchen_task,ctx)
            results.append(result); s.traces.extend(result.trace or [])
            if result.proposal: proposals.append(result.proposal)
        msg="\n\n".join(x.message for x in results) or "Could you clarify whether you need booking help or kitchen assistance?"
        s.history.append({"role":"assistant","content":msg})
        if proposals: return self.pause(s,proposals[0],msg)
        return self.response(s,msg)
    def pause(self,s,proposal,message):
        p=self.approval.request(s.session_id,s.context.guest_id,s.context.room,proposal); s.pending_approval_id=p.approval_id
        return {"message":message,"pending_approval_id":p.approval_id,"proposal":proposal,"paused":True,"trace":s.traces[-10:]}
    def decide(self,sid,approval_id,approved):
        s=self.sessions.get(sid)
        if not s or s.pending_approval_id!=approval_id: raise ValueError("No matching approval is pending.")
        p=self.approval.decide(approval_id,sid,approved); s.pending_approval_id=None
        if approved:
            p=self.approval.consume_approved(approval_id,sid); outcome=execute_approved_action(p.action); a=p.action
            msg=(f"Approved and confirmed: {a['action']} for room {a['room']} at {a['when']}. Booking status is now {outcome['status']}."
                 if a["type"]=="booking_action" else f"Approved and confirmed: order placed for room {a['room']} (₹{outcome['total']}).")
        else: msg="The request was rejected. No booking change or kitchen order was made."
        s.history.append({"role":"assistant","content":msg}); s.traces.append({"type":"approval","status":p.status})
        return self.response(s,msg)
    def response(self,s,msg): return {"message":msg,"paused":False,"trace":s.traces[-10:],"history_count":len(s.history)}
    @staticmethod
    def extract_when(text):
        m=re.search(r"(tomorrow|today|\d{1,2}(?::\d{2})?\s*(?:am|pm))",text,re.I); return m.group(0) if m else None
    @staticmethod
    def extract_items(text):
        names=["veg sandwich","coffee","masala dosa","peanut butter toast","fruit bowl","paneer wrap","tea"]
        return [{"name":n.title() if n!="veg sandwich" else "Veg sandwich","quantity":1} for n in names if n in text]
