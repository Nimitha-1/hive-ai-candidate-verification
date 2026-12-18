"""Two-role interview room for local, synthetic records only."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr
from sqlalchemy import create_engine, select, event
from sqlalchemy.orm import sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.interview_web import BrowserChecks, Offline
from app.database.connection import Base
from app.database.models import Candidate, InterviewSession, AuditLog, Correction
from app.database.repository import CandidateRepository
from app.graph.workflow import build_graph, create_session, FIRST_QUESTION
from app.schemas.candidate import CandidateRecord, FieldCheck, Status, ValidationResult
from app.services.address_service import AddressService
from app.services.llm_service import LLMService

FIELDS = ("name","email","phone","address")
QUESTIONS = [FIRST_QUESTION, "Could you describe a project you worked on and your contribution?"]
SEED = [
    ("C001","Rahul Kumar","hiii","98765432101","Kochi"),
    ("C002","Anjali Menon","anjali@example.com",None,"Kakkanad, Kochi, India"),
    ("C003","Arjun Patel","arjun@example.com","+12025550123","Al Barsha, Dubai, UAE"),
]


class Checks(BrowserChecks):
    def __init__(self, llm, offline, trusted=None):
        super().__init__(region=None, address_service=AddressService(llm_service=llm))
        self.offline, self.trusted = offline, trusted

    def check_field(self, field, value):
        if field=="phone" and value and not re.fullmatch(r"\+[0-9 ()-]+", value.strip()):
            return FieldCheck(field="phone",status=Status.INVALID,reason_code="PHONE_PREFIX",
                              question="What’s your phone number, including + and the country code?")
        result = super().check_field(field, value)
        if field!="address" or result.status in (Status.MISSING,Status.INVALID):
            return result
        # Only the demo's explicit place pairs are interpreted automatically offline.
        parts=[s.strip().casefold() for s in (value or "").split(",") if s.strip()]
        known = {("kochi","india"),("thrissur","india"),("dubai","uae"),
                 ("dubai","united arab emirates"),("ras al khaimah","uae")}
        if self.offline and len(parts)==3 and tuple(parts[1:]) in known and any(c.isalpha() for c in parts[0]):
            return FieldCheck(field=field,status=Status.VALID,reason_code="KNOWN_FORMAT")
        if self.offline and len(parts)==3 and parts[1:]==["kerala","india"]:
            return FieldCheck(field=field,status=Status.INCOMPLETE,reason_code="LOCALITY_NEEDED",
                              question="Which neighbourhood or locality should I add before the city?")
        if len(parts)>=3 and not any(any(c.isalpha() for c in p) for p in parts):
            return FieldCheck(field=field,status=Status.INVALID,reason_code="NO_PLACE",
                              question="Please provide your locality, city and country.")
        return result

    def validate_candidate(self, candidate):
        checks=[]
        for field in FIELDS:
            value=getattr(candidate,field)
            if field=="address" and value and value==self.trusted:
                result=FieldCheck(field=field,status=Status.VALID,reason_code="SELF_CONFIRMED")
            else:
                result=self.check_field(field,value)
            checks.append(result)
        return ValidationResult(candidate_id=candidate.candidate_id,checks=tuple(checks))


class Turn(BaseModel):
    model_config=ConfigDict(extra="forbid")
    turn: str=Field(max_length=128)
    answer: StrictStr | StrictBool


def create_room(admin, path=None, live=False):
    folder=Path(path or Path.home()/".fern-room")
    folder.mkdir(parents=True,exist_ok=True)
    engine=create_engine("sqlite:///"+(folder/"records.db").as_posix())
    @event.listens_for(engine,"connect")
    def keys(conn,_):
        conn.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    factory=sessionmaker(engine,expire_on_commit=False)
    with factory.begin() as db:
        for cid,name,email,phone,address in SEED:
            if not db.get(Candidate,cid):
                CandidateRepository(db).create_candidate(CandidateRecord(
                    candidate_id=cid,name=name,email=email,phone=phone,address=address))

    @contextmanager
    def store():
        with closing(sqlite3.connect(folder/"room.db")) as db, db:
            db.row_factory=sqlite3.Row
            yield db

    with store() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS rooms (
        cid TEXT PRIMARY KEY, sid TEXT, invite TEXT, access TEXT, expiry REAL,
        stage TEXT, messages TEXT, n INTEGER, nonce TEXT)""")

    llm=LLMService() if live else Offline()
    if live and llm.client is None:
        raise RuntimeError("Live mode requires AI_ENABLED=true and OPENAI_API_KEY")
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.state.engine=engine
    lock=Lock()
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","testserver"])

    @app.middleware("http")
    async def protect(request:Request,call_next):
        resp=await call_next(request)
        resp.headers.update({"Cache-Control":"no-store","X-Frame-Options":"DENY",
            "Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})
        return resp

    def bearer(request):
        value=request.headers.get("Authorization","")
        if not value.startswith("Bearer ") or len(value)<15:
            raise HTTPException(401,"Access required")
        return value[7:]

    def hr(request):
        if not secrets.compare_digest(bearer(request).encode(),admin.encode()):
            raise HTTPException(403,"Check your local HR key.")

    def hashed(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def confirmed(db,cid):
        return db.scalar(select(Correction.proposed_value).join(
            AuditLog,AuditLog.correction_id==Correction.correction_id).where(
            AuditLog.candidate_id==cid,Correction.field_name=="address",
            Correction.status=="CONFIRMED").order_by(Correction.candidate_version.desc()))

    @app.get("/api/hr")
    def dashboard(request:Request):
        hr(request)
        with lock, store() as meta, factory() as db:
            people=[]
            for cid,*_ in SEED:
                record=CandidateRepository(db).get_candidate_record(cid)
                report=Checks(Offline(),True,confirmed(db,cid)).validate_candidate(record)
                row=meta.execute("SELECT * FROM rooms WHERE cid=?",(cid,)).fetchone()
                changes=db.execute(select(AuditLog,Correction).join(
                    Correction,AuditLog.correction_id==Correction.correction_id).where(
                    AuditLog.candidate_id==cid).order_by(Correction.candidate_version.desc())).all()
                people.append(dict(id=cid,name=record.name,stage=row["stage"] if row else "READY",
                    fields=[dict(label=c.field,value=getattr(record,c.field),status=c.status.value,
                                 reason=c.reason_code) for c in report.checks],
                    history=[dict(field=c.field_name,value=c.proposed_value,
                                  time=str(getattr(a,"changed_at",""))[:19],version=c.candidate_version+1)
                             for a,c in changes],
                    messages=json.loads(row["messages"]) if row else []))
            return dict(people=people,live=live)

    @app.post("/api/hr/{cid}/invite")
    def invite(cid:str,request:Request):
        hr(request)
        if cid not in {r[0] for r in SEED}:
            raise HTTPException(404,"Unknown profile")
        with lock, store() as db:
            token=secrets.token_urlsafe(32)
            db.execute("INSERT OR REPLACE INTO rooms VALUES(?,?,?,?,?,?,?,?,?)",
                (cid,None,hashed(token),None,time.time()+900,"INVITED","[]",0,None))
            return {"invite":token}

    def advance(db,row,body=None,opening=False):
        cid,sid=row["cid"],row["sid"]
        with factory() as records:
            person=records.get(Candidate,cid)
            name=person.name.split()[0]
            trusted=confirmed(records,cid)
        messages=json.loads(row["messages"])
        n=row["n"]
        def say(text,who="assistant"):
            messages.append({"speaker":who,"text":text})
        if opening:
            say(f"Hi {name}, welcome to your interview.")
        stage=row["stage"]
        prompt=None
        turn=row["nonce"]
        if stage=="VERIFYING":
            cfg={"configurable":{"thread_id":sid}}
            with SqliteSaver.from_conn_string(str(folder/"progress.db")) as saver:
                graph=build_graph(factory,Checks(llm,not live,trusted),saver)
                if opening:
                    graph.invoke({"session_id":sid},cfg)
                if body:
                    state=graph.get_state(cfg)
                    current=[i for task in state.tasks for i in task.interrupts]
                    if len(current)!=1 or body.turn!=current[0].id:
                        raise HTTPException(409,"Refresh to see the latest question.")
                    confirm=current[0].value["kind"]=="confirm"
                    if confirm != isinstance(body.answer,bool):
                        raise HTTPException(422,"Use the confirmation buttons.")
                    say(("Yes, save it." if body.answer else "Let me change that.") if confirm else body.answer.strip(),"candidate")
                    graph.invoke(Command(resume=body.answer),cfg)
                state=graph.get_state(cfg)
                pending=[i for task in state.tasks for i in task.interrupts]
                stage=state.values["stage"]
                if pending:
                    item=pending[0].value
                    turn=pending[0].id
                    prompt={"kind":item["kind"],"field":item["field"]}
                    if opening or body:
                        if item["kind"]=="confirm":
                            say(f"Should I save this {item['field']}?\n{item['value']}")
                        else:
                            if opening:
                                say("I’ll check a few details before we begin.")
                            feedback=item.get("feedback")
                            if feedback:
                                say("That entry needs another look. "+feedback if feedback==item["question"] else feedback)
                            else:
                                say(item["question"])
                            if item.get("existing"):
                                say("Currently on file: "+item["existing"])
                    prompt["existing"]=item.get("existing")
                elif stage=="REVIEW":
                    say("Let’s pause here. HR can review the details with you.")
                elif stage=="HR":
                    say("Thank you. Let’s begin the interview.")
                    say(QUESTIONS[0])
                    turn=secrets.token_hex(16)
                else:
                    raise HTTPException(409,"Session needs review.")
        elif stage=="HR" and body:
            if not isinstance(body.answer,str):
                raise HTTPException(422,"Enter a text answer.")
            say(body.answer.strip(),"candidate")
            n+=1
            turn=secrets.token_hex(16)
            if n==len(QUESTIONS):
                stage="DONE"
                say("Thank you for sharing your experience. Your practice interview is complete.")
            else:
                say(QUESTIONS[n])
        if stage=="HR":
            prompt={"kind":"answer","field":"interview"}
        if opening or body:
            db.execute("UPDATE rooms SET messages=?,stage=?,nonce=?,n=? WHERE cid=?",
                       (json.dumps(messages),stage,turn,n,cid))
        return dict(messages=messages,prompt=prompt,stage=stage,turn=turn,live=live)

    @app.post("/api/join")
    def join(request:Request):
        with lock,store() as db:
            row=db.execute("SELECT * FROM rooms WHERE invite=? AND expiry>?",
                           (hashed(bearer(request)),time.time())).fetchone()
            if not row:
                raise HTTPException(401,"This link was used or expired. Ask HR for a new one.")
            sid=create_session(factory,row["cid"])
            token=secrets.token_urlsafe(32)
            db.execute("UPDATE rooms SET sid=?,access=?,invite=NULL,stage='VERIFYING',expiry=? WHERE cid=?",
                       (sid,hashed(token),time.time()+3600,row["cid"]))
            row=db.execute("SELECT * FROM rooms WHERE sid=?",(sid,)).fetchone()
            return {**advance(db,row,opening=True),"access":token}

    def visit(request,body=None):
        with lock,store() as db:
            row=db.execute("SELECT * FROM rooms WHERE access=? AND expiry>?",
                           (hashed(bearer(request)),time.time())).fetchone()
            if not row:
                raise HTTPException(401,"Session expired. Ask HR for another link.")
            if body:
                if body.turn!=row["nonce"] or row["stage"] in ("DONE","REVIEW"):
                    raise HTTPException(409,"Refresh to see your current question.")
                if isinstance(body.answer,str) and (not body.answer.strip() or len(body.answer)>1000):
                    raise HTTPException(422,"Enter between 1 and 1,000 characters.")
            return advance(db,row,body)

    @app.get("/api/chat")
    def chat(request:Request):
        return visit(request)

    @app.post("/api/chat")
    def answer(request:Request,body:Turn):
        return visit(request,body)

    static=Path(__file__).resolve().parents[2]/"frontend"/"room"/"dist"
    if static.exists():
        @app.get("/candidate")
        def candidate_page():
            return FileResponse(static/"index.html")
        app.mount("/",StaticFiles(directory=static,html=True))
    return app


if __name__=="__main__":
    import uvicorn
    key=secrets.token_urlsafe(24)
    print("Local HR key (keep private):",key,flush=True)
    uvicorn.run(create_room(key,live=os.getenv("WEB_LIVE_AI")=="1"),host="127.0.0.1",port=8010)
