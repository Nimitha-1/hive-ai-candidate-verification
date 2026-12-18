from app.services.validation_service import ValidationService
from app.validators.field_validators import (
    validate_name, validate_candidate_email, validate_phone,
)


class InterviewChecks(ValidationService):
    def check_field(self, field, value):
        validators = {
            "name": validate_name,
            "email": validate_candidate_email,
            "phone": lambda text: validate_phone(text, self.region),
            "address": self.address_service.validate,
        }
        return validators[field](value)
