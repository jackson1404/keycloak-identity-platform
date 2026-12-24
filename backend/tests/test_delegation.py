import base64
import json
import time
from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.config import Settings, get_settings
from app.main import app, get_delegation_http_client
from app.wallets import find_wallet, wallet_digest, wallets_for_sub

ISSUER = "http://localhost:8080/realms/agent-auth-platform"
CLIENT_ID = "agent-gateway-ui"
BACKEND_ID = "agent-gateway-backend"
BACKEND_SECRET = "test-backend-secret"
DISPATCH_KEY = "test-dispatch-key"
AGENT_CLIENT_ID = "assistant-agent"
AUDIENCE = "agent-gateway-api"
WALLET_AUDIENCE = "wallet-resource-api"
WALLET_URL = "http://wallet-resource.test"
AGENT_URL = "http://agent.test"
TOKEN_URL = "http://keycloak.test/token"
WALLET_SCOPE = "wallet:balance:read"
USER_SUB = "user-1"
USER_SCOPES = "openid profile email wallet:balance:read"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()

SETTINGS = Settings(
    issuer=ISSUER,
    jwks_url=f"{ISSUER}/protocol/openid-connect/certs",
    client_id=CLIENT_ID,
    audience=AUDIENCE,
    cors_origins=("http://localhost:5173",),
    token_url=TOKEN_URL,
    backend_client_id=BACKEND_ID,
    backend_client_secret=BACKEND_SECRET,
    agent_dispatch_api_key=DISPATCH_KEY,
    agent_service_url=AGENT_URL,
    wallet_resource_url=WALLET_URL,
)


def make_user_token(
    *,
    sub=USER_SUB,
    roles=("employee", "wallet-reader"),
    scope=USER_SCOPES,
    omit=(),
    **overrides,
):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": sub,
        "preferred_username": "jackson",
        "name": "Jackson Example",
        "email": "jackson@example.test",
        "azp": CLIENT_ID,
        "aud": [AUDIENCE, "account"],
        "typ": "Bearer",
        "iat": now,
        "exp": now + 300,
        "scope": scope,
        "realm_access": {"roles": list(roles)},
    }
    claims.update(overrides)
    for claim in omit:
        claims.pop(claim, None)
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256")


def make_delegated_token(
    *,
    sub=USER_SUB,
    scope=USER_SCOPES,
    omit=(),
    **overrides,
):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": sub,
        "azp": BACKEND_ID,
        "aud": [WALLET_AUDIENCE],
        "typ": "Bearer",
        "iat": now,
        "exp": now + 120,
        "scope": scope,
    }
    claims.update(overrides)
    for claim in omit:
        claims.pop(claim, None)
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256")


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def request_json(request):
    return json.loads(request.content.decode("utf-8"))


class FakeServices:
    def __init__(self, *, sub=USER_SUB, delegated_token=None):
        self.sub = sub
        self.delegated_token = (
            delegated_token
            if delegated_token is not None
            else make_delegated_token(sub=sub)
        )
        self.requests = []
        self.exchange_handler = None
        self.task_handler = None
        self.agent_handler = None

    def route(self, request):
        self.requests.append(request)
        url = str(request.url)
        if url == TOKEN_URL:
            handler = self.exchange_handler or self.default_exchange
            return handler(request)
        if url == f"{WALLET_URL}/internal/tasks":
            handler = self.task_handler or self.default_task
            return handler(request)
        if url == f"{AGENT_URL}/tasks/execute":
            handler = self.agent_handler or self.default_agent
            return handler(request)
        raise AssertionError(f"Unexpected request URL: {url}")

    def default_exchange(self, request):
        return httpx.Response(
            200,
            json={
                "access_token": self.delegated_token,
                "token_type": "Bearer",
                "expires_in": 60,
            },
        )

    def default_task(self, request):
        body = request_json(request)
        return httpx.Response(
            201,
            json={
                "task_id": "task-123",
                "wallet_id": body["wallet_id"],
                "operation": body["operation"],
                "scope": WALLET_SCOPE,
                "agent_client_id": AGENT_CLIENT_ID,
                "expires_at": int(time.time()) + 60,
            },
        )

    def completed_payload(self, wallet_id):
        wallet = find_wallet(self.sub, wallet_id)
        assert wallet is not None
        return {
            "status": "completed",
            "task_id": "task-123",
            "operation": "get_wallet_balance",
            "wallet": wallet.to_dict(include_balance=True),
            "authorization": {
                "delegated_user_sub": self.sub,
                "delegated_client_id": BACKEND_ID,
                "delegated_audience": WALLET_AUDIENCE,
                "scope": WALLET_SCOPE,
                "task_status": "consumed",
                "agent_client_id": AGENT_CLIENT_ID,
                "agent_role_verified": True,
                "single_use": True,
            },
        }

    def default_agent(self, request):
        body = request_json(request)
        return httpx.Response(
            200, json=self.completed_payload(body["wallet_id"])
        )

    def urls(self):
        return [str(request.url) for request in self.requests]


@pytest.fixture(autouse=True)
def test_environment(monkeypatch):
    monkeypatch.setattr(auth, "_signing_key", lambda token, jwks_url: PUBLIC_KEY)
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def install_http():
    clients = []

    def install(services):
        mock_client = httpx.Client(transport=httpx.MockTransport(services.route))
        clients.append(mock_client)
        app.dependency_overrides[get_delegation_http_client] = lambda: mock_client
        return services

    yield install
    for mock_client in clients:
        mock_client.close()


def wallet_id_for(sub=USER_SUB, suffix="main"):
    return f"wallet-{wallet_digest(sub)}-{suffix}"


def test_wallet_fixtures_are_deterministic_and_owned():
    first = wallets_for_sub(USER_SUB)
    second = wallets_for_sub(USER_SUB)
    assert first == second
    assert [wallet.id for wallet in first] == [
        wallet_id_for(USER_SUB, "main"),
        wallet_id_for(USER_SUB, "savings"),
    ]
    assert find_wallet(USER_SUB, first[0].id) == first[0]
    assert find_wallet("user-2", first[0].id) is None
    assert all(wallet.balance.count(".") == 1 for wallet in first)
    assert wallets_for_sub("user-2")[0].id != first[0].id


def test_wallets_endpoint_requires_authentication(client):
    response = client.get("/api/wallets")
    assert response.status_code == 401


def test_wallets_endpoint_lists_wallet_metadata_without_balances(client):
    response = client.get("/api/wallets", headers=auth_header(make_user_token()))
    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"sub": USER_SUB, "username": "jackson"}
    assert [wallet["id"] for wallet in body["wallets"]] == [
        wallet.id for wallet in wallets_for_sub(USER_SUB)
    ]
    assert all("balance" not in wallet for wallet in body["wallets"])
    assert body["wallets"][0]["label"] == "Main wallet"
    assert body["wallets"][0]["simulated"] is True
    assert body["authorization"] == {
        "required_role": "wallet-reader",
        "required_scope": WALLET_SCOPE,
        "has_required_role": True,
        "has_required_scope": True,
        "can_request_balance": True,
        "delegation_configured": True,
    }


@pytest.mark.parametrize(
    ("roles", "scope", "has_role", "has_scope"),
    [
        (("employee",), USER_SCOPES, False, True),
        (("employee", "wallet-reader"), "openid profile", True, False),
        (("employee",), "openid profile", False, False),
    ],
)
def test_wallets_endpoint_reports_authorization_status(
    client, roles, scope, has_role, has_scope
):
    response = client.get(
        "/api/wallets",
        headers=auth_header(make_user_token(roles=roles, scope=scope)),
    )
    assert response.status_code == 200
    authorization = response.json()["authorization"]
    assert authorization["has_required_role"] is has_role
    assert authorization["has_required_scope"] is has_scope
    assert authorization["can_request_balance"] is (has_role and has_scope)


def test_wallet_balance_requires_authentication(client):
    response = client.post(
        "/api/agent/wallet-balance", json={"wallet_id": wallet_id_for()}
    )
    assert response.status_code == 401


