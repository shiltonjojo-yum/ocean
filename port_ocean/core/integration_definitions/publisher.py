"""Runtime publishing of the integration's definitions.

Failures never stop the integration: every problem is logged as a warning and
the integration keeps running.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loguru import logger

from port_ocean.config.settings import DefinitionsPublishSettings
from port_ocean.core.integration_definitions.api_client import (
    DefinitionsApiClient,
    DefinitionsApiError,
)
from port_ocean.core.integration_definitions.registry import (
    DEFINITIONS,
    IntegrationDefinitionSpec,
    build_definition,
)
from port_ocean.core.integrations.base import BaseIntegration

Sleep = Callable[[float], Awaitable[None]]


@dataclass
class PublishResult:
    skipped_reason: str | None = None
    published: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.skipped_reason is None and not self.failed


class DefinitionPublisher:
    def __init__(
        self,
        settings: DefinitionsPublishSettings,
        api_client: DefinitionsApiClient | None,
        sleep: Sleep = asyncio.sleep,
        registry: dict[str, IntegrationDefinitionSpec] | None = None,
    ) -> None:
        self._settings = settings
        self._api_client = api_client
        self._sleep = sleep
        self._registry = DEFINITIONS if registry is None else registry

    async def _should_publish(
        self, integration_type: str, version: str
    ) -> tuple[bool, str | None]:
        mode = self._settings.mode
        if mode == "off":
            return False, "mode is off"
        if self._api_client is None or not self._settings.api_url:
            logger.warning(
                "Definitions publishing is enabled but no definitions_publish.api_url "
                "is configured, skipping"
            )
            return False, "no api_url"
        if not version:
            logger.warning("Could not determine the integration version, skipping")
            return False, "no version"
        if mode == "dev":
            return True, None
        in_catalog = await self._api_client.is_in_catalog(integration_type, version)
        if in_catalog is None:
            logger.warning(
                f"Could not tell whether {integration_type}@{version} is in the "
                "catalog, skipping definitions publishing"
            )
            return False, "catalog probe failed"
        if in_catalog:
            return False, "version is in the catalog"
        return True, None

    async def _put_with_retry(
        self,
        api_client: DefinitionsApiClient,
        integration_type: str,
        definition_type: str,
        version: str,
        content: dict[str, Any],
    ) -> bool:
        attempts = max(1, self._settings.max_attempts)
        delay = self._settings.initial_backoff_seconds
        for attempt in range(1, attempts + 1):
            try:
                await api_client.put_definition(
                    integration_type, definition_type, version, content
                )
                return True
            except DefinitionsApiError as error:
                if not error.retryable or attempt == attempts:
                    logger.warning(
                        f"Failed to publish definition '{definition_type}' "
                        f"after {attempt} attempt(s): {error}"
                    )
                    return False
                logger.debug(
                    f"Publishing '{definition_type}' failed ({error}), "
                    f"retrying in {delay}s"
                )
                await self._sleep(delay)
                delay *= 2
        return False

    async def publish_all(
        self,
        integration_class: type[BaseIntegration],
        path: Path,
        integration_type: str,
        version: str,
    ) -> PublishResult:
        should_publish, reason = await self._should_publish(integration_type, version)
        if not should_publish:
            return PublishResult(skipped_reason=reason)
        assert self._api_client is not None

        result = PublishResult()
        for definition in self._registry.values():
            try:
                content = build_definition(definition, integration_class, path)
            except Exception as error:
                logger.warning(
                    f"Failed to build definition '{definition.type}': {error}"
                )
                result.failed.append(definition.type)
                continue
            if content is None:
                continue
            if await self._put_with_retry(
                self._api_client, integration_type, definition.type, version, content
            ):
                result.published.append(definition.type)
            else:
                result.failed.append(definition.type)
        logger.info(
            "Definitions publishing finished",
            published=result.published,
            failed=result.failed,
        )
        return result
