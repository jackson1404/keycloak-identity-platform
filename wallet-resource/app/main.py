import logging
import time
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .auth import (
    CredentialError,
    PermissionDeniedError,
    authenticate_delegated,
    authenticate_machine,
    require_agent_role,
    require_wallet_scope,
)
from .config import Settings, get_settings
from .tasks import TaskStore
from .wallets import find_wallet

WALLET_OPERATION = "get_wallet_balance"
logger = logging.getLogger(__name__)

app = FastAPI(title="ChainPilot Wallet Resource", version="0.2.0")

_task_store = TaskStore()


class TaskCreateRequest(BaseModel):
    wallet_id: str = Field(min_length=1, max_length=128)
    operation: str = Field(min_length=1, max_length=128)


class WalletBalanceRequest(BaseModel):
    task_id: str = Field(min_length=1, max_length=256)
    wallet_id: str = Field(min_length=1, max_length=128)
    operation: str = Field(min_length=1, max_length=128)


def get_task_store() -> TaskStore:
    return _task_store


@app.exception_handler(CredentialError)
async def credential_error_handler(
    _request: Request, exc: CredentialError
) -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"detail": str(exc)},
        headers={"WWW-Authenticate": "Bearer"},
    )


@app.exception_handler(PermissionDeniedError)
async def permission_error_handler(
    _request: Request, exc: PermissionDeniedError
) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "wallet-resource"}


@app.post("/internal/tasks", status_code=201)
def create_task(
    payload: TaskCreateRequest,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    store: TaskStore = Depends(get_task_store),
) -> dict[str, object]:
    delegated = authenticate_delegated(authorization, settings)
    require_wallet_scope(delegated, settings)
    if payload.operation != WALLET_OPERATION:
        raise PermissionDeniedError("Operation is not allowed")
    if find_wallet(delegated.user_sub, payload.wallet_id) is None:
        raise PermissionDeniedError("Wallet is not owned by the delegated user")
    task = store.create(
        user_sub=delegated.user_sub,
        wallet_id=payload.wallet_id,
        operation=payload.operation,
        scope=settings.wallet_scope,
        agent_client_id=settings.agent_client_id,
        delegated_client_id=delegated.client_id,
        token_hash=delegated.token_hash,
        ttl_seconds=settings.task_ttl_seconds,
        token_expires_at=delegated.expires_at,
        now=time.time(),
    )
    logger.info(
        "Delegated wallet task created task_id=%s user_sub=%s wallet_id=%s",
        task.task_id,
        task.user_sub,
        task.wallet_id,
    )
    return task.to_grant()


@app.post("/api/wallet/balance")
def wallet_balance(
    payload: WalletBalanceRequest,
    authorization: str | None = Header(default=None),
    x_delegated_authorization: str | None = Header(
        default=None, alias="X-Delegated-Authorization"
    ),
    settings: Settings = Depends(get_settings),
    store: TaskStore = Depends(get_task_store),
) -> dict[str, Any]:
    machine = authenticate_machine(authorization, settings)
    require_agent_role(machine, settings)
    delegated = authenticate_delegated(x_delegated_authorization, settings)
    require_wallet_scope(delegated, settings)
    if payload.operation != WALLET_OPERATION:
        raise PermissionDeniedError("Operation is not allowed")
    wallet = find_wallet(delegated.user_sub, payload.wallet_id)
    if wallet is None:
        raise PermissionDeniedError("Wallet is not owned by the delegated user")
    task = store.consume(
        task_id=payload.task_id,
        token_hash=delegated.token_hash,
        user_sub=delegated.user_sub,
        wallet_id=payload.wallet_id,
        operation=payload.operation,
        scope=settings.wallet_scope,
        agent_client_id=machine.client_id,
        delegated_client_id=delegated.client_id,
        now=time.time(),
    )
    logger.info(
        "Delegated wallet balance served task_id=%s user_sub=%s wallet_id=%s "
        "agent_client_id=%s",
        task.task_id,
        task.user_sub,
        task.wallet_id,
        machine.client_id,
    )
    return {
        "status": "completed",
        "task_id": task.task_id,
        "operation": task.operation,
        "wallet": wallet.to_dict(include_balance=True),
        "authorization": {
            "delegated_user_sub": task.user_sub,
            "delegated_client_id": delegated.client_id,
            "delegated_audience": settings.wallet_audience,
            "scope": task.scope,
            "task_status": "consumed",
            "agent_client_id": machine.client_id,
            "agent_role_verified": True,
            "single_use": True,
        },
    }
