"""Interview orchestration for the Phase 2–5.1 service interfaces."""
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from sqlalchemy import update

from app.database.models import AuditLog, Candidate, Correction, InterviewSession
from app.database.repository import CandidateRepository
from app.schemas.candidate import Status

MAX_ATTEMPTS = 3
LIMITS = {"name": 200, "email": 320, "phone": 50, "address": 1000}
FIRST_QUESTION = "What interested you in this role?"


class State(TypedDict, total=False):
    session_id: str
    version: int
    queue: list[dict]
    attempts: int
    exhausted_field: str
    address_parts: dict[str, str]
    feedback: str
    value: str
    decision: bool
    token: str
    stage: str


def create_session(factory, candidate_id):
    with factory.begin() as db:
        row = CandidateRepository(db).create_session(candidate_id)
        return row.session_id


def build_graph(factory, validator, saver):
    """The caller must verify session ownership before starting or resuming."""
    def load(state):
        with factory() as db:
            session = db.get(InterviewSession, state["session_id"])
            if not session or session.status != "VERIFYING":
                raise ValueError("Session unavailable")
            record = CandidateRepository(db).get_candidate_record(session.candidate_id)
            version = db.get(Candidate, session.candidate_id).version
        report = validator.validate_candidate(record)
        queue = []
        for check in report.pending_checks:
            item = {"field": check.field, "question": check.question}
            if check.status == Status.UNCERTAIN:
                item["existing"] = getattr(record, check.field)
            queue.append(item)
        return {"queue": queue, "attempts": 0, "feedback": "",
                "version": version, "stage": "VERIFYING"}

    def ask(state):
        item = state["queue"][0]
        field = item["field"]
        value = interrupt({"kind": "answer", **item, "feedback": state["feedback"],
                           "attempt": state["attempts"] + 1})
        # Only the currently requested field can be changed.
        attempts = state["attempts"] + 1
        if not isinstance(value, str) or not value.strip() or len(value) > LIMITS[field]:
            return {"feedback": "Enter a non-empty value within the field limit.",
                    "attempts": attempts, "value": ""}
        value = value.strip()
        if field == "address" and hasattr(type(validator), "collect_address_slots") and validator.collect_address_slots:
            from app.services.address_slots import collect
            return collect(state, value, validator)
        check = validator.check_field(field, value)
        if check.status != Status.VALID:
            # Human confirmation may resolve ambiguity, never an invalid/missing value.
            allowed = (check.status == Status.UNCERTAIN and
                       (field, check.reason_code) in {
                           ("address", "ADDRESS_REVIEW_REQUIRED"),
                           ("address", "ADDRESS_NEEDS_REVIEW"),
                           ("name", "UNUSUAL_NAME"),
                       })
            if not allowed:
                return {"feedback": check.question or "Please try again.",
                        "attempts": attempts, "value": ""}
        return {"value": value, "attempts": 0, "feedback": "",
                "token": str(uuid4())}

    def confirm(state):
        decision = interrupt({"kind": "confirm", "field": state["queue"][0]["field"],
                              "value": state["value"]})
        if decision is not True and state.get("address_parts"):
            from app.services.address_slots import question
            return {"decision": False, "attempts": 0, "feedback": "Nothing saved. " + question(state["address_parts"]),
                    "value": ""}
        if decision is not True:
            return {"decision": False, "attempts": 0, "feedback": "Nothing saved. Enter a new value.",
                    "value": ""}
        return {"decision": True}

    def save(state):
        # A checkpoint already holds the confirmed value and idempotency key.
        sid, token = state["session_id"], state["token"]
        field = state["queue"][0]["field"]
        with factory.begin() as db:
            session = db.get(InterviewSession, sid)
            if not session or session.status != "VERIFYING":
                raise ValueError("Session unavailable")
            cid = session.candidate_id
            prior = db.get(Correction, token)
            if prior is None:
                result = db.execute(update(Candidate).where(
                    Candidate.candidate_id == cid,
                    Candidate.version == state["version"]
                ).values({field: state["value"], "version": state["version"] + 1}))
                if result.rowcount != 1:
                    return {"stage": "REVIEW", "value": ""}
                db.add(Correction(correction_id=token, session_id=sid,
                                  field_name=field, proposed_value=state["value"],
                                  candidate_version=state["version"], status="CONFIRMED"))
                db.flush()
                db.add(AuditLog(candidate_id=cid, correction_id=token,
                                field_name=field, action="CANDIDATE_CONFIRMED"))
            elif (prior.session_id != sid or prior.field_name != field or
                  prior.proposed_value != state["value"] or prior.status != "CONFIRMED"):
                raise ValueError("Conflicting confirmation")
        return {"queue": state["queue"][1:], "attempts": 0, "address_parts": {},
                "feedback": "", "value": "", "version": state["version"] + 1}

    def finish(state):
        with factory.begin() as db:
            session = db.get(InterviewSession, state["session_id"])
            if not session:
                raise ValueError("Session unavailable")
            candidate = db.get(Candidate, session.candidate_id)
            if session.status == "VERIFYING":
                session.status = ("REVIEW" if state["queue"] or
                                  candidate.version != state["version"] else "HR")
            exhausted = (state["stage"] == "VERIFYING" and state["queue"]
                         and state["attempts"] >= MAX_ATTEMPTS)
            return {"stage": session.status, "value": "", "queue": [], "address_parts": {},
                    "exhausted_field": state["queue"][0]["field"] if exhausted else ""}

    def route(state):
        if state["stage"] == "REVIEW" or not state["queue"] or state["attempts"] >= MAX_ATTEMPTS:
            return "finish"
        return "ask"

    graph = StateGraph(State)
    for node in (load, ask, confirm, save, finish):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "load")
    graph.add_conditional_edges("load", route)
    graph.add_conditional_edges("ask", lambda s: "confirm" if s["value"] else route(s))
    graph.add_conditional_edges("confirm", lambda s: "save" if s["decision"] else route(s))
    graph.add_conditional_edges("save", route)
    graph.add_edge("finish", END)
    return graph.compile(checkpointer=saver)
