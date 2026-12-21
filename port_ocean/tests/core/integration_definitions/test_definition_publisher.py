from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from port_ocean.config.settings import DefinitionsPublishSettings
from port_ocean.core.integration_definitions.api_client import (
    DefinitionsApiClient,
    DefinitionsApiError,
)
from port_ocean.core.integration_definitions.publisher import DefinitionPublisher
from port_ocean.core.integration_definitions.registry import (
    IntegrationDefinitionSpec,
)
from port_ocean.core.integrations.base import BaseIntegration


def _registry(
    **builders: Any,
) -> dict[str, IntegrationDefinitionSpec]:
    return {
        name: IntegrationDefinitionSpec(name, f"{name}.json", build)
        for name, build in builders.items()
    }


def _settings(**overrides: Any) -> DefinitionsPublishSettings:
    values: dict[str, Any] = {
        "mode": "dev",
        "api_url": "http://fake",
        "max_attempts": 3,
        "initial_backoff_seconds": 1.0,
    }
    return DefinitionsPublishSettings(**{**values, **overrides})


def _api(first_party: bool | None = False) -> MagicMock:
    api = MagicMock(spec=DefinitionsApiClient)
    api.is_first_party = AsyncMock(return_value=first_party)
    api.put_definition = AsyncMock()
    return api


def _publisher(
    settings: DefinitionsPublishSettings,
    api: MagicMock,
    registry: dict[str, IntegrationDefinitionSpec] | None = None,
    sleeps: list[float] | None = None,
) -> DefinitionPublisher:
    async def sleep(seconds: float) -> None:
        if sleeps is not None:
            sleeps.append(seconds)

    return DefinitionPublisher(
        settings,
        api,
        sleep=sleep,
        registry=registry or _registry(a=lambda *_: {"a": 1}, b=lambda *_: {"b": 1}),
    )


async def _publish(publisher: DefinitionPublisher) -> Any:
    return await publisher.publish_all(BaseIntegration, Path("."), "demo", "1.0.0")


def test_settings_default_to_off() -> None:
    # Act / Assert
    settings = DefinitionsPublishSettings()
    assert settings.mode == "off"
    assert settings.api_url is None


def test_settings_reject_unknown_mode() -> None:
    # Act / Assert
    with pytest.raises(ValueError):
        DefinitionsPublishSettings(mode="always")  # type: ignore[arg-type]


async def test_off_mode_publishes_nothing_and_does_not_probe() -> None:
    # Arrange
    api = _api()

    # Act
    result = await _publish(_publisher(_settings(mode="off"), api))

    # Assert
    assert result.skipped_reason == "mode is off"
    api.is_first_party.assert_not_called()
    api.put_definition.assert_not_called()


async def test_dev_mode_publishes_without_probing() -> None:
    # Arrange
    api = _api()

    # Act
    result = await _publish(_publisher(_settings(mode="dev"), api))

    # Assert
    assert result.published == ["a", "b"]
    api.is_first_party.assert_not_called()
    api.put_definition.assert_any_await("demo", "a", "1.0.0", {"a": 1})


@pytest.mark.parametrize(
    ("first_party", "reason"),
    [(True, "first-party integration"), (None, "first-party check failed")],
)
async def test_auto_mode_skips_when_first_party_or_unknown(
    first_party: bool | None, reason: str
) -> None:
    # Arrange
    api = _api(first_party)

    # Act
    result = await _publish(_publisher(_settings(mode="auto"), api))

    # Assert
    assert result.skipped_reason == reason
    api.put_definition.assert_not_called()


async def test_auto_mode_publishes_when_not_first_party() -> None:
    # Arrange
    api = _api(False)

    # Act
    result = await _publish(_publisher(_settings(mode="auto"), api))

    # Assert
    assert result.skipped_reason is None
    assert result.published == ["a", "b"]


async def test_definition_with_nothing_to_publish_is_not_sent() -> None:
    # Arrange
    api = _api()
    publisher = _publisher(
        _settings(),
        api,
        _registry(a=lambda *_: {"a": 1}, none=lambda *_: None),
    )

    # Act
    result = await _publish(publisher)

    # Assert
    assert result.published == ["a"]
    assert api.put_definition.await_count == 1


async def test_retries_server_errors_with_backoff_then_succeeds() -> None:
    # Arrange
    api = _api()
    api.put_definition.side_effect = [
        DefinitionsApiError("500", retryable=True),
        DefinitionsApiError("500", retryable=True),
        None,
    ]
    sleeps: list[float] = []
    publisher = _publisher(
        _settings(), api, _registry(a=lambda *_: {"a": 1}), sleeps=sleeps
    )

    # Act
    result = await _publish(publisher)

    # Assert
    assert result.published == ["a"]
    assert api.put_definition.await_count == 3
    assert sleeps == [1.0, 2.0]


async def test_gives_up_after_max_attempts_and_continues_with_the_next() -> None:
    # Arrange
    api = _api()
    api.put_definition.side_effect = lambda _t, definition, *_: (
        (_ for _ in ()).throw(DefinitionsApiError("500", retryable=True))
        if definition == "a"
        else None
    )

    # Act
    result = await _publish(_publisher(_settings(), api))

    # Assert
    assert result.failed == ["a"]
    assert result.published == ["b"]
    assert api.put_definition.await_count == 3 + 1


async def test_client_errors_are_not_retried() -> None:
    # Arrange
    api = _api()
    api.put_definition.side_effect = DefinitionsApiError("400", retryable=False)
    publisher = _publisher(_settings(), api, _registry(a=lambda *_: {"a": 1}))

    # Act
    result = await _publish(publisher)

    # Assert
    assert result.failed == ["a"]
    assert api.put_definition.await_count == 1


async def test_a_failing_builder_does_not_stop_the_others() -> None:
    # Arrange
    def broken(*_: Any) -> dict[str, Any]:
        raise RuntimeError("bad")

    api = _api()
    publisher = _publisher(
        _settings(), api, _registry(broken=broken, ok=lambda *_: {"ok": 1})
    )

    # Act
    result = await _publish(publisher)

    # Assert
    assert result.failed == ["broken"]
    assert result.published == ["ok"]
