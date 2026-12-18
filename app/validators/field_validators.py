import re
import phonenumbers

from email_validator import validate_email, EmailNotValidError

from app.schemas.candidate import FieldCheck, Status


PLACEHOLDERS = {
    "n/a", "none", "null", "unknown",
    "not provided", "test", "dummy", "-"
}


def is_missing(value: str | None) -> bool:
    return (
        value is None
        or not value.strip()
        or value.strip().casefold() in PLACEHOLDERS
    )


def validate_name(value: str | None) -> FieldCheck:

    if is_missing(value):
        return FieldCheck(
            field="name",
            status=Status.MISSING,
            reason_code="NAME_MISSING",
            question="Could you please provide your full name?"
        )

    value = value.strip()

    if not any(char.isalpha() for char in value):
        return FieldCheck(
            field="name",
            status=Status.INVALID,
            reason_code="INVALID_NAME",
            question="Could you please provide your correct name?"
        )

    if any(char.isdigit() for char in value):
        return FieldCheck(
            field="name",
            status=Status.UNCERTAIN,
            reason_code="UNUSUAL_NAME",
            question="Could you confirm your name?"
        )

    return FieldCheck(
        field="name",
        status=Status.VALID,
        reason_code="NAME_ACCEPTED"
    )


def validate_candidate_email(value: str | None) -> FieldCheck:

    if is_missing(value):
        return FieldCheck(
            field="email",
            status=Status.MISSING,
            reason_code="EMAIL_MISSING",
            question="Could you provide your email address?"
        )

    try:
        validate_email(
            value.strip(),
            check_deliverability=False
        )

    except EmailNotValidError:
        return FieldCheck(
            field="email",
            status=Status.INVALID,
            reason_code="INVALID_EMAIL_FORMAT",
            question="Could you provide a valid email address?"
        )

    return FieldCheck(
        field="email",
        status=Status.VALID,
        reason_code="EMAIL_ACCEPTED"
    )


def validate_phone(
    value: str | None,
    region: str | None = None
) -> FieldCheck:

    if is_missing(value):
        return FieldCheck(
            field="phone",
            status=Status.MISSING,
            reason_code="PHONE_MISSING",
            question="Could you provide your phone number?"
        )

    value = value.strip()

    if not value.startswith("+") and not region:
        return FieldCheck(
            field="phone",
            status=Status.UNCERTAIN,
            reason_code="COUNTRY_CODE_REQUIRED",
            question="Could you provide your phone number with country code?"
        )

    try:
        number = phonenumbers.parse(value, region)
        valid = phonenumbers.is_valid_number(number)

    except phonenumbers.NumberParseException:
        valid = False

    if not valid:
        return FieldCheck(
            field="phone",
            status=Status.INVALID,
            reason_code="INVALID_PHONE_FORMAT",
            question="Could you provide a valid phone number with country code?"
        )

    return FieldCheck(
        field="phone",
        status=Status.VALID,
        reason_code="PHONE_ACCEPTED"
    )


def validate_address(value: str | None) -> FieldCheck:

    if is_missing(value):
        return FieldCheck(
            field="address",
            status=Status.MISSING,
            reason_code="ADDRESS_MISSING",
            question="Could you provide your current address?"
        )

    value = value.strip()

    if not any(char.isalpha() for char in value):
        return FieldCheck(
            field="address",
            status=Status.INVALID,
            reason_code="INVALID_ADDRESS",
            question="Could you provide a valid address?"
        )

    if len(value.split()) < 3:
        return FieldCheck(
            field="address",
            status=Status.INCOMPLETE,
            reason_code="ADDRESS_INCOMPLETE",
            question="Could you include your locality, city and country?"
        )

    parts = [
        part.strip()
        for part in re.split(r"[,\n]", value)
        if part.strip()
    ]

    if len(parts) < 3:
        return FieldCheck(
            field="address",
            status=Status.UNCERTAIN,
            reason_code="ADDRESS_NEEDS_REVIEW",
            question="Could you confirm your complete address?"
        )

    return FieldCheck(
        field="address",
        status=Status.VALID,
        reason_code="ADDRESS_ACCEPTED"
    )