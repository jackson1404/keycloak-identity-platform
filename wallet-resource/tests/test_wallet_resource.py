import hashlib
import time
from dataclasses import replace
from threading import Barrier, Thread

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.auth import PermissionDeniedError
from app.config import Settings, get_settings
from app.main import app, get_task_store
from app.tasks import TaskStore
from app.wallets import find_wallet, wallet_digest

ISSUER = "http://localhost:8080/realms/agent-auth-platform"
AGENT_CLIENT_ID = "assistant-agent"
AGENT_ROLE = "ai-agent"
DELEGATED_CLIENT_ID = "agent-gateway-api"
WALLET_AUDIENCE = "wallet-resource-api"
WALLET_SCOPE = "wallet:balance:read"
USER_SUB = "user-1"
WALLET_ID = f"wallet-{wallet_digest(USER_SUB)}-main"
SAVINGS_WALLET_ID = f"wallet-{wallet_digest(USER_SUB)}-savings"
OTHER_WALLET_ID = f"wallet-{wallet_digest('user-2')}-main"
DELEGATED_SCOPES = f"openid profile {WALLET_SCOPE}"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

SETTINGS = Settings(
    issuer=ISSUER,
    jwks_url=f"{ISSUER}/protocol/openid-connect/certs",
)


def make_agent_token(
    *,
    roles=(AGENT_ROLE,),
    omit=(),
    key=PRIVATE_KEY,
    **overrides,
):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": "service-account-assistant-agent",
        "azp": AGENT_CLIENT_ID,
        "aud": [WALLET_AUDIENCE],
        "typ": "Bearer",
        "iat": now,
        "exp": now + 300,
        "realm_access": {"roles": list(roles)},
    }
    claims.update(overrides)
    for claim in omit:
        claims.pop(claim, None)
    return jwt.encode(claims, key, algorithm="RS256")


def make_delegated_token(
    *,
    sub=USER_SUB,
    scope=DELEGATED_SCOPES,
    omit=(),
    key=PRIVATE_KEY,
    **overrides,
):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": sub,
        "azp": DELEGATED_CLIENT_ID,
        "aud": [WALLET_AUDIENCE],
        "typ": "Bearer",
        "iat": now,
        "exp": now + 120,
        "scope": scope,
    }
    claims.update(overrides)
    for claim in omit:
        claims.pop(claim, None)
    return jwt.encode(claims, key, algorithm="RS256")


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def delegated_header(token):
    return {"X-Delegated-Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def task_store(monkeypatch):
    monkeypatch.setattr(auth, "_signing_key", lambda token, jwks_url: PUBLIC_KEY)
    store = TaskStore()
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    app.dependency_overrides[get_task_store] = lambda: store
    yield store
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def create_task(
    client,
    *,
    delegated_token=None,
    wallet_id=WALLET_ID,
    operation="get_wallet_balance",
):
    token = delegated_token or make_delegated_token()
    return client.post(
        "/internal/tasks",
        json={"wallet_id": wallet_id, "operation": operation},
        headers=bearer(token),
    )


def create_task_id(client, **kwargs):
    response = create_task(client, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()["task_id"]


def post_balance(
    client,
    task_id,
    *,
    agent_token=None,
    delegated_token=None,
    wallet_id=WALLET_ID,
    operation="get_wallet_balance",
):
    headers = {**bearer(agent_token or make_agent_token())}
    headers.update(delegated_header(delegated_token or make_delegated_token()))
    return client.post(
        "/api/wallet/balance",
        json={
            "task_id": task_id,
            "wallet_id": wallet_id,
            "operation": operation,
        },
        headers=headers,
    )


def assert_no_secrets(response, *values):
    for value in values:
        assert value not in response.text


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "wallet-resource"}


def test_task_creation_requires_delegated_token(client):
    response = client.post(
        "/internal/tasks",
        json={"wallet_id": WALLET_ID, "operation": "get_wallet_balance"},
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "header_value",
    ["Basic abc", "Bearer", "Bearer   ", "token-without-scheme"],
)
def test_task_creation_rejects_malformed_delegated_header(client, header_value):
    response = client.post(
        "/internal/tasks",
        json={"wallet_id": WALLET_ID, "operation": "get_wallet_balance"},
        headers={"Authorization": header_value},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda: make_delegated_token(azp=AGENT_CLIENT_ID),
        lambda: make_delegated_token(aud=["agent-gateway-api"]),
        lambda: make_delegated_token(aud=["account"]),
        lambda: make_delegated_token(omit=("aud",)),
        lambda: make_delegated_token(exp=int(time.time()) - 10),
        lambda: make_delegated_token(typ="ID"),
        lambda: make_delegated_token(iss="http://localhost:8080/realms/other"),
        lambda: make_delegated_token(omit=("sub",)),
        lambda: make_delegated_token(key=OTHER_KEY),
        lambda: make_delegated_token(sub=""),
    ],
    ids=[
        "wrong-azp",
        "backend-audience",
        "account-audience",
        "missing-audience",
        "expired",
        "wrong-type",
        "wrong-issuer",
        "missing-subject",
        "bad-signature",
        "empty-subject",
    ],
)
def test_task_creation_rejects_invalid_delegated_tokens(client, token_factory):
    response = create_task(client, delegated_token=token_factory())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_task_creation_rejects_machine_token_as_delegated_token(client):
    response = create_task(client, delegated_token=make_agent_token())
    assert response.status_code == 401


