import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from agent_service.app import app, get_agent_http_client, get_config
from agent_service.config import AgentConfig

TOKEN_URL = "http://keycloak.test/token"
API_URL = "http://backend.test"
WALLET_URL = "http://wallet.test"
AGENT_ID = "assistant-agent"
AGENT_SECRET = "test-agent-secret"
DISPATCH_KEY = "test-dispatch-key"
DELEGATED_TOKEN = "test-delegated-user-token"
TASK_ID = "task-123"
WALLET_ID = "wallet-abc123-main"

CONFIG = AgentConfig(
    token_url=TOKEN_URL,
    client_id=AGENT_ID,
    client_secret=AGENT_SECRET,
    api_url=API_URL,
    timeout_seconds=5,
    wallet_resource_url=WALLET_URL,
    dispatch_api_key=DISPATCH_KEY,
)


def task_body(**overrides):
    payload = {
        "task_id": TASK_ID,
        "operation": "get_wallet_balance",
        "wallet_id": WALLET_ID,
        "agent_client_id": AGENT_ID,
        "expires_at": int(time.time()) + 60,
    }
    payload.update(overrides)
    return payload


def dispatch_headers(**overrides):
    headers = {
        "X-Dispatch-Key": DISPATCH_KEY,
        "X-Delegated-Authorization": f"Bearer {DELEGATED_TOKEN}",
    }
    headers.update(overrides)
    for key in [key for key, value in headers.items() if value is None]:
        headers.pop(key)
    return headers


def wallet_payload():
    return {
        "status": "completed",
        "task_id": TASK_ID,
        "operation": "get_wallet_balance",
        "wallet": {
            "id": WALLET_ID,
            "label": "Main wallet",
            "balance": "123.45",
            "currency": "USD",
            "simulated": True,
        },
        "authorization": {
            "delegated_user_sub": "user-1",
            "delegated_client_id": "agent-gateway-api",
            "delegated_audience": "wallet-resource-api",
            "scope": "wallet:balance:read",
            "task_status": "consumed",
            "agent_client_id": AGENT_ID,
            "agent_role_verified": True,
            "single_use": True,
        },
    }


class FakeWallet:
    def __init__(self):
        self.requests = []
        self.token_calls = 0
        self.wallet_calls = 0
        self.wallet_handler = None

    def route(self, request):
        self.requests.append(request)
        url = str(request.url)
        if url == TOKEN_URL:
            self.token_calls += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"machine-token-{self.token_calls}",
                    "token_type": "Bearer",
                    "expires_in": 300,
                },
            )
        if url == f"{WALLET_URL}/api/wallet/balance":
            self.wallet_calls += 1
            if self.wallet_handler is not None:
                return self.wallet_handler(request, self.wallet_calls)
            return httpx.Response(200, json=wallet_payload())
        raise AssertionError(f"Unexpected request URL: {url}")

    def urls(self):
        return [str(request.url) for request in self.requests]


@pytest.fixture(autouse=True)
def clean_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def install_http():
    clients = []

    def install(services, config=CONFIG):
        mock_client = httpx.Client(transport=httpx.MockTransport(services.route))
        clients.append(mock_client)
        app.dependency_overrides[get_config] = lambda: config
        app.dependency_overrides[get_agent_http_client] = lambda: mock_client
        return services

    yield install
    for mock_client in clients:
        mock_client.close()


def request_json(request):
    return json.loads(request.content.decode("utf-8"))


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "assistant-agent"}


def test_execute_returns_503_when_agent_config_missing(client, monkeypatch):
    monkeypatch.delenv("AGENT_CLIENT_SECRET", raising=False)
    response = client.post("/tasks/execute", json=task_body(), headers=dispatch_headers())
    assert response.status_code == 503
    assert response.json()["detail"] == "Agent is not configured"


def test_execute_returns_503_when_dispatch_key_not_configured(
    client, install_http
):
    services = install_http(FakeWallet(), config=AgentConfig(
        token_url=TOKEN_URL,
        client_id=AGENT_ID,
        client_secret=AGENT_SECRET,
        api_url=API_URL,
        wallet_resource_url=WALLET_URL,
        dispatch_api_key="",
    ))
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "Agent task dispatch is not configured"
    assert services.requests == []


