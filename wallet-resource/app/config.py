import os
from dataclasses import dataclass
from functools import lru_cache

DEFAULT_ISSUER = "http://localhost:8080/realms/agent-auth-platform"
DEFAULT_AGENT_CLIENT_ID = "assistant-agent"
DEFAULT_AGENT_ROLE = "ai-agent"
DEFAULT_DELEGATED_CLIENT_ID = "agent-gateway-api"
DEFAULT_WALLET_AUDIENCE = "wallet-resource-api"
DEFAULT_WALLET_SCOPE = "wallet:balance:read"
DEFAULT_TASK_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class Settings:
    issuer: str
    jwks_url: str
    agent_client_id: str = DEFAULT_AGENT_CLIENT_ID
    agent_role: str = DEFAULT_AGENT_ROLE
    delegated_client_id: str = DEFAULT_DELEGATED_CLIENT_ID
    wallet_audience: str = DEFAULT_WALLET_AUDIENCE
    wallet_scope: str = DEFAULT_WALLET_SCOPE
    task_ttl_seconds: float = DEFAULT_TASK_TTL_SECONDS


@lru_cache
def get_settings() -> Settings:
    issuer = os.getenv("KEYCLOAK_ISSUER", DEFAULT_ISSUER).strip().rstrip("/")
    jwks_url = os.getenv(
        "KEYCLOAK_JWKS_URL", f"{issuer}/protocol/openid-connect/certs"
    ).strip()
    agent_client_id = os.getenv(
        "KEYCLOAK_AGENT_CLIENT_ID", DEFAULT_AGENT_CLIENT_ID
    ).strip()
    agent_role = os.getenv("KEYCLOAK_AGENT_ROLE", DEFAULT_AGENT_ROLE).strip()
    delegated_client_id = os.getenv(
        "BACKEND_CLIENT_ID", DEFAULT_DELEGATED_CLIENT_ID
    ).strip()
    wallet_audience = os.getenv(
        "WALLET_AUDIENCE", DEFAULT_WALLET_AUDIENCE
    ).strip()
    wallet_scope = os.getenv("WALLET_SCOPE", DEFAULT_WALLET_SCOPE).strip()
    if not all(
        (
            issuer,
            jwks_url,
            agent_client_id,
            agent_role,
            delegated_client_id,
            wallet_audience,
            wallet_scope,
        )
    ):
        raise ValueError("Wallet resource settings must not be empty")
    try:
        task_ttl_seconds = float(
            os.getenv("WALLET_TASK_TTL_SECONDS", str(DEFAULT_TASK_TTL_SECONDS))
        )
    except ValueError:
        raise ValueError("WALLET_TASK_TTL_SECONDS must be a number") from None
    if task_ttl_seconds <= 0 or task_ttl_seconds > 300:
        raise ValueError(
            "WALLET_TASK_TTL_SECONDS must be positive and at most 300 seconds"
        )
    return Settings(
        issuer=issuer,
        jwks_url=jwks_url,
        agent_client_id=agent_client_id,
        agent_role=agent_role,
        delegated_client_id=delegated_client_id,
        wallet_audience=wallet_audience,
        wallet_scope=wallet_scope,
        task_ttl_seconds=task_ttl_seconds,
    )
