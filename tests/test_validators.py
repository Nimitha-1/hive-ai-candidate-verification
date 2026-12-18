import unittest

from app.schemas.candidate import CandidateRecord, Status
from app.services.validation_service import ValidationService

from app.validators.field_validators import (
    validate_name,
    validate_candidate_email,
    validate_phone,
    validate_address,
)


class TestValidators(unittest.TestCase):

    def test_valid_name(self):
        self.assertEqual(
            validate_name("Rahul Kumar").status,
            Status.VALID
        )

    def test_missing_name(self):
        self.assertEqual(
            validate_name(None).status,
            Status.MISSING
        )

    def test_invalid_email(self):
        self.assertEqual(
            validate_candidate_email("hiii").status,
            Status.INVALID
        )

    def test_valid_email(self):
        self.assertEqual(
            validate_candidate_email("rahul@example.com").status,
            Status.VALID
        )

    def test_invalid_phone(self):
        self.assertEqual(
            validate_phone("98765432101", "IN").status,
            Status.INVALID
        )

    def test_missing_phone(self):
        self.assertEqual(
            validate_phone("").status,
            Status.MISSING
        )

    def test_incomplete_address(self):
        self.assertEqual(
            validate_address("Kochi").status,
            Status.INCOMPLETE
        )

    def test_placeholder(self):
        self.assertEqual(
            validate_name("N/A").status,
            Status.MISSING
        )

    def test_candidate_validation(self):
        candidate = CandidateRecord(
            candidate_id="C001",
            name="Rahul Kumar",
            email="hiii",
            phone="98765432101",
            address="Kochi"
        )

        service = ValidationService(region="IN")
        result = service.validate_candidate(candidate)

        self.assertEqual(len(result.pending_checks), 3)
        self.assertFalse(result.is_complete)


if __name__ == "__main__":
    unittest.main()