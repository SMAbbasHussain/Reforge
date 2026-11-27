"""Unit & integration tests for the codebase_cleanup stage."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from httpx import AsyncClient
from reforge_api.execution.cleanup import cleanup_workspace

from tests.conftest import signup


def test_cleanup_removes_excluded_modules_orphan_files_temp_patches_shims_and_stale_imports(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "workspace"
    (ws / "src" / "modules" / "auth").mkdir(parents=True)
    (ws / "src" / "modules" / "broken-upstream").mkdir(parents=True)
    (ws / "src" / "modules" / "orphan-mod").mkdir(parents=True)
    (ws / "src" / "contracts").mkdir(parents=True)
    (ws / "src" / "adapters").mkdir(parents=True)
    (ws / "src" / "types").mkdir(parents=True)
    (ws / "src" / "unused").mkdir(parents=True)
    (ws / "public").mkdir(parents=True)
    (ws / "provenance").mkdir(parents=True)
    (ws / "tests").mkdir(parents=True)
    (ws / "empty-folder" / "nested").mkdir(parents=True)

    # Active files that MUST remain untouched
    (ws / "package.json").write_text('{"name": "clean-app"}\n', encoding="utf-8")
    (ws / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {"strict": True},
                "include": ["src/**/*.ts"],
                "exclude": ["src/modules/broken-upstream/**"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (ws / "server.mjs").write_text("export const running = true;\n", encoding="utf-8")
    (ws / "src" / "contracts" / "models.ts").write_text("export interface ReforgeUser { id: string; }\n", encoding="utf-8")
    (ws / "src" / "adapters" / "adapters.ts").write_text("export const ok = true;\n", encoding="utf-8")
    (ws / "src" / "modules" / "auth" / "index.ts").write_text(
        "import { stale } from '../broken-upstream/index.js';\nexport const login = () => true;\n",
        encoding="utf-8",
    )
    (ws / "src" / "modules" / "index.ts").write_text(
        "// Modules integrated from approved upstream sources.\n"
        'export const integratedModules = ["auth", "broken-upstream"] as const;\n'
        "export const deferredModules = [] as const;\n",
        encoding="utf-8",
    )
    (ws / "src" / "index.ts").write_text(
        "import * as models from './contracts/models.js';\nexport { models };\n",
        encoding="utf-8",
    )
    (ws / "tests" / "app.test.mjs").write_text("export const testOk = true;\n", encoding="utf-8")

    # Unused / dead / duplicate clutter that MUST be removed
    (ws / "src" / "modules" / "broken-upstream" / "index.ts").write_text("import 'react-native';\n", encoding="utf-8")
    (ws / "src" / "modules" / "orphan-mod" / "dead.ts").write_text("export const dead = 1;\n", encoding="utf-8")
    (ws / "src" / "unused" / "scratch.ts").write_text("export const unused = 2;\n", encoding="utf-8")
    (ws / "src" / "types" / "upstream-shims.d.ts").write_text(
        "// Auto-generated\ndeclare module 'react-native';\n", encoding="utf-8"
    )
    (ws / "provenance" / "repair-attempt-1.patch").write_text("diff --git ...", encoding="utf-8")
    (ws / "provenance" / "repair.patch").write_text("diff --git ...", encoding="utf-8")
    (ws / "provenance" / "dependencies.json").write_text("{}\n", encoding="utf-8")
    (ws / ".DS_Store").write_text("junk", encoding="utf-8")
    (ws / "notes.tmp").write_text("temp", encoding="utf-8")
    html_body = "<!doctype html><html><body><h1>Snake</h1></body></html>\n"
    (ws / "public" / "app.html").write_text(html_body, encoding="utf-8")
    (ws / "public" / "index.html").write_text(html_body, encoding="utf-8")

    report = cleanup_workspace(ws, active_modules={"auth", "broken-upstream"})

    # Dead / excluded / temp / duplicate files are gone
    assert not (ws / "src" / "modules" / "broken-upstream").exists()
    assert not (ws / "src" / "modules" / "orphan-mod").exists()
    assert not (ws / "src" / "unused" / "scratch.ts").exists()
    assert not (ws / "src" / "types" / "upstream-shims.d.ts").exists()
    assert not (ws / "provenance" / "repair-attempt-1.patch").exists()
    assert not (ws / "provenance" / "repair.patch").exists()
    assert not (ws / ".DS_Store").exists()
    assert not (ws / "notes.tmp").exists()
    assert not (ws / "public" / "index.html").exists()
    assert not (ws / "empty-folder").exists()

    # Active files & core structure are preserved
    assert (ws / "package.json").is_file()
    assert (ws / "server.mjs").is_file()
    assert (ws / "public" / "app.html").is_file()
    assert (ws / "src" / "index.ts").is_file()
    assert (ws / "src" / "modules" / "auth" / "index.ts").is_file()
    assert (ws / "src" / "contracts" / "models.ts").is_file()
    assert (ws / "src" / "adapters" / "adapters.ts").is_file()
    assert (ws / "provenance" / "dependencies.json").is_file()
    assert (ws / "tests" / "app.test.mjs").is_file()

    # Stale references pruned cleanly
    tsconfig = json.loads((ws / "tsconfig.json").read_text(encoding="utf-8"))
    assert "exclude" not in tsconfig
    auth_src = (ws / "src" / "modules" / "auth" / "index.ts").read_text(encoding="utf-8")
    assert "broken-upstream" not in auth_src
    assert "export const login" in auth_src
    mod_index = (ws / "src" / "modules" / "index.ts").read_text(encoding="utf-8")
    assert '"auth"' in mod_index
    assert 'integratedModules = ["auth"]' in mod_index
    assert "broken-upstream" in report.removed_modules
    assert "react-native" in report.removed_shims
    assert len(report.pruned_references) >= 3


async def test_build_runs_codebase_cleanup_stage_and_exports_clean_archive(client: AsyncClient) -> None:
    await signup(client, email="cleanup@example.com", password="strong-password-1")
    project = (
        await client.post(
            "/api/projects",
            json={
                "name": "Clean Snake",
                "description": "A simple snake game using WASD keys to eat apples",
                "target_license": "MIT",
            },
        )
    ).json()
    project_id = project["id"]

    plan = (
        await client.post(
            f"/api/projects/{project_id}/planning/start",
            json={
                "idea": "A simple snake game using WASD keys to eat apples",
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
    run_res = await client.post(f"/api/builds/{build['id']}/run")
    assert run_res.status_code == 200, run_res.text
    finished = run_res.json()
    assert finished["status"] == "completed"
    assert finished["stages"]["codebase_cleanup"]["status"] == "completed"

    artifacts = (await client.get(f"/api/builds/{build['id']}/artifacts")).json()
    by_kind = {a["kind"]: a for a in artifacts}
    assert "codebase-cleanup" in by_kind

    cleanup_data = (await client.get(f"/api/artifacts/{by_kind['codebase-cleanup']['id']}/content")).json()
    assert "public/index.html" in cleanup_data["removed_files"]
    assert cleanup_data["removed_file_count"] >= 1

    archive_bytes = (await client.get(f"/api/artifacts/{by_kind['application-archive']['id']}/content")).content
    names = set(zipfile.ZipFile(io.BytesIO(archive_bytes)).namelist())
    assert "public/app.html" in names
    assert "public/index.html" not in names
    assert not any(name.endswith(".patch") for name in names)
