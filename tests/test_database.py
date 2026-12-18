import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.database.models import AuditLog
from app.database.repository import CandidateRepository
from app.services.correction_service import CorrectionService
from app.schemas.candidate import CandidateRecord


class TestDatabase(unittest.TestCase):

    def setUp(self):

        self.engine = create_engine("sqlite:///:memory:")

        Base.metadata.create_all(self.engine)

        self.db = Session(self.engine)

        self.repository = CandidateRepository(self.db)

        self.repository.create_candidate(
            CandidateRecord(
                candidate_id="C001",
                name="Rahul Kumar",
                email="hiii"
            )
        )

        self.interview = self.repository.create_session("C001")

        self.service = CorrectionService(self.db)

        self.db.commit()

    def tearDown(self):

        self.db.close()
        self.engine.dispose()

    def test_candidate_retrieval(self):

        candidate = self.repository.get_candidate("C001")

        self.assertEqual(candidate.name, "Rahul Kumar")

    def test_no_update_before_confirmation(self):

        self.service.propose(
            self.interview.session_id,
            "email",
            "rahul@example.com"
        )

        candidate = self.repository.get_candidate("C001")

        self.assertEqual(candidate.email, "hiii")

    def test_confirmed_update(self):

        correction = self.service.propose(
            self.interview.session_id,
            "email",
            "rahul@example.com"
        )

        self.service.confirm(
            self.interview.session_id,
            correction.correction_id,
            True
        )

        self.db.commit()

        candidate = self.repository.get_candidate("C001")

        self.assertEqual(
            candidate.email,
            "rahul@example.com"
        )

        logs = self.db.scalars(select(AuditLog)).all()

        self.assertEqual(len(logs), 1)

    def test_rejected_update(self):

        correction = self.service.propose(
            self.interview.session_id,
            "email",
            "rahul@example.com"
        )

        self.service.confirm(
            self.interview.session_id,
            correction.correction_id,
            False
        )

        candidate = self.repository.get_candidate("C001")

        self.assertEqual(candidate.email, "hiii")

    def test_invalid_correction(self):

        with self.assertRaises(ValueError):

            self.service.propose(
                self.interview.session_id,
                "email",
                "wrong-email"
            )


if __name__ == "__main__":
    unittest.main()