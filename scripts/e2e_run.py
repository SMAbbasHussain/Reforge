"""End-to-end driver: create a full-scale project, plan, approve, discover, build, monitor.

Usage: uv run python scripts/e2e_run.py <project-slug>
Project definitions live in PROJECTS below.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
EMAIL = "e2e@reforgetest.dev"
PASSWORD = "reforge-e2e-pass-1"

PROJECTS: dict[str, dict] = {
    "docuvault": {
        "name": "DocuVault",
        "idea": (
            "Build a self-hosted enterprise document management platform called DocuVault. "
            "It must integrate multiple independent modules into one application: (1) a document "
            "ingestion module that accepts uploads of PDF, DOCX, images and plain text with virus-free "
            "validation and metadata extraction; (2) a full-text search module with indexing, query "
            "parsing and relevance ranking; (3) a PDF processing module that renders page thumbnails, "
            "extracts text and merges/splits documents; (4) an authentication and authorization module "
            "with users, roles, sessions and API tokens; (5) a REST API layer exposing all of this over "
            "HTTP with pagination and error handling; (6) a minimal web UI with document list, upload "
            "form and search page. The final app must be runnable, expose health endpoints, and include "
            "unit tests for the core modules. Reuse existing open-source libraries and GitHub repositories "
            "for the heavy lifting (PDF parsing, text extraction, search indexing) instead of writing "
            "those capabilities from scratch."
        ),
        "repository_urls": [
            "https://github.com/pymupdf/PyMuPDF",
            "https://github.com/pdm-project/pdm",
            "https://github.com/fastapi/fastapi",
        ],
    },
    "shopstream": {
        "name": "ShopStream",
        "idea": (
            "Build a headless e-commerce storefront backend called ShopStream. It must compose multiple "
            "modules into one application: (1) a product catalog module with categories, attributes, "
            "pricing and image references; (2) an inventory module tracking stock levels per warehouse "
            "with reservation and release operations; (3) a cart and checkout module computing totals, "
            "discounts and shipping estimates; (4) an order management module with order lifecycle "
            "states (placed, paid, shipped, delivered, refunded) and an event log; (5) a payment "
            "integration module with a pluggable gateway interface and a mock gateway implementation; "
            "(6) a REST API layer with pagination, filtering and consistent error envelopes; (7) a "
            "minimal web UI listing products and orders. The final app must be runnable, expose health "
            "endpoints and include unit tests for pricing, inventory and order-state logic. Reuse "
            "existing open-source GitHub repositories and libraries for validation, money/decimal "
            "handling and web framework plumbing instead of reimplementing them."
        ),
        "repository_urls": [
            "https://github.com/fastapi/fastapi",
            "https://github.com/sqlalchemy/sqlalchemy",
            "https://github.com/pydantic/pydantic",
        ],
    },
    "pulseboard": {
        "name": "PulseBoard",
        "idea": (
            "Build a self-hosted analytics dashboard platform called PulseBoard. It must integrate "
            "multiple modules: (1) an ingestion module that accepts JSON event batches over HTTP with "
            "schema validation and deduplication; (2) a time-series aggregation module computing counts, "
            "sums, averages and percentiles over sliding windows; (3) a dashboard module that stores "
            "chart definitions (line, bar, number cards) and serves aggregated series for them; (4) an "
            "alerting module with threshold rules that evaluates on each ingest and records triggered "
            "alerts; (5) an authentication module with users, projects and API keys; (6) a REST API "
            "layer; (7) a minimal web UI rendering a dashboard with charts. The final app must be "
            "runnable, expose health endpoints, and include unit tests for aggregation math, dedup "
            "logic and alert rules. Reuse existing open-source GitHub repositories and libraries for "
            "chart rendering, HTTP plumbing and data validation rather than building from scratch."
        ),
        "repository_urls": [
            "https://github.com/fastapi/fastapi",
            "https://github.com/pydantic/pydantic",
            "https://github.com/plotly/plotly.py",
        ],
    },
}


def req(client: httpx.Client, method: str, path: str, ok=(200, 201), **kwargs):
    r = client.request(method, BASE + path, timeout=600, **kwargs)
    if r.status_code not in ok:
        print(f"!! {method} {path} -> {r.status_code}: {r.text[:600]}")
        raise SystemExit(1)
    return r.json() if r.content else {}


def main() -> None:
    slug = sys.argv[1] if len(sys.argv) > 1 else "docuvault"
    spec = PROJECTS[slug]
    out: dict = {}

    with httpx.Client() as client:
        # --- auth ---
        r = client.post(
            BASE + "/api/auth/register",
            json={"email": EMAIL, "password": PASSWORD, "display_name": "E2E"},
            timeout=30,
        )
        if r.status_code == 409:
            r = client.post(
                BASE + "/api/auth/login", json={"email": EMAIL, "password": PASSWORD}, timeout=30
            )
        r.raise_for_status()
        print("[1] authenticated")

        # --- project ---
        project = req(client, "POST", "/api/projects", json={"name": spec["name"], "description": spec["idea"][:2000]})
        pid = project["id"]
        out["project_id"] = pid
        print(f"[2] project created: {pid}")

        # --- planning (LLM-driven decomposition) ---
        t0 = time.time()
        plan = req(
            client,
            "POST",
            f"/api/projects/{pid}/planning/start",
            json={
                "idea": spec["idea"],
                "constraints": {"language": "python", "delivery": "single runnable app"},
                "repository_urls": spec["repository_urls"],
            },
        )
        print(f"[3] planning done in {time.time() - t0:.0f}s; keys={sorted(plan)[:12]}")
        out["plan_modules"] = [
            m if isinstance(m, str) else (m.get("id") or m.get("name"))
            for m in (plan.get("modules") or plan.get("plan", {}).get("modules") or [])
        ]

        # --- current blueprint (list is newest-first) ---
        versions = req(client, "GET", f"/api/projects/{pid}/blueprints")
        current = versions[0]
        bpid = current["id"]
        out["blueprint_id"] = bpid
        doc = current["document"]
        print(f"[4] blueprint {bpid} v{current['version']}; document keys={sorted(doc)[:15]}")
        Path(f"e2e_{slug}_blueprint.json").write_text(json.dumps(doc, indent=2))

        # --- approve blueprint ---
        approval = req(
            client, "POST", f"/api/blueprints/{bpid}/approve", json={"decision": "granted", "comment": "e2e auto-approve"}
        )
        print(f"[5] blueprint approval {approval['id']} -> {approval['status']}")

        # --- discovery (GitHub candidate search + LLM selection) ---
        t0 = time.time()
        discovery = req(client, "POST", f"/api/blueprints/{bpid}/discovery", json={"max_candidates_per_module": 5})
        print(f"[6] discovery done in {time.time() - t0:.0f}s; modules={list(discovery.get('modules', {}))[:10]}")
        Path(f"e2e_{slug}_discovery.json").write_text(json.dumps(discovery, indent=2))

        # discovery may publish a new current version (reuse changes) — approve it
        versions = req(client, "GET", f"/api/projects/{pid}/blueprints")
        current = versions[0]
        if current["id"] != bpid:
            bpid = current["id"]
            approval = req(
                client, "POST", f"/api/blueprints/{bpid}/approve", json={"decision": "granted", "comment": "e2e post-discovery"}
            )
            print(f"[6b] new blueprint {bpid} v{current['version']} approved -> {approval['status']}")

        # --- grant any pending approvals (e.g. license exceptions) ---
        approvals = req(client, "GET", f"/api/projects/{pid}/approvals")
        for a in approvals:
            if a.get("status") == "pending":
                d = req(client, "POST", f"/api/approvals/{a['id']}/decision", json={"decision": "granted", "comment": "e2e"})
                print(f"[7] granted approval {a['id']} ({a.get('approval_type')}) -> {d.get('status')}")

        # --- build ---
        build = req(client, "POST", f"/api/projects/{pid}/builds", json={"auto_start": True})
        bid = build["id"]
        out["build_id"] = bid
        print(f"[8] build started: {bid}")

    Path(f"e2e_{slug}_ids.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
