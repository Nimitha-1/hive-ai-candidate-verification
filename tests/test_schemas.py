import unittest

from pydantic import ValidationError

from app.schemas.candidate import (
    CandidateRecord,
    FieldCheck,
    Status,
    ValidationResult,
)


class TestCandidateSchemas(unittest.TestCase):

    def test_candidate_accepts_incorrect_email(self):
        candidate = CandidateRecord(
            candidate_id="C001",
            name="Rahul Kumar",
            email="hiii",
            phone="98765432101",
            address="Kochi",
        )

        self.assertEqual(candidate.email, "hiii")

    def test_missing_fields(self):
        candidate = CandidateRecord(candidate_id="C002")

        self.assertIsNone(candidate.email)
        self.assertIsNone(candidate.phone)
        self.assertIsNone(candidate.address)

    def test_invalid_candidate_id(self):
        with self.assertRaises(ValidationError):
            CandidateRecord(candidate_id="   ")

    def test_wrong_phone_type(self):
        with self.assertRaises(ValidationError):
            CandidateRecord(
                candidate_id="C003",
                phone=9876543210
            )

    def test_valid_field_without_question(self):
        check = FieldCheck(
            field="name",
            status=Status.VALID,
            reason_code="NAME_ACCEPTED"
        )

        self.assertFalse(check.requires_question)

    def test_invalid_field_without_question(self):
        with self.assertRaises(ValidationError):
            FieldCheck(
                field="email",
                status=Status.INVALID,
                reason_code="INVALID_EMAIL_FORMAT"
            )

    def test_valid_field_with_question(self):
        with self.assertRaises(ValidationError):
            FieldCheck(
                field="name",
                status=Status.VALID,
                reason_code="NAME_ACCEPTED",
                question="What is your name?"
            )

    def test_duplicate_fields_rejected(self):
        check = FieldCheck(
            field="name",
            status=Status.VALID,
            reason_code="NAME_ACCEPTED"
        )

        with self.assertRaises(ValidationError):
            ValidationResult(
                candidate_id="C001",
                checks=(check, check, check, check)
            )

    def test_complete_validation_report(self):
        result = ValidationResult(
            candidate_id="C001",
            checks=(
                FieldCheck(
                    field="name",
                    status=Status.VALID,
                    reason_code="NAME_ACCEPTED"
                ),
                FieldCheck(
                    field="email",
                    status=Status.INVALID,
                    reason_code="INVALID_EMAIL_FORMAT",
                    question="Could you provide your email address?"
                ),
                FieldCheck(
                    field="phone",
                    status=Status.INVALID,
                    reason_code="INVALID_PHONE_FORMAT",
                    question="Could you provide your phone number?"
                ),
                FieldCheck(
                    field="address",
                    status=Status.INCOMPLETE,
                    reason_code="ADDRESS_INCOMPLETE",
                    question="Could you provide your full address?"
                ),
            )
        )

        self.assertEqual(len(result.pending_checks), 3)
        self.assertFalse(result.is_complete)

        restored = ValidationResult.model_validate_json(
            result.model_dump_json()
        )

        self.assertEqual(result, restored)


if __name__ == "__main__":
    unittest.main()