from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


# -------------------------------
# Candidate input model
# -------------------------------

class CandidateRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    candidate_id: str = Field(
        min_length=1,
        pattern=r"\S"
    )

    name: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None


# -------------------------------
# Validation status
# -------------------------------

class Status(StrEnum):
    VALID = "VALID"
    MISSING = "MISSING"
    INVALID = "INVALID"
    INCOMPLETE = "INCOMPLETE"
    UNCERTAIN = "UNCERTAIN"


# -------------------------------
# Individual field validation
# -------------------------------

class FieldCheck(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True
    )

    field: Literal["name", "email", "phone", "address"]

    status: Status

    reason_code: str = Field(
        min_length=1,
        pattern=r"^[A-Z][A-Z0-9_]*$"
    )

    question: str | None = Field(
        default=None,
        pattern=r"\S"
    )

    @property
    def requires_question(self) -> bool:
        return self.status != Status.VALID

    @model_validator(mode="after")
    def validate_question(self) -> Self:

        if self.requires_question and self.question is None:
            raise ValueError(
                "A question is required for a field needing attention."
            )

        if not self.requires_question and self.question is not None:
            raise ValueError(
                "A valid field must not contain a question."
            )

        return self


# -------------------------------
# Complete candidate validation
# -------------------------------

class ValidationResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True
    )

    candidate_id: str = Field(
        min_length=1,
        pattern=r"\S"
    )

    checks: tuple[FieldCheck, ...] = Field(
        min_length=4,
        max_length=4
    )

    @model_validator(mode="after")
    def validate_fields(self) -> Self:

        fields = [check.field for check in self.checks]

        expected_fields = {
            "name",
            "email",
            "phone",
            "address"
        }

        if set(fields) != expected_fields:
            raise ValueError(
                "Each candidate field must be checked exactly once."
            )

        return self

    @property
    def pending_checks(self) -> list[FieldCheck]:

        return [
            check
            for check in self.checks
            if check.requires_question
        ]

    @property
    def is_complete(self) -> bool:

        return len(self.pending_checks) == 0