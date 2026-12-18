import os

from dotenv import load_dotenv


load_dotenv()


class Settings:

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

    OPENAI_MODEL = (
        os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
    )

    AI_ENABLED = (
        os.getenv("AI_ENABLED", "false").lower() == "true"
    )

    AI_TIMEOUT = float(
        os.getenv("AI_TIMEOUT", "15")
    )

    MAX_RETRIES = int(
        os.getenv("MAX_RETRIES", "2")
    )


settings = Settings()