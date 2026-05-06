from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

_bearer = HTTPBearer()


async def require_jwt(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> str:
    """Validate a Bearer JWT and return the team_id claim."""
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, detail={"error": "token_expired", "message": "Your token has expired. Log in again via POST /client/auth/login."})
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, detail={"error": "invalid_token", "message": f"Invalid token: {exc}"})

    team_id: str | None = payload.get("teamId")
    if not team_id:
        raise HTTPException(401, detail={"error": "invalid_token", "message": "Token is missing the teamId claim. Log in again."})
    return team_id
