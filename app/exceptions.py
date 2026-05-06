from fastapi import HTTPException


class GameError(Exception):
    pass


class SessionCompleted(GameError):
    pass


class SessionNotFound(GameError):
    pass


class TooManySessions(GameError):
    pass


class TeamNotFound(GameError):
    pass


class InvalidGuess(GameError):
    pass


class NoGuessesRemaining(GameError):
    pass


class InvalidQuestionID(GameError):
    pass


class EnumValueRequired(GameError):
    pass


class InsufficientQuestions(GameError):
    pass


class PendingDecryption(GameError):
    pass


class NotStage2(GameError):
    pass


class NoPendingDecryption(GameError):
    pass


class WrongDecryption(GameError):
    pass


class WrongWitnessKey(GameError):
    pass


class SessionLocked(GameError):
    pass


class TraitNotFound(GameError):
    pass


class TransientError(GameError):
    pass


def http_error_for(exc: GameError, session_id: str = "", hint: str = "") -> HTTPException:
    if isinstance(exc, SessionCompleted):
        return HTTPException(409, detail={
            "error": "session_completed",
            "message": "This session has concluded. Start a new session with POST /sessions/start.",
            "sessionId": session_id,
        })
    if isinstance(exc, EnumValueRequired):
        return HTTPException(400, detail={
            "error": "value_required",
            "message": (
                f'This is an enum trait with multiple possible values. You must include a "value" field '
                f'— e.g. {{"questionId": "{hint}", "value": "brown"}}. Boolean traits do not require a value '
                f'— e.g. {{"questionId": "T04"}}. Consult GET /sessions/{{sessionId}}/questions for trait types.'
            ),
        })
    if isinstance(exc, InvalidQuestionID):
        return HTTPException(400, detail={
            "error": "invalid_question_id",
            "message": f"'{hint}' is not a recognised question. Consult GET /sessions/{session_id}/questions for the available set.",
        })
    if isinstance(exc, NoGuessesRemaining):
        return HTTPException(409, detail={
            "error": "no_guesses_remaining",
            "message": f"All guesses have been spent. The session is over. You may POST /sessions/{session_id}/reveal to learn the target's identity, then start fresh.",
            "sessionId": session_id,
        })
    if isinstance(exc, InvalidGuess):
        return HTTPException(400, detail={
            "error": "invalid_candidate_id",
            "message": f"'{hint}' does not match any candidate on the board. Consult GET /sessions/{session_id}/board for valid IDs.",
        })
    if isinstance(exc, InsufficientQuestions):
        return HTTPException(409, detail={
            "error": "insufficient_questions",
            "message": "You must ask more questions before you can reveal the target.",
            "sessionId": session_id,
        })
    if isinstance(exc, TransientError):
        return HTTPException(500, detail={
            "error": "transient_error",
            "message": "A transient server error occurred. Please retry your last request.",
            "sessionId": session_id,
        })
    if isinstance(exc, TraitNotFound):
        return HTTPException(500, detail={
            "error": "internal_error",
            "message": "An internal error occurred. Please retry or contact the event organiser.",
            "sessionId": session_id,
        })
    if isinstance(exc, NotStage2):
        return HTTPException(400, detail={
            "error": "not_stage_2",
            "message": "The /decrypt endpoint is not available for this session. It unlocks at a later stage of the game.",
            "sessionId": session_id,
        })
    if isinstance(exc, NoPendingDecryption):
        return HTTPException(409, detail={
            "error": "no_pending_decryption",
            "message": "There is no cipher to break. This operation is only available when an encrypted response is pending.",
            "sessionId": session_id,
        })
    if isinstance(exc, WrongDecryption):
        return HTTPException(422, detail={
            "error": "wrong_decryption",
            "message": "Decryption failed. Re-examine your key derivation and cipher implementation, then try again.",
            "sessionId": session_id,
        })
    if isinstance(exc, WrongWitnessKey):
        return HTTPException(422, detail={
            "error": "wrong_witness_key",
            "message": 'The witness key is incorrect. Derive it from your unencrypted trait answers using HKDF-SHA256 (salt=sessionId, info="guesswho-witness-v1").',
            "sessionId": session_id,
        })
    if isinstance(exc, SessionLocked):
        return HTTPException(503, detail={
            "error": "session_locked",
            "message": "This session is currently being modified by another request. Retry shortly.",
            "sessionId": session_id,
        })
    if isinstance(exc, PendingDecryption):
        return HTTPException(409, detail={
            "error": "pending_decryption",
            "message": (
                f'An encrypted challenge is awaiting your response. Resolve it via POST /sessions/{session_id}/decrypt '
                'before making another guess. Derive the Witness Key from your unencrypted trait answers using '
                'HKDF-SHA256 (salt=sessionId, info="guesswho-witness-v1"), then decrypt the encryptedCharacterId '
                "to reveal the candidate ID. Submit both candidateId and witnessKey to the decrypt endpoint."
            ),
            "sessionId": session_id,
        })
    if isinstance(exc, TeamNotFound):
        return HTTPException(403, detail={
            "error": "team_not_found",
            "message": "The provided team ID does not correspond to a registered team. Verify your X-Team-Id header.",
        })
    if isinstance(exc, SessionNotFound):
        return HTTPException(404, detail={
            "error": "session_not_found",
            "message": "No session exists with this ID. It may have expired or the ID is incorrect. Start a new session with POST /sessions/start.",
            "sessionId": session_id,
        })
    return HTTPException(404, detail={
        "error": "session_not_found",
        "message": "No session exists with this ID. It may have expired or the ID is incorrect. Start a new session with POST /sessions/start.",
        "sessionId": session_id,
    })