def test_task_creation_rejects_missing_wallet_scope(client):
    response = create_task(
        client, delegated_token=make_delegated_token(scope="openid profile")
    )
    assert response.status_code == 403
    assert (
        response.json()["detail"]
        == "Delegated token is missing the required wallet scope"
    )


def test_task_creation_rejects_extra_wallet_scope(client):
    response = create_task(
        client,
        delegated_token=make_delegated_token(
            scope=f"{DELEGATED_SCOPES} wallet:transfer"
        ),
    )
    assert response.status_code == 403
    assert "unexpected wallet scopes" in response.json()["detail"]


def test_task_creation_rejects_disallowed_operation(client):
    response = create_task(client, operation="transfer")
    assert response.status_code == 403
    assert response.json()["detail"] == "Operation is not allowed"


@pytest.mark.parametrize("wallet_id", [OTHER_WALLET_ID, "unknown-wallet"])
def test_task_creation_rejects_unowned_wallet(client, wallet_id):
    response = create_task(client, wallet_id=wallet_id)
    assert response.status_code == 403
    assert response.json()["detail"] == "Wallet is not owned by the delegated user"


def test_task_creation_returns_single_use_grant_without_credentials(
    client, task_store
):
    delegated_token = make_delegated_token()
    before = time.time()
    response = create_task(client, delegated_token=delegated_token)
    after = time.time()
    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["task_id"], str) and len(body["task_id"]) >= 24
    assert body["wallet_id"] == WALLET_ID
    assert body["operation"] == "get_wallet_balance"
    assert body["scope"] == WALLET_SCOPE
    assert body["agent_client_id"] == AGENT_CLIENT_ID
    assert before < body["expires_at"] <= after + SETTINGS.task_ttl_seconds + 1
    token_hash = hashlib.sha256(delegated_token.encode("utf-8")).hexdigest()
    assert_no_secrets(response, delegated_token, token_hash)
    second = create_task(client, delegated_token=delegated_token)
    assert second.status_code == 201
    assert second.json()["task_id"] != body["task_id"]


def test_task_expiry_is_capped_by_delegated_token_expiry(client):
    exp = int(time.time()) + 5
    before = time.time()
    response = create_task(
        client, delegated_token=make_delegated_token(exp=exp)
    )
    assert response.status_code == 201
    expires_at = response.json()["expires_at"]
    assert before < expires_at <= float(exp)
    assert expires_at <= before + SETTINGS.task_ttl_seconds


def test_balance_requires_machine_token(client):
    task_id = create_task_id(client)
    delegated_token = make_delegated_token()
    response = client.post(
        "/api/wallet/balance",
        json={
            "task_id": task_id,
            "wallet_id": WALLET_ID,
            "operation": "get_wallet_balance",
        },
        headers=delegated_header(delegated_token),
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert post_balance(client, task_id, delegated_token=delegated_token).status_code == 200


@pytest.mark.parametrize(
    "header_value",
    ["Basic abc", "Bearer", "Bearer   ", "token-without-scheme"],
)
def test_balance_rejects_malformed_machine_header(client, header_value):
    task_id = create_task_id(client)
    headers = delegated_header(make_delegated_token())
    headers["Authorization"] = header_value
    response = client.post(
        "/api/wallet/balance",
        json={
            "task_id": task_id,
            "wallet_id": WALLET_ID,
            "operation": "get_wallet_balance",
        },
        headers=headers,
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda: make_agent_token(azp=DELEGATED_CLIENT_ID),
        lambda: make_agent_token(aud=["agent-gateway-api"]),
        lambda: make_agent_token(omit=("aud",)),
        lambda: make_agent_token(exp=int(time.time()) - 10),
        lambda: make_agent_token(typ="ID"),
        lambda: make_agent_token(iss="http://localhost:8080/realms/other"),
        lambda: make_agent_token(key=OTHER_KEY),
        lambda: make_agent_token(aud=[WALLET_AUDIENCE, "other-api"], key=OTHER_KEY),
    ],
    ids=[
        "wrong-azp",
        "wrong-audience",
        "missing-audience",
        "expired",
        "wrong-type",
        "wrong-issuer",
        "bad-signature",
        "tampered-signature",
    ],
)
def test_balance_rejects_invalid_machine_tokens(client, token_factory):
    task_id = create_task_id(client)
    response = post_balance(
        client, task_id, agent_token=token_factory()
    )
    assert response.status_code == 401


@pytest.mark.parametrize("roles", [(), ("manager",), ("employee", "manager")])
def test_balance_requires_agent_service_role(client, roles):
    task_id = create_task_id(client)
    response = post_balance(
        client, task_id, agent_token=make_agent_token(roles=roles)
    )
    assert response.status_code == 403
    assert (
        response.json()["detail"]
        == "Agent does not have the required service permission"
    )


def test_machine_only_balance_access_is_rejected_and_does_not_consume_task(client):
    task_id = create_task_id(client)
    response = client.post(
        "/api/wallet/balance",
        json={
            "task_id": task_id,
            "wallet_id": WALLET_ID,
            "operation": "get_wallet_balance",
        },
        headers=bearer(make_agent_token()),
    )
    assert response.status_code == 401
    assert post_balance(client, task_id).status_code == 200


def test_balance_requires_delegated_token_header(client):
    task_id = create_task_id(client)
    response = client.post(
        "/api/wallet/balance",
        json={
            "task_id": task_id,
            "wallet_id": WALLET_ID,
            "operation": "get_wallet_balance",
        },
        headers=bearer(make_agent_token()),
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "delegated_header_value",
    [
        "Basic abc",
        "Bearer",
        "Bearer   ",
        "delegated-token-without-scheme",
        "Bearer machine-token-as-delegated",
    ],
)
def test_balance_rejects_malformed_delegated_header(
    client, delegated_header_value
):
    task_id = create_task_id(client)
    headers = bearer(make_agent_token())
    headers["X-Delegated-Authorization"] = delegated_header_value
    response = client.post(
        "/api/wallet/balance",
        json={
            "task_id": task_id,
            "wallet_id": WALLET_ID,
            "operation": "get_wallet_balance",
        },
        headers=headers,
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda: make_delegated_token(azp=AGENT_CLIENT_ID),
        lambda: make_delegated_token(aud=["agent-gateway-api"]),
        lambda: make_delegated_token(exp=int(time.time()) - 10),
        lambda: make_delegated_token(typ="ID"),
        lambda: make_delegated_token(iss="http://localhost:8080/realms/other"),
        lambda: make_delegated_token(key=OTHER_KEY),
        lambda: make_delegated_token(aud=[WALLET_AUDIENCE, "other-api"], key=OTHER_KEY),
    ],
    ids=[
        "wrong-azp",
        "wrong-audience",
        "expired",
        "wrong-type",
        "wrong-issuer",
        "bad-signature",
        "tampered-signature",
    ],
)
def test_balance_rejects_invalid_delegated_tokens(client, token_factory):
    token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=token)
    response = post_balance(
        client, task_id, delegated_token=token_factory()
    )
    assert response.status_code == 401


def test_balance_rejects_delegated_token_as_machine_token(client):
    token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=token)
    response = post_balance(client, task_id, agent_token=token)
    assert response.status_code == 401


def test_balance_rejects_missing_or_extra_wallet_scope(client):
    task_id = create_task_id(client)
    missing = post_balance(
        client, task_id, delegated_token=make_delegated_token(scope="openid")
    )
    assert missing.status_code == 403
    assert "missing the required wallet scope" in missing.json()["detail"]
    extra = post_balance(
        client,
        task_id,
        delegated_token=make_delegated_token(
            scope=f"{DELEGATED_SCOPES} wallet:transfer"
        ),
    )
    assert extra.status_code == 403
    assert "unexpected wallet scopes" in extra.json()["detail"]


def test_balance_rejects_disallowed_operation(client):
    task_id = create_task_id(client)
    response = post_balance(client, task_id, operation="transfer")
    assert response.status_code == 403
    assert response.json()["detail"] == "Operation is not allowed"


def test_balance_enforces_independent_wallet_ownership_without_consuming_task(
    client,
):
    token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=token)
    other_user_token = make_delegated_token(sub="user-2")
    denied = post_balance(client, task_id, delegated_token=other_user_token)
    assert denied.status_code == 403
    assert denied.json()["detail"] == "Wallet is not owned by the delegated user"
    assert post_balance(client, task_id, delegated_token=token).status_code == 200


def test_balance_rejects_unknown_task(client):
    response = post_balance(client, "unknown-task-id")
    assert response.status_code == 403
    assert "unavailable or already consumed" in response.json()["detail"]


def test_balance_rejects_task_for_different_delegated_token(client):
    token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=token)
    different_token = make_delegated_token(jti="different-token")
    denied = post_balance(client, task_id, delegated_token=different_token)
    assert denied.status_code == 403
    assert "does not match" in denied.json()["detail"]
    assert post_balance(client, task_id, delegated_token=token).status_code == 200


def test_balance_rejects_task_for_different_wallet_without_consuming_task(client):
    token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=token)
    denied = post_balance(
        client, task_id, delegated_token=token, wallet_id=SAVINGS_WALLET_ID
    )
    assert denied.status_code == 403
    assert "does not match" in denied.json()["detail"]
    assert post_balance(client, task_id, delegated_token=token).status_code == 200


def test_balance_succeeds_once_and_rejects_replay(client):
    agent_token = make_agent_token()
    delegated_token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=delegated_token)
    response = post_balance(
        client,
        task_id,
        agent_token=agent_token,
        delegated_token=delegated_token,
    )
    assert response.status_code == 200, response.text
    wallet = find_wallet(USER_SUB, WALLET_ID)
    assert response.json() == {
        "status": "completed",
        "task_id": task_id,
        "operation": "get_wallet_balance",
        "wallet": wallet.to_dict(include_balance=True),
        "authorization": {
            "delegated_user_sub": USER_SUB,
            "delegated_client_id": DELEGATED_CLIENT_ID,
            "delegated_audience": WALLET_AUDIENCE,
            "scope": WALLET_SCOPE,
            "task_status": "consumed",
            "agent_client_id": AGENT_CLIENT_ID,
            "agent_role_verified": True,
            "single_use": True,
        },
    }
    assert_no_secrets(
        response,
        agent_token,
        delegated_token,
        hashlib.sha256(delegated_token.encode("utf-8")).hexdigest(),
    )
    replay = post_balance(
        client,
        task_id,
        agent_token=agent_token,
        delegated_token=delegated_token,
    )
    assert replay.status_code == 403
    assert "unavailable or already consumed" in replay.json()["detail"]


def test_balance_rejects_expired_task(client, monkeypatch):
    short_settings = replace(SETTINGS, task_ttl_seconds=0.05)
    app.dependency_overrides[get_settings] = lambda: short_settings
    token = make_delegated_token()
    task_id = create_task_id(client, delegated_token=token)
    time.sleep(0.08)
    response = post_balance(client, task_id, delegated_token=token)
    assert response.status_code == 403


def test_store_consume_binds_all_fields_and_single_use():
    store = TaskStore()
    token_hash = hashlib.sha256(b"delegated-token").hexdigest()
    task = store.create(
        user_sub=USER_SUB,
        wallet_id=WALLET_ID,
        operation="get_wallet_balance",
        scope=WALLET_SCOPE,
        agent_client_id=AGENT_CLIENT_ID,
        delegated_client_id=DELEGATED_CLIENT_ID,
        token_hash=token_hash,
        ttl_seconds=60,
        token_expires_at=1060,
        now=1000,
    )
    assert task.expires_at == 1060
    base = {
        "task_id": task.task_id,
        "token_hash": token_hash,
        "user_sub": USER_SUB,
        "wallet_id": WALLET_ID,
        "operation": "get_wallet_balance",
        "scope": WALLET_SCOPE,
        "agent_client_id": AGENT_CLIENT_ID,
        "delegated_client_id": DELEGATED_CLIENT_ID,
    }
    for field, value in {
        "task_id": "other-task",
        "token_hash": "wrong-hash",
        "user_sub": "user-2",
        "wallet_id": SAVINGS_WALLET_ID,
        "operation": "transfer",
        "scope": "wallet:other",
        "agent_client_id": "other-agent",
        "delegated_client_id": "other-client",
    }.items():
        with pytest.raises(PermissionDeniedError):
            store.consume(**(base | {field: value}), now=1001)
    consumed = store.consume(**base, now=1001)
    assert consumed.task_id == task.task_id
    assert consumed.consumed is True
    with pytest.raises(PermissionDeniedError):
        store.consume(**base, now=1002)


def test_store_task_expiry_uses_minimum_and_prunes_expired_tasks():
    store = TaskStore()
    token_hash = hashlib.sha256(b"delegated-token").hexdigest()
    base = {
        "user_sub": USER_SUB,
        "wallet_id": WALLET_ID,
        "operation": "get_wallet_balance",
        "scope": WALLET_SCOPE,
        "agent_client_id": AGENT_CLIENT_ID,
        "delegated_client_id": DELEGATED_CLIENT_ID,
        "token_hash": token_hash,
        "ttl_seconds": 60,
    }
    with pytest.raises(PermissionDeniedError):
        store.create(**base, token_expires_at=1000, now=1000)
    capped = store.create(**base, token_expires_at=1030, now=1000)
    assert capped.expires_at == 1030
    unlimited = store.create(**base, token_expires_at=5000, now=1000)
    assert unlimited.expires_at == 1060
    with pytest.raises(PermissionDeniedError):
        store.consume(
            task_id=capped.task_id,
            token_hash=token_hash,
            user_sub=USER_SUB,
            wallet_id=WALLET_ID,
            operation="get_wallet_balance",
            scope=WALLET_SCOPE,
            agent_client_id=AGENT_CLIENT_ID,
            delegated_client_id=DELEGATED_CLIENT_ID,
            now=1030,
        )
    store.create(**base, token_expires_at=5000, now=2000)
    with pytest.raises(PermissionDeniedError):
        store.consume(
            task_id=unlimited.task_id,
            token_hash=token_hash,
            user_sub=USER_SUB,
            wallet_id=WALLET_ID,
            operation="get_wallet_balance",
            scope=WALLET_SCOPE,
            agent_client_id=AGENT_CLIENT_ID,
            delegated_client_id=DELEGATED_CLIENT_ID,
            now=2000,
        )


def test_store_allows_exactly_one_concurrent_consumption():
    store = TaskStore()
    token_hash = hashlib.sha256(b"delegated-token").hexdigest()
    task = store.create(
        user_sub=USER_SUB,
        wallet_id=WALLET_ID,
        operation="get_wallet_balance",
        scope=WALLET_SCOPE,
        agent_client_id=AGENT_CLIENT_ID,
        delegated_client_id=DELEGATED_CLIENT_ID,
        token_hash=token_hash,
        ttl_seconds=60,
        token_expires_at=1060,
        now=1000,
    )
    barrier = Barrier(8)
    outcomes = []
    errors = []

    def worker():
        barrier.wait()
        try:
            outcomes.append(
                store.consume(
                    task_id=task.task_id,
                    token_hash=token_hash,
                    user_sub=USER_SUB,
                    wallet_id=WALLET_ID,
                    operation="get_wallet_balance",
                    scope=WALLET_SCOPE,
                    agent_client_id=AGENT_CLIENT_ID,
                    delegated_client_id=DELEGATED_CLIENT_ID,
                    now=1001,
                ).task_id
            )
        except PermissionDeniedError as exc:
            errors.append(str(exc))

    threads = [Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes == [task.task_id]
    assert len(errors) == 7


def test_settings_reads_environment_and_validates(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_ISSUER", f"{ISSUER}/")
    monkeypatch.setenv("KEYCLOAK_AGENT_CLIENT_ID", AGENT_CLIENT_ID)
    monkeypatch.setenv("KEYCLOAK_AGENT_ROLE", AGENT_ROLE)
    monkeypatch.setenv("BACKEND_CLIENT_ID", DELEGATED_CLIENT_ID)
    monkeypatch.setenv("WALLET_AUDIENCE", WALLET_AUDIENCE)
    monkeypatch.setenv("WALLET_SCOPE", WALLET_SCOPE)
    monkeypatch.setenv("WALLET_TASK_TTL_SECONDS", "30")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.issuer == ISSUER
    assert settings.jwks_url == f"{ISSUER}/protocol/openid-connect/certs"
    assert settings.task_ttl_seconds == 30.0
    assert settings.delegated_client_id == DELEGATED_CLIENT_ID
    monkeypatch.setenv("WALLET_TASK_TTL_SECONDS", "0")
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        get_settings()
    monkeypatch.setenv("WALLET_TASK_TTL_SECONDS", "301")
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        get_settings()
    get_settings.cache_clear()