@pytest.mark.parametrize(
    "headers",
    [
        dispatch_headers(**{"X-Dispatch-Key": None}),
        dispatch_headers(**{"X-Dispatch-Key": ""}),
        dispatch_headers(**{"X-Dispatch-Key": "wrong-key"}),
    ],
    ids=["missing-key", "empty-key", "wrong-key"],
)
def test_execute_rejects_invalid_dispatch_key(client, install_http, headers):
    services = install_http(FakeWallet())
    response = client.post("/tasks/execute", json=task_body(), headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid agent dispatch credentials"
    assert services.requests == []


@pytest.mark.parametrize(
    "delegated_header",
    [
        None,
        "",
        "Basic abc",
        "Bearer",
        "Bearer   ",
    ],
    ids=["missing", "empty", "wrong-scheme", "no-token", "whitespace-token"],
)
def test_execute_requires_delegated_bearer_token(
    client, install_http, delegated_header
):
    services = install_http(FakeWallet())
    response = client.post(
        "/tasks/execute",
        json=task_body(),
        headers=dispatch_headers(
            **{"X-Delegated-Authorization": delegated_header}
        ),
    )
    assert response.status_code == 401
    assert services.requests == []


def test_execute_rejects_task_for_other_agent(client, install_http):
    services = install_http(FakeWallet())
    response = client.post(
        "/tasks/execute",
        json=task_body(agent_client_id="other-agent"),
        headers=dispatch_headers(),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Task is not assigned to this agent"
    assert services.requests == []


def test_execute_rejects_disallowed_operation(client, install_http):
    services = install_http(FakeWallet())
    response = client.post(
        "/tasks/execute",
        json=task_body(operation="transfer"),
        headers=dispatch_headers(),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Operation is not allowed"
    assert services.requests == []


def test_execute_rejects_expired_task(client, install_http):
    services = install_http(FakeWallet())
    response = client.post(
        "/tasks/execute",
        json=task_body(expires_at=int(time.time()) - 5),
        headers=dispatch_headers(),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Task grant has expired"
    assert services.requests == []


def test_execute_forwards_delegated_token_and_returns_wallet_result(
    client, install_http
):
    services = install_http(FakeWallet())
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 200, response.text
    assert response.json() == wallet_payload()
    assert services.urls() == [TOKEN_URL, f"{WALLET_URL}/api/wallet/balance"]
    token_request, wallet_request = services.requests

    form = token_request.content.decode()
    assert "grant_type=client_credentials" in form
    assert f"client_id={AGENT_ID}" in form
    assert f"client_secret={AGENT_SECRET}" in form
    assert DELEGATED_TOKEN not in form
    assert DISPATCH_KEY not in form

    assert wallet_request.method == "POST"
    assert wallet_request.headers["authorization"] == "Bearer machine-token-1"
    assert wallet_request.headers["x-delegated-authorization"] == (
        f"Bearer {DELEGATED_TOKEN}"
    )
    assert "x-dispatch-key" not in wallet_request.headers
    assert request_json(wallet_request) == {
        "task_id": TASK_ID,
        "wallet_id": WALLET_ID,
        "operation": "get_wallet_balance",
    }
    assert DISPATCH_KEY not in wallet_request.content.decode()
    assert AGENT_SECRET not in wallet_request.content.decode()
    assert AGENT_SECRET not in response.text
    assert DISPATCH_KEY not in response.text
    assert DELEGATED_TOKEN not in response.text
    assert "machine-token-1" not in response.text


def test_execute_accepts_case_insensitive_bearer_scheme(client, install_http):
    services = install_http(FakeWallet())
    response = client.post(
        "/tasks/execute",
        json=task_body(expires_at=None),
        headers=dispatch_headers(
            **{"X-Delegated-Authorization": f"bearer {DELEGATED_TOKEN}"}
        ),
    )
    assert response.status_code == 200
    assert services.wallet_calls == 1


def test_execute_retries_wallet_once_after_401_with_new_machine_token(
    client, install_http
):
    services = FakeWallet()
    machine_headers = []
    delegated_headers = []

    def wallet_handler(request, call):
        machine_headers.append(request.headers["authorization"])
        delegated_headers.append(request.headers["x-delegated-authorization"])
        if call == 1:
            return httpx.Response(401, json={"detail": "token invalid"})
        return httpx.Response(200, json=wallet_payload())

    services.wallet_handler = wallet_handler
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 200
    assert services.token_calls == 2
    assert services.wallet_calls == 2
    assert machine_headers == [
        "Bearer machine-token-1",
        "Bearer machine-token-2",
    ]
    assert delegated_headers == [
        f"Bearer {DELEGATED_TOKEN}",
        f"Bearer {DELEGATED_TOKEN}",
    ]


def test_execute_does_not_retry_persistent_wallet_401(client, install_http):
    services = FakeWallet()
    services.wallet_handler = lambda request, call: httpx.Response(
        401, json={"detail": "invalid delegated credential"}
    )
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Wallet resource rejected the agent or delegated credential"
    )
    assert services.token_calls == 2
    assert services.wallet_calls == 2


def test_execute_maps_wallet_policy_denial_to_403(client, install_http):
    services = FakeWallet()
    services.wallet_handler = lambda request, call: httpx.Response(
        403, json={"detail": "Task has already been consumed"}
    )
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Task has already been consumed"
    assert services.wallet_calls == 1


def test_execute_maps_wallet_error_to_502(client, install_http):
    services = FakeWallet()
    services.wallet_handler = lambda request, call: httpx.Response(
        500, json={"detail": "internal detail"}
    )
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Wallet resource request failed"
    assert "internal detail" not in response.text
    assert services.wallet_calls == 1


def test_execute_rejects_non_object_wallet_result(client, install_http):
    services = FakeWallet()
    services.wallet_handler = lambda request, call: httpx.Response(200, json=[])
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Wallet resource returned an invalid response"


def test_execute_maps_machine_token_failure_to_502(client, install_http):
    services = FakeWallet()

    def route(request):
        services.requests.append(request)
        return httpx.Response(
            401,
            json={
                "error": "invalid_client",
                "error_description": "Invalid client credentials",
            },
        )

    services.route = route
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Agent machine identity could not be acquired"
    assert services.urls() == [TOKEN_URL]
    assert AGENT_SECRET not in response.text


def test_execute_maps_wallet_transport_error_to_502(client, install_http):
    services = FakeWallet()

    def fail(request, call):
        raise httpx.ReadTimeout("timeout", request=request)

    services.wallet_handler = fail
    install_http(services)
    response = client.post(
        "/tasks/execute", json=task_body(), headers=dispatch_headers()
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Agent could not complete the wallet task"
    assert services.wallet_calls == 1
