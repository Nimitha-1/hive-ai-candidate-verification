import logging

from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from app.core.config import settings
from app.prompts.validation_prompt import (
    ADDRESS_VALIDATION_PROMPT
)
from app.schemas.ai_response import AddressAssessment


logger = logging.getLogger(__name__)


class LLMService:

    def __init__(self, client=None):

        self.client = client

        if (
            self.client is None
            and settings.AI_ENABLED
            and settings.OPENAI_API_KEY
        ):
            self.client = OpenAI(
                api_key=settings.OPENAI_API_KEY,
                timeout=settings.AI_TIMEOUT,
                max_retries=settings.MAX_RETRIES
            )

    def assess_address(
        self,
        address: str
    ) -> AddressAssessment | None:

        if self.client is None:
            return None

        if not address.strip() or len(address) > 1000:
            return None

        try:
            response = self.client.responses.parse(
                model=settings.OPENAI_MODEL,
                input=[
                    {
                        "role": "system",
                        "content": ADDRESS_VALIDATION_PROMPT
                    },
                    {
                        "role": "user",
                        "content": address
                    }
                ],
                text_format=AddressAssessment,
                store=False
            )

            assessment = response.output_parsed

            if assessment is None:
                return None

            if (
                assessment.status == "VALID"
                and assessment.missing_components
            ):
                return None

            return assessment

        except (OpenAIError, ValidationError, ValueError) as error:

            logger.warning(
                "AI assessment unavailable: %s",
                type(error).__name__
            )

            return None