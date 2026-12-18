import unittest

from unittest.mock import MagicMock, patch

from app.schemas.ai_response import AddressAssessment
from app.schemas.candidate import Status
from app.services.llm_service import LLMService
from app.services.address_service import AddressService


class TestLLMService(unittest.TestCase):

    def setUp(self):

        self.mock_client = MagicMock()

        self.llm = LLMService(
            client=self.mock_client
        )

        self.service = AddressService(
            llm_service=self.llm
        )

    def set_ai_response(self, status, missing):

        response = MagicMock()

        response.output_parsed = AddressAssessment(
            status=status,
            missing_components=missing
        )

        self.mock_client.responses.parse.return_value = response

    def test_valid_address(self):

        self.set_ai_response("VALID", [])

        result = self.service.validate(
            "Kakkanad, Kochi, India"
        )

        self.assertEqual(result.status, Status.VALID)

    def test_incomplete_address(self):

        self.set_ai_response(
            "INCOMPLETE",
            ["LOCALITY", "COUNTRY"]
        )

        result = self.service.validate("Kochi")

        self.assertEqual(
            result.status,
            Status.INCOMPLETE
        )

        self.assertIn("locality", result.question)

    def test_uncertain_address(self):

        self.set_ai_response("UNCERTAIN", [])

        result = self.service.validate(
            "Near the old railway station"
        )

        self.assertEqual(
            result.status,
            Status.UNCERTAIN
        )

    def test_missing_address_skips_ai(self):

        result = self.service.validate(None)

        self.assertEqual(
            result.status,
            Status.MISSING
        )

        self.mock_client.responses.parse.assert_not_called()

    def test_fallback_when_no_response(self):

        self.mock_client.responses.parse.return_value.output_parsed = None

        result = self.service.validate("Kochi")

        self.assertEqual(
            result.status,
            Status.INCOMPLETE
        )

    def test_contradictory_response(self):

        self.set_ai_response(
            "VALID",
            ["COUNTRY"]
        )

        result = self.llm.assess_address("Kochi")

        self.assertIsNone(result)

    @patch("app.services.llm_service.settings.AI_ENABLED", False)
    def test_ai_disabled(self):

        service = LLMService()

        result = service.assess_address("Kochi")

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()