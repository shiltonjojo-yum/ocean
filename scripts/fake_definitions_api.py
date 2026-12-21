"""Fake definitions API for trying out runtime publishing locally.

    uvicorn scripts.fake_definitions_api:app --port 8099
    OCEAN__DEFINITIONS_PUBLISH__MODE=dev \
    OCEAN__DEFINITIONS_PUBLISH__API_URL=http://localhost:8099 ocean sail ...

Every PUT is printed and kept in memory; GET /integration/<type>/first-party
answers ``{"ok": true, "firstParty": false}`` unless the type is in ``first_party_types``.
"""

from typing import Any

from fastapi import FastAPI

app = FastAPI()
published: dict[tuple[str, str, str], dict[str, Any]] = {}
first_party_types: set[str] = set()


@app.put("/integration/{integration_type}/definitions/{definition_type}")
async def put_definition(
    integration_type: str, definition_type: str, body: dict[str, Any]
) -> dict[str, str]:
    published[(integration_type, body["version"], definition_type)] = body
    print(f"PUT {integration_type}@{body['version']} {definition_type}")
    return {"status": "ok"}


@app.get("/integration/{integration_type}/first-party")
async def is_first_party(integration_type: str) -> dict[str, bool]:
    return {"ok": True, "firstParty": integration_type in first_party_types}
