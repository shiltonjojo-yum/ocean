"""HTTP client for the definitions endpoints.

The routes and the request body live only here, so when the real Port endpoint
replaces the fake one this is the single place to change.
"""

from __future__ import annotations

from typing import Any
from collections.abc import Awaitable, Callable

import httpx
from loguru import logger

from port_ocean.core.integration_definitions.registry import content_hash

HeadersProvider = Callable[[], Awaitable[dict[str, str]]]


class DefinitionsApiError(Exception):
    """A definitions API call failed. ``retryable`` is False for 4xx responses."""

    def __init__(self, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


class DefinitionsApiClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        headers_provider: HeadersProvider,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._headers_provider = headers_provider

    async def is_native(self, integration_type: str) -> bool | None:
        """Whether ``integration_type`` is a Port native integration.

        Returns the ``isNative`` boolean on 200, or None when it could not be
        determined (non-200, invalid body, or a network failure). Callers must
        not publish on None.
        """
        url = f"{self._base_url}/integration/{integration_type}/is-native"
        try:
            response = await self._client.get(
                url,
                headers=await self._headers_provider(),
            )
        except (httpx.HTTPError, OSError) as error:
            logger.warning(f"Could not check native status: {error}")
            return None
        if response.status_code != 200:
            logger.warning(
                f"Unexpected native status {response.status_code} "
                f"for {integration_type}"
            )
            return None
        try:
            payload = response.json()
        except ValueError as error:
            logger.warning(f"Invalid native response body: {error}")
            return None
        if isinstance(payload, dict) and isinstance(payload.get("isNative"), bool):
            return payload["isNative"]
        logger.warning(f"Missing boolean 'isNative' in response for {integration_type}")
        return None

    async def put_definition(
        self,
        integration_type: str,
        definition_type: str,
        version: str,
        content: dict[str, Any],
    ) -> None:
        """Publish one definition. Raises ``DefinitionsApiError`` on failure."""
        url = (
            f"{self._base_url}/integration/{integration_type}"
            f"/definitions/{definition_type}"
        )
        body = {
            "version": version,
            "contentHash": content_hash(content),
            "content": content,
        }
        try:
            response = await self._client.put(
                url, json=body, headers=await self._headers_provider()
            )
        except (httpx.HTTPError, OSError) as error:
            raise DefinitionsApiError(str(error), retryable=True) from error
        if response.is_error:
            raise DefinitionsApiError(
                f"PUT {definition_type} failed with {response.status_code}",
                retryable=response.status_code >= 500,
            )
