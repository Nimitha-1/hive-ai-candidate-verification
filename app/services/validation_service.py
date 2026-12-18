from app.schemas.candidate import (
    CandidateRecord,
    ValidationResult
)

from app.validators.field_validators import (
    validate_name,
    validate_candidate_email,
    validate_phone
)

from app.services.address_service import AddressService


class ValidationService:

    def __init__(
        self,
        region: str | None = None,
        address_service=None
    ):

        self.region = region

        self.address_service = (
            address_service or AddressService()
        )

    def validate_candidate(
        self,
        candidate: CandidateRecord
    ) -> ValidationResult:

        checks = (
            validate_name(candidate.name),

            validate_candidate_email(candidate.email),

            validate_phone(
                candidate.phone,
                self.region
            ),

            self.address_service.validate(
                candidate.address
            )
        )

        return ValidationResult(
            candidate_id=candidate.candidate_id,
            checks=checks
        )