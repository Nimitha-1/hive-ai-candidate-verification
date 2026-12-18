class ActionGuardrails:

    ALLOWED_FIELDS = frozenset({
        "name",
        "email",
        "phone",
        "address"
    })

    @classmethod
    def validate_field(cls, field: str) -> None:

        if field not in cls.ALLOWED_FIELDS:
            raise ValueError(
                "Unauthorized candidate field"
            )

    @staticmethod
    def validate_confirmation(
        confirmed: bool
    ) -> None:

        if type(confirmed) is not bool:
            raise ValueError(
                "Explicit boolean confirmation required"
            )

    @staticmethod
    def validate_session(
        interview,
        expected_candidate_id: str
    ) -> None:

        if interview is None:
            raise ValueError("Interview session not found")

        if interview.status != "VERIFYING":
            raise ValueError("Interview session is inactive")

        if interview.candidate_id != expected_candidate_id:
            raise PermissionError(
                "Candidate does not own this session"
            )

    @staticmethod
    def validate_correction(
        correction,
        session_id: str
    ) -> None:

        if correction is None:
            raise ValueError("Correction not found")

        if correction.session_id != session_id:
            raise PermissionError(
                "Correction belongs to another session"
            )

        if correction.status != "PENDING":
            raise ValueError(
                "Correction already processed"
            )