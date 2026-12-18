from app.schemas.ai_response import AddressAssessment


class OutputGuardrails:

    @staticmethod
    def validate_assessment(
        assessment: AddressAssessment | None
    ) -> tuple[bool, str]:

        if assessment is None:
            return False, "EMPTY_AI_RESPONSE"

        if not isinstance(assessment, AddressAssessment):
            return False, "INVALID_RESPONSE_TYPE"

        missing = assessment.missing_components

        if len(missing) != len(set(missing)):
            return False, "DUPLICATE_COMPONENTS"

        if assessment.status == "VALID" and missing:
            return False, "CONTRADICTORY_AI_RESPONSE"

        if assessment.status == "INCOMPLETE" and not missing:
            return False, "MISSING_EXPLANATION"

        if assessment.status == "INVALID" and missing:
            return False, "INCONSISTENT_INVALID_RESPONSE"

        return True, "OUTPUT_ACCEPTED"