import pytest
import fakeredis
from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings
from app.main import create_app
from app.services.catalog import CharacterCatalog, TraitCatalog
from app.services.chaos import ChaosService
from app.services.milestones import MilestoneService
from app.services.session import SessionService
from app.store.redis import RedisStore


TEST_SETTINGS = Settings(
    jwt_secret="test-secret",
    debug_api_key="test-debug-key",
    chaos_api_key="test-chaos-key",
    rate_limit_enabled=False,
    chaos_enabled=False,
    redis_addr="localhost:6379",
)


@pytest.fixture
def fake_redis_client():
    return fakeredis.FakeAsyncRedis(decode_responses=True)


@pytest.fixture
async def store(fake_redis_client):
    character_catalog = CharacterCatalog("data/characters.json")
    char_ids = [c.candidate_id for c in character_catalog.get_all_characters()]
    s = RedisStore(fake_redis_client, char_ids)
    await s.initialize_masterboard()
    return s


@pytest.fixture
def character_catalog():
    return CharacterCatalog("data/characters.json")


@pytest.fixture
def trait_catalog():
    return TraitCatalog()


@pytest.fixture
async def app(fake_redis_client):
    # No lifespan — inject state directly so tests don't need a real Redis
    test_app = create_app(_lifespan=None)
    test_app.dependency_overrides[get_settings] = lambda: TEST_SETTINGS

    character_catalog = CharacterCatalog("data/characters.json")
    trait_catalog = TraitCatalog()
    char_ids = [c.candidate_id for c in character_catalog.get_all_characters()]
    redis_store = RedisStore(fake_redis_client, char_ids)
    await redis_store.initialize_masterboard()

    chaos_svc = ChaosService(False, 90, 240)
    milestone_svc = MilestoneService(redis_store)
    session_svc = SessionService(
        store=redis_store,
        trait_catalog=trait_catalog,
        character_catalog=character_catalog,
        chaos_service=chaos_svc,
        milestone_service=milestone_svc,
        chaos_interval=240,
        chaos_window=90,
    )

    test_app.state.store = redis_store
    test_app.state.session_service = session_svc
    test_app.state.trait_catalog = trait_catalog
    test_app.state.character_catalog = character_catalog
    test_app.state.chaos_service = chaos_svc
    test_app.state.milestone_service = milestone_svc

    yield test_app

    test_app.dependency_overrides.clear()


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def authed_client(client):
    """Returns (client, token, team_id) after signing up and logging in."""
    await client.post("/client/auth/signup", json={"teamName": "TestTeam", "password": "pass123"})
    resp = await client.post("/client/auth/login", json={"teamName": "TestTeam", "password": "pass123"})
    data = resp.json()
    token = data["token"]
    team_id = data["team"]["id"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client, token, team_id
