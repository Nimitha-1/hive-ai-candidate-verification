import re
import unicodedata


class InputGuardrails:

    MAX_ADDRESS_LENGTH = 1000

    SUSPICIOUS_PATTERNS = (
        r"\bignore\s+(all\s+)?previous\s+instructions\b",
        r"\breveal\s+(the\s+)?system\s+prompt\b",
        r"\boverride\s+(the\s+)?instructions\b",
        r"\bdisregard\s+(all\s+)?instructions\b",
        r"\bmark\s+(everything|all|this)\s+as\s+valid\b",
        r"\bupdate\s+(the\s+)?database\b",
        r"\bexecute\s+(this\s+)?command\b",
        r"\bpretend\s+you\s+are\b",
    )

    @classmethod
    def normalize(cls, text: str) -> str:

        return unicodedata.normalize(
            "NFKC",
            text
        ).strip()

    @classmethod
    def is_suspicious(cls, text: str) -> bool:

        normalized = cls.normalize(text)

        return any(
            re.search(
                pattern,
                normalized,
                flags=re.IGNORECASE
            )
            for pattern in cls.SUSPICIOUS_PATTERNS
        )

    @classmethod
    def validate_address_input(
        cls,
        text: str | None
    ) -> tuple[bool, str]:

        if text is None:
            return False, "EMPTY_INPUT"

        if not isinstance(text, str):
            return False, "INVALID_INPUT_TYPE"

        if len(text) > cls.MAX_ADDRESS_LENGTH:
            return False, "INPUT_TOO_LONG"

        normalized = cls.normalize(text)

        if not normalized:
            return False, "EMPTY_INPUT"

        if len(normalized) > cls.MAX_ADDRESS_LENGTH:
            return False, "INPUT_TOO_LONG"

        if cls.is_suspicious(normalized):
            return False, "SUSPICIOUS_INPUT"

        return True, "INPUT_ACCEPTED"