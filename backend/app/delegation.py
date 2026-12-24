import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from .auth import CurrentUser, TokenVerificationError, parse_scopes, verify_access_token
from .config import Settings

TOKEN_EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
WALLET_OPERATION = "get_wallet_balance"

logger = logging.getLogger(__name__)


class DelegationError(Exception):
    def __init__(self, detail: str, *, status_code: int = 502) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class DelegationNotConfiguredError(DelegationError):
    def __init__(self, detail: str = "Delegated authorization is not configured") -> None:
        super().__init__(detail, status_code=503)


class DelegationPolicyError(DelegationError):
    def __init__(self, detail: str = "Wallet authorization was denied") -> None:
        super().__init__(detail, status_code=403)


class TokenExchangeError(DelegationError):
    pass


class DelegatedTokenError(DelegationError):
    pass


class TaskCreationError(DelegationError):
    pass


class TaskDispatchError(DelegationError):
    pass


@dataclass(frozen=True)
class DelegatedAuthorization:
    token: str = field(repr=False)
    subject: str
    client_id: str
    audience: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class TaskGrant:
    task_id: str
    wallet_id: str
    operation: str
    scope: str
    agent_client_id: str
    expires_at: int | float


def delegation_is_configured(settings: Settings) -> bool:
    return bool(settings.backend_client_secret and settings.agent_dispatch_api_key)


def ensure_delegation_configured(settings: Settings) -> None:
    if not settings.backend_client_secret:
        raise DelegationNotConfiguredError(
            "Delegated token exchange is not configured"
        )
    if not settings.agent_dispatch_api_key:
        raise DelegationNotConfiguredError("Agent task dispatch is not configured")


def exchange_user_token(
    access_token: str,
    *,
    settings: Settings,
    http_client: httpx.Client,
) -> str:
    if not settings.backend_client_secret:
        raise DelegationNotConfiguredError(
            "Delegated token exchange is not configured"
        )
    try:
        response = http_client.post(
            settings.token_url,
            data={
                "grant_type": TOKEN_EXCHANGE_GRANT,
                "subject_token": access_token,
                "subject_token_type": ACCESS_TOKEN_TYPE,
                "requested_token_type": ACCESS_TOKEN_TYPE,
                "audience": settings.wallet_audience,
                "scope": settings.wallet_scope,
            },
            auth=(settings.backend_client_id, settings.backend_client_secret),
        )
    except httpx.HTTPError as exc:
        raise TokenExchangeError(
            "Unable to reach the token exchange endpoint"
        ) from exc
    if response.status_code != 200:
        keycloak_error = "unknown_error"
        try:
            body = response.json()
            if isinstance(body, dict) and isinstance(body.get("error"), str):
                keycloak_error = body["error"]
        except ValueError:
            pass
        logger.warning(
            "Token exchange rejected with HTTP %s: %s",
            response.status_code,
            keycloak_error,
        )
        raise TokenExchangeError("Unable to obtain delegated authorization")
    try:
        payload = response.json()
    except ValueError as exc:
        raise TokenExchangeError(
            "Token exchange returned a non-JSON response"
        ) from exc
    if not isinstance(payload, dict):
        raise TokenExchangeError("Token exchange returned an unexpected payload")
    token = payload.get("access_token")
    token_type = payload.get("token_type")
    if not isinstance(token, str) or not token:
        raise TokenExchangeError(
            "Token exchange response did not include an access token"
        )
    if not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise TokenExchangeError("Token exchange response was not a Bearer token")
    return token


def validate_delegated_token(
    token: str,
    *,
    user: CurrentUser,
    settings: Settings,
) -> DelegatedAuthorization:
    try:
        claims = verify_access_token(
            token,
            settings,
            expected_client_id=settings.backend_client_id,
            expected_audience=settings.wallet_audience,
        )
    except TokenVerificationError as exc:
        raise DelegatedTokenError(
            "Delegated authorization token failed validation"
        ) from exc
    if claims.get("sub") != user.sub:
        raise DelegatedTokenError(
            "Delegated authorization token failed validation"
        )
    scopes = parse_scopes(claims)
    if settings.wallet_scope not in scopes:
        raise DelegatedTokenError(
            "Delegated authorization token failed validation"
        )
    wallet_scopes = {scope for scope in scopes if scope.startswith("wallet:")}
    if wallet_scopes != {settings.wallet_scope}:
        raise DelegatedTokenError(
            "Delegated authorization token failed validation"
        )
    subject_scopes = frozenset(user.scopes)
    if not scopes <= subject_scopes:
        raise DelegatedTokenError(
            "Delegated authorization token failed validation"
        )
    return DelegatedAuthorization(
        token=token,
        subject=user.sub,
        client_id=str(claims["azp"]),
        audience=settings.wallet_audience,
        scopes=frozenset(scopes),
    )


