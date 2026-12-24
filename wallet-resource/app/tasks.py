import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field

from .auth import PermissionDeniedError


@dataclass
class WalletTask:
    task_id: str
    user_sub: str
    wallet_id: str
    operation: str
    scope: str
    agent_client_id: str
    delegated_client_id: str
    token_hash: str = field(repr=False)
    created_at: float
    expires_at: float
    consumed: bool = False

    def to_grant(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "wallet_id": self.wallet_id,
            "operation": self.operation,
            "scope": self.scope,
            "agent_client_id": self.agent_client_id,
            "expires_at": self.expires_at,
        }


class TaskStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, WalletTask] = {}

    def create(
        self,
        *,
        user_sub: str,
        wallet_id: str,
        operation: str,
        scope: str,
        agent_client_id: str,
        delegated_client_id: str,
        token_hash: str,
        ttl_seconds: float,
        token_expires_at: float,
        now: float | None = None,
    ) -> WalletTask:
        created_at = time.time() if now is None else now
        expires_at = min(created_at + ttl_seconds, token_expires_at)
        if expires_at <= created_at:
            raise PermissionDeniedError("Delegated authorization has expired")
        task = WalletTask(
            task_id=secrets.token_urlsafe(24),
            user_sub=user_sub,
            wallet_id=wallet_id,
            operation=operation,
            scope=scope,
            agent_client_id=agent_client_id,
            delegated_client_id=delegated_client_id,
            token_hash=token_hash,
            created_at=created_at,
            expires_at=expires_at,
        )
        with self._lock:
            self._prune(created_at)
            self._tasks[task.task_id] = task
        return task

    def consume(
        self,
        *,
        task_id: str,
        token_hash: str,
        user_sub: str,
        wallet_id: str,
        operation: str,
        scope: str,
        agent_client_id: str,
        delegated_client_id: str,
        now: float | None = None,
    ) -> WalletTask:
        consumed_at = time.time() if now is None else now
        with self._lock:
            self._prune(consumed_at)
            task = self._tasks.get(task_id)
            if task is None or task.consumed:
                raise PermissionDeniedError(
                    "Delegated task is unavailable or already consumed"
                )
            if (
                not hmac.compare_digest(task.token_hash, token_hash)
                or task.user_sub != user_sub
                or task.wallet_id != wallet_id
                or task.operation != operation
                or task.scope != scope
                or task.agent_client_id != agent_client_id
                or task.delegated_client_id != delegated_client_id
            ):
                raise PermissionDeniedError(
                    "Delegated task authorization does not match the request"
                )
            task.consumed = True
            return task

    def _prune(self, now: float) -> None:
        expired = [
            task_id
            for task_id, task in self._tasks.items()
            if task.expires_at <= now
        ]
        for task_id in expired:
            del self._tasks[task_id]

    def clear(self) -> None:
        with self._lock:
            self._tasks.clear()
