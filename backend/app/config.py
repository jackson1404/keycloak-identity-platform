import os
from dataclasses import dataclass
from functools import lru_cache

DEFAULT_ISSUER = "http://localhost:8080/realms/agent-auth-platform"
DEFAULT_CLIENT_ID = "agent-gateway-ui"
DEFAULT_CORS_ORIGINS = "http://localhost:5173"


@dataclass(frozen=True)
class Settings:
    issuer: str
    jwks_url: str
    client_id: str
    cors_origins: tuple[str, ...]


@lru_cache
def get_settings() -> Settings:
    issuer = os.getenv("KEYCLOAK_ISSUER", DEFAULT_ISSUER).strip().rstrip("/")
    jwks_url = os.getenv(
        "KEYCLOAK_JWKS_URL", f"{issuer}/protocol/openid-connect/certs"
    ).strip()
    client_id = os.getenv("KEYCLOAK_CLIENT_ID", DEFAULT_CLIENT_ID).strip()
    cors_origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
        if origin.strip()
    )
    return Settings(
        issuer=issuer,
        jwks_url=jwks_url,
        client_id=client_id,
        cors_origins=cors_origins,
    )
