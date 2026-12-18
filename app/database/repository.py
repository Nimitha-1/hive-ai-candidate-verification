from sqlalchemy.orm import Session

from app.database.models import Candidate, InterviewSession
from app.schemas.candidate import CandidateRecord


class CandidateRepository:

    def __init__(self, db: Session):
        self.db = db

    def get_candidate(self, candidate_id: str):

        return self.db.get(Candidate, candidate_id)

    def create_candidate(self, record: CandidateRecord):

        candidate = Candidate(**record.model_dump())

        self.db.add(candidate)
        self.db.flush()

        return candidate

    def get_candidate_record(
        self,
        candidate_id: str
    ) -> CandidateRecord:

        candidate = self.get_candidate(candidate_id)

        if candidate is None:
            raise ValueError("Candidate not found")

        return CandidateRecord(
            candidate_id=candidate.candidate_id,
            name=candidate.name,
            email=candidate.email,
            phone=candidate.phone,
            address=candidate.address
        )

    def create_session(self, candidate_id: str):

        if self.get_candidate(candidate_id) is None:
            raise ValueError("Candidate not found")

        interview = InterviewSession(
            candidate_id=candidate_id
        )

        self.db.add(interview)
        self.db.flush()

        return interview