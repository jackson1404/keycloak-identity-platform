import time
from dataclasses import dataclass
from typing import Callable

import httpx


class TokenAcquisitionError(RuntimeError):
    pass


@dataclass
class _CachedToken:
    access_token: str
    refresh_at: float


class TokenProvider:
    """Client Credentials token cache. This grant has no refresh token."""

    def __init__(
        self,
        *,
        token_url: str,
        client_id: str,
        client_secret: str,
        http_client: httpx.Client,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = http_client
        self._clock = clock
        self._cached: _CachedToken | None = None
        self.acquisitions = 0

    def get_token(self, *, force_refresh: bool = False) -> str:
        now = self._clock()
        if (
            not force_refresh
            and self._cached is not None
            and now < self._cached.refresh_at
        ):
            return self._cached.access_token
        self._cached = None
        access_token, expires_in = self._acquire()
        obtained_at = self._clock()
        buffer_seconds = min(30.0, expires_in / 2)
        self._cached = _CachedToken(
            access_token=access_token,
            refresh_at=obtained_at + max(0.0, expires_in - buffer_seconds),
        )
        self.acquisitions += 1
        return access_token

    def invalidate(self) -> None:
        self._cached = None

    def _acquire(self) -> tuple[str, float]:
        try:
            response = self._http.post(
                self._token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )
        except httpx.HTTPError as exc:
            raise TokenAcquisitionError(
                f"Token request failed: {type(exc).__name__}"
            ) from None
        if response.status_code != 200:
            error = "unknown_error"
            try:
                body = response.json()
                if isinstance(body, dict) and isinstance(body.get("error"), str):
                    error = body["error"]
            except ValueError:
                pass
            raise TokenAcquisitionError(
                f"Token request rejected with HTTP {response.status_code}: {error}"
            )
        try:
            payload = response.json()
        except ValueError:
            raise TokenAcquisitionError(
                "Token endpoint returned a non-JSON response"
            ) from None
        if not isinstance(payload, dict):
            raise TokenAcquisitionError("Token endpoint returned an unexpected payload")
        access_token = payload.get("access_token")
        token_type = payload.get("token_type")
        if not isinstance(access_token, str) or not access_token:
            raise TokenAcquisitionError(
                "Token endpoint response did not include an access token"
            )
        if not isinstance(token_type, str) or token_type.lower() != "bearer":
            raise TokenAcquisitionError(
                "Token endpoint response was not a Bearer token"
            )
        try:
            expires_in = float(payload.get("expires_in"))
        except (TypeError, ValueError):
            raise TokenAcquisitionError(
                "Token endpoint response did not include expires_in"
            ) from None
        if expires_in <= 0:
            raise TokenAcquisitionError(
                "Token endpoint returned a non-positive expires_in"
            )
        return access_token, expires_in
