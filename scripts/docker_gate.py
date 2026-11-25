"""Drive the full acceptance path against a Docker-backed API.

Usage:
    REFORGE_GATE_URL=http://127.0.0.1:8001 uv run python scripts/docker_gate.py

Prints every build stage outcome, the manifest validation summary, the pinned
source commits and the export size. Exits non-zero unless the build completes.
"""

from __future__ import annotations

import json
import os
import sys

import httpx

BASE = os.environ.get("REFORGE_GATE_URL", "http://127.0.0.1:8001")
EMAIL = os.environ.get("REFORGE_GATE_EMAIL", "docker-gate@example.com")
PASSWORD = os.environ.get("REFORGE_GATE_PASSWORD", "docker-gate-password-1")


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=900.0) as client:
        register = client.post(
            "/api/auth/register",
            json={"email": EMAIL, "password": PASSWORD, "display_name": "Docker Gate"},
        )
        if register.status_code not in {201, 409}:
            print("register failed", register.status_code, register.text)
            return 1
        if register.status_code == 409:
            login = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
            if login.status_code != 200:
                print("login failed", login.status_code, login.text)
                return 1

        project = client.post(
            "/api/projects",
            json={"name": "Docker Messenger", "description": "real sandbox gate"},
        )
        if project.status_code != 201:
            print("project failed", project.status_code, project.text)
            return 1
        project_id = project.json()["id"]

        plan = client.post(
            f"/api/projects/{project_id}/planning/start",
            json={
                "idea": "Build a messaging application with authentication and file sharing",
                "constraints": {},
            },
        )
        if plan.status_code != 200:
            print("planning failed", plan.status_code, plan.text)
            return 1
        blueprint_id = plan.json()["blueprint_version_id"]
        print("blueprint", blueprint_id, "modules", plan.json()["modules"])

        approval = client.post(
            f"/api/blueprints/{blueprint_id}/approve", json={"decision": "granted"}
        )
        if approval.status_code != 200:
            print("approval failed", approval.status_code, approval.text)
            return 1

        build = client.post(f"/api/projects/{project_id}/builds", json={"auto_start": False})
        if build.status_code != 201:
            print("build create failed", build.status_code, build.text)
            return 1
        build_id = build.json()["id"]
        print("build", build_id)

        run = client.post(f"/api/builds/{build_id}/run")
        if run.status_code != 200:
            print("run failed", run.status_code, run.text)
            return 1
        result = run.json()
        print("status:", result["status"])
        print("failure:", result["failure_summary"])
        for stage, info in result["stages"].items():
            print(
                f"  {stage:<26} {str(info.get('status')):<10} attempts={info.get('attempts')} "
                f"ms={info.get('duration_ms')}"
            )

        artifacts = client.get(f"/api/builds/{build_id}/artifacts").json()
        print("artifacts:", sorted(item["kind"] for item in artifacts))

        manifest_artifact = next(
            (item for item in artifacts if item["kind"] == "build-manifest"), None
        )
        if manifest_artifact is None:
            print("no build manifest: the build did not reach packaging")
            return 2
        manifest = json.loads(
            client.get(f"/api/artifacts/{manifest_artifact['id']}/content").content
        )
        print("validation:", json.dumps(manifest["validation"], indent=2))
        print(
            "sources:",
            [
                (source["repository"], source["commit_sha"][:10], source["license"])
                for source in manifest["sources"]
            ],
        )
        print("files:", len(manifest["files"]))

        archive = next(item for item in artifacts if item["kind"] == "application-archive")
        content = client.get(f"/api/artifacts/{archive['id']}/content").content
        listing_artifact = next(item for item in artifacts if item["kind"] == "source-listing")
        listing = client.get(f"/api/artifacts/{listing_artifact['id']}/content").json()
        print("export bytes:", len(content), "source files:", len(listing["files"]))
        return 0 if result["status"] == "completed" else 2


if __name__ == "__main__":
    sys.exit(main())
