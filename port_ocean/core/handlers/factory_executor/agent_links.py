"""Infer the factory agent / agent session links from what an action registered.

Whatever an executor maps to the system `_agent` / `_agent_session` blueprints is
decided by the integration's own mapping, so the run output carries the
identifiers of the entities actually registered instead of a provider convention.
"""

from collections.abc import Iterable

from port_ocean.core.models import Entity

AGENT_BLUEPRINT = "_agent"
AGENT_SESSION_BLUEPRINT = "_agent_session"

AGENT_OUTPUT_KEY = "agent"
AGENT_SESSION_OUTPUT_KEY = "agentSession"

_OUTPUT_KEY_BY_BLUEPRINT = {
    AGENT_BLUEPRINT: AGENT_OUTPUT_KEY,
    AGENT_SESSION_BLUEPRINT: AGENT_SESSION_OUTPUT_KEY,
}


def agent_links_from_entities(entities: Iterable[Entity]) -> dict[str, str]:
    """Run-output entries pointing at the registered `_agent` / `_agent_session`.

    The first entity per blueprint wins. Entities with a search-query identifier
    are ignored, as they do not name a single entity.
    """
    links: dict[str, str] = {}
    for entity in entities:
        output_key = _OUTPUT_KEY_BY_BLUEPRINT.get(entity.blueprint)
        if output_key and isinstance(entity.identifier, str):
            links.setdefault(output_key, entity.identifier)
    return links
