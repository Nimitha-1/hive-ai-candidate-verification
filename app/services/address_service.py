import logging

from app.schemas.candidate import FieldCheck, Status
from app.services.llm_service import LLMService
from app.validators.field_validators import validate_address
from app.guardrails.input_guardrails import InputGuardrails
from app.guardrails.output_guardrails import OutputGuardrails


logger = logging.getLogger(__name__)


class AddressService:

    def __init__(self, llm_service=None):
        self.llm_service = llm_service or LLMService()

    @staticmethod
    def safe_fallback() -> FieldCheck:

        return FieldCheck(
            field="address",
            status=Status.UNCERTAIN,
            reason_code="ADDRESS_REVIEW_REQUIRED",
            question="Could you confirm your complete address?"
        )

    def validate(
        self,
        address: str | None
    ) -> FieldCheck:

        # Input guardrails
        accepted, reason = (
            InputGuardrails.validate_address_input(address)
        )

        if not accepted:

            if reason == "EMPTY_INPUT":
                return validate_address(None)

            return FieldCheck(
                field="address",
                status=Status.INVALID,
                reason_code=reason,
                question="Please provide your residential address."
            )

        # Deterministic validation
        initial_check = validate_address(address)

        if initial_check.status in (
            Status.MISSING,
            Status.INVALID
        ):
            return initial_check

        # AI assessment
        assessment = self.llm_service.assess_address(
            address.strip()
        )

        # Safe fallback
        if assessment is None:

            if initial_check.status == Status.VALID:
                return self.safe_fallback()

            return initial_check

        # Output guardrails
        accepted, reason = (
            OutputGuardrails.validate_assessment(assessment)
        )

        if not accepted:
            logger.warning("AI output rejected: %s", reason)
            return self.safe_fallback()

        if assessment.status == "VALID":

            if initial_check.status == Status.INCOMPLETE:
                return self.safe_fallback()

            return FieldCheck(
                field="address",
                status=Status.VALID,
                reason_code="AI_ADDRESS_ACCEPTED"
            )

        if assessment.status == "INCOMPLETE":

            missing = ", ".join(
                item.lower()
                for item in assessment.missing_components
            )

            return FieldCheck(
                field="address",
                status=Status.INCOMPLETE,
                reason_code="AI_ADDRESS_INCOMPLETE",
                question=f"Could you provide your {missing}?"
            )

        if assessment.status == "INVALID":

            return FieldCheck(
                field="address",
                status=Status.INVALID,
                reason_code="AI_ADDRESS_INVALID",
                question="Could you provide a valid address?"
            )

        return self.safe_fallback()