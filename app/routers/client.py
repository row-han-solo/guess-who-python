import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.dependencies import get_character_catalog, get_store
from app.domain.milestone import MILESTONE_META_MAP
from app.middleware.auth import require_jwt
from app.services import encryption as enc_svc
from app.services.catalog import CharacterCatalog
from app.store.redis import RedisStore, TeamData

router = APIRouter(prefix="/client", tags=["client"])


class SignupRequest(BaseModel):
    teamName: str
    password: str


class LoginRequest(BaseModel):
    teamName: str
    password: str


@router.post("/auth/signup", status_code=201)
async def signup(
    body: SignupRequest,
    store: Annotated[RedisStore, Depends(get_store)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    if not body.teamName:
        raise HTTPException(400, detail={"error": "missing_field", "message": '"teamName" is required.', "field": "teamName"})
    if not body.password:
        raise HTTPException(400, detail={"error": "missing_field", "message": '"password" is required.', "field": "password"})

    team_id = f"team-{uuid.uuid4()}"
    hashed = enc_svc.hash_password(body.password)

    registered = await store.register_team_name(body.teamName, team_id)
    if not registered:
        raise HTTPException(409, detail={
            "error": "team_name_taken",
            "message": f'The team name "{body.teamName}" is already taken. Choose a different name.',
            "field": "teamName",
        })

    color = f"#{uuid.uuid4().int % 0xFFFFFF:06x}"
    data = TeamData(
        name=body.teamName,
        password_hash=hashed,
        registered_at=datetime.now(timezone.utc),
        color=color,
    )
    await store.write_team_data(team_id, data)
    return {"message": "Team created successfully"}


@router.post("/auth/login")
async def login(
    body: LoginRequest,
    store: Annotated[RedisStore, Depends(get_store)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    if not body.teamName or not body.password:
        raise HTTPException(400, detail={"error": "missing_field", "message": '"teamName" and "password" are required.'})

    team_id = await store.get_team_id_by_name(body.teamName)
    if not team_id:
        raise HTTPException(401, detail={"error": "invalid_credentials", "message": "Invalid team name or password."})

    team = await store.read_team_data(team_id)
    if not team:
        raise HTTPException(401, detail={"error": "invalid_credentials", "message": "Invalid team name or password."})

    if not enc_svc.check_password_hash(body.password, team.password_hash):
        raise HTTPException(401, detail={"error": "invalid_credentials", "message": "Invalid team name or password."})

    token = jwt.encode(
        {"teamId": team_id, "exp": datetime.now(timezone.utc) + timedelta(hours=72)},
        settings.jwt_secret,
        algorithm="HS256",
    )
    return {
        "token": token,
        "team": {"id": team_id, "name": team.name, "color": team.color},
    }


@router.get("/game/leaderboard")
async def get_leaderboard(store: Annotated[RedisStore, Depends(get_store)]) -> dict:
    entries = await store.get_leaderboard_entries()
    return {"entries": [
        {
            "teamId": e.team_id,
            "score": e.score,
            "name": e.name,
            "color": e.color,
            "solves": e.solves,
            "fastestSolveMs": e.fastest_solve_ms,
        }
        for e in entries
    ]}


@router.get("/game/master-board")
async def get_masterboard(
    store: Annotated[RedisStore, Depends(get_store)],
    character_catalog: Annotated[CharacterCatalog, Depends(get_character_catalog)],
) -> dict:
    masterboard = await store.get_masterboard_from_sets()

    all_team_ids = list({tid for teams in masterboard.values() for tid in teams})
    team_colors = await store.get_team_colors(all_team_ids)

    characters = []
    for char_id in sorted(masterboard.keys()):
        solved_by = masterboard[char_id]
        char = character_catalog.get_character_by_id(char_id)
        image_path = char.image_path if char else f"/images/{char_id}.png"
        characters.append({
            "id": char_id,
            "imagePath": image_path,
            "solvedByTeams": [
                {"teamId": tid, "color": team_colors.get(tid, "#000000")}
                for tid in solved_by
            ],
        })

    return {"characters": characters}


@router.get("/team/progress")
async def get_team_progress(
    team_id: Annotated[str, Depends(require_jwt)],
    store: Annotated[RedisStore, Depends(get_store)],
) -> dict:
    team = await store.read_team_data(team_id)
    if not team:
        raise HTTPException(404, detail={"error": "team_not_found", "message": "No team found for the ID in your token."})

    milestones = [
        {
            "id": m,
            "name": MILESTONE_META_MAP[m].name if m in MILESTONE_META_MAP else m,
            "score": MILESTONE_META_MAP[m].score if m in MILESTONE_META_MAP else 0,
            "timeTaken": "",
        }
        for m in team.milestones if m
    ]

    return {
        "id": team_id,
        "teamName": team.name,
        "teamColor": team.color,
        "challengeStartTime": team.registered_at.isoformat(),
        "totalSolves": team.solves,
        "solvedCharacters": team.solved_characters or [],
        "fastestSolve": team.fastest_solve_ns // 1_000_000,
        "totalScore": team.score,
        "completedMilestones": milestones,
        "activeSessionId": team.active_session_id,
    }


@router.post("/team/reset")
async def reset_team(
    team_id: Annotated[str, Depends(require_jwt)],
    store: Annotated[RedisStore, Depends(get_store)],
) -> dict:
    await store.reset_team_progress(team_id)
    return {"message": "Team progress reset successfully"}
