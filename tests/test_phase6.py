import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.database.models import AuditLog, Candidate, Correction
from app.database.repository import CandidateRepository
from app.graph.checks import InterviewChecks
from app.graph.workflow import build_graph, create_session
from app.schemas.candidate import CandidateRecord, FieldCheck, Status


class TestPhase6(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = str(Path(temp.name) / "checkpoints.db")
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.factory = sessionmaker(engine, expire_on_commit=False)
        self.address = Mock()
        self.address.validate.return_value = FieldCheck(
            field="address", status=Status.UNCERTAIN,
            reason_code="ADDRESS_REVIEW_REQUIRED", question="Confirm address?")
        self.checks = InterviewChecks(region="IN", address_service=self.address)

    def start(self, email="hiii"):
        with self.factory.begin() as db:
            CandidateRepository(db).create_candidate(CandidateRecord(
                candidate_id="C1", name="Rahul Kumar", email=email,
                phone="+12025550123", address="Kakkanad, Kochi, India"))
        self.sid = create_session(self.factory, "C1")
        return self.invoke({"session_id": self.sid})

    def invoke(self, payload):
        # Reopen the checkpoint database on each turn to simulate restart.
        with SqliteSaver.from_conn_string(self.path) as saver:
            graph = build_graph(self.factory, self.checks, saver)
            result = graph.invoke(payload, {"configurable": {"thread_id": self.sid}})
            if result.get("__interrupt__"):
                return result["__interrupt__"][0].value
            return result["stage"]

    def answer(self, value):
        return self.invoke(Command(resume=value))

    def test_restart_confirm_and_handoff(self):
        self.assertEqual(self.start()["field"], "email")
        self.assertEqual(self.answer("rahul@example.com")["kind"], "confirm")
        with self.factory() as db:
            self.assertEqual(db.get(Candidate, "C1").email, "hiii")
        self.assertEqual(self.answer(True)["field"], "address")
        self.answer("Kakkanad, Kochi, India")
        self.assertEqual(self.answer(True), "HR")
        with self.factory() as db:
            self.assertEqual(db.get(Candidate, "C1").email, "rahul@example.com")
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 2)

    def test_reject_and_retry(self):
        self.start()
        self.answer("rahul@example.com")
        self.assertEqual(self.answer(False)["field"], "email")
        with self.factory() as db:
            self.assertIsNone(db.scalar(select(Correction)))
            self.assertEqual(db.get(Candidate, "C1").email, "hiii")

    def test_string_cannot_confirm(self):
        self.start()
        self.answer("rahul@example.com")
        self.assertEqual(self.answer("yes")["field"], "email")
        with self.factory() as db:
            self.assertIsNone(db.scalar(select(AuditLog)))

    def test_retry_limit(self):
        self.start()
        self.answer("bad")
        self.answer("bad")
        self.assertEqual(self.answer("bad"), "REVIEW")

    def test_concurrent_edit(self):
        self.start()
        self.answer("rahul@example.com")
        with self.factory.begin() as db:
            db.get(Candidate, "C1").email = "other@example.com"
        self.assertEqual(self.answer(True), "REVIEW")
        with self.factory() as db:
            self.assertEqual(db.get(Candidate, "C1").email, "other@example.com")
            self.assertIsNone(db.scalar(select(AuditLog)))

    def test_skip_valid_record(self):
        self.address.validate.return_value = FieldCheck(
            field="address", status=Status.VALID, reason_code="AI_ADDRESS_ACCEPTED")
        self.assertEqual(self.start("rahul@example.com"), "HR")
