from typing import Any

from port_ocean.core.handlers.factory_executor.agent_links import (
    agent_links_from_entities,
)
from port_ocean.core.models import Entity


def _entity(blueprint: str, identifier: Any) -> Entity:
    return Entity(identifier=identifier, blueprint=blueprint, icon=None, title="t")


def test_links_session_and_agent_from_registered_entities() -> None:
    # Arrange
    entities = [
        _entity("_agent_session", "sess_1"),
        _entity("_agent", "agent_1"),
        _entity("claudeSession", "other"),
    ]

    # Act
    links = agent_links_from_entities(entities)

    # Assert
    assert links == {"agentSession": "sess_1", "agent": "agent_1"}


def test_returns_nothing_when_no_system_entities_were_registered() -> None:
    # Act / Assert
    assert agent_links_from_entities([]) == {}
    assert agent_links_from_entities([_entity("claudeSession", "x")]) == {}


def test_first_entity_per_blueprint_wins() -> None:
    # Act
    links = agent_links_from_entities(
        [_entity("_agent", "first"), _entity("_agent", "second")]
    )

    # Assert
    assert links == {"agent": "first"}


def test_ignores_search_query_identifiers() -> None:
    # Act
    links = agent_links_from_entities(
        [_entity("_agent", {"combinator": "and", "rules": []})]
    )

    # Assert
    assert links == {}
