import json,uuid
from pathlib import Path
from fastapi import FastAPI,HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from .context import GuestContext
from .orchestrator import Orchestrator

ROOT=Path(__file__).resolve().parents[2]
GUESTS=json.loads((ROOT/"data/guests_bookings.json").read_text(encoding="utf-8"))
app=FastAPI(title="Sunrise Hostel Concierge")
agent=Orchestrator()
class Login(BaseModel): guest_id:str
class Chat(BaseModel): session_id:str; message:str
class Decision(BaseModel): session_id:str; approval_id:str; approved:bool

@app.get("/",response_class=HTMLResponse)
def home(): return (ROOT/"static/index.html").read_text(encoding="utf-8")
@app.get("/api/guests")
def guests(): return [{"guest_id":g["guest_id"],"name":g["name"],"room":g["room"]} for g in GUESTS]
@app.post("/api/session")
def login(body:Login):
    try: ctx=GuestContext.from_guest_id(body.guest_id,GUESTS)
    except ValueError as e: raise HTTPException(404,str(e)) from e
    sid=str(uuid.uuid4()); agent.session(sid,ctx)
    g=next(x for x in GUESTS if x["guest_id"]==body.guest_id)
    return {"session_id":sid,"guest":{"name":g["name"],"room":ctx.room}}
@app.post("/api/chat")
def chat(body:Chat):
    s=agent.sessions.get(body.session_id)
    if not s: raise HTTPException(404,"Session not found; log in again.")
    try: return agent.handle(body.session_id,s.context,body.message)
    except (ValueError,PermissionError,RuntimeError) as e: raise HTTPException(400,str(e)) from e
@app.post("/api/approval")
def decide(body:Decision):
    try: return agent.decide(body.session_id,body.approval_id,body.approved)
    except (ValueError,PermissionError) as e: raise HTTPException(400,str(e)) from e
