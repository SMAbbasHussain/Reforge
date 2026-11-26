"""Unit & API tests for live web preview and mobile emulator endpoints."""

from __future__ import annotations

import io
import zipfile

from httpx import AsyncClient
from reforge_api.execution.preview import detect_targets, render_preview_html

from tests.conftest import signup


def test_detect_targets_distinguishes_web_and_mobile() -> None:
    web_only = detect_targets({"project": {"targets": ["web"]}})
    assert web_only["is_web"] is True
    assert web_only["is_mobile"] is False

    mobile_app = detect_targets({"project": {"targets": ["web", "mobile"]}})
    assert mobile_app["is_web"] is True
    assert mobile_app["is_mobile"] is True

    ios_only = detect_targets({"project": {"targets": ["ios"]}})
    assert ios_only["is_mobile"] is True
    assert ios_only["is_web"] is False


def test_render_preview_html_contains_project_modules_and_adapter_sandbox() -> None:
    page = render_preview_html(
        project_name="Pocket Chat",
        description="Mobile & web messaging app",
        blueprint_doc={
            "project": {"targets": ["web", "mobile"]},
            "modules": [
                {
                    "id": "messaging",
                    "name": "Messaging",
                    "purpose": "Direct chats",
                    "composition_strategy": "extract",
                    "provides": ["MessageService"],
                }
            ],
            "requirements": [{"statement": "Send direct messages"}],
        },
        manifest={"validation": {"build_passed": True}, "sources": []},
        source_files={"src/index.ts": "export const ok = true;"},
    )
    assert "<!doctype html>" in page.lower()
    assert "Pocket Chat" in page
    assert "Messaging" in page
    assert "Normalize to ReforgeUser" in page
    assert "Mobile + Web Preview" in page


async def test_preview_and_emulator_endpoints_on_completed_build(client: AsyncClient) -> None:
    await signup(client, email="preview@example.com", password="strong-password-1")
    project = (
        await client.post(
            "/api/projects",
            json={
                "name": "Mobile Messenger",
                "description": "Build a mobile messaging app with authentication",
                "target_license": "MIT",
            },
        )
    ).json()
    project_id = project["id"]

    plan = (
        await client.post(
            f"/api/projects/{project_id}/planning/start",
            json={
                "idea": "Build a mobile messaging app with authentication",
                "constraints": {"target_license": "MIT"},
            },
        )
    ).json()
    v1_id = plan["blueprint_version_id"]
    assert (
        await client.post(f"/api/blueprints/{v1_id}/approve", json={"decision": "granted"})
    ).status_code == 200

    build = (
        await client.post(f"/api/projects/{project_id}/builds", json={"auto_start": False})
    ).json()
    build_id = build["id"]
    run_res = await client.post(f"/api/builds/{build_id}/run")
    assert run_res.status_code == 200
    assert run_res.json()["status"] == "completed"

    info_res = await client.get(f"/api/builds/{build_id}/preview-info")
    assert info_res.status_code == 200
    info = info_res.json()
    assert info["is_mobile"] is True
    assert info["preview_url"] == f"/api/builds/{build_id}/preview"

    html_res = await client.get(f"/api/builds/{build_id}/preview")
    assert html_res.status_code == 200
    assert "text/html" in html_res.headers["content-type"]
    assert "Mobile Messenger" in html_res.text
    assert "composerForm" in html_res.text
    assert "Sign in" in html_res.text

    emu_res = await client.post(f"/api/builds/{build_id}/emulator/launch", json={})
    assert emu_res.status_code == 200
    emu = emu_res.json()
    assert emu["mode"] in {"local_emulator", "browser_emulator"}
    assert emu["preview_url"] == f"/api/builds/{build_id}/preview"

    # Live Preview Chat edit -> updates preview HTML and revision
    chat_res = await client.post(
        f"/api/builds/{build_id}/preview/chat",
        json={
            "message": "Switch theme to emerald green and rename the app to PulseChat",
            "history": [],
        },
    )
    assert chat_res.status_code == 200, chat_res.text
    chat = chat_res.json()
    assert chat["updated"] is True
    assert chat["revision"] == 1

    updated_html_res = await client.get(f"/api/builds/{build_id}/preview")
    assert updated_html_res.status_code == 200
    assert "PulseChat" in updated_html_res.text
    assert "#10b981" in updated_html_res.text

    # Download code (.zip) includes the updated preview HTML + server.mjs
    code_res = await client.get(f"/api/builds/{build_id}/download/code")
    assert code_res.status_code == 200
    assert "application/zip" in code_res.headers["content-type"]
    with zipfile.ZipFile(io.BytesIO(code_res.content)) as zf:
        names = set(zf.namelist())
        assert "server.mjs" in names
        assert "public/app.html" in names
        assert "PulseChat" in zf.read("public/app.html").decode("utf-8")

    # Download executable (.exe on Windows or .sh launcher elsewhere)
    exe_res = await client.get(f"/api/builds/{build_id}/download/executable")
    assert exe_res.status_code == 200
    assert len(exe_res.content) > 512
    fmt = exe_res.headers.get("x-executable-format")
    assert fmt in {"windows-exe", "shell-launcher"}
    if fmt == "windows-exe":
        assert exe_res.content[:2] == b"MZ"
