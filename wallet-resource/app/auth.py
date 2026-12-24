import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError, PyJWTError

from .config import Settings

ALGORITHMS = ["RS256"]
REQUIRED_CLAIMS = ["exp", "iat", "iss", "sub", "azp", "aud"]


class CredentialError(Exception):
    pass


class PermissionDeniedError(Exception):
    pass


@lru_cache(maxsize=4)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)


def _signing_key(token: str, jwks_url: str) -> Any:
    try:
        return _jwks_client(jwks_url).get_signing_key_from_jwt(token).key
    except PyJWKClientError as exc:
        raise CredentialError("Unable to resolve a signing key") from exc
    except (ValueError, KeyError) as exc:
        raise CredentialError("Malformed token header") from exc


def extract_bearer_token(header_value: str | None, missing_detail: str) -> str:
    if not header_value:
        raise CredentialError(missing_detail)
    parts = header_value.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise CredentialError("Authorization header must contain a Bearer token")
    return parts[1].strip()


def verify_access_token(
    token: str,
    settings: Settings,
    *,
    expected_client_id: str,
) -> dict[str, Any]:
    key = _signing_key(token, settings.jwks_url)
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=ALGORITHMS,
            issuer=settings.issuer,
            audience=settings.wallet_audience,
            options={"require": REQUIRED_CLAIMS, "verify_aud": True},
        )
    except PyJWTError as exc:
        raise CredentialError("Invalid access token") from exc
    if claims.get("typ") != "Bearer":
        raise CredentialError("Invalid access token type")
    if claims.get("azp") != expected_client_id:
        raise CredentialError("Unexpected authorized party")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise CredentialError("Invalid token subject")
    return claims


def parse_scopes(claims: dict[str, Any]) -> frozenset[str]:
    scope = claims.get("scope")
    if not isinstance(scope, str):
        return frozenset()
    return frozenset(part for part in scope.split() if part)


def _realm_roles(claims: dict[str, Any]) -> tuple[str, ...]:
    realm_access = claims.get("realm_access")
    raw_roles = (
        realm_access.get("roles", []) if isinstance(realm_access, dict) else []
    )
    return tuple(sorted({role for role in raw_roles if isinstance(role, str)}))


@dataclass(frozen=True)
class MachinePrincipal:
    client_id: str
    subject: str
    roles: tuple[str, ...]


@dataclass(frozen=True)
class DelegatedPrincipal:
    user_sub: str
    client_id: str
    scopes: frozenset[str]
    expires_at: float
    token_hash: str = field(repr=False)


def authenticate_machine(
    authorization_header: str | None, settings: Settings
) -> MachinePrincipal:
    token = extract_bearer_token(
        authorization_header, "Agent bearer token is required"
    )
    claims = verify_access_token(
        token, settings, expected_client_id=settings.agent_client_id
    )
    return MachinePrincipal(
        client_id=str(claims["azp"]),
        subject=str(claims["sub"]),
        roles=_realm_roles(claims),
    )


def require_agent_role(principal: MachinePrincipal, settings: Settings) -> None:
    if settings.agent_role not in principal.roles:
        raise PermissionDeniedError(
            "Agent does not have the required service permission"
        )


def authenticate_delegated(
    delegated_header: str | None, settings: Settings
) -> DelegatedPrincipal:
    token = extract_bearer_token(
        delegated_header, "Delegated user authorization is required"
    )
    claims = verify_access_token(
        token, settings, expected_client_id=settings.delegated_client_id
    )
    return DelegatedPrincipal(
        user_sub=str(claims["sub"]),
        client_id=str(claims["azp"]),
        scopes=parse_scopes(claims),
        expires_at=float(claims["exp"]),
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
    )


def require_wallet_scope(principal: DelegatedPrincipal, settings: Settings) -> None:
    if settings.wallet_scope not in principal.scopes:
        raise PermissionDeniedError(
            "Delegated token is missing the required wallet scope"
        )
    wallet_scopes = {
        scope for scope in principal.scopes if scope.startswith("wallet:")
    }
    if wallet_scopes != {settings.wallet_scope}:
        raise PermissionDeniedError(
            "Delegated token contains unexpected wallet scopes"
        )
