from typing import Literal

from pydantic import BaseModel, ConfigDict


class AddressAssessment(BaseModel):

    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "VALID",
        "INCOMPLETE",
        "INVALID",
        "UNCERTAIN"
    ]

    missing_components: list[
        Literal[
            "LOCALITY",
            "CITY",
            "COUNTRY"
        ]
    ]