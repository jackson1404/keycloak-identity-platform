from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError, PyJWTError

from .config import Settings, get_settings

ALGORITHMS = ["RS256"]
REQUIRED_CLAIMS = ["exp", "iat", "iss", "sub", "azp", "aud"]

bearer_scheme = HTTPBearer(auto_error=False)


class TokenVerificationError(Exception):
    pass


@lru_cache(maxsize=4)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)


def _signing_key(token: str, jwks_url: str) -> Any:
    try:
        return _jwks_client(jwks_url).get_signing_key_from_jwt(token).key
    except PyJWKClientError as exc:
        raise TokenVerificationError("Unable to resolve a signing key") from exc
    except (ValueError, KeyError) as exc:
        raise TokenVerificationError("Malformed token header") from exc


def verify_access_token(
    token: str, settings: Settings, *, expected_client_id: str | None = None
) -> dict[str, Any]:
    key = _signing_key(token, settings.jwks_url)
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=ALGORITHMS,
            issuer=settings.issuer,
            audience=settings.audience,
            options={"require": REQUIRED_CLAIMS, "verify_aud": True},
        )
    except PyJWTError as exc:
        raise TokenVerificationError("Invalid access token") from exc

    if claims.get("typ") != "Bearer":
        raise TokenVerificationError("Not an access token")
    if claims.get("azp") != (expected_client_id or settings.client_id):
        raise TokenVerificationError("Unexpected authorized party")
    return claims


def _realm_roles(claims: dict[str, Any]) -> tuple[str, ...]:
    realm_access = claims.get("realm_access")
    raw_roles = (
        realm_access.get("roles", []) if isinstance(realm_access, dict) else []
    )
    return tuple(sorted({role for role in raw_roles if isinstance(role, str)}))


@dataclass(frozen=True)
class CurrentUser:
    sub: str
    username: str
    name: str | None
    email: str | None
    roles: tuple[str, ...]

    @classmethod
    def from_claims(cls, claims: dict[str, Any]) -> "CurrentUser":
        sub = str(claims["sub"])
        return cls(
            sub=sub,
            username=str(claims.get("preferred_username") or sub),
            name=claims.get("name") if isinstance(claims.get("name"), str) else None,
            email=claims.get("email") if isinstance(claims.get("email"), str) else None,
            roles=_realm_roles(claims),
        )

    def to_response(self) -> dict[str, Any]:
        return {
            "sub": self.sub,
            "username": self.username,
            "name": self.name,
            "email": self.email,
            "roles": list(self.roles),
        }


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid bearer token is required",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        claims = verify_access_token(credentials.credentials, settings)
    except TokenVerificationError:
        raise _unauthorized() from None
    return CurrentUser.from_claims(claims)


def require_roles(*allowed_roles: str):
    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not set(allowed_roles).intersection(user.roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account does not have the required role",
            )
        return user

    return dependency


@dataclass(frozen=True)
class AgentPrincipal:
    client_id: str
    subject: str
    roles: tuple[str, ...]

    @classmethod
    def from_claims(cls, claims: dict[str, Any]) -> "AgentPrincipal":
        return cls(
            client_id=str(claims["azp"]),
            subject=str(claims["sub"]),
            roles=_realm_roles(claims),
        )


def get_current_agent(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AgentPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        claims = verify_access_token(
            credentials.credentials,
            settings,
            expected_client_id=settings.agent_client_id,
        )
    except TokenVerificationError:
        raise _unauthorized() from None
    return AgentPrincipal.from_claims(claims)


def require_agent_role(
    agent: AgentPrincipal = Depends(get_current_agent),
    settings: Settings = Depends(get_settings),
) -> AgentPrincipal:
    if settings.agent_role not in agent.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent does not have the required service permission",
        )
    return agent