def test_wallet_balance_rejects_missing_role_before_exchange(client, install_http):
    services = install_http(FakeServices())
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token(roles=("employee",))),
    )
    assert response.status_code == 403
    assert "wallet-reader" in response.json()["detail"]
    assert services.requests == []


def test_wallet_balance_rejects_missing_scope_before_exchange(client, install_http):
    services = install_http(FakeServices())
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token(scope="openid profile")),
    )
    assert response.status_code == 403
    assert WALLET_SCOPE in response.json()["detail"]
    assert services.requests == []


def test_wallet_balance_rejects_unowned_wallet_before_exchange(client, install_http):
    services = install_http(FakeServices())
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for("user-2")},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "You do not have access to this wallet"
    assert services.requests == []


@pytest.mark.parametrize(
    "override",
    [
        {"backend_client_secret": ""},
        {"agent_dispatch_api_key": ""},
    ],
)
def test_wallet_balance_returns_503_when_delegation_not_configured(
    client, install_http, override
):
    services = install_http(FakeServices())
    app.dependency_overrides[get_settings] = lambda: replace(SETTINGS, **override)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 503
    assert services.requests == []


def test_wallet_balance_completes_full_delegation_chain(client, install_http):
    services = install_http(FakeServices())
    user_token = make_user_token()
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(user_token),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    wallet = find_wallet(USER_SUB, wallet_id_for())
    assert body["status"] == "completed"
    assert body["task_id"] == "task-123"
    assert body["operation"] == "get_wallet_balance"
    assert body["wallet"] == wallet.to_dict(include_balance=True)
    assert body["authorization"] == {
        "delegated_user_sub": USER_SUB,
        "delegated_client_id": BACKEND_ID,
        "delegated_audience": WALLET_AUDIENCE,
        "scope": WALLET_SCOPE,
        "task_status": "consumed",
        "agent_client_id": AGENT_CLIENT_ID,
        "agent_role_verified": True,
        "single_use": True,
        "user_role_verified": True,
        "user_scope_verified": True,
        "wallet_scope_validated": True,
        "task_bound": True,
    }
    assert user_token not in response.text
    assert services.delegated_token not in response.text
    assert BACKEND_SECRET not in response.text
    assert DISPATCH_KEY not in response.text
    assert services.urls() == [
        TOKEN_URL,
        f"{WALLET_URL}/internal/tasks",
        f"{AGENT_URL}/tasks/execute",
    ]

    exchange_request, task_request, agent_request = services.requests
    basic = exchange_request.headers["authorization"]
    assert basic.startswith("Basic ")
    credentials = base64.b64decode(basic.split(" ", 1)[1]).decode()
    assert credentials == f"{BACKEND_ID}:{BACKEND_SECRET}"
    form = parse_qs(exchange_request.content.decode())
    assert form == {
        "grant_type": ["urn:ietf:params:oauth:grant-type:token-exchange"],
        "subject_token": [user_token],
        "subject_token_type": ["urn:ietf:params:oauth:token-type:access_token"],
        "requested_token_type": ["urn:ietf:params:oauth:token-type:access_token"],
        "audience": [WALLET_AUDIENCE],
        "scope": [WALLET_SCOPE],
    }

    assert task_request.headers["authorization"] == (
        f"Bearer {services.delegated_token}"
    )
    assert request_json(task_request) == {
        "wallet_id": wallet_id_for(),
        "operation": "get_wallet_balance",
    }

    assert agent_request.headers["x-dispatch-key"] == DISPATCH_KEY
    assert agent_request.headers["x-delegated-authorization"] == (
        f"Bearer {services.delegated_token}"
    )
    agent_body = request_json(agent_request)
    assert agent_body["task_id"] == "task-123"
    assert agent_body["operation"] == "get_wallet_balance"
    assert agent_body["wallet_id"] == wallet_id_for()
    assert agent_body["agent_client_id"] == AGENT_CLIENT_ID
    assert isinstance(agent_body["expires_at"], (int, float))
    assert user_token not in agent_request.content.decode()
    assert user_token not in agent_request.headers.get("x-delegated-authorization", "")
    assert DISPATCH_KEY not in task_request.headers.get("authorization", "")


