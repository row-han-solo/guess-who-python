import asyncio
import json
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import AsyncIterator

import redis.asyncio as aioredis

from app.domain.session import Session

# ---------------------------------------------------------------------------
# Lua scripts — exact Go parity (key/arg order preserved)
# ---------------------------------------------------------------------------

_UPDATE_TEAM_STATS_LUA = """
redis.call('HINCRBY', KEYS[1], 'score', ARGV[1])
redis.call('HINCRBY', KEYS[1], 'solves', 1)
redis.call('SADD', KEYS[2], ARGV[2])
redis.call('ZINCRBY', KEYS[3], ARGV[1], ARGV[3])
redis.call('SADD', KEYS[4], ARGV[3])
return 1
"""

_UPDATE_FASTEST_SOLVE_LUA = """
local cur = redis.call('HGET', KEYS[1], 'fastest_solve_ns')
if cur == false or cur == '' or tonumber(cur) == 0 or tonumber(ARGV[1]) < tonumber(cur) then
    redis.call('HSET', KEYS[1], 'fastest_solve_ns', ARGV[1])
    return 1
end
return 0
"""

_RELEASE_SESSION_LOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
else
    return 0
end
"""

_AWARD_MILESTONE_LUA = """
local milestones = redis.call('HGET', KEYS[1], 'milestones')
local milestone = ARGV[1]
local bonus = tonumber(ARGV[2])
local teamID = ARGV[3]

if milestones and milestones ~= '' then
    for m in string.gmatch(milestones, '[^,]+') do
        if m == milestone then
            return 0
        end
    end
    milestones = milestones .. ',' .. milestone
else
    milestones = milestone
end

