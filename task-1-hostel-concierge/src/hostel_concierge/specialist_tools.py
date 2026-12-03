"""Specialist agents are exposed to the orchestrator as callable tools."""
from .specialists import BookingSpecialist,KitchenSpecialist
class SpecialistToolRegistry:
    def __init__(self):
        self._tools={"booking_specialist":BookingSpecialist,"kitchen_specialist":KitchenSpecialist}
        self.calls={}
    @property
    def names(self): return frozenset(self._tools)
    def reset_request_budget(self): self.calls={"booking_specialist":0,"kitchen_specialist":0}
    def call(self,name,instruction,context):
        if name not in self._tools: raise PermissionError(f"Specialist tool {name} is not registered.")
        if self.calls.get(name,0)>=2: raise RuntimeError(f"Specialist invocation limit reached for {name}.")
        self.calls[name]=self.calls.get(name,0)+1
        return self._tools[name]().run(instruction,context)
