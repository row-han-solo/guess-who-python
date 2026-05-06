import logging
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.timeout import TimeoutMiddleware

from app.config import get_settings
from app.middleware.logging import RequestLoggingMiddleware
from app.middleware.rate_limit import RateLimiter
from app.routers import chaos, client, debug, traits
from app.routers.sessions import build_session_router
from app.services.catalog import CharacterCatalog, TraitCatalog
from app.services.chaos import ChaosService
from app.services.milestones import MilestoneService
from app.services.session import SessionService
from app.store.redis import RedisStore, create_redis_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    log_level_map = {
        "debug": logging.DEBUG,
        "info": logging.INFO,
        "warn": logging.WARNING,
        "warning": logging.WARNING,
        "error": logging.ERROR,
    }
    logging.basicConfig(level=log_level_map.get(settings.log_level.lower(), logging.WARNING))

    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(
            log_level_map.get(settings.log_level.lower(), logging.WARNING)
        ),
    )

    log = structlog.get_logger("startup")

    redis_client = create_redis_client(settings.redis_addr)
    try:
        await redis_client.ping()
    except Exception as exc:
        log.error("failed to connect to Redis", addr=settings.redis_addr, error=str(exc))
        raise

    log.info("connected to Redis", addr=settings.redis_addr)

    character_catalog = CharacterCatalog("data/characters.json")
    trait_catalog = TraitCatalog()

    log.info("character catalog loaded", count=len(character_catalog.get_all_characters()))

    store = RedisStore(redis_client, [c.candidate_id for c in character_catalog.get_all_characters()])
    await store.initialize_masterboard()
    log.info("masterboard initialized")

    chaos_svc = ChaosService(settings.chaos_enabled, settings.chaos_window_seconds, settings.chaos_interval_seconds)
    milestone_svc = MilestoneService(store)
    session_svc = SessionService(
        store=store,
        trait_catalog=trait_catalog,
        character_catalog=character_catalog,
        chaos_service=chaos_svc,
        milestone_service=milestone_svc,
        chaos_interval=settings.chaos_interval_seconds,
        chaos_window=settings.chaos_window_seconds,
    )

    app.state.store = store
    app.state.session_service = session_svc
    app.state.trait_catalog = trait_catalog
    app.state.character_catalog = character_catalog
    app.state.chaos_service = chaos_svc
    app.state.milestone_service = milestone_svc

    log.info(
        "starting server",
        port=settings.port,
        rate_limit_enabled=settings.rate_limit_enabled,
        chaos_enabled=settings.chaos_enabled,
    )

    yield

    await redis_client.aclose()
    log.info("server shutting down")


def create_app(_lifespan=lifespan) -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Guess Who API",
        version="1.0.0",
        lifespan=_lifespan,
    )

    app.add_middleware(TimeoutMiddleware, timeout=60)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Team-Id", "X-Api-Key", "X-Key-Id", "X-Debug-Key", "Authorization"],
    )

    rate_limiter = RateLimiter(enabled=settings.rate_limit_enabled)

    app.include_router(build_session_router(rate_limiter))
    app.include_router(client.router)
    app.include_router(traits.router)
    app.include_router(debug.router)
    app.include_router(chaos.router)

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {"status": "healthy"}

    @app.get("/", tags=["info"])
    async def root() -> dict:
        return {
            "service": "Guess Who API",
            "version": "1.0.0",
            "endpoints": {
                "health": "GET /health",
                "start_session": "POST /sessions/start",
                "get_board": "GET /sessions/{sessionId}/board",
                "get_questions": "GET /sessions/{sessionId}/questions",
                "session_status": "GET /sessions/{sessionId}/status",
                "ask_question": "POST /sessions/{sessionId}/ask",
                "submit_guess": "POST /sessions/{sessionId}/guess",
                "reveal": "POST /sessions/{sessionId}/reveal",
                "decode": "POST /sessions/{sessionId}/decode",
                "decrypt": "POST /sessions/{sessionId}/decrypt",
            },
        }

    return app


app = create_app()
