import os
from dataclasses import dataclass, field

DEFAULT_TOKEN_URL = (
    "http://localhost:8080/realms/agent-auth-platform"
    "/protocol/openid-connect/token"
)
DEFAULT_CLIENT_ID = "assistant-agent"
DEFAULT_API_URL = "http://localhost:8000"
DEFAULT_WALLET_RESOURCE_URL = "http://localhost:8002"
DEFAULT_TIMEOUT_SECONDS = 10.0


class AgentConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class AgentConfig:
    token_url: str
    client_id: str
    client_secret: str = field(repr=False)
    api_url: str = DEFAULT_API_URL
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    wallet_resource_url: str = DEFAULT_WALLET_RESOURCE_URL
    dispatch_api_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "AgentConfig":
        client_secret = os.getenv("AGENT_CLIENT_SECRET", "").strip()
        if not client_secret or client_secret.startswith("REPLACE_WITH"):
            raise AgentConfigurationError(
                "AGENT_CLIENT_SECRET is required; set the assistant-agent client secret "
                "in your local environment without committing it"
            )
        client_id = os.getenv("AGENT_CLIENT_ID", DEFAULT_CLIENT_ID).strip()
        token_url = os.getenv("KEYCLOAK_TOKEN_URL", DEFAULT_TOKEN_URL).strip()
        api_url = os.getenv("AGENT_API_URL", DEFAULT_API_URL).strip().rstrip("/")
        wallet_resource_url = os.getenv(
            "WALLET_RESOURCE_URL", DEFAULT_WALLET_RESOURCE_URL
        ).strip().rstrip("/")
        dispatch_api_key = os.getenv("AGENT_DISPATCH_API_KEY", "").strip()
        if not client_id or not token_url or not api_url or not wallet_resource_url:
            raise AgentConfigurationError(
                "AGENT_CLIENT_ID, KEYCLOAK_TOKEN_URL, AGENT_API_URL and "
                "WALLET_RESOURCE_URL must not be empty"
            )
        try:
            timeout_seconds = float(
                os.getenv("AGENT_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS))
            )
        except ValueError:
            raise AgentConfigurationError(
                "AGENT_TIMEOUT_SECONDS must be a number"
            ) from None
        if timeout_seconds <= 0:
            raise AgentConfigurationError("AGENT_TIMEOUT_SECONDS must be positive")
        return cls(
            token_url=token_url,
            client_id=client_id,
            client_secret=client_secret,
            api_url=api_url,
            timeout_seconds=timeout_seconds,
            wallet_resource_url=wallet_resource_url,
            dispatch_api_key=dispatch_api_key,
        )