def test_wallet_balance_maps_token_exchange_failure_to_502(client, install_http):
    services = FakeServices()
    services.exchange_handler = lambda request: httpx.Response(
        400, json={"error": "invalid_grant", "error_description": "secret detail"}
    )
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Unable to obtain delegated authorization"
    assert "invalid_grant" not in response.text
    assert "secret detail" not in response.text
    assert "test-backend-secret" not in response.text
    assert services.urls() == [TOKEN_URL]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"token_type": "Bearer"}),
        httpx.Response(200, json={"access_token": "", "token_type": "Bearer"}),
        httpx.Response(200, json={"access_token": "token", "token_type": "MAC"}),
    ],
)
def test_wallet_balance_rejects_malformed_exchange_response(
    client, install_http, response
):
    services = FakeServices()
    services.exchange_handler = lambda request: response
    install_http(services)
    result = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert result.status_code == 502
    assert services.urls() == [TOKEN_URL]


def test_wallet_balance_maps_exchange_transport_error_to_502(client, install_http):
    services = FakeServices()

    def fail(request):
        raise httpx.ConnectError("connection failed", request=request)

    services.exchange_handler = fail
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert services.urls() == [TOKEN_URL]


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda: make_delegated_token(azp=CLIENT_ID),
        lambda: make_delegated_token(aud=[AUDIENCE]),
        lambda: make_delegated_token(sub="user-2"),
        lambda: make_delegated_token(scope="openid profile"),
        lambda: make_delegated_token(scope=f"{USER_SCOPES} wallet:transfer"),
        lambda: make_delegated_token(scope=f"{USER_SCOPES} extra"),
        lambda: make_delegated_token(exp=int(time.time()) - 10),
        lambda: make_delegated_token(typ="ID"),
        lambda: make_delegated_token(scope=None),
    ],
    ids=[
        "wrong-azp",
        "wrong-audience",
        "wrong-subject",
        "missing-wallet-scope",
        "extra-wallet-scope",
        "scope-not-in-subject",
        "expired",
        "wrong-token-type",
        "missing-scope-claim",
    ],
)
def test_wallet_balance_rejects_invalid_delegated_token(
    client, install_http, token_factory
):
    services = FakeServices(delegated_token=token_factory())
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Delegated authorization token failed validation"
    assert services.urls() == [TOKEN_URL]


def test_wallet_balance_rejects_task_creation_policy_denial(client, install_http):
    services = FakeServices()
    services.task_handler = lambda request: httpx.Response(
        403, json={"detail": "internal policy detail"}
    )
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Wallet task authorization was denied"
    assert "internal policy detail" not in response.text
    assert services.urls() == [TOKEN_URL, f"{WALLET_URL}/internal/tasks"]


@pytest.mark.parametrize("status_code", [401, 500])
def test_wallet_balance_maps_task_creation_error_to_502(
    client, install_http, status_code
):
    services = FakeServices()
    services.task_handler = lambda request: httpx.Response(status_code, json={})
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert services.urls() == [TOKEN_URL, f"{WALLET_URL}/internal/tasks"]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda body: body.update(task_id=""),
        lambda body: body.update(wallet_id=wallet_id_for(USER_SUB, "savings")),
        lambda body: body.update(operation="transfer"),
        lambda body: body.update(scope="wallet:other"),
        lambda body: body.update(agent_client_id="other-agent"),
        lambda body: body.update(expires_at="later"),
        lambda body: body.update(expires_at=True),
    ],
    ids=[
        "missing-task-id",
        "wrong-wallet",
        "wrong-operation",
        "wrong-scope",
        "wrong-agent",
        "wrong-expiry-type",
        "boolean-expiry",
    ],
)
def test_wallet_balance_rejects_invalid_task_grant(client, install_http, mutation):
    services = FakeServices()

    def task_handler(request):
        body = request_json(request)
        grant = {
            "task_id": "task-123",
            "wallet_id": body["wallet_id"],
            "operation": body["operation"],
            "scope": WALLET_SCOPE,
            "agent_client_id": AGENT_CLIENT_ID,
            "expires_at": int(time.time()) + 60,
        }
        mutation(grant)
        return httpx.Response(201, json=grant)

    services.task_handler = task_handler
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert response.json()["detail"] == (
        "Wallet resource returned an invalid task grant"
    )
    assert services.urls() == [TOKEN_URL, f"{WALLET_URL}/internal/tasks"]


