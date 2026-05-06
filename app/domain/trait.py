from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class TraitType(str, Enum):
    BOOLEAN = "boolean"
    ENUM = "enum"
    NUMERIC = "numeric"


class TraitDefinition(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    question_id: str
    trait_key: str
    question: str
    type: TraitType
    values: list[str] = []


class TraitAnswer(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        # omit None fields from JSON output, matching Go's omitempty
    )

    question_id: str
    trait_key: str
    blocked: bool | None = None
    message: str | None = None
    encrypted: bool | None = None
    ciphertext: str | None = None
    cipher_type: str | None = None
    answer: bool | None = None

    def to_response(self) -> dict[str, Any]:
        data = self.model_dump(by_alias=True, exclude_none=True)
        return data
