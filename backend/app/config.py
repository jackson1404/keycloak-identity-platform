import os
from dataclasses import dataclass, field
from functools import lru_cache

DEFAULT_ISSUER = "http://localhost:8080/realms/agent-auth-platform"
DEFAULT_CLIENT_ID = "agent-gateway-ui"
DEFAULT_AUDIENCE = "agent-gateway-api"
DEFAULT_AGENT_CLIENT_ID = "assistant-agent"
DEFAULT_AGENT_ROLE = "ai-agent"
DEFAULT_BACKEND_CLIENT_ID = "agent-gateway-api"
DEFAULT_WALLET_AUDIENCE = "wallet-resource-api"
DEFAULT_WALLET_SCOPE = "wallet:balance:read"
DEFAULT_WALLET_ROLE = "wallet-reader"
DEFAULT_AGENT_SERVICE_URL = "http://localhost:8001"
DEFAULT_WALLET_RESOURCE_URL = "http://localhost:8002"
DEFAULT_DELEGATION_TIMEOUT_SECONDS = 10.0
DEFAULT_CORS_ORIGINS = "http://localhost:5173"


@dataclass(frozen=True)
class Settings:
    issuer: str
    jwks_url: str
    client_id: str
    audience: str
    cors_origins: tuple[str, ...]
    agent_client_id: str = DEFAULT_AGENT_CLIENT_ID
    agent_role: str = DEFAULT_AGENT_ROLE
    token_url: str = f"{DEFAULT_ISSUER}/protocol/openid-connect/token"
    backend_client_id: str = DEFAULT_BACKEND_CLIENT_ID
    backend_client_secret: str = field(default="", repr=False)
    wallet_audience: str = DEFAULT_WALLET_AUDIENCE
    wallet_scope: str = DEFAULT_WALLET_SCOPE
    wallet_role: str = DEFAULT_WALLET_ROLE
    agent_service_url: str = DEFAULT_AGENT_SERVICE_URL
    wallet_resource_url: str = DEFAULT_WALLET_RESOURCE_URL
    agent_dispatch_api_key: str = field(default="", repr=False)
    delegation_timeout_seconds: float = DEFAULT_DELEGATION_TIMEOUT_SECONDS


@lru_cache
def get_settings() -> Settings:
    issuer = os.getenv("KEYCLOAK_ISSUER", DEFAULT_ISSUER).strip().rstrip("/")
    jwks_url = os.getenv(
        "KEYCLOAK_JWKS_URL", f"{issuer}/protocol/openid-connect/certs"
    ).strip()
    token_url = os.getenv(
        "KEYCLOAK_TOKEN_URL", f"{issuer}/protocol/openid-connect/token"
    ).strip()
    client_id = os.getenv("KEYCLOAK_CLIENT_ID", DEFAULT_CLIENT_ID).strip()
    audience = os.getenv("KEYCLOAK_AUDIENCE", DEFAULT_AUDIENCE).strip()
    agent_client_id = os.getenv(
        "KEYCLOAK_AGENT_CLIENT_ID", DEFAULT_AGENT_CLIENT_ID
    ).strip()
    agent_role = os.getenv("KEYCLOAK_AGENT_ROLE", DEFAULT_AGENT_ROLE).strip()
    backend_client_id = os.getenv(
        "BACKEND_CLIENT_ID", DEFAULT_BACKEND_CLIENT_ID
    ).strip()
    backend_client_secret = os.getenv("BACKEND_CLIENT_SECRET", "").strip()
    wallet_audience = os.getenv(
        "WALLET_AUDIENCE", DEFAULT_WALLET_AUDIENCE
    ).strip()
    wallet_scope = os.getenv("WALLET_SCOPE", DEFAULT_WALLET_SCOPE).strip()
    wallet_role = os.getenv("WALLET_ROLE", DEFAULT_WALLET_ROLE).strip()
    agent_service_url = os.getenv(
        "AGENT_SERVICE_URL", DEFAULT_AGENT_SERVICE_URL
    ).strip().rstrip("/")
    wallet_resource_url = os.getenv(
        "WALLET_RESOURCE_URL", DEFAULT_WALLET_RESOURCE_URL
    ).strip().rstrip("/")
    agent_dispatch_api_key = os.getenv("AGENT_DISPATCH_API_KEY", "").strip()
    if not audience:
        raise ValueError("KEYCLOAK_AUDIENCE must not be empty")
    if not all(
        (
            agent_client_id,
            agent_role,
            backend_client_id,
            wallet_audience,
            wallet_scope,
            wallet_role,
            token_url,
            agent_service_url,
            wallet_resource_url,
        )
    ):
        raise ValueError("Delegated authorization settings must not be empty")
    try:
        delegation_timeout_seconds = float(
            os.getenv(
                "DELEGATION_TIMEOUT_SECONDS",
                str(DEFAULT_DELEGATION_TIMEOUT_SECONDS),
            )
        )
    except ValueError:
        raise ValueError("DELEGATION_TIMEOUT_SECONDS must be a number") from None
    if delegation_timeout_seconds <= 0:
        raise ValueError("DELEGATION_TIMEOUT_SECONDS must be positive")
    cors_origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
        if origin.strip()
    )
    return Settings(
        issuer=issuer,
        jwks_url=jwks_url,
        client_id=client_id,
        audience=audience,
        cors_origins=cors_origins,
        agent_client_id=agent_client_id,
        agent_role=agent_role,
        token_url=token_url,
        backend_client_id=backend_client_id,
        backend_client_secret=backend_client_secret,
        wallet_audience=wallet_audience,
        wallet_scope=wallet_scope,
        wallet_role=wallet_role,
        agent_service_url=agent_service_url,
        wallet_resource_url=wallet_resource_url,
        agent_dispatch_api_key=agent_dispatch_api_key,
        delegation_timeout_seconds=delegation_timeout_seconds,
    )
