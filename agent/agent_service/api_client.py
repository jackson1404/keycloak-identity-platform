from dataclasses import dataclass
from typing import Any

import httpx

from .token_provider import TokenProvider


@dataclass(frozen=True)
class AgentApiResult:
    status_code: int
    body: Any


class AgentApiClient:
    def __init__(
        self,
        *,
        api_url: str,
        tokens: TokenProvider,
        http_client: httpx.Client,
    ) -> None:
        self._api_url = api_url.rstrip("/")
        self._tokens = tokens
        self._http = http_client

    def get(self, path: str) -> AgentApiResult:
        return self.request("GET", path)

    def post(
        self,
        path: str,
        *,
        payload: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> AgentApiResult:
        return self.request("POST", path, payload=payload, headers=headers)

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> AgentApiResult:
        if not path.startswith("/"):
            raise ValueError("Path must start with '/'")
        for attempt in range(2):
            token = self._tokens.get_token(force_refresh=attempt == 1)
            request_headers = dict(headers or {})
            request_headers["Authorization"] = f"Bearer {token}"
            try:
                response = self._http.request(
                    method,
                    f"{self._api_url}{path}",
                    headers=request_headers,
                    json=payload if payload is not None else None,
                )
            except httpx.HTTPError as exc:
                raise RuntimeError(
                    f"API request failed: {type(exc).__name__}"
                ) from None
            if response.status_code == 401 and attempt == 0:
                self._tokens.invalidate()
                continue
            try:
                body = response.json()
            except ValueError:
                body = response.text
            return AgentApiResult(status_code=response.status_code, body=body)
        raise RuntimeError("API request retry exhausted")
