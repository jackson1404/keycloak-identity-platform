import hmac
import logging
import time
from collections.abc import Iterator
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from .api_client import AgentApiClient
from .config import AgentConfig, AgentConfigurationError
from .token_provider import TokenAcquisitionError, TokenProvider

ALLOWED_OPERATION = "get_wallet_balance"
logger = logging.getLogger(__name__)

app = FastAPI(title="ChainPilot Assistant Agent", version="0.2.0")


class TaskExecuteRequest(BaseModel):
    task_id: str = Field(min_length=1, max_length=256)
    operation: str = Field(min_length=1, max_length=128)
    wallet_id: str = Field(min_length=1, max_length=128)
    agent_client_id: str = Field(min_length=1, max_length=128)
    expires_at: int | float | None = None


def get_config() -> AgentConfig:
    try:
        return AgentConfig.from_env()
    except AgentConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent is not configured",
        ) from None


def get_agent_http_client(
    config: AgentConfig = Depends(get_config),
) -> Iterator[httpx.Client]:
    with httpx.Client(timeout=config.timeout_seconds) as client:
        yield client


def _parse_delegated_token(header_value: str | None) -> str:
    if not header_value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Delegated user authorization is required",
        )
    parts = header_value.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Delegated user authorization must be a Bearer token",
        )
    return parts[1].strip()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "assistant-agent"}


@app.post("/tasks/execute")
def execute_task(
    payload: TaskExecuteRequest,
    x_dispatch_key: str | None = Header(default=None, alias="X-Dispatch-Key"),
    x_delegated_authorization: str | None = Header(
        default=None, alias="X-Delegated-Authorization"
    ),
    config: AgentConfig = Depends(get_config),
    http_client: httpx.Client = Depends(get_agent_http_client),
) -> dict[str, Any]:
    if not config.dispatch_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent task dispatch is not configured",
        )
    if not x_dispatch_key or not hmac.compare_digest(
        x_dispatch_key, config.dispatch_api_key
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent dispatch credentials",
        )
    if payload.agent_client_id != config.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Task is not assigned to this agent",
        )
    if payload.operation != ALLOWED_OPERATION:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation is not allowed",
        )
    if payload.expires_at is not None and payload.expires_at <= time.time():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Task grant has expired",
        )
    delegated_token = _parse_delegated_token(x_delegated_authorization)

    tokens = TokenProvider(
        token_url=config.token_url,
        client_id=config.client_id,
        client_secret=config.client_secret,
        http_client=http_client,
    )
    wallet_api = AgentApiClient(
        api_url=config.wallet_resource_url,
        tokens=tokens,
        http_client=http_client,
    )
    try:
        result = wallet_api.post(
            "/api/wallet/balance",
            payload={
                "task_id": payload.task_id,
                "wallet_id": payload.wallet_id,
                "operation": payload.operation,
            },
            headers={
                "X-Delegated-Authorization": f"Bearer {delegated_token}",
            },
        )
    except TokenAcquisitionError:
        logger.warning(
            "Wallet task failed: machine identity could not be acquired "
            "task_id=%s wallet_id=%s",
            payload.task_id,
            payload.wallet_id,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Agent machine identity could not be acquired",
        ) from None
    except (RuntimeError, ValueError):
        logger.warning(
            "Wallet task failed: wallet resource unavailable task_id=%s wallet_id=%s",
            payload.task_id,
            payload.wallet_id,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Agent could not complete the wallet task",
        ) from None

    if result.status_code == 200:
        if not isinstance(result.body, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Wallet resource returned an invalid response",
            )
        logger.info(
            "Wallet task completed task_id=%s wallet_id=%s operation=%s",
            payload.task_id,
            payload.wallet_id,
            payload.operation,
        )
        return result.body
    if result.status_code == 403:
        detail = "Wallet authorization was denied"
        if isinstance(result.body, dict) and isinstance(
            result.body.get("detail"), str
        ):
            detail = result.body["detail"]
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=detail
        )
    if result.status_code == 401:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wallet resource rejected the agent or delegated credential",
        )
    logger.info(
        "Wallet task failed task_id=%s wallet_id=%s wallet_status=%s",
        payload.task_id,
        payload.wallet_id,
        result.status_code,
    )
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Wallet resource request failed",
    )
