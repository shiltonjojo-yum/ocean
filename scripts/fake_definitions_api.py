"""Fake definitions API for trying out runtime publishing locally.

    uvicorn scripts.fake_definitions_api:app --port 8099
    OCEAN__DEFINITIONS_PUBLISH__MODE=dev \
    OCEAN__DEFINITIONS_PUBLISH__API_URL=http://localhost:8099 ocean sail ...

Every PUT is printed and kept in memory; GET /integration/<type>/port-app-config/schema
answers 200 once any definition of that type and version was published, else 404.
"""

from typing import Any

from fastapi import FastAPI, HTTPException

app = FastAPI()
published: dict[tuple[str, str, str], dict[str, Any]] = {}


@app.put("/integration/{integration_type}/definitions/{definition_type}")
async def put_definition(
    integration_type: str, definition_type: str, body: dict[str, Any]
) -> dict[str, str]:
    published[(integration_type, body["version"], definition_type)] = body
    print(f"PUT {integration_type}@{body['version']} {definition_type}")
    return {"status": "ok"}


@app.get("/integration/{integration_type}/port-app-config/schema")
async def catalog_probe(integration_type: str, version: str) -> dict[str, bool]:
    if not any(key[:2] == (integration_type, version) for key in published):
        raise HTTPException(status_code=404)
    return {"ok": True}


@app.get("/published")
async def list_published() -> list[str]:
    return [f"{t}@{v} {d}" for t, v, d in published]
