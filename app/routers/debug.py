import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.dependencies import get_store
from app.services import encryption as enc_svc
from app.store.redis import RedisStore

router = APIRouter(prefix="/debug", tags=["debug"])


def _authorize(x_debug_key: str, settings: Settings) -> None:
    if not settings.debug_api_key:
        raise HTTPException(503, detail={"error": "debug endpoints are not configured"})
    if not hmac.compare_digest(x_debug_key.encode(), settings.debug_api_key.encode()):
        raise HTTPException(401, detail={"error": "unauthorized"})


@router.get("/teams")
async def list_teams(
    x_debug_key: Annotated[str, Header(alias="X-Debug-Key")] = "",
    store: RedisStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_debug_key, settings)
    team_ids = await store.get_all_team_ids()
    teams: dict[str, Any] = {}
    for team_id in team_ids:
        team = await store.read_team_data(team_id)
        if not team:
            continue
        data: dict[str, Any] = {
            "color": team.color,
            "registeredAt": team.registered_at.isoformat(),
            "score": team.score,
            "solves": team.solves,
            "solvedCharacters": team.solved_characters,
            "milestones": team.milestones,
        }
        if team.active_session_id:
            session = await store.read_session(team.active_session_id)
            if session:
                target_fake_id = ""
                if session.target_candidate and session.candidate_id_map_rev:
                    target_fake_id = session.candidate_id_map_rev.get(session.target_candidate.candidate_id, "")
                data["activeSession"] = {
                    "targetCandidate": target_fake_id,
                    "questionsAsked": session.questions_asked,
                    "failedRequests": session.failed_requests,
                    "timeouts": session.timeouts,
                    "unhandled5xx": session.unhandled_5xx,
                    "guessesRemaining": session.guesses_remaining,
                    "completed": session.completed,
                    "correctGuess": session.correct_guess,
                    "guessedCandidates": session.guessed_candidates,
                    "encryptKey": session.encrypt_key,
                    "encryptCipher": session.encrypt_cipher,
                    "encryptedQuestions": session.encrypted_questions,
                    "blockedQuestions": session.blocked_questions,
                }
        teams[team.name] = {"teamId": team_id, "data": data}
    return {"count": len(teams), "teams": teams}


@router.get("/team/{team_id}")
async def get_team(
    team_id: str,
    x_debug_key: Annotated[str, Header(alias="X-Debug-Key")] = "",
    store: RedisStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_debug_key, settings)
    team = await store.read_team_data(team_id)
    if not team:
        raise HTTPException(404, detail={"error": "team_not_found", "message": f"No team found with ID '{team_id}'."})

    result: dict[str, Any] = {
        "teamId": team_id,
        "team": {
            "name": team.name,
            "color": team.color,
            "registeredAt": team.registered_at.isoformat(),
            "score": team.score,
            "solves": team.solves,
            "fastestSolveMs": team.fastest_solve_ns // 1_000_000,
            "solvedCharacters": team.solved_characters,
            "milestones": team.milestones,
            "activeSessionId": team.active_session_id,
        },
    }
    if team.active_session_id:
        session = await store.read_session(team.active_session_id)
        if session:
            result["session"] = session.model_dump(by_alias=True, exclude={"seed"})
    return result


@router.delete("/team/{team_id}")
async def delete_team(
    team_id: str,
    x_debug_key: Annotated[str, Header(alias="X-Debug-Key")] = "",
    store: RedisStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_debug_key, settings)
    deleted = await store.delete_team(team_id)
    if not deleted:
        raise HTTPException(404, detail={"error": "team_not_found", "message": f"No team found with ID '{team_id}'."})
    return {"status": "ok", "message": f"Team {team_id} and all associated data deleted."}


@router.post("/flush")
async def flush_all(
    x_debug_key: Annotated[str, Header(alias="X-Debug-Key")] = "",
    store: RedisStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_debug_key, settings)
    await store.flush_all()
    await store.initialize_masterboard()
    return {"status": "ok", "message": "All Redis data has been flushed. Ready for a fresh run."}


class DecryptDebugRequest(BaseModel):
    ciphertext: str
    cipherType: str
    keyHex: str = ""


@router.post("/decrypt")
async def debug_decrypt(
    body: DecryptDebugRequest,
    x_debug_key: Annotated[str, Header(alias="X-Debug-Key")] = "",
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_debug_key, settings)
    if not body.ciphertext:
        raise HTTPException(400, detail={"error": "missing_field", "message": "Field 'ciphertext' is required."})
    if not body.cipherType:
        raise HTTPException(400, detail={"error": "missing_field", "message": "Field 'cipherType' is required."})
    try:
        plaintext = enc_svc.decrypt(body.ciphertext, body.cipherType, body.keyHex)
    except Exception as exc:
        raise HTTPException(400, detail={"error": "decrypt_failed", "message": str(exc)})
    return {"plaintext": plaintext, "cipherType": body.cipherType}
