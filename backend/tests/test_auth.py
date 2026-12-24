import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.auth import TokenVerificationError, verify_access_token
from app.config import Settings, get_settings
from app.main import app

ISSUER = "http://localhost:8080/realms/agent-auth-platform"
CLIENT_ID = "agent-gateway-ui"
AGENT_CLIENT_ID = "assistant-agent"
AGENT_ROLE = "ai-agent"
AUDIENCE = "agent-gateway-api"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()

SETTINGS = Settings(
    issuer=ISSUER,
    jwks_url=f"{ISSUER}/protocol/openid-connect/certs",
    client_id=CLIENT_ID,
    audience=AUDIENCE,
    cors_origins=("http://localhost:5173",),
)


def make_token(*, omit=(), **overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": "user-1",
        "preferred_username": "jackson",
        "name": "Jackson Example",
        "email": "jackson@example.test",
        "azp": CLIENT_ID,
        "aud": [AUDIENCE, "account"],
        "typ": "Bearer",
        "iat": now,
        "exp": now + 300,
        "realm_access": {"roles": ["employee"]},
    }
    claims.update(overrides)
    for claim in omit:
        claims.pop(claim, None)
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256")


def make_agent_token(*, roles=(AGENT_ROLE,), omit=(), **overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": "service-account-agent-1",
        "azp": AGENT_CLIENT_ID,
        "aud": [AUDIENCE],
        "typ": "Bearer",
        "iat": now,
        "exp": now + 300,
        "realm_access": {"roles": list(roles)},
    }
    claims.update(overrides)
    for claim in omit:
        claims.pop(claim, None)
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256")


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch):
    monkeypatch.setattr(auth, "_signing_key", lambda token, jwks_url: PUBLIC_KEY)
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_valid_token_returns_claims():
    claims = verify_access_token(make_token(), SETTINGS)
    assert claims["preferred_username"] == "jackson"
    assert claims["realm_access"]["roles"] == ["employee"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "http://localhost:8080/realms/other"},
        {"exp": int(time.time()) - 10},
        {"azp": "some-other-client"},
        {"typ": "ID"},
    ],
)
def test_rejects_untrusted_or_wrong_tokens(overrides):
    with pytest.raises(TokenVerificationError):
        verify_access_token(make_token(**overrides), SETTINGS)


def test_rejects_tampered_token():
    token = make_token()
    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload[:-2]}aa.{signature}"
    with pytest.raises(TokenVerificationError):
        verify_access_token(tampered, SETTINGS)


def test_me_requires_token(client):
    response = client.get("/api/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_invalid_token(client):
    response = client.get("/api/me", headers=auth_header(make_token(iss="wrong")))
    assert response.status_code == 401


def test_me_returns_identity_without_token(client):
    token = make_token()
    response = client.get("/api/me", headers=auth_header(token))
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "jackson"
    assert body["roles"] == ["employee"]
    assert token not in response.text


def test_manager_summary_denies_employee(client):
    response = client.get(
        "/api/manager/summary", headers=auth_header(make_token())
    )
    assert response.status_code == 403


def test_manager_summary_allows_manager(client):
    token = make_token(realm_access={"roles": ["employee", "manager"]})
    response = client.get("/api/manager/summary", headers=auth_header(token))
    assert response.status_code == 200
    assert response.json()["message"] == "Manager access granted"
    assert "manager" in response.json()["roles"]


@pytest.mark.parametrize("audience", [AUDIENCE, [AUDIENCE], ["account", AUDIENCE]])
def test_accepts_expected_audience(audience):
    claims = verify_access_token(make_token(aud=audience), SETTINGS)
    assert claims["aud"] == audience


@pytest.mark.parametrize("audience", ["another-api", ["account"], [], None])
def test_rejects_wrong_or_empty_audience(audience):
    with pytest.raises(TokenVerificationError):
        verify_access_token(make_token(aud=audience), SETTINGS)


@pytest.mark.parametrize("path", ["/api/me", "/api/manager/summary"])
@pytest.mark.parametrize("token_case", ["wrong", "missing"])
def test_api_rejects_invalid_audience_before_role_check(client, path, token_case):
    # The user has the manager role, but the token is not intended for this API.
    roles = {"roles": ["manager"]}
    token = (
        make_token(aud="another-api", realm_access=roles)
        if token_case == "wrong"
        else make_token(omit=("aud",), realm_access=roles)
    )
    response = client.get(path, headers=auth_header(token))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_agent_identity_requires_token(client):
    response = client.get("/api/agent/identity")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_agent_identity_allows_authorized_agent(client):
    token = make_agent_token()
    response = client.get("/api/agent/identity", headers=auth_header(token))
    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "Agent machine identity verified"
    assert body["actor_type"] == "agent"
    assert body["client_id"] == AGENT_CLIENT_ID
    assert body["subject"] == "service-account-agent-1"
    assert body["roles"] == [AGENT_ROLE]
    assert body["delegated_user"] is None
    assert token not in response.text


@pytest.mark.parametrize("roles", [(), ("manager",), ("employee", "manager")])
def test_agent_identity_denies_agent_without_service_permission(client, roles):
    token = make_agent_token(roles=roles)
    response = client.get("/api/agent/identity", headers=auth_header(token))
    assert response.status_code == 403


def test_agent_identity_rejects_human_token_with_manager_role(client):
    token = make_token(realm_access={"roles": ["employee", "manager", "app-admin"]})
    response = client.get("/api/agent/identity", headers=auth_header(token))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_agent_identity_rejects_invalid_agent_tokens(client):
    tokens = {
        "wrong_audience": make_agent_token(aud="another-api"),
        "missing_audience": make_agent_token(omit=("aud",)),
        "human_azp": make_agent_token(azp=CLIENT_ID),
        "expired": make_agent_token(exp=int(time.time()) - 10),
        "wrong_issuer": make_agent_token(iss="http://localhost:8080/realms/other"),
        "wrong_type": make_agent_token(typ="ID"),
    }
    for case, token in tokens.items():
        response = client.get("/api/agent/identity", headers=auth_header(token))
        assert response.status_code == 401, case
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("path", ["/api/me", "/api/manager/summary"])
def test_human_endpoints_reject_agent_token(client, path):
    token = make_agent_token(roles=(AGENT_ROLE, "employee", "manager", "app-admin"))
    response = client.get(path, headers=auth_header(token))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_verify_agent_token_with_expected_client():
    claims = verify_access_token(
        make_agent_token(), SETTINGS, expected_client_id=AGENT_CLIENT_ID
    )
    assert claims["azp"] == AGENT_CLIENT_ID
