import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from port_ocean.bootstrap import create_default_app
from port_ocean.context import ocean as ocean_context_module
from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.integration_definitions.publisher import PublishResult
from port_ocean.ocean import Ocean
from port_ocean.utils import signal as signal_module
from port_ocean.utils.signal import SignalHandler
from werkzeug.local import LocalStack

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FAKE_INTEGRATION = _REPO_ROOT / "integrations" / "fake-integration"
_PORT_CONFIG = {"client_id": "test-client", "client_secret": "test-secret"}


@pytest.fixture(autouse=True)
def reset_port_ocean_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocean_context_module, "_port_ocean", PortOceanContext(None))


@pytest.fixture(autouse=True)
def fresh_signal_handler(monkeypatch: pytest.MonkeyPatch) -> SignalHandler:
    handler = SignalHandler()
    stack: LocalStack[SignalHandler] = LocalStack()
    stack.push(handler)
    monkeypatch.setattr(signal_module, "_signal_handler", stack)
    return handler


def _app(definitions_publish: dict[str, str] | None = None) -> Ocean:
    config: dict[str, object] = {"port": _PORT_CONFIG}
    if definitions_publish is not None:
        config["definitions_publish"] = definitions_publish
    with patch("port_ocean.bootstrap.get_integration_class", return_value=None):
        app = create_default_app(str(_FAKE_INTEGRATION), config_override=config)
    assert isinstance(app, Ocean)
    return app


async def test_mode_off_does_not_start_a_publish_task() -> None:
    # Arrange
    app = _app()

    # Act
    with patch("port_ocean.ocean.DefinitionPublisher") as publisher:
        app._start_definitions_publish()

    # Assert
    assert app._definitions_publish_task is None
    publisher.assert_not_called()


async def test_mode_without_api_url_does_not_start_a_publish_task() -> None:
    # Arrange
    app = _app({"mode": "dev"})

    # Act
    with patch("port_ocean.ocean.DefinitionPublisher") as publisher:
        app._start_definitions_publish()

    # Assert
    assert app._definitions_publish_task is None
    publisher.assert_not_called()


async def test_dev_mode_publishes_in_the_background() -> None:
    # Arrange
    app = _app({"mode": "dev", "api_url": "http://fake"})

    # Act
    with patch("port_ocean.ocean.DefinitionPublisher") as publisher:
        publisher.return_value.publish_all = AsyncMock(return_value=PublishResult())
        app._start_definitions_publish()
        assert app._definitions_publish_task is not None
        await app._definitions_publish_task

    # Assert
    publisher.return_value.publish_all.assert_awaited_once()


async def test_publish_failure_is_swallowed() -> None:
    # Arrange
    app = _app({"mode": "dev", "api_url": "http://fake"})

    # Act
    with patch("port_ocean.ocean.DefinitionPublisher") as publisher:
        publisher.return_value.publish_all = AsyncMock(side_effect=RuntimeError("x"))
        app._start_definitions_publish()
        assert app._definitions_publish_task is not None
        await app._definitions_publish_task

    # Assert
    assert app._definitions_publish_task.exception() is None


async def test_stop_cancels_a_running_publish_task() -> None:
    # Arrange
    app = _app({"mode": "dev", "api_url": "http://fake"})

    async def never_finishes(*_: object) -> PublishResult:
        await asyncio.sleep(60)
        return PublishResult()

    # Act
    with patch("port_ocean.ocean.DefinitionPublisher") as publisher:
        publisher.return_value.publish_all = never_finishes
        app._start_definitions_publish()
        await asyncio.sleep(0)
        await app._stop_definitions_publish()

    # Assert
    assert app._definitions_publish_task is None
