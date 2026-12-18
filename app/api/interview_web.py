"""Local synthetic-data app. Launch with one worker on loopback."""
from contextlib import closing
import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.database.connection import Base
from app.database.models import Candidate, InterviewSession
from app.database.repository import CandidateRepository
from app.graph.checks import InterviewChecks
from app.graph.workflow import build_graph, create_session, FIRST_QUESTION
from app.schemas.candidate import CandidateRecord
from app.services.address_service import AddressService
from app.services.llm_service import LLMService

COOKIE = "interview_local_v1"
LIFETIME = 3600


class Offline:
    def assess_address(self, address):
        return None


def spaced(value):
    return re.sub(r",\s*", ", ", value).strip() if value else value


class BrowserChecks(InterviewChecks):
    def check_field(self, field, value):
        # Preserve the exact string for preview and saving. Normalize only for checking.
        return super().check_field(field, spaced(value) if field == "address" else value)

    def validate_candidate(self, candidate):
        return super().validate_candidate(candidate.model_copy(
            update={"address": spaced(candidate.address)}))


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn_id: str = Field(min_length=1, max_length=128)
    answer: StrictStr | StrictBool


def create_app(directory=None, live=False):
    folder = Path(directory or Path.home() / ".candidate-interview-demo")
    folder.mkdir(parents=True, exist_ok=True)
    engine = create_engine("sqlite:///" + (folder / "records.db").as_posix())
    @event.listens_for(engine, "connect")
    def enable_keys(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    sessions = folder / "access.db"
    with closing(sqlite3.connect(sessions)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS access (digest TEXT PRIMARY KEY, sid TEXT, expires REAL)")
    llm = LLMService() if live else Offline()
    if live and llm.client is None:
        raise RuntimeError("Set AI_ENABLED=true and OPENAI_API_KEY for live assessment.")
    checks = BrowserChecks(region=None, address_service=AddressService(llm_service=llm))
    lock = threading.Lock()
    app = FastAPI(title="Candidate interview • local demo")
    app.state.engine = engine
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost","testserver"])

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method == "POST" and request.headers.get("X-Demo") != "1":
            return JSONResponse({"detail":"Missing demo header"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):
        return JSONResponse({"detail":"Invalid turn format."}, status_code=422)

    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def session_id(request):
        with closing(sqlite3.connect(sessions)) as db, db:
            row = db.execute("SELECT sid FROM access WHERE digest=? AND expires>?",
                             (digest(request.cookies.get(COOKIE, "")), time.time())).fetchone()
        if not row:
            raise HTTPException(401, "Start a new demo session.")
        return row[0]

    def run(sid, *, start=False, turn=None):
        config = {"configurable":{"thread_id":sid}}
        with SqliteSaver.from_conn_string(str(folder / "progress.db")) as saver:
            graph = build_graph(factory, checks, saver)
            if start:
                graph.invoke({"session_id":sid}, config)
            if turn:
                state = graph.get_state(config)
                current = [i for t in state.tasks for i in t.interrupts]
                if len(current)!=1 or current[0].id != turn.turn_id:
                    raise HTTPException(409, "This question changed. Refresh the page.")
                confirmation = current[0].value["kind"] == "confirm"
                if confirmation != isinstance(turn.answer,bool):
                    raise HTTPException(422, "Unexpected answer type.")
                if not confirmation and len(turn.answer)>1000:
                    raise HTTPException(422, "Please use 1,000 characters or fewer.")
                graph.invoke(Command(resume=turn.answer),config)
            state = graph.get_state(config)
            pauses = [i for t in state.tasks for i in t.interrupts]
            if state.next and not pauses:
                raise HTTPException(409,"Interrupted session. Start a new demo.")
            pause = pauses[0] if pauses else None
            stage = state.values["stage"]
            with factory() as db:
                record = db.get(Candidate, db.get(InterviewSession,sid).candidate_id)
                values = {f:getattr(record,f) for f in ("name","email","phone","address")}
            return dict(stage=stage, turn_id=pause.id if pause else None,
                        prompt=pause.value if pause else None, details=values,
                        pending=[i["field"] for i in state.values["queue"]],
                        question=FIRST_QUESTION if stage=="HR" else None, live=live)

    @app.post("/api/start")
    def start(request: Request, response: Response):
        with lock:
            cid = str(uuid4())
            with factory.begin() as db:
                CandidateRepository(db).create_candidate(CandidateRecord(
                    candidate_id=cid, name="Rahul Kumar", email="hiii",
                    phone="98765432101", address="Kochi"))
            sid = create_session(factory, cid)
            output = run(sid,start=True)
            token = secrets.token_urlsafe(32)
            with closing(sqlite3.connect(sessions)) as db, db:
                db.execute("DELETE FROM access WHERE expires<=? OR digest=?",
                           (time.time(), digest(request.cookies.get(COOKIE,""))))
                db.execute("INSERT INTO access VALUES(?,?,?)",
                           (digest(token),sid,time.time()+LIFETIME))
            response.set_cookie(COOKIE,token,max_age=LIFETIME,httponly=True,samesite="strict")
            return output

    @app.get("/api/current")
    def current(request: Request):
        with lock:
            return run(session_id(request))

    @app.post("/api/turn")
    def answer(request: Request, turn: Turn):
        with lock:
            return run(session_id(request),turn=turn)

    static = Path(__file__).resolve().parents[2] / "frontend" / "interview" / "dist"
    if static.is_dir():
        app.mount("/",StaticFiles(directory=static,html=True))
    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(create_app(live=os.getenv("WEB_LIVE_AI")=="1"),host="127.0.0.1",port=8000)
