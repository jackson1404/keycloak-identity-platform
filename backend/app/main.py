import logging
from collections.abc import Iterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .auth import (
    AgentPrincipal,
    AuthenticatedUser,
    CurrentUser,
    get_authenticated_user,
    get_current_user,
    require_agent_role,
    require_roles,
)
from .config import Settings, get_settings
from .delegation import (
    WALLET_OPERATION,
    DelegationError,
    create_wallet_task,
    delegation_is_configured,
    dispatch_wallet_task,
    ensure_delegation_configured,
    exchange_user_token,
    validate_delegated_token,
)
from .wallets import find_wallet, wallets_for_sub

logger = logging.getLogger(__name__)

settings = get_settings()

app = FastAPI(title="ChainPilot Identity API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


class WalletBalanceRequest(BaseModel):
    wallet_id: str = Field(min_length=1, max_length=128)


def get_delegation_http_client(
    app_settings: Settings = Depends(get_settings),
) -> Iterator[httpx.Client]:
    with httpx.Client(timeout=app_settings.delegation_timeout_seconds) as client:
        yield client


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/me")
def read_me(user: CurrentUser = Depends(get_current_user)) -> dict[str, object]:
    return user.to_response()


@app.get("/api/manager/summary")
def manager_summary(
    user: CurrentUser = Depends(require_roles("manager", "app-admin")),
) -> dict[str, object]:
    return {
        "message": "Manager access granted",
        "username": user.username,
        "roles": list(user.roles),
    }


@app.get("/api/agent/identity")
def agent_identity(
    agent: AgentPrincipal = Depends(require_agent_role),
) -> dict[str, object]:
    return {
        "message": "Agent machine identity verified",
        "actor_type": "agent",
        "client_id": agent.client_id,
        "subject": agent.subject,
        "roles": list(agent.roles),
        "delegated_user": None,
        "simulated_capabilities": ["identity_check"],
    }


@app.get("/api/wallets")
def list_wallets(
    user: CurrentUser = Depends(get_current_user),
    app_settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    has_role = app_settings.wallet_role in user.roles
    has_scope = app_settings.wallet_scope in user.scopes
    return {
        "user": {"sub": user.sub, "username": user.username},
        "wallets": [
            wallet.to_dict(include_balance=False)
            for wallet in wallets_for_sub(user.sub)
        ],
        "authorization": {
            "required_role": app_settings.wallet_role,
            "required_scope": app_settings.wallet_scope,
            "has_required_role": has_role,
            "has_required_scope": has_scope,
            "can_request_balance": has_role and has_scope,
            "delegation_configured": delegation_is_configured(app_settings),
        },
    }


@app.post("/api/agent/wallet-balance")
def agent_wallet_balance(
    payload: WalletBalanceRequest,
    authenticated: AuthenticatedUser = Depends(get_authenticated_user),
    app_settings: Settings = Depends(get_settings),
    http_client: httpx.Client = Depends(get_delegation_http_client),
) -> dict[str, object]:
    user = authenticated.user
    if app_settings.wallet_role not in user.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Your account does not have the required role "
                f"({app_settings.wallet_role}) for delegated wallet access"
            ),
        )
    if app_settings.wallet_scope not in user.scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Your access token does not include the required scope "
                f"({app_settings.wallet_scope}) for delegated wallet access"
            ),
        )
    if find_wallet(user.sub, payload.wallet_id) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this wallet",
        )
    try:
        ensure_delegation_configured(app_settings)
        logger.info(
            "Delegated wallet balance requested sub=%s wallet_id=%s operation=%s",
            user.sub,
            payload.wallet_id,
            WALLET_OPERATION,
        )
        exchanged_token = exchange_user_token(
            authenticated.access_token,
            settings=app_settings,
            http_client=http_client,
        )
        delegated = validate_delegated_token(
            exchanged_token,
            user=user,
            settings=app_settings,
        )
        grant = create_wallet_task(
            wallet_id=payload.wallet_id,
            delegated=delegated,
            settings=app_settings,
            http_client=http_client,
        )
        logger.info(
            "Delegated wallet task created sub=%s task_id=%s wallet_id=%s",
            user.sub,
            grant.task_id,
            grant.wallet_id,
        )
        return dispatch_wallet_task(
            grant=grant,
            delegated=delegated,
            user=user,
            settings=app_settings,
            http_client=http_client,
        )
    except DelegationError as exc:
        logger.info(
            "Delegated wallet balance failed sub=%s wallet_id=%s status=%s",
            user.sub,
            payload.wallet_id,
            exc.status_code,
        )
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
