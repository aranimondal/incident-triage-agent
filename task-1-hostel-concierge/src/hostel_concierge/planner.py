"""Optional LLM planner for the orchestrator. The model chooses specialist delegation only;
all identity, permissions, validation, approvals and business operations remain in code."""
import json,os,urllib.request
class AgentPlanner:
    MAX_CALLS_PER_REQUEST=3
    def __init__(self):
        self.calls=0
        self.api_key=os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.base=os.getenv("OPENAI_BASE_URL","https://api.groq.com/openai/v1").rstrip("/")
        self.model=os.getenv("OPENAI_MODEL","openai/gpt-oss-120b")
    def plan(self,user_text,history):
        if not self.api_key: return None
        if self.calls>=self.MAX_CALLS_PER_REQUEST: raise RuntimeError("Orchestrator model-call limit reached.")
        self.calls+=1
        system=("You are the Sunrise Hostel guest-request orchestrator. Decide whether to delegate to booking, kitchen, both, ask a clarification, or decline. "
                "Return only JSON with keys booking_task, kitchen_task, clarification, out_of_scope. Each task is null or an object. "
                "booking_task.intent is booking_read, check-in or check-out and may include when. "
                "kitchen_task.intent is kitchen_status, menu or order and may include items [{name,quantity}]. "
                "Never request or infer guest ID or room; those are injected by the application. "
                "For missing action/date/order details ask clarification. Weather and unrelated requests are out of scope. "
                "A checkout plus breakfast request must delegate to both; do not invent breakfast items.")
        payload={"model":self.model,"temperature":0,"response_format":{"type":"json_object"},
                 "messages":[{"role":"system","content":system},
                 {"role":"user","content":"Recent conversation: "+json.dumps(history[-6:])+"\nCurrent request: "+user_text}]}
        req=urllib.request.Request(self.base+"/chat/completions",data=json.dumps(payload).encode(),
             headers={"Authorization":"Bearer "+self.api_key,"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=25) as response: body=json.loads(response.read())
            content=body["choices"][0]["message"]["content"]
            plan=json.loads(content)
            if not isinstance(plan,dict): return None
            return plan
        except Exception:
            # A provider outage must not bypass the deterministic safety path.
            return None
