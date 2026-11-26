"""Verify blueprint schema 1.1 through the real HTTP API and PostgreSQL.

This is the API/DB-level companion to the headless spike. It creates a project,
runs planning, reads the blueprint back over HTTP, then reads the persisted
blueprint JSON and module rows directly from PostgreSQL.

Usage:
    REFORGE_BLUEPRINT_URL=http://127.0.0.1:8001 \
    REFORGE_BLUEPRINT_DATABASE_URL=postgresql+asyncpg://... \
    uv run python scripts/verify_blueprint_api.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from reforge_blueprint_schema import CompositionStrategy

BASE = os.environ.get("REFORGE_BLUEPRINT_URL", "http://127.0.0.1:8001")
DATABASE_URL = os.environ.get(
    "REFORGE_BLUEPRINT_DATABASE_URL",
    "postgresql+asyncpg://reforge:reforge@127.0.0.1:55432/reforge",
)
STRATEGIES = {strategy.value for strategy in CompositionStrategy}


def fail(message: str) -> int:
    print(f"BLUEPRINT VALIDATION FAILED: {message}")
    return 1


async def read_database(blueprint_id: str) -> dict[str, Any]:
    engine = create_async_engine(DATABASE_URL)
    try:
        async with engine.connect() as connection:
            version = (
                await connection.execute(
                    text(
                        "select project_id, schema_version, document "
                        "from blueprint_versions where id = :id"
                    ),
                    {"id": blueprint_id},
                )
            ).mappings().one()
            modules = (
                await connection.execute(
                    text(
                        "select key, composition_strategy from modules "
                        "where blueprint_version_id = :id order by key"
                    ),
                    {"id": blueprint_id},
                )
            ).mappings().all()
            return {
                "project_id": version["project_id"],
                "schema_version": version["schema_version"],
                "document": version["document"],
                "modules": [dict(row) for row in modules],
            }
    finally:
        await engine.dispose()


def main() -> int:
    email = f"blueprint-verify-{int(time.time())}@example.com"
    password = "blueprint-verify-password-1"
    with httpx.Client(base_url=BASE, timeout=300.0) as client:
        register = client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "display_name": "Blueprint Verify"},
        )
        if register.status_code != 201:
            return fail(f"register returned {register.status_code}: {register.text}")

        project = client.post(
            "/api/projects",
            json={"name": "Blueprint Verify", "description": "schema 1.1 API/DB path"},
        )
        if project.status_code != 201:
            return fail(f"project returned {project.status_code}: {project.text}")
        project_id = project.json()["id"]

        plan = client.post(
            f"/api/projects/{project_id}/planning/start",
            json={"idea": "Build a team chat app with sign-in and attachments", "constraints": {}},
        )
        if plan.status_code != 200:
            return fail(f"planning returned {plan.status_code}: {plan.text}")
        blueprint_id = plan.json()["blueprint_version_id"]

        detail = client.get(f"/api/blueprints/{blueprint_id}")
        if detail.status_code != 200:
            return fail(f"blueprint read returned {detail.status_code}: {detail.text}")
        body = detail.json()
        document = body["document"]

    for field in ("target_license", "target_chassis", "canonical_schema"):
        if field not in document:
            return fail(f"API document is missing {field}")
    if body["schema_version"] != "1.1":
        return fail(f"API schema_version is {body['schema_version']!r}, expected '1.1'")
    if not isinstance(document["target_chassis"], dict) or not document["target_chassis"]:
        return fail("target_chassis is not a non-empty object")
    if not isinstance(document["canonical_schema"], dict) or not document["canonical_schema"]:
        return fail("canonical_schema is not a non-empty object")
    api_strategies = {}
    for module in document.get("modules") or []:
        strategy = module.get("composition_strategy")
        if strategy not in STRATEGIES:
            return fail(f"module {module.get('id')!r} has invalid strategy {strategy!r}")
        api_strategies[module["id"]] = strategy

    persisted = asyncio.run(read_database(blueprint_id))
    persisted_document = persisted["document"]
    if isinstance(persisted_document, str):
        persisted_document = json.loads(persisted_document)
    if not isinstance(persisted_document, dict):
        return fail("PostgreSQL document is not a JSON object")
    for field in ("target_license", "target_chassis", "canonical_schema"):
        if field not in persisted_document:
            return fail(f"PostgreSQL document is missing {field}")
    db_strategies = {
        row["key"]: row["composition_strategy"] for row in persisted["modules"]
    }
    if db_strategies != api_strategies:
        return fail(
            f"module strategies differ: API={api_strategies} DB={db_strategies}"
        )
    if persisted["schema_version"] != "1.1":
        return fail(
            f"PostgreSQL schema_version is {persisted['schema_version']!r}, expected '1.1'"
        )

    evidence = {
        "project_id": project_id,
        "blueprint_id": blueprint_id,
        "api_schema_version": body["schema_version"],
        "db_schema_version": persisted["schema_version"],
        "target_license": document["target_license"],
        "target_chassis": document["target_chassis"],
        "canonical_schema": document["canonical_schema"],
        "module_strategies": api_strategies,
        "db_module_strategies": db_strategies,
        "status": "passed",
    }
    print(json.dumps(evidence, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
