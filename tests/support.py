"""Shared test helpers."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

MESSENGER_IDEA = (
    "Build a messaging application with authentication and file sharing"
)
NOTIFICATION_IDEA = "Build a notification service with authentication"


def module(
    module_id: str,
    name: str,
    *,
    provides: list[str] | None = None,
    requires: list[str] | None = None,
    responsibilities: list[str] | None = None,
    composition_strategy: str = "extract",
    package_dependencies: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": module_id,
        "name": name,
        "purpose": f"{name} responsibilities",
        "responsibilities": responsibilities or [f"{name} behaviour"],
        "functional_requirements": [f"{name} works"],
        "non_functional_requirements": ["Typed interfaces"],
        "technology_constraints": ["typescript"],
        "provides": provides or [],
        "requires": requires or [],
        "composition_strategy": composition_strategy,
        "package_dependencies": package_dependencies or [],
        "status": "proposed",
    }


def blueprint_document(
    *,
    name: str = "Example Messenger",
    modules: list[dict[str, Any]] | None = None,
    dependencies: list[dict[str, Any]] | None = None,
    stack: dict[str, str] | None = None,
) -> dict[str, Any]:
    modules = modules or [
        module("authentication", "Authentication", provides=["AuthenticatedUser"]),
        module("messaging", "Messaging", provides=["MessageService"], requires=["AuthenticatedUser"]),
    ]
    dependencies = dependencies if dependencies is not None else [
        {
            "source_module_id": "messaging",
            "target_module_id": "authentication",
            "dependency_type": "runtime",
            "reason": "messaging needs authenticated users",
            "is_optional": False,
        }
    ]
    return {
        "schema_version": "1.1",
        "project": {
            "name": name,
            "description": "Fixture blueprint",
            "targets": ["web"],
            "constraints": {"language": "typescript"},
        },
        "target_license": "MIT",
        "target_chassis": {
            "name": "reforge-golden-stack",
            "language": "typescript",
            "runtime": "node",
            "framework": "nextjs-app-router",
            "orm": "drizzle",
            "database": "postgresql",
            "validation": "zod",
            "styling": "tailwind",
            "ui_primitives": "radix-shadcn",
            "package_manager": "npm",
            "allowed_http_frameworks": ["nextjs-app-router"],
            "allowed_orms": ["drizzle"],
            "allowed_css_frameworks": ["tailwind"],
            "allowed_validation_libraries": ["zod"],
        },
        "canonical_schema": {
            "database": "postgresql",
            "orm": "drizzle",
            "migration_strategy": "generated",
            "entities": [
                {
                    "name": "User",
                    "table": "user",
                    "fields": [
                        {"name": "id", "type": "string", "nullable": False},
                        {"name": "email", "type": "string | null", "nullable": True},
                    ],
                    "repository_interface": "UserRepository",
                }
            ],
            "repository_ports": ["UserRepository"],
        },
        "requirements": [
            {
                "id": "req-1",
                "type": "functional",
                "statement": "Users can authenticate",
                "priority": "must",
                "acceptance_criteria": [{"id": "ac-1", "statement": "Login succeeds"}],
                "source": "user",
                "confidence": 1.0,
            }
        ],
        "modules": modules,
        "module_dependencies": dependencies,
        "architecture": {
            "stack": stack or {"language": "typescript", "runtime": "node", "package_manager": "npm"},
            "data_models": ["User", "Message"],
            "integration_strategy": "composition_spectrum",
        },
        "risks": [],
        "open_questions": [],
    }


async def signup(
    client: AsyncClient, email: str = "ada@example.com", password: str = "correct-horse-1"
) -> dict[str, Any]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "Ada"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def create_project(client: AsyncClient, name: str = "Example Messenger") -> dict[str, Any]:
    response = await client.post("/api/projects", json={"name": name, "description": ""})
    assert response.status_code == 201, response.text
    return response.json()


async def plan_project(client: AsyncClient, project_id: str, idea: str = MESSENGER_IDEA) -> dict[str, Any]:
    response = await client.post(
        f"/api/projects/{project_id}/planning/start", json={"idea": idea, "constraints": {}}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def approve_blueprint(client: AsyncClient, blueprint_id: str) -> dict[str, Any]:
    response = await client.post(
        f"/api/blueprints/{blueprint_id}/approve",
        json={"decision": "granted", "comment": "approved in test"},
    )
    assert response.status_code == 200, response.text
    return response.json()