def test_wallet_balance_maps_task_creation_transport_error_to_502(
    client, install_http
):
    services = FakeServices()

    def fail(request):
        raise httpx.ConnectError("connection failed", request=request)

    services.task_handler = fail
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert services.urls() == [TOKEN_URL, f"{WALLET_URL}/internal/tasks"]


def test_wallet_balance_validates_request_body(client):
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": ""},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 422


def test_wallet_balance_rejects_agent_policy_denial(client, install_http):
    services = FakeServices()
    services.agent_handler = lambda request: httpx.Response(
        403, json={"detail": "task already consumed"}
    )
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Wallet authorization was denied"
    assert "task already consumed" not in response.text
    assert services.urls() == [
        TOKEN_URL,
        f"{WALLET_URL}/internal/tasks",
        f"{AGENT_URL}/tasks/execute",
    ]


@pytest.mark.parametrize("status_code", [401, 500])
def test_wallet_balance_maps_agent_error_to_502(client, install_http, status_code):
    services = FakeServices()
    services.agent_handler = lambda request: httpx.Response(status_code, json={})
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502


def test_wallet_balance_maps_agent_transport_error_to_502(client, install_http):
    services = FakeServices()

    def fail(request):
        raise httpx.ReadTimeout("timeout", request=request)

    services.agent_handler = fail
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502


@pytest.mark.parametrize(
    "mutation",
    [
        lambda body: body.update(status="failed"),
        lambda body: body.update(task_id="other-task"),
        lambda body: body.update(operation="transfer"),
        lambda body: body.update(wallet=None),
        lambda body: body["wallet"].update(id=wallet_id_for(USER_SUB, "savings")),
        lambda body: body["wallet"].update(balance=12.5),
        lambda body: body.update(authorization=None),
        lambda body: body["authorization"].update(delegated_user_sub="user-2"),
        lambda body: body["authorization"].update(delegated_client_id=CLIENT_ID),
        lambda body: body["authorization"].update(delegated_audience=AUDIENCE),
        lambda body: body["authorization"].update(scope="wallet:other"),
        lambda body: body["authorization"].update(task_status="created"),
        lambda body: body["authorization"].update(agent_client_id="other-agent"),
        lambda body: body["authorization"].update(agent_role_verified=False),
        lambda body: body["authorization"].update(single_use=False),
    ],
    ids=[
        "wrong-status",
        "wrong-task",
        "wrong-operation",
        "missing-wallet",
        "wrong-wallet",
        "non-string-balance",
        "missing-authorization",
        "wrong-user",
        "wrong-delegated-client",
        "wrong-audience",
        "wrong-scope",
        "task-not-consumed",
        "wrong-agent",
        "agent-role-not-verified",
        "not-single-use",
    ],
)
def test_wallet_balance_rejects_invalid_agent_result(
    client, install_http, mutation
):
    services = FakeServices()

    def agent_handler(request):
        body = request_json(request)
        payload = services.completed_payload(body["wallet_id"])
        mutation(payload)
        return httpx.Response(200, json=payload)

    services.agent_handler = agent_handler
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Wallet balance response failed validation"


def test_wallet_balance_rejects_non_object_agent_response(client, install_http):
    services = FakeServices()
    services.agent_handler = lambda request: httpx.Response(200, json=[])
    install_http(services)
    response = client.post(
        "/api/agent/wallet-balance",
        json={"wallet_id": wallet_id_for()},
        headers=auth_header(make_user_token()),
    )
    assert response.status_code == 502


def test_cors_preflight_allows_post(client):
    response = client.options(
        "/api/agent/wallet-balance",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200
    assert "POST" in response.headers["access-control-allow-methods"]
