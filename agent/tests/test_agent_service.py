import pytest

import httpx

from agent_service.api_client import AgentApiClient
from agent_service.config import AgentConfig, AgentConfigurationError
from agent_service.token_provider import TokenAcquisitionError, TokenProvider

TOKEN_URL = "http://keycloak.test/token"
API_URL = "http://api.test"
CLIENT_ID = "assistant-agent"
CLIENT_SECRET = "test-only-secret"


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def token_response(access_token, expires_in=300):
    return httpx.Response(
        200,
        json={
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": expires_in,
        },
    )


def test_client_credentials_token_is_cached_and_reacquired():
    clock = FakeClock()
    token_calls = []

    def handler(request):
        token_calls.append(request)
        return token_response(f"machine-token-{len(token_calls)}")

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        provider = TokenProvider(
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            http_client=http_client,
            clock=clock,
        )
        assert provider.get_token() == "machine-token-1"
        assert provider.get_token() == "machine-token-1"
        assert provider.acquisitions == 1
        assert len(token_calls) == 1
        request = token_calls[0]
        assert str(request.url) == TOKEN_URL
        body = request.content.decode()
        assert "grant_type=client_credentials" in body
        assert f"client_id={CLIENT_ID}" in body
        assert f"client_secret={CLIENT_SECRET}" in body

        clock.now += 271
        assert provider.get_token() == "machine-token-2"
        assert provider.acquisitions == 2
        assert len(token_calls) == 2


def test_force_refresh_and_invalidate_reacquire():
    token_calls = 0

    def handler(request):
        nonlocal token_calls
        token_calls += 1
        return token_response(f"machine-token-{token_calls}")

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        provider = TokenProvider(
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            http_client=http_client,
            clock=FakeClock(),
        )
        assert provider.get_token() == "machine-token-1"
        assert provider.get_token(force_refresh=True) == "machine-token-2"
        provider.invalidate()
        assert provider.get_token() == "machine-token-3"
        assert provider.acquisitions == 3


def test_token_error_reports_only_error_code():
    def handler(request):
        return httpx.Response(
            401,
            json={
                "error": "invalid_client",
                "error_description": "Invalid client or Invalid client credentials",
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        provider = TokenProvider(
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            http_client=http_client,
        )
        with pytest.raises(TokenAcquisitionError) as exc_info:
            provider.get_token()
    message = str(exc_info.value)
    assert "invalid_client" in message
    assert "401" in message
    assert CLIENT_SECRET not in message


def test_rejects_unexpected_token_response():
    def handler(request):
        return httpx.Response(
            200, json={"access_token": "machine-token", "expires_in": 300}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        provider = TokenProvider(
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            http_client=http_client,
        )
        with pytest.raises(TokenAcquisitionError):
            provider.get_token()


def test_api_retries_once_with_new_token_after_401():
    token_calls = 0
    api_calls = []

    def handler(request):
        nonlocal token_calls
        if str(request.url) == TOKEN_URL:
            token_calls += 1
            return token_response(f"machine-token-{token_calls}")
        api_calls.append(request.headers["authorization"])
        if len(api_calls) == 1:
            return httpx.Response(401, json={"detail": "A valid bearer token is required"})
        return httpx.Response(200, json={"client_id": CLIENT_ID})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        tokens = TokenProvider(
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            http_client=http_client,
            clock=FakeClock(),
        )
        api = AgentApiClient(api_url=API_URL, tokens=tokens, http_client=http_client)
        result = api.get("/api/agent/identity")

    assert result.status_code == 200
    assert result.body == {"client_id": CLIENT_ID}
    assert api_calls == [
        "Bearer machine-token-1",
        "Bearer machine-token-2",
    ]
    assert tokens.acquisitions == 2


def test_api_does_not_retry_persistent_401():
    token_calls = 0
    api_calls = 0

    def handler(request):
        nonlocal token_calls, api_calls
        if str(request.url) == TOKEN_URL:
            token_calls += 1
            return token_response(f"machine-token-{token_calls}")
        api_calls += 1
        return httpx.Response(401, json={"detail": "A valid bearer token is required"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        tokens = TokenProvider(
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            http_client=http_client,
            clock=FakeClock(),
        )
        api = AgentApiClient(api_url=API_URL, tokens=tokens, http_client=http_client)
        result = api.get("/api/agent/identity")

    assert result.status_code == 401
    assert api_calls == 2
    assert tokens.acquisitions == 2


def test_config_requires_a_real_client_secret(monkeypatch):
    monkeypatch.delenv("AGENT_CLIENT_SECRET", raising=False)
    with pytest.raises(AgentConfigurationError):
        AgentConfig.from_env()

    monkeypatch.setenv(
        "AGENT_CLIENT_SECRET", "REPLACE_WITH_ASSISTANT_AGENT_CLIENT_SECRET"
    )
    with pytest.raises(AgentConfigurationError):
        AgentConfig.from_env()


def test_config_reads_environment(monkeypatch):
    for name, value in {
        "AGENT_CLIENT_SECRET": CLIENT_SECRET,
        "AGENT_CLIENT_ID": CLIENT_ID,
        "KEYCLOAK_TOKEN_URL": TOKEN_URL,
        "AGENT_API_URL": f"{API_URL}/",
        "AGENT_TIMEOUT_SECONDS": "5",
    }.items():
        monkeypatch.setenv(name, value)
    config = AgentConfig.from_env()
    assert config.client_secret == CLIENT_SECRET
    assert config.client_id == CLIENT_ID
    assert config.token_url == TOKEN_URL
    assert config.api_url == API_URL
    assert config.timeout_seconds == 5.0