redis.call('HSET', KEYS[1], 'milestones', milestones)
redis.call('HINCRBY', KEYS[1], 'score', bonus)
redis.call('ZINCRBY', KEYS[2], bonus, teamID)
return 1
"""


@dataclass
class TeamData:
    name: str = ""
    password_hash: str = ""
    registered_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    color: str = ""
    score: int = 0
    solves: int = 0
    fastest_solve_ns: int = 0  # nanoseconds
    solved_characters: list[str] = field(default_factory=list)
    milestones: list[str] = field(default_factory=list)
    active_session_id: str = ""


@dataclass
class LeaderboardEntry:
    team_id: str
    score: float
    name: str
    color: str
    solves: int
    fastest_solve_ms: int


def create_redis_client(addr: str) -> aioredis.Redis:
    if ":" in addr:
        host, port_str = addr.rsplit(":", 1)
        port = int(port_str)
    else:
        host, port = addr, 6379
    return aioredis.Redis(host=host, port=port, decode_responses=True)


class RedisStore:
    def __init__(self, client: aioredis.Redis, character_ids: list[str]) -> None:
        self._client = client
        self._character_ids = character_ids
        self._update_team_stats = client.register_script(_UPDATE_TEAM_STATS_LUA)
        self._update_fastest_solve = client.register_script(_UPDATE_FASTEST_SOLVE_LUA)
        self._release_session_lock = client.register_script(_RELEASE_SESSION_LOCK_LUA)
        self._award_milestone = client.register_script(_AWARD_MILESTONE_LUA)

    # ------------------------------------------------------------------
    # Teams
    # ------------------------------------------------------------------

    async def write_team_data(self, team_id: str, data: TeamData) -> None:
        team_key = f"team:{team_id}"
        solved_key = f"team:{team_id}:solved_characters"
        async with self._client.pipeline() as pipe:
            pipe.hset("team_names_to_ids", data.name, team_id)
            pipe.sadd("all_team_ids", team_id)
            pipe.hset(team_key, mapping={
                "name": data.name,
                "password_hash": data.password_hash,
                "registered_at": data.registered_at.isoformat(),
                "color": data.color,
                "score": data.score,
                "solves": data.solves,
                "milestones": ",".join(data.milestones),
                "active_session_id": data.active_session_id,
            })
            pipe.delete(solved_key)
            if data.solved_characters:
                pipe.sadd(solved_key, *data.solved_characters)
            await pipe.execute()

    async def read_team_data(self, team_id: str) -> TeamData | None:
        team_key = f"team:{team_id}"
        solved_key = f"team:{team_id}:solved_characters"
        async with self._client.pipeline() as pipe:
            pipe.hgetall(team_key)
            pipe.smembers(solved_key)
            results = await pipe.execute()

        raw, solved = results[0], results[1]
        if not raw:
            return None

        data = TeamData()
        data.name = raw.get("name", "")
        data.password_hash = raw.get("password_hash", "")
        try:
            data.registered_at = datetime.fromisoformat(raw["registered_at"])
        except (KeyError, ValueError):
            pass
        data.color = raw.get("color", "")
        data.score = int(raw.get("score", 0) or 0)
        data.solves = int(raw.get("solves", 0) or 0)
        ns_str = raw.get("fastest_solve_ns", "")
        if ns_str:
            try:
                ns = int(ns_str)
                if ns > 0:
                    data.fastest_solve_ns = ns
            except ValueError:
                pass
        milestones_str = raw.get("milestones", "")
        data.milestones = [m for m in milestones_str.split(",") if m] if milestones_str else []
        data.active_session_id = raw.get("active_session_id", "")
        data.solved_characters = list(solved) if solved else []
        return data

    async def get_team_id_by_name(self, name: str) -> str | None:
        return await self._client.hget("team_names_to_ids", name)

    async def get_all_team_ids(self) -> list[str]:
        return list(await self._client.smembers("all_team_ids"))

    async def team_exists(self, team_id: str) -> bool:
        return bool(await self._client.exists(f"team:{team_id}"))

    async def register_team_name(self, team_name: str, team_id: str) -> bool:
        return bool(await self._client.hsetnx("team_names_to_ids", team_name, team_id))

    async def set_active_session(self, team_id: str, session_id: str) -> None:
        await self._client.hset(f"team:{team_id}", "active_session_id", session_id)

    async def clear_active_session(self, team_id: str) -> None:
        await self._client.hset(f"team:{team_id}", "active_session_id", "")

    async def clear_solved_characters(self, team_id: str) -> None:
        await self._client.delete(f"team:{team_id}:solved_characters")

    async def reset_team_progress(self, team_id: str) -> None:
        async with self._client.pipeline() as pipe:
            pipe.hset(f"team:{team_id}", "active_session_id", "")
            pipe.delete(f"team:{team_id}:solved_characters")
            await pipe.execute()

    async def delete_team(self, team_id: str) -> bool:
        async with self._client.pipeline() as pipe:
            pipe.hget(f"team:{team_id}", "name")
            pipe.smembers(f"active_sessions:team:{team_id}")
            results = await pipe.execute()

        team_name, session_ids = results[0], results[1]
        if not team_name:
            return False

        async with self._client.pipeline() as pipe:
            pipe.delete(f"team:{team_id}")
            pipe.hdel("team_names_to_ids", team_name)
            pipe.srem("all_team_ids", team_id)
            pipe.delete(f"team:{team_id}:solved_characters")
            pipe.delete(f"active_sessions:team:{team_id}")
            pipe.zrem("leaderboard", team_id)
            for char_id in self._character_ids:
                pipe.srem(f"masterboard:{char_id}", team_id)
            for sid in session_ids:
                pipe.delete(f"session:{sid}")
                pipe.delete(f"lock:session:{sid}")
            await pipe.execute()
        return True

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    async def write_session(self, session: Session) -> None:
        key = f"session:{session.session_id}"
        val = session.to_json()
        await self._client.set(key, val, ex=86400)  # 24h TTL

    async def read_session(self, session_id: str) -> Session | None:
        key = f"session:{session_id}"
        val = await self._client.get(key)
        if val is None:
            return None
        return Session.from_json(val)

    # ------------------------------------------------------------------
    # Active session tracking
    # ------------------------------------------------------------------

    async def count_active_sessions(self, team_id: str) -> int:
        return await self._client.scard(f"active_sessions:team:{team_id}")

    async def add_active_session(self, team_id: str, session_id: str) -> None:
        key = f"active_sessions:team:{team_id}"
        async with self._client.pipeline() as pipe:
            pipe.sadd(key, session_id)
            pipe.expire(key, 86400)
            await pipe.execute()

    async def remove_active_session(self, team_id: str, session_id: str) -> None:
        await self._client.srem(f"active_sessions:team:{team_id}", session_id)

    # ------------------------------------------------------------------
    # Session locking
    # ------------------------------------------------------------------

    async def acquire_session_lock(self, session_id: str) -> str:
        lock_key = f"lock:session:{session_id}"
        lock_value = secrets.token_hex(16)
        for _ in range(10):
            ok = await self._client.set(lock_key, lock_value, nx=True, ex=5)
            if ok:
                return lock_value
            await asyncio.sleep(0.05)
        raise RuntimeError(f"could not acquire session lock: contention on {session_id}")

    async def release_session_lock(self, session_id: str, lock_value: str) -> None:
        try:
            lock_key = f"lock:session:{session_id}"
            await self._release_session_lock(keys=[lock_key], args=[lock_value])
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Scoring & stats
    # ------------------------------------------------------------------

    async def update_team_stats_atomic(self, team_id: str, character_id: str, score_increment: int) -> None:
        await self._update_team_stats(
            keys=[
                f"team:{team_id}",
                f"team:{team_id}:solved_characters",
                "leaderboard",
                f"masterboard:{character_id}",
            ],
            args=[score_increment, character_id, team_id],
        )

    async def update_fastest_solve(self, team_id: str, elapsed_ns: int) -> None:
        await self._update_fastest_solve(
            keys=[f"team:{team_id}"],
            args=[str(elapsed_ns)],
        )

    async def increment_team_score(self, team_id: str, score_increment: int) -> None:
        async with self._client.pipeline() as pipe:
            pipe.hincrby(f"team:{team_id}", "score", score_increment)
            pipe.zincrby("leaderboard", score_increment, team_id)
            await pipe.execute()

    async def award_milestone_atomic(self, team_id: str, milestone: str, score_bonus: int) -> bool:
        result = await self._award_milestone(
            keys=[f"team:{team_id}", "leaderboard"],
            args=[milestone, score_bonus, team_id],
        )
        return int(result) == 1

    # ------------------------------------------------------------------
    # Leaderboard
    # ------------------------------------------------------------------

    async def get_leaderboard_entries(self) -> list[LeaderboardEntry]:
        z_results = await self._client.zrevrange("leaderboard", 0, -1, withscores=True)
        if not z_results:
            return []

        async with self._client.pipeline() as pipe:
            for member, _ in z_results:
                team_key = f"team:{member}"
                pipe.hget(team_key, "name")
                pipe.hget(team_key, "color")
                pipe.hget(team_key, "solves")
                pipe.hget(team_key, "fastest_solve_ns")
            results = await pipe.execute()

        entries = []
        for i, (member, score) in enumerate(z_results):
            base = i * 4
            name = results[base] or ""
            color = results[base + 1] or ""
            solves_str = results[base + 2] or "0"
            ns_str = results[base + 3] or "0"
            solves = int(solves_str) if solves_str else 0
            fastest_ms = 0
            if ns_str:
                try:
                    ns = int(ns_str)
                    if ns > 0:
                        fastest_ms = ns // 1_000_000
                except ValueError:
                    pass
            entries.append(LeaderboardEntry(
                team_id=member,
                score=score,
                name=name,
                color=color,
                solves=solves,
                fastest_solve_ms=fastest_ms,
            ))
        return entries

    async def get_team_colors(self, team_ids: list[str]) -> dict[str, str]:
        if not team_ids:
            return {}
        async with self._client.pipeline() as pipe:
            for team_id in team_ids:
                pipe.hget(f"team:{team_id}", "color")
            results = await pipe.execute()
        return {tid: (color or "") for tid, color in zip(team_ids, results)}

    # ------------------------------------------------------------------
    # Masterboard
    # ------------------------------------------------------------------

    async def initialize_masterboard(self) -> None:
        if not self._character_ids:
            return
        async with self._client.pipeline() as pipe:
            for char_id in self._character_ids:
                pipe.hsetnx("masterboard", char_id, "[]")
            await pipe.execute()

    async def get_masterboard_from_sets(self) -> dict[str, list[str]]:
        char_ids = await self._client.hkeys("masterboard")
        if not char_ids:
            await self.initialize_masterboard()
            char_ids = await self._client.hkeys("masterboard")
        if not char_ids:
            return {}

        result = {cid: [] for cid in char_ids}
        async with self._client.pipeline() as pipe:
            for char_id in char_ids:
                pipe.smembers(f"masterboard:{char_id}")
            solved_results = await pipe.execute()

        for char_id, teams in zip(char_ids, solved_results):
            if teams:
                result[char_id] = list(teams)
        return result

    # ------------------------------------------------------------------
    # Pub/Sub
    # ------------------------------------------------------------------

    async def publish_game_update(self, team_id: str, character_id: str) -> None:
        payload = json.dumps({"teamId": team_id, "characterId": character_id})
        await self._client.publish("game_updates", payload)

    # ------------------------------------------------------------------
    # Admin / Debug
    # ------------------------------------------------------------------

    async def flush_all(self) -> None:
        await self._client.flushdb()


@asynccontextmanager
async def session_lock(store: RedisStore, session_id: str) -> AsyncIterator[None]:
    """Async context manager for session locking — replaces Go's defer pattern."""
    token = await store.acquire_session_lock(session_id)
    try:
        yield
    finally:
        await store.release_session_lock(session_id, token)
