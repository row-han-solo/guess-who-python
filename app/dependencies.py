from fastapi import Request

from app.services.catalog import CharacterCatalog, TraitCatalog
from app.services.chaos import ChaosService
from app.services.encryption import DecryptionHint
from app.services.milestones import MilestoneService
from app.services.session import SessionService
from app.store.redis import RedisStore


def get_store(request: Request) -> RedisStore:
    return request.app.state.store


def get_session_service(request: Request) -> SessionService:
    return request.app.state.session_service


def get_trait_catalog(request: Request) -> TraitCatalog:
    return request.app.state.trait_catalog


def get_character_catalog(request: Request) -> CharacterCatalog:
    return request.app.state.character_catalog


def get_chaos_service(request: Request) -> ChaosService:
    return request.app.state.chaos_service


def get_milestone_service(request: Request) -> MilestoneService:
    return request.app.state.milestone_service
