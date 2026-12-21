import json

import httpx
import pytest

from port_ocean.core.integration_definitions.api_client import (
    DefinitionsApiClient,
    DefinitionsApiError,
)
from port_ocean.core.integration_definitions.registry import content_hash


async def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer t"}


def _client(handler: httpx.MockTransport) -> DefinitionsApiClient:
    return DefinitionsApiClient(
        httpx.AsyncClient(transport=handler), "http://fake/v1/", _headers
    )


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"ok": True, "firstParty": True}, True),
        (200, {"ok": True, "firstParty": False}, False),
        (200, {"ok": True}, None),
        (500, None, None),
        (401, None, None),
    ],
)
async def test_is_first_party_maps_responses(
    status: int, body: dict[str, object] | None, expected: bool | None
) -> None:
    # Arrange
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (
            httpx.Response(status, json=body)
            if body is not None
            else httpx.Response(status)
        )

    client = _client(httpx.MockTransport(handler))

    # Act
    result = await client.is_first_party("demo")

    # Assert
    assert result is expected
    assert seen[0].url.path == "/v1/integration/demo/first-party"
    assert seen[0].headers["Authorization"] == "Bearer t"


async def test_is_first_party_returns_none_on_network_failure() -> None:
    # Arrange
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("boom")

    client = _client(httpx.MockTransport(handler))

    # Act / Assert
    assert await client.is_first_party("demo") is None


async def test_put_definition_sends_version_hash_and_content() -> None:
    # Arrange
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    client = _client(httpx.MockTransport(handler))
    content = {"b": 1, "a": 2}

    # Act
    await client.put_definition("demo", "actions", "1.0.0", content)

    # Assert
    assert seen[0].method == "PUT"
    assert seen[0].url.path == "/v1/integration/demo/definitions/actions"
    assert json.loads(seen[0].content) == {
        "version": "1.0.0",
        "contentHash": content_hash(content),
        "content": content,
    }


@pytest.mark.parametrize(
    ("status", "retryable"), [(500, True), (503, True), (400, False), (404, False)]
)
async def test_put_definition_flags_retryable_errors(
    status: int, retryable: bool
) -> None:
    # Arrange
    client = _client(httpx.MockTransport(lambda request: httpx.Response(status)))

    # Act
    with pytest.raises(DefinitionsApiError) as error:
        await client.put_definition("demo", "actions", "1.0.0", {})

    # Assert
    assert error.value.retryable is retryable


async def test_put_definition_treats_network_failure_as_retryable() -> None:
    # Arrange
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    client = _client(httpx.MockTransport(handler))

    # Act
    with pytest.raises(DefinitionsApiError) as error:
        await client.put_definition("demo", "actions", "1.0.0", {})

    # Assert
    assert error.value.retryable is True
