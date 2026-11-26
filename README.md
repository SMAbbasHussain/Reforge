# Reforge

[![CI](https://github.com/SMAbbasHussain/Reforge/actions/workflows/ci.yml/badge.svg)](https://github.com/SMAbbasHussain/Reforge/actions/workflows/ci.yml)

**Reforge** is an AI-powered software composition platform that turns a natural-language product idea into a reviewed blueprint, discovers and evaluates reusable open-source components, adapts incompatible interfaces inside a hardened sandbox, self-heals build failures, and delivers a live-previewable, agent-customizable, downloadable application.

Planning Mode is strictly **research-only** (no cloning, package installation, or code execution), and Build Mode cannot begin until a human grants an immutable approval bound to the exact blueprint version. Every extracted file retains full provenance (upstream repository, pinned commit SHA, license SPDX, and SHA-256 digests), and untrusted builds only ever run inside an isolated two-phase Docker container.

---

## Core Capabilities

- **Idea → Structured Blueprint (Planning Mode):** Transforms a plain-English idea into a human-readable summary of gathered requirements, acceptance criteria, target license, target chassis, open questions, and a modular Blueprint v1.1 graph (`package`, `extract`, `adapt_pattern`, or `generate` per module) with an optional advanced JSON editor.
- **5-Tier Progressive Repository Discovery:** Evaluates candidates across cache, metadata search, manifest/tree inspection, entry-point analysis, and finalist cloning under strict query/API/clone budgets, with deterministic **SPDX license** and **target-chassis** compatibility matrices.
- **Immutable Approval Gates:** Enforces version-bound `blueprint`, `license_exception`, and `architecture_exception` approvals before Build Mode or restricted extractions can proceed.
- **16-Stage Durable Build Pipeline & Self-Healing:** Runs blueprint validation, discovery, acquisition, analysis, selection, extraction planning, TypeScript Compiler API closure extraction, contract/adapter generation, assembly, two-phase sandbox validation (`unit`, `integration`, `security`, `end-to-end`), independent `ReviewerAgent` verification, and packaging.
  - **Automatic Self-Recovery:** `IntegratorAgent` inspects failing validation/compiler output and automatically repairs issues across bounded retry attempts.
  - **Per-Stage Retry:** Any failed stage can be retried directly from the Build Timeline without rebuilding the entire project from scratch.
- **Two-Phase Hardened Sandbox:**
  - **Phase 1 (`dependency_fetch`):** Joins an internal Docker network (`reforge-egress`) whose only route out is an allowlisted Squid proxy (`registry.npmjs.org` only), running with `--ignore-scripts`.
  - **Phase 2 (`build_and_test`):** Air-gapped (`--network none`), `--read-only`, `--cap-drop ALL`, `no-new-privileges`, non-root `uid 1000:1000`, CPU/memory/PID limits, and command allowlisting.
- **Live App Preview, Mobile Emulator & Agent Chat Studio:**
  - Instantly launches the built end-user application in an interactive browser preview with **Desktop Web** and **Mobile Emulator** (Pixel 8 / iPhone 15 + optional local Android AVD / iOS Simulator launch) views.
  - Built-in **Customize with Agent** chat box lets you request UI, theme, and behavior changes while previewing and immediately reloads the updated app.
- **Dual Downloads & Full Provenance:**
  - **Download Source Code (`.zip`):** Full workspace archive including any preview chat edits, `BUILD_MANIFEST.json`, and `THIRD_PARTY_NOTICES.md`.
  - **Download Executable:** Standalone native Windows `.exe` (or cross-platform `.sh` launcher on Linux/macOS) bundling the built app for one-click launch.
- **Hybrid Multi-Provider LLM Routing:** Supports deterministic offline testing (`fake`), single-provider OpenAI-compatible endpoints (`openai`, `gemini`, `openrouter`), or **hybrid routing** (`hybrid`) that sends planning/architecture/embeddings/preview edits to **Google Gemini** and analysis/selection/repair/review to **OpenRouter** with automatic retry and fallback cycling.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS |
| **Backend API** | FastAPI, SQLAlchemy (async), Alembic, Pydantic v2, SSE event streaming |
| **Data & Queue** | PostgreSQL 16 + `pgvector`, Redis 7, local or S3/MinIO artifact storage |
| **Code Intelligence** | TypeScript Compiler API (`ts_closure.mjs`) with tree-sitter fallback, SPDX policy engine |
| **Execution Sandbox** | Two-phase Docker containers (`node:22-bookworm-slim`) + Squid allowlisted egress proxy |
| **Testing & Quality** | `pytest` (unit, contract, integration, E2E), `ruff`, `mypy`, ESLint, `tsc`, test-strength audit |

---

## Quick Start

### 1. Run the Milestone 0 Composition Spike (No DB or UI needed)

Verify SPDX policy, TypeScript compiler closure, extraction, canonical adapters, a real TypeScript build, and `BUILD_MANIFEST.json` offline in seconds:

```bash
npm install
uv sync
uv run python scripts/run_spike.py
```

### 2. Run Locally for Development (Hot Reload + Optional Live Providers)

```bash
cp .env.example .env
uv sync
npm install

# Start PostgreSQL (pgvector) and Redis
docker compose up -d db redis

# Apply database migrations
uv run alembic -c apps/api/alembic.ini upgrade head

# Terminal 1 — FastAPI backend (http://127.0.0.1:8000)
uv run uvicorn reforge_api.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js web app (http://127.0.0.1:3000)
npm --workspace apps/web run dev
```

Open **http://127.0.0.1:3000**, register an account, create a project, describe your product idea, approve the generated blueprint, watch the 16-stage build run, preview and customize your finished app via chat, and download the code `.zip` or standalone executable.

> The web app proxies `/api/*` to the FastAPI backend so httpOnly session cookies stay first-party.

### 3. Run the Full Container Stack

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps          # api and web should report "healthy"
```

### 4. Enable Real Two-Phase Docker Sandbox Builds

```bash
docker build -f infrastructure/docker/sandbox.Dockerfile -t reforge-sandbox:latest .
docker compose up -d egress-proxy
```

Set `SANDBOX_MODE=docker` in `.env` when running the API on the host.

---

## Configuring Providers (`.env`)

No API key or GitHub token is required for offline development — `.env.example` defaults to `LLM_PROVIDER=fake` and `REPOSITORY_PROVIDER=fixture`.

| Mode | `.env` Settings |
| --- | --- |
| **Offline deterministic (default)** | `LLM_PROVIDER=fake`, `REPOSITORY_PROVIDER=fixture`, `SANDBOX_MODE=fake` |
| **Hybrid Gemini + OpenRouter** | `LLM_PROVIDER=hybrid`, `GEMINI_API_KEY=...`, `OPEN_ROUTER_KEY=...` (routes planning, embeddings & preview edits to Gemini and analysis/repair/review to OpenRouter with automatic model fallbacks) |
| **Live GitHub discovery** | `REPOSITORY_PROVIDER=github`, `GITHUB_TOKEN=ghp_...` |
| **Two-phase Docker sandbox** | `SANDBOX_MODE=docker` (requires Docker daemon, `reforge-sandbox:latest`, and `egress-proxy`) |

See [`.env.example`](.env.example) for all available environment variables and model routing options.

---

## Verification & CI Pipeline

Automated checks run on every push and pull request to `main` via [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

| CI Job | Checks Executed |
| --- | --- |
| **`backend`** | `ruff` lint, `mypy` strict check, Blueprint TypeScript schema codegen parity, test-strength assertion audit (`scripts/audit_test_strength.py`), full `pytest` suite (unit, contract, integration, E2E), and Milestone 0 headless composition spike |
| **`web`** | Next.js ESLint (`next lint`), TypeScript typecheck (`tsc --noEmit`), and production build (`next build`) |
| **`postgres-and-api`** | Real `pgvector/pgvector:pg16` Alembic migrations, Redis + FastAPI health/readiness probes, and end-to-end Blueprint v1.1 HTTP API + PostgreSQL verification (`scripts/verify_blueprint_api.py`) |
| **`docker-sandbox`** | Builds `reforge-sandbox:latest`, starts the Squid allowlisted `egress-proxy`, and runs `scripts/run_spike.py --sandbox docker` to verify Phase 1 allowlisted fetch & Phase 2 air-gapped execution |

Run the local verification suite anytime:

```bash
bash scripts/check.sh                      # ruff, mypy, assertion audit, pytest, web lint & typecheck
uv run python scripts/run_spike.py         # Milestone 0 headless composition spike
uv run python scripts/docker_gate.py       # real Docker sandbox end-to-end API gate
```

---

## Project Layout

```text
Reforge/
├── .github/workflows/ci.yml        # Automated CI pipeline
├── apps/
│   ├── api/                        # FastAPI service, agents, workflows, sandbox, packager, migrations
│   └── web/                        # Next.js UI (planning workspace, build timeline, live preview studio)
├── packages/
│   ├── blueprint-schema/           # Canonical Blueprint v1.1 schema + TS codegen
│   ├── provenance/                 # SPDX license policy, manifests, notices & digests
│   └── observability/              # Structured logging, secret redaction & metrics
├── infrastructure/docker/          # API, Web, hardened Sandbox Dockerfiles & Squid egress ACL
├── scripts/                        # check.sh, Milestone 0 spike, docker gate & audit scripts
├── tests/                          # Unit, contract, integration & E2E suites + controlled fixtures
└── RUNBOOK.md                      # Operations, security checklist, configuration & troubleshooting
```

---

## Documentation

- [RUNBOOK.md](RUNBOOK.md) — Operations guide, security checklist, configuration reference, and troubleshooting.
- [`.env.example`](.env.example) — Complete configuration template for offline, hybrid, and live deployments.
