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
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()

SETTINGS = Settings(
    issuer=ISSUER,
    jwks_url=f"{ISSUER}/protocol/openid-connect/certs",
    client_id=CLIENT_ID,
    cors_origins=("http://localhost:5173",),
)


def make_token(**overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": "user-1",
        "preferred_username": "jackson",
        "name": "Jackson Example",
        "email": "jackson@example.test",
        "azp": CLIENT_ID,
        "typ": "Bearer",
        "iat": now,
        "exp": now + 300,
        "realm_access": {"roles": ["employee"]},
    }
    claims.update(overrides)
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