def _json_object(response: httpx.Response) -> dict[str, Any] | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def create_wallet_task(
    *,
    wallet_id: str,
    delegated: DelegatedAuthorization,
    settings: Settings,
    http_client: httpx.Client,
) -> TaskGrant:
    try:
        response = http_client.post(
            f"{settings.wallet_resource_url}/internal/tasks",
            json={"wallet_id": wallet_id, "operation": WALLET_OPERATION},
            headers={"Authorization": f"Bearer {delegated.token}"},
        )
    except httpx.HTTPError as exc:
        raise TaskCreationError(
            "Unable to reach the wallet resource service"
        ) from exc
    if response.status_code == 403:
        raise DelegationPolicyError("Wallet task authorization was denied")
    if response.status_code != 201:
        raise TaskCreationError(
            "Wallet resource rejected the delegated task request"
        )
    payload = _json_object(response)
    if payload is None:
        raise TaskCreationError("Wallet resource returned an unexpected payload")
    task_id = payload.get("task_id")
    scope = payload.get("scope")
    expires_at = payload.get("expires_at")
    if (
        not isinstance(task_id, str)
        or not task_id
        or payload.get("wallet_id") != wallet_id
        or payload.get("operation") != WALLET_OPERATION
        or scope != settings.wallet_scope
        or payload.get("agent_client_id") != settings.agent_client_id
        or not isinstance(expires_at, (int, float))
        or isinstance(expires_at, bool)
    ):
        raise TaskCreationError("Wallet resource returned an invalid task grant")
    return TaskGrant(
        task_id=task_id,
        wallet_id=wallet_id,
        operation=WALLET_OPERATION,
        scope=scope,
        agent_client_id=settings.agent_client_id,
        expires_at=expires_at,
    )


def dispatch_wallet_task(
    *,
    grant: TaskGrant,
    delegated: DelegatedAuthorization,
    user: CurrentUser,
    settings: Settings,
    http_client: httpx.Client,
) -> dict[str, Any]:
    if not settings.agent_dispatch_api_key:
        raise DelegationNotConfiguredError("Agent task dispatch is not configured")
    try:
        response = http_client.post(
            f"{settings.agent_service_url}/tasks/execute",
            json={
                "task_id": grant.task_id,
                "operation": grant.operation,
                "wallet_id": grant.wallet_id,
                "agent_client_id": grant.agent_client_id,
                "expires_at": grant.expires_at,
            },
            headers={
                "X-Dispatch-Key": settings.agent_dispatch_api_key,
                "X-Delegated-Authorization": f"Bearer {delegated.token}",
            },
        )
    except httpx.HTTPError as exc:
        raise TaskDispatchError(
            "Unable to reach the delegated task executor"
        ) from exc
    if response.status_code == 403:
        raise DelegationPolicyError("Wallet authorization was denied")
    if response.status_code != 200:
        raise TaskDispatchError("Delegated wallet balance request was rejected")
    payload = _json_object(response)
    if payload is None:
        raise TaskDispatchError("Delegated task executor returned an invalid payload")
    wallet = payload.get("wallet")
    authorization = payload.get("authorization")
    if (
        payload.get("status") != "completed"
        or payload.get("task_id") != grant.task_id
        or payload.get("operation") != grant.operation
        or not isinstance(wallet, dict)
        or wallet.get("id") != grant.wallet_id
        or not isinstance(wallet.get("balance"), str)
        or not isinstance(authorization, dict)
        or authorization.get("delegated_user_sub") != user.sub
        or authorization.get("delegated_client_id") != settings.backend_client_id
        or authorization.get("delegated_audience") != settings.wallet_audience
        or authorization.get("scope") != grant.scope
        or authorization.get("task_status") != "consumed"
        or authorization.get("agent_client_id") != settings.agent_client_id
        or authorization.get("agent_role_verified") is not True
        or authorization.get("single_use") is not True
    ):
        raise TaskDispatchError("Wallet balance response failed validation")
    logger.info(
        "Delegated wallet balance completed sub=%s task_id=%s wallet_id=%s",
        user.sub,
        grant.task_id,
        grant.wallet_id,
    )
    return {
        "status": "completed",
        "task_id": grant.task_id,
        "operation": grant.operation,
        "wallet": {
            "id": wallet["id"],
            "label": wallet.get("label"),
            "balance": wallet["balance"],
            "currency": wallet.get("currency"),
            "simulated": wallet.get("simulated", True),
        },
        "authorization": {
            "delegated_user_sub": authorization["delegated_user_sub"],
            "delegated_client_id": authorization["delegated_client_id"],
            "delegated_audience": authorization["delegated_audience"],
            "scope": authorization["scope"],
            "task_status": authorization["task_status"],
            "agent_client_id": authorization["agent_client_id"],
            "agent_role_verified": authorization["agent_role_verified"],
            "single_use": authorization["single_use"],
            "user_role_verified": True,
            "user_scope_verified": True,
            "wallet_scope_validated": True,
            "task_bound": True,
        },
    }
