import os
from dataclasses import dataclass
from functools import lru_cache

DEFAULT_ISSUER = "http://localhost:8080/realms/agent-auth-platform"
DEFAULT_CLIENT_ID = "agent-gateway-ui"
DEFAULT_AUDIENCE = "agent-gateway-api"
DEFAULT_AGENT_CLIENT_ID = "assistant-agent"
DEFAULT_AGENT_ROLE = "ai-agent"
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


@lru_cache
def get_settings() -> Settings:
    issuer = os.getenv("KEYCLOAK_ISSUER", DEFAULT_ISSUER).strip().rstrip("/")
    jwks_url = os.getenv(
        "KEYCLOAK_JWKS_URL", f"{issuer}/protocol/openid-connect/certs"
    ).strip()
    client_id = os.getenv("KEYCLOAK_CLIENT_ID", DEFAULT_CLIENT_ID).strip()
    audience = os.getenv("KEYCLOAK_AUDIENCE", DEFAULT_AUDIENCE).strip()
    if not audience:
        raise ValueError("KEYCLOAK_AUDIENCE must not be empty")
    agent_client_id = os.getenv(
        "KEYCLOAK_AGENT_CLIENT_ID", DEFAULT_AGENT_CLIENT_ID
    ).strip()
    agent_role = os.getenv("KEYCLOAK_AGENT_ROLE", DEFAULT_AGENT_ROLE).strip()
    if not agent_client_id or not agent_role:
        raise ValueError(
            "KEYCLOAK_AGENT_CLIENT_ID and KEYCLOAK_AGENT_ROLE must not be empty"
        )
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
    )
