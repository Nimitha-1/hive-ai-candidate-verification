from sqlalchemy import select
from sqlalchemy.orm import Session
from app.guardrails.action_guardrails import ActionGuardrails
from app.services.address_service import AddressService

from app.database.models import (
    Candidate,
    InterviewSession,
    Correction,
    AuditLog
)

from app.validators.field_validators import (
    validate_name,
    validate_candidate_email,
    validate_phone
)

from app.schemas.candidate import Status


class CorrectionService:

    def __init__(
        self,
        db: Session,
        region: str | None = None
    ):
        self.db = db
        self.address_service = AddressService()

        self.validators = {
            "name": validate_name,
            "email": validate_candidate_email,
            "phone": lambda value: validate_phone(value, region),
            "address": self.address_service.validate
        }

    def propose(
        self,
        session_id: str,
        field: str,
        value: str
    ):

        interview = self.db.get(
            InterviewSession,
            session_id
        )

        if not interview or interview.status != "VERIFYING":
            raise ValueError("Invalid interview session")

        if field not in self.validators:
            raise ValueError("Unsupported field")

        if not isinstance(value, str):
            raise ValueError("Expected a text value")

        value = value.strip()

        limits = {
            "name": 200,
            "email": 320,
            "phone": 50,
            "address": 1000
        }

        if len(value) > limits[field]:
            raise ValueError("Value exceeds allowed length")

        check = self.validators[field](value)

        if check.status != Status.VALID:
            raise ValueError(check.question)

        candidate = self.db.get(
            Candidate,
            interview.candidate_id
        )

        if candidate is None:
            raise ValueError("Candidate not found")

        pending = self.db.scalar(
            select(Correction).where(
                Correction.session_id == session_id,
                Correction.status == "PENDING"
            )
        )

        if pending:
            raise ValueError(
                "Resolve the existing correction first"
            )

        correction = Correction(
            session_id=session_id,
            field_name=field,
            proposed_value=value,
            candidate_version=candidate.version
        )

        self.db.add(correction)
        self.db.flush()

        return correction

    def confirm(
        self,
        session_id: str,
        correction_id: str,
        confirmed: bool
    ):

        if type(confirmed) is not bool:
            raise ValueError("Explicit confirmation required")

        correction = self.db.get(
            Correction,
            correction_id
        )

        if not correction or correction.session_id != session_id:
            raise ValueError("Correction not found")

        if correction.status != "PENDING":
            raise ValueError("Correction already resolved")

        interview = self.db.get(
            InterviewSession,
            session_id
        )

        if not interview or interview.status != "VERIFYING":
            raise ValueError("Invalid interview session")

        if not confirmed:
            correction.status = "REJECTED"
            self.db.flush()
            return correction

        candidate = self.db.get(
            Candidate,
            interview.candidate_id
        )

        if candidate is None:
            raise ValueError("Candidate not found")

        if candidate.version != correction.candidate_version:
            raise ValueError("Candidate record has changed")

        field = correction.field_name

        if field not in self.validators:
            raise ValueError("Unsupported field")

        check = self.validators[field](
            correction.proposed_value
        )

        if check.status != Status.VALID:
            raise ValueError("Correction requires revalidation")

        setattr(candidate, field, correction.proposed_value)

        correction.status = "CONFIRMED"

        audit = AuditLog(
            candidate_id=candidate.candidate_id,
            correction_id=correction.correction_id,
            field_name=field
        )

        self.db.add(audit)
        self.db.flush()

        return correction