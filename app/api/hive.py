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

from app.services.hive_extract import extract, hint
from app.api.interview_web import BrowserChecks, Offline
from app.database.connection import Base
from app.database.models import Candidate, InterviewSession, AuditLog, Correction
from app.database.repository import CandidateRepository
from app.graph.workflow import build_graph, create_session, FIRST_QUESTION, MAX_ATTEMPTS
from app.schemas.candidate import CandidateRecord, FieldCheck, Status, ValidationResult
from app.services.address_service import AddressService
from app.services.llm_service import LLMService

FIELDS = ("name","email","phone","address")
QUESTIONS = [FIRST_QUESTION, "Could you describe a project you worked on and your contribution?"]
SEED = [
    ("C001","Rahul Kumar","hiii","12345","Kochi"),
    ("C002","Anjali Menon","anjali@example.com",None,"Kakkanad, Kochi, India"),
    ("C003","Arjun Patel","arjun@example.com","+12025550123","Al Barsha, Dubai, UAE"),
]


FULL_ADDRESS = ("Please send your locality, city and country together in one reply, "
                "for example Kakkanad, Kochi, India.")
GMAIL_HINT = ("Please check your Gmail username before the @. Use letters, numbers "
              "and periods in the base username. A +tag can follow it.")


def gmail_problem(value):
    if not value or value.count("@") != 1:
        return False
    user, domain = value.strip().rsplit("@", 1)
    if domain.casefold() != "gmail.com":
        return False
    # Check only the base username. The existing validator still checks syntax.
    base = user.partition("+")[0]
    return not re.fullmatch(r"[a-zA-Z0-9]+(?:[.][a-zA-Z0-9]+)*", base)


def retry_hint(field, value):
    if field == "address":
        return FULL_ADDRESS
    if field == "email" and gmail_problem(value):
        return GMAIL_HINT
    return hint(field, value)


class Checks(BrowserChecks):
    collect_address_slots = True
    def __init__(self, llm, offline, trusted=None):
        super().__init__(region=None, address_service=AddressService(llm_service=llm))
        self.offline, self.trusted = offline, trusted
        self.address_client = None if offline else llm.client

    def check_field(self, field, value):
        if field=="phone" and value and not re.fullmatch(r"\+[0-9 ()-]+", value.strip()):
            return FieldCheck(field="phone",status=Status.INVALID,reason_code="PHONE_PREFIX",
                              question="What’s your phone number, including + and the country code?")
        if field == "address" and not (value or "").strip():
            return FieldCheck(field="address", status=Status.MISSING, reason_code="MISSING_ADDRESS",
                              question="What is your city?")
        if field == "email" and gmail_problem(value):
            return FieldCheck(field="email", status=Status.INVALID,
                              reason_code="INVALID_EMAIL", question=GMAIL_HINT)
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


def create_room(admin, path=None, live=False, demo_host=None):
    practice = os.getenv("HIVE_PRACTICE_QUESTIONS", "false").lower() == "true"
    folder=Path(path or Path.home()/".fern-dialogue")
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
        db.execute("CREATE TABLE IF NOT EXISTS drafts (sid TEXT PRIMARY KEY, data TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS rooms (
        cid TEXT PRIMARY KEY, sid TEXT, invite TEXT, access TEXT, expiry REAL,
        stage TEXT, messages TEXT, n INTEGER, nonce TEXT)""")

    from app.services.hive_groq import GroqAdapter, using_groq
    groq_active = live and using_groq()
    llm=LLMService() if live else Offline()
    if groq_active:
        llm.client = GroqAdapter()
    provider = "Groq" if groq_active else "OpenAI"
    if live and llm.client is None:
        raise RuntimeError("Live mode requires AI_ENABLED=true and OPENAI_API_KEY")
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.state.engine=engine
    lock=Lock()
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=[demo_host] if demo_host and demo_host != "localhost" else ["localhost","127.0.0.1","testserver"])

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
        last_hr = db.scalar(text("SELECT max(revision) FROM hive_hr_events WHERE cid=:id AND changed_fields LIKE '%address%'"), {"id":cid}) or 0
        return db.scalar(select(Correction.proposed_value).join(
            AuditLog,AuditLog.correction_id==Correction.correction_id).where(
            AuditLog.candidate_id==cid,Correction.field_name=="address",
            Correction.status=="CONFIRMED", Correction.candidate_version>=last_hr).order_by(Correction.candidate_version.desc()))

    from sqlalchemy import text, update
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS hive_hr_events (
            cid TEXT, revision INTEGER, changed_fields TEXT,
            changed_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(cid,revision))"""))

    def read_profile(body):
        if set(body) - {"name","email","phone","address","version"}:
            raise HTTPException(422, "Unexpected profile field.")
        values = {}
        for field, limit in (("name",120),("email",250),("phone",45),("address",500)):
            value = body.get(field)
            if value is not None and (not isinstance(value,str) or len(value)>limit or not value.isprintable() and value):
                raise HTTPException(422, f"Check the {field} field.")
            values[field] = (value or "").strip() or None
        if not values["name"]:
            raise HTTPException(422, "Please enter a name.")
        return values

    def log_hr(db, cid, version, fields):
        db.execute(text("INSERT INTO hive_hr_events(cid, revision, changed_fields) VALUES(:id,:v,:fields)"),
                   {"id": cid, "v":version, "fields":",".join(fields)})

    @app.post("/api/hr/profiles")
    def add_profile(request:Request, body:dict):
        hr(request)
        values = read_profile(body)
        with lock, factory.begin() as db:
            cid = "C" + secrets.token_hex(5).upper()
            record = CandidateRecord(candidate_id=cid, **values)
            CandidateRepository(db).create_candidate(record)
            db.flush()
            row = db.get(Candidate, cid)
            log_hr(db, cid, row.version, list(values))
            return {"id":cid}

    @app.post("/api/hr/profiles/{cid}")
    def edit_profile(cid:str, request:Request, body:dict):
        hr(request)
        if not all(k in body for k in FIELDS) or type(body.get("version")) is not int:
            raise HTTPException(422, "Reload the profile first.")
        values = read_profile(body)
        with lock, store() as meta, factory.begin() as db:
            row = db.get(Candidate, cid)
            if not row:
                raise HTTPException(404, "Unknown profile")
            version = body["version"]
            if row.version != version:
                raise HTTPException(409, "The profile changed. Cancel and reopen the editor.")
            fields = [k for k,v in values.items() if getattr(row,k)!=v]
            if not fields:
                return {"id":cid}
            saved = db.execute(update(Candidate).where(Candidate.candidate_id==cid,
                Candidate.version==version).values(**values,version=version+1))
            if saved.rowcount != 1:
                raise HTTPException(409, "Reload the profile and try again.")
            log_hr(db, cid, version+1, fields)
            meta.execute("DELETE FROM drafts WHERE sid IN (SELECT sid FROM rooms WHERE cid=?)",(cid,))
            meta.execute("UPDATE rooms SET stage='READY',invite=NULL,access=NULL,nonce=NULL,expiry=0 WHERE cid=?",(cid,))
            return {"id":cid}

    @app.get("/api/hr")
    def dashboard(request:Request):
        hr(request)
        with lock, store() as meta, factory() as db:
            people=[]
            for person in db.scalars(select(Candidate).order_by(Candidate.candidate_id)):
                cid=person.candidate_id
                record=CandidateRepository(db).get_candidate_record(cid)
                report=Checks(Offline(),True,confirmed(db,cid)).validate_candidate(record)
                row=meta.execute("SELECT * FROM rooms WHERE cid=?",(cid,)).fetchone()
                changes=db.execute(select(AuditLog,Correction).join(
                    Correction,AuditLog.correction_id==Correction.correction_id).where(
                    AuditLog.candidate_id==cid).order_by(Correction.candidate_version.desc())).all()
                people.append(dict(id=cid,version=person.version,name=record.name,stage=row["stage"] if row else "READY",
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
        with factory() as lookup:
            if lookup.get(Candidate,cid) is None:
                raise HTTPException(404,"Unknown profile")
        with lock, store() as db:
            token=secrets.token_urlsafe(32)
            db.execute("DELETE FROM drafts WHERE sid IN (SELECT sid FROM rooms WHERE cid=?)",(cid,))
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
            say(f"Hi {name}, I’m HiVe, your interview assistant. Welcome!")
            if live:
                say(f"Live mode sends your detail-check replies and addresses to {provider}. Use fictional data only.")
            else:
                say("Offline mode. You can give your email, phone and address in one reply. Use fictional data only.")
        stage=row["stage"]
        prompt=None
        turn=row["nonce"]
        if stage=="VERIFYING":
            cfg={"configurable":{"thread_id":sid}}
            with SqliteSaver.from_conn_string(str(folder/"progress.db")) as saver:
                graph=build_graph(factory,Checks(llm,not live,trusted),saver)
                if opening:
                    graph.invoke({"session_id":sid},cfg)
                note=""
                draft=db.execute("SELECT data FROM drafts WHERE sid=?",(sid,)).fetchone()
                saved=json.loads(draft[0]) if draft else {}
                if body:
                    state=graph.get_state(cfg)
                    current=[i for task in state.tasks for i in task.interrupts]
                    if len(current)!=1 or body.turn!=current[0].id:
                        raise HTTPException(409,"Refresh to see the latest question.")
                    confirm=current[0].value["kind"]=="confirm"
                    if confirm != isinstance(body.answer,bool):
                        raise HTTPException(422,"Use the confirmation buttons.")
                    say(("Yes, save it." if body.answer else "Let me change that.") if confirm else body.answer.strip(),"candidate")
                    if confirm:
                        graph.invoke(Command(resume=body.answer),cfg)
                        if not body.answer:
                            saved.clear()
                    else:
                        field=current[0].value["field"]
                        allowed={q["field"] for q in state.values["queue"]}
                        if field == "address":
                            # Address turns are parsed once inside the checkpointed graph.
                            intent,values,source = "provide", {"address":body.answer.strip()}, "address-graph"
                        else:
                            intent,values,source=extract(body.answer,field,allowed,
                                llm.client if live else None,os.getenv("OPENAI_MODEL","gpt-4.1-mini"))
                        if live:
                            print("Extraction route:",source,flush=True)
                        if source=="fallback":
                            if not any(m.get("text") == "I’ll use local checks for this reply. Please enter one detail at a time." for m in messages):
                                say("I’ll use local checks for this reply. Please enter one detail at a time.")
                        if intent=="human":
                            db.execute("UPDATE rooms SET stage='REVIEW',nonce=NULL WHERE sid=?",(sid,))
                            say("I’ve paused this session for HR review.")
                            db.execute("UPDATE rooms SET messages=? WHERE sid=?",(json.dumps(messages),sid))
                            db.execute("DELETE FROM drafts WHERE sid=?",(sid,))
                            return dict(messages=messages,prompt=None,stage="REVIEW",turn=None,live=live)
                        # A failed extraction must never become a proposed value.
                        # Resume with an empty string so the graph counts the failure
                        # without storing a correction. Questions and other pending
                        # fields are not failed attempts.
                        if field not in values and not values and intent != "clarify":
                            saved.pop(field, None)
                            graph.invoke(Command(resume=""), cfg)
                            note = retry_hint(field, body.answer)
                        elif field not in values:
                            if values:
                                saved.update(values)
                                say("I’ll show those details for confirmation when we reach them.")
                            if intent=="clarify":
                                say("I need your current "+field+" for your profile.")
                            say(retry_hint(field,body.answer))
                            db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)",(sid,json.dumps(saved)))
                            db.execute("UPDATE rooms SET messages=? WHERE sid=?",(json.dumps(messages),sid))
                            return dict(messages=messages,prompt={"kind":"answer","field":field},stage=stage,turn=turn,live=live)
                        saved.update(values)
                    for _ in range(4):
                        snapshot=graph.get_state(cfg)
                        pauses=[i for task in snapshot.tasks for i in task.interrupts]
                        if not pauses or pauses[0].value["kind"]!="answer":
                            break
                        field=pauses[0].value["field"]
                        if field not in saved:
                            break
                        raw=saved.pop(field)
                        graph.invoke(Command(resume=raw),cfg)
                        after=graph.get_state(cfg)
                        if after.values.get("feedback") and field in ("email","phone"):
                            note=retry_hint(field,raw)
                    db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)",(sid,json.dumps(saved)))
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
                            if item["field"] == "address":
                                from app.services.address_slots import START
                                say(feedback or START)
                            elif note:
                                say(note)
                            elif feedback:
                                say("That entry needs another look. "+feedback if feedback==item["question"] else feedback)
                            else:
                                say(item["question"])
                            used = state.values.get("attempts", 0)
                            if 0 < used < MAX_ATTEMPTS:
                                remaining = MAX_ATTEMPTS - used
                                reminder = ("You have 1 attempt left before HR review." if remaining == 1
                                            else f"You have {remaining} attempts left.")
                                messages[-1]["text"] += " " + reminder
                            if item.get("existing") and not state.values.get("address_parts"):
                                say("Currently on file: "+item["existing"])
                    prompt["existing"]=None if state.values.get("address_parts") else item.get("existing")
                elif stage=="REVIEW":
                    field = state.values.get("exhausted_field")
                    if field:
                        label = {"email":"email address", "phone":"phone number"}.get(field, field)
                        say(f"We couldn’t confirm your {label} after {MAX_ATTEMPTS} attempts. "
                            "You’ve reached the limit for this detail. We’ve paused this session "
                            "so HR can review it with you. Your previously saved details are unchanged.")
                    else:
                        say("Let’s pause here. HR can review the details with you.")
                elif stage=="HR":
                    if practice:
                        say("Thank you. Let’s begin the interview.")
                        say(QUESTIONS[0])
                        turn=secrets.token_hex(16)
                    else:
                        turn = None
                        say("Your contact detail check is complete. HR can take it from here.")
                else:
                    raise HTTPException(409,"Session needs review.")
        elif stage=="HR" and body:
            if not practice:
                raise HTTPException(409, "This contact check is complete.")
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
        if stage=="HR" and practice:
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

    @app.get("/healthz")
    def health():
        return {"status":"ok"}

    static=Path(__file__).resolve().parents[2]/"frontend"/"hive"/"dist"
    if static.exists():
        @app.get("/candidate")
        def candidate_page():
            return FileResponse(static/"index.html")
        app.mount("/",StaticFiles(directory=static,html=True))
    return app


