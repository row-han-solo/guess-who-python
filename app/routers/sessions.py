import asyncio
import random
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.dependencies import get_session_service, get_trait_catalog
from app.exceptions import (
    ChaosError,
    GameError,
    SessionNotFound,
    TooManySessions,
    TeamNotFound,
    http_error_for,
)
from app.middleware.auth import require_jwt
from app.middleware.rate_limit import RateLimiter
from app.services.chaos import ChaosError as ChaosServiceError
from app.services.session import SessionService
from app.services.catalog import TraitCatalog

router = APIRouter(prefix="/sessions", tags=["sessions"])


class AskRequest(BaseModel):
    questionId: str
    value: str = ""


class GuessRequest(BaseModel):
    candidateId: str
    evidence: list[dict] = []


class DecryptRequest(BaseModel):
    candidateId: str
    witnessKey: str


def _make_session_router(rate_limiter: RateLimiter) -> APIRouter:
    r = APIRouter(prefix="/sessions", tags=["sessions"])

    @r.post("/start")
    async def start_session(
        x_team_id: Annotated[str, Header(alias="X-Team-Id")],
        team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
        _rl: Annotated[None, Depends(rate_limiter.make_authed_dependency(10, 1))],
        request: Request,
    ) -> dict:
        try:
            session = await session_svc.start_session(x_team_id)
        except TooManySessions:
            raise HTTPException(429, detail={
                "error": "too_many_sessions",
                "message": "Your team already has the maximum number of active sessions. Complete or reveal an existing session before starting a new one.",
            })
        except TeamNotFound:
            raise HTTPException(403, detail={
                "error": "team_not_found",
                "message": "The team ID provided does not correspond to a registered team.",
                "field": "X-Team-Id",
            })
        except Exception as exc:
            raise HTTPException(500, detail={
                "error": "session_creation_failed",
                "message": "The server was unable to create a new session. Please retry.",
            })
        return {
            "sessionId": session.session_id,
            "boardSize": session.board_size,
            "traitsAvailable": session.traits_available,
            "guessLimit": session.guess_limit,
        }

    @r.get("/{session_id}/board")
    async def get_board(
        session_id: str,
        _team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
        trait_catalog: Annotated[TraitCatalog, Depends(get_trait_catalog)],
    ) -> dict:
        try:
            session = await session_svc.get_session(session_id)
        except SessionNotFound:
            raise HTTPException(404, detail={
                "error": "session_not_found",
                "message": f"No session exists with ID '{session_id}'.",
                "sessionId": session_id,
            })

        trait_defs = trait_catalog.get_all_traits()
        defs = []
        for td in trait_defs:
            entry: dict[str, Any] = {"traitKey": td.trait_key, "type": td.type.value}
            if td.values:
                entry["values"] = td.values
            defs.append(entry)

        board = []
        for c in session.candidates:
            fake_id = session.candidate_id_map_rev.get(c.candidate_id, c.candidate_id)
            visible_traits = {
                k: v for k, v in c.traits.items()
                if session.is_trait_visible_for_candidate(c.candidate_id, k)
            }
            board.append({"candidateId": fake_id, "traits": visible_traits})

        return {
            "sessionId": session.session_id,
            "board": board,
            "traitDefinitions": defs,
        }

    @r.get("/{session_id}/status")
    async def get_status(
        session_id: str,
        _team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
    ) -> dict:
        try:
            session = await session_svc.get_session(session_id)
        except SessionNotFound:
            raise HTTPException(404, detail={
                "error": "session_not_found",
                "message": f"No session exists with ID '{session_id}'.",
                "sessionId": session_id,
            })
        return {
            "sessionId": session.session_id,
            "active": not session.completed,
            "questionsAsked": session.get_questions_asked_count(),
            "guessesRemaining": session.guesses_remaining,
            "startTime": session.created_at.isoformat(),
            "elapsedSeconds": session.get_elapsed_seconds(),
        }

    @r.get("/{session_id}/questions")
    async def get_questions(
        session_id: str,
        trait_catalog: Annotated[TraitCatalog, Depends(get_trait_catalog)],
    ) -> dict:
        traits = trait_catalog.get_all_traits()
        questions = [
            {"questionId": t.question_id, "traitKey": t.trait_key, "type": t.type.value}
            for t in traits
        ]
        return {"questions": questions}

    @r.post("/{session_id}/ask")
    async def ask_question(
        session_id: str,
        body: AskRequest,
        team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
        _rl: Annotated[None, Depends(rate_limiter.make_authed_dependency(60, 5))],
    ) -> Any:
        try:
            answer = await session_svc.ask_question(session_id, body.questionId, body.value)
        except ChaosServiceError as ce:
            raise HTTPException(ce.status_code, detail={"error": ce.error_code, "message": ce.message})
        except GameError as exc:
            raise http_error_for(exc, session_id, body.questionId)
        except Exception as exc:
            raise HTTPException(500, detail={"error": "internal_error", "message": str(exc)})

        # Timing jitter — applied after service call, before response
        await asyncio.sleep(random.randint(50, 200) / 1000)
        return JSONResponse(answer.to_response())

    @r.post("/{session_id}/guess")
    async def submit_guess(
        session_id: str,
        body: GuessRequest,
        _team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
    ) -> Any:
        try:
            result = await session_svc.submit_guess(session_id, body.candidateId)
        except ChaosServiceError as ce:
            raise HTTPException(ce.status_code, detail={"error": ce.error_code, "message": ce.message})
        except GameError as exc:
            raise http_error_for(exc, session_id, body.candidateId)

        # Re-read session for current state
        try:
            session = await session_svc.get_session(session_id)
        except SessionNotFound:
            raise HTTPException(500, detail={"error": "internal_error", "message": "Session not found after guess."})

        if session.pending_decryption:
            return {
                "pending": True,
                "encryptedCharacterId": session.pending_encrypted_response,
                "cipher": session.encrypt_cipher,
                "encoding": "hex",
                "hint": 'Derive the Witness Key from your unencrypted trait answers using HKDF-SHA256 (salt=sessionId, info="guesswho-witness-v1"), then decrypt to reveal the character ID',
            }

        if result.correct:
            return {
                "correct": True,
                "questionsAsked": session.get_questions_asked_count(),
                "timeElapsed": session.get_elapsed_seconds(),
                "score": result.score,
                "sessionEnded": session.completed,
                "guessesRemaining": session.guesses_remaining,
                "guessedCount": session.get_guessed_count(),
            }

        return {
            "correct": False,
            "sessionEnded": session.completed,
            "guessesRemaining": session.guesses_remaining,
            "guessedCount": session.get_guessed_count(),
        }

    @r.post("/{session_id}/reveal")
    async def reveal(
        session_id: str,
        _team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
    ) -> Any:
        try:
            return await session_svc.reveal(session_id)
        except ChaosServiceError as ce:
            raise HTTPException(ce.status_code, detail={"error": ce.error_code, "message": ce.message})
        except GameError as exc:
            raise http_error_for(exc, session_id)

    @r.post("/{session_id}/decode")
    async def decode(
        session_id: str,
        body: dict,
        _team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
        trait_catalog: Annotated[TraitCatalog, Depends(get_trait_catalog)],
    ) -> dict:
        from app.services import encryption as enc_svc
        question_id = body.get("questionId", "")
        encrypted_val = body.get("encrypted", "")
        if not question_id or not encrypted_val:
            raise HTTPException(400, detail={
                "error": "invalid_request_body",
                "message": 'Expected JSON body with "questionId" and "encrypted" fields.',
            })
        try:
            session = await session_svc.get_session(session_id)
        except SessionNotFound:
            raise HTTPException(404, detail={"error": "session_not_found", "message": f"No session '{session_id}'.", "sessionId": session_id})

        if not session.encrypted_questions.get(question_id):
            raise HTTPException(400, detail={
                "error": "not_encrypted",
                "message": f"Question '{question_id}' was not encrypted in this session.",
            })

        try:
            hint = enc_svc.get_cipher_info(session.encrypt_cipher, session.encrypt_key)
        except Exception:
            raise HTTPException(500, detail={"error": "cipher_info_error", "message": "Failed to retrieve cipher information."})

        response: dict[str, Any] = {
            "cipher": hint.cipher,
            "encoding": hint.encoding,
            "hint": hint.hint,
        }
        if hint.key:
            response["key"] = hint.key
        return response

    @r.post("/{session_id}/decrypt")
    async def submit_decryption(
        session_id: str,
        body: DecryptRequest,
        x_team_id: Annotated[str, Header(alias="X-Team-Id")],
        _team_id: Annotated[str, Depends(require_jwt)],
        session_svc: Annotated[SessionService, Depends(get_session_service)],
    ) -> Any:
        if not body.candidateId or not body.witnessKey:
            raise HTTPException(400, detail={
                "error": "invalid_request",
                "message": 'A JSON body with "candidateId" and "witnessKey" is required.',
                "sessionId": session_id,
            })
        try:
            result = await session_svc.submit_decryption(session_id, x_team_id, body.candidateId, body.witnessKey)
        except GameError as exc:
            raise http_error_for(exc, session_id)

        if result.correct:
            return {
                "correct": True,
                "score": result.score,
                "stats": result.stats.model_dump(by_alias=True),
                "message": "Cipher Master! You decrypted the response and identified the character.",
            }

        # Fetch current guessesRemaining for the error response
        try:
            session = await session_svc.get_session(session_id)
            guesses_remaining = session.guesses_remaining
        except Exception:
            guesses_remaining = 0
        return {
            "correct": False,
            "guessesRemaining": guesses_remaining,
            "message": "Decryption accepted but your original guess was wrong. −200 penalty applied.",
        }

    return r


def build_session_router(rate_limiter: RateLimiter) -> APIRouter:
    return _make_session_router(rate_limiter)
