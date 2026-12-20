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
)
from port_ocean.core.integrations.base import BaseIntegration

Sleep = Callable[[float], Awaitable[None]]


@dataclass
class PublishResult:
    skipped_reason: str | None = None
    published: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


class DefinitionPublisher:
    def __init__(
        self,
        settings: DefinitionsPublishSettings,
        api_client: DefinitionsApiClient,
        sleep: Sleep = asyncio.sleep,
        registry: dict[str, IntegrationDefinitionSpec] = DEFINITIONS,
    ) -> None:
        self._settings = settings
        self._api_client = api_client
        self._sleep = sleep
        self._registry = registry

    async def _skip_reason(self, integration_type: str, version: str) -> str | None:
        """Why nothing should be published, or None to publish."""
        if self._settings.mode == "off":
            return "mode is off"
        if not version:
            logger.warning("Could not determine the integration version, skipping")
            return "no version"
        if self._settings.mode == "dev":
            return None
        in_catalog = await self._api_client.is_in_catalog(integration_type, version)
        if in_catalog is None:
            logger.warning(
                f"Could not tell whether {integration_type}@{version} is in the "
                "catalog, skipping definitions publishing"
            )
            return "catalog probe failed"
        return "version is in the catalog" if in_catalog else None

    async def _put_with_retry(
        self,
        integration_type: str,
        definition_type: str,
        version: str,
        content: dict[str, Any],
    ) -> bool:
        delay = self._settings.initial_backoff_seconds
        for attempt in range(1, self._settings.max_attempts + 1):
            try:
                await self._api_client.put_definition(
                    integration_type, definition_type, version, content
                )
                return True
            except DefinitionsApiError as error:
                if not error.retryable or attempt == self._settings.max_attempts:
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
        if reason := await self._skip_reason(integration_type, version):
            return PublishResult(skipped_reason=reason)

        result = PublishResult()
        for definition in self._registry.values():
            try:
                content = definition.build(integration_class, path)
            except Exception as error:
                logger.warning(
                    f"Failed to build definition '{definition.type}': {error}"
                )
                result.failed.append(definition.type)
                continue
            if content is None:
                continue
            if await self._put_with_retry(
                integration_type, definition.type, version, content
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
