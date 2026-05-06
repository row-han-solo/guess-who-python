import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.dependencies import get_chaos_service
from app.services.chaos import ChaosService

router = APIRouter(prefix="/chaos", tags=["chaos"])


def _authorize(x_key_id: str, settings: Settings) -> None:
    if not settings.chaos_api_key:
        raise HTTPException(503, detail={"error": "chaos trigger is not configured"})
    if not hmac.compare_digest(x_key_id.encode(), settings.chaos_api_key.encode()):
        raise HTTPException(401, detail={"error": "unauthorized", "message": "Invalid or missing X-Key-Id header."})


class TriggerRequest(BaseModel):
    enabled: bool
    windowSeconds: int = 0
    intervalSeconds: int = 0


@router.post("/trigger")
async def trigger_chaos(
    body: TriggerRequest,
    x_key_id: Annotated[str, Header(alias="X-Key-Id")] = "",
    chaos_svc: ChaosService = Depends(get_chaos_service),
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_key_id, settings)

    if body.enabled:
        chaos_svc.enable()
    else:
        chaos_svc.disable()

    if body.windowSeconds > 0 or body.intervalSeconds > 0:
        chaos_svc.set_window_config(body.windowSeconds, body.intervalSeconds)

    window_seconds, interval_seconds = chaos_svc.get_window_config()

    message = (
        "Chaos mode activated. Session APIs will experience intermittent failures during chaos windows."
        if body.enabled
        else "Chaos mode deactivated. Session APIs will respond normally."
    )

    return {
        "chaosEnabled": body.enabled,
        "message": message,
        "windowSeconds": window_seconds,
        "intervalSeconds": interval_seconds,
    }


@router.get("/status")
async def get_chaos_status(
    x_key_id: Annotated[str, Header(alias="X-Key-Id")] = "",
    chaos_svc: ChaosService = Depends(get_chaos_service),
    settings: Settings = Depends(get_settings),
) -> dict:
    _authorize(x_key_id, settings)
    window_seconds, interval_seconds = chaos_svc.get_window_config()
    return {
        "chaosEnabled": chaos_svc.is_enabled(),
        "windowSeconds": window_seconds,
        "intervalSeconds": interval_seconds,
    }
