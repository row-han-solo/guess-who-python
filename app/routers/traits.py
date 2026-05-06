from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import get_trait_catalog
from app.services.catalog import TraitCatalog

router = APIRouter(tags=["traits"])


@router.get("/questions")
async def get_questions(
    trait_catalog: Annotated[TraitCatalog, Depends(get_trait_catalog)],
) -> dict:
    traits = trait_catalog.get_all_traits()
    questions = [
        {"questionId": t.question_id, "traitKey": t.trait_key, "type": t.type.value}
        for t in traits
    ]
    return {"questions": questions}
