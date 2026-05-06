from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class Candidate(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    candidate_id: str
    display_name: str = ""
    image_path: str = ""
    traits: dict[str, Any] = {}

    def get_trait(self, key: str) -> tuple[Any, bool]:
        if key in self.traits:
            return self.traits[key], True
        return None, False

    def has_trait(self, key: str, value: Any) -> bool:
        return self.traits.get(key) == value
