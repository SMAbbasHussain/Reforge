# Reforge runbook

How to run, verify and operate Reforge. The product contract lives in
`docs/PRD.md` and `docs/Reforge_Architecture.md` (kept out of git).

## 1. Prerequisites

- Docker Desktop (daemon running) — the whole stack, the sandbox and Postgres/Redis.
- Python 3.13 and [uv](https://docs.astral.sh/uv/) 0.11+ for host-side development and tests.
- Node 22+ and npm 11+ for host-side web development.

No model key and no GitHub token are needed: the `fake` LLM provider and the
fixture repository provider are deterministic.

## 2. Run the stack (containers)

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps          # api and web must read "healthy"
```

Open <http://127.0.0.1:3000>, register, create a project and describe the idea.

The `api` container applies Alembic migrations in its entrypoint before serving,
so there is no separate migration step and no SQLite database anywhere in the
running system — Postgres is the only store, and its volume survives restarts.

Checks:

```bash
curl -fsS http://127.0.0.1:8000/ready            # {"status":"ready",...}
curl -fsS http://127.0.0.1:3000/api/ready        # same body, through the web proxy
curl -fsS http://127.0.0.1:8000/health/live
docker compose logs -f api
```

The containerized API runs with `SANDBOX_MODE=fake`, `LLM_PROVIDER=fake`,
`REPOSITORY_PROVIDER=fixture` and local artifact storage. That is the
self-contained offline path: builds complete deterministically in seconds, but
the validation stages are simulated. Real container-isolated builds need the
host-run API described in §4.

Port overrides (when something already owns 5432/6379/8000/3000):

```bash
REFORGE_DB_PORT=55432 REFORGE_REDIS_PORT=56379 \
REFORGE_API_PORT=8001 REFORGE_WEB_PORT=3001 docker compose up -d --build
```

Live providers: copy `docker-compose.yml` values into a `compose.override.yml`
(`LLM_PROVIDER=openai` with `LLM_BASE_URL`/`LLM_API_KEY`, or
`REPOSITORY_PROVIDER=github` with `GITHUB_TOKEN`). The base file pins the offline
defaults so `docker compose up` never depends on a key.

## 3. Host development (no containers for the app)

Use this when you want hot reload or the real Docker sandbox.

```bash
uv sync
npm install
docker compose up -d db redis          # dependencies only
# or: REFORGE_DB_PORT=55432 REFORGE_REDIS_PORT=56379 docker compose up -d db redis

export DATABASE_URL=postgresql+asyncpg://reforge:reforge@127.0.0.1:5432/reforge
export REDIS_URL=redis://127.0.0.1:6379/0
uv run alembic -c apps/api/alembic.ini upgrade head

uv run uvicorn reforge_api.main:app --reload --host 127.0.0.1 --port 8000
npm --workspace apps/web run dev      # http://127.0.0.1:3000
```

With the port overrides, point `DATABASE_URL`/`REDIS_URL` at `55432`/`56379`.
The web app rewrites `/api/*` to `API_ORIGIN` (default `http://127.0.0.1:8000`),
so the httpOnly session cookie stays first-party; set `API_ORIGIN` for a
different API port.

SQLite is used only inside the test suite (`sqlite+aiosqlite:///…`), never for a
running instance.

## 4. Real sandbox builds

```bash
docker build -f infrastructure/docker/sandbox.Dockerfile -t reforge-sandbox:latest .

DATABASE_URL=postgresql+asyncpg://reforge:reforge@127.0.0.1:5432/reforge \
REDIS_URL=redis://127.0.0.1:6379/0 SANDBOX_MODE=docker \
LLM_PROVIDER=fake REPOSITORY_PROVIDER=fixture STORAGE_BACKEND=local \
uv run uvicorn reforge_api.main:app --host 127.0.0.1 --port 8001

REFORGE_GATE_URL=http://127.0.0.1:8001 uv run python scripts/docker_gate.py
```

`scripts/docker_gate.py` prints every stage outcome, the manifest validation
summary, the pinned source commits and the export size; it exits non-zero unless
the build completes.

## 5. Verification

```bash
bash scripts/check.sh      # ruff, mypy, pytest, web ESLint, web typecheck
```

The suite is green without Docker, network or keys: SQLite, `FakeSandbox`,
`FakeLLMProvider`, `FixtureRepositoryProvider`. It covers auth and ownership,
planning, approvals, discovery budgets/ranking, snapshot pinning, retrieval,
extraction provenance, compatibility, the full build orchestration and the
acceptance path (`tests/e2e/test_acceptance.py`).

## 6. Watching a build

The web build page subscribes to `/api/projects/{id}/events` (server-sent
events, proxied by Next.js) and also polls every 2.5 s as a safety net.

```bash
# stream from the API directly
curl -N http://127.0.0.1:8000/api/projects/$PROJECT_ID/events

# through the web proxy, resuming after event 42
curl -N -H "Last-Event-ID: 42" http://127.0.0.1:3000/api/projects/$PROJECT_ID/events
curl -N "http://127.0.0.1:3000/api/projects/$PROJECT_ID/events?last_event_id=42"
```

Every frame carries `id:`, `event:` and JSON `data:`. EventSource sends the last
id automatically on reconnect; the query parameter exists for proxies that strip
the header. A `: heartbeat` comment is emitted after 15 s of no events so proxies
keep the stream open.

## 7. Configuration

All settings are read by `reforge_api/settings.py` without a prefix; see
`.env.example` for the full list. The ones that matter day to day:

| Setting | Purpose |
| --- | --- |
| `DATABASE_URL` | Postgres (`postgresql+asyncpg://…`) |
| `REDIS_URL` | Redis for readiness and future queueing |
| `STORAGE_BACKEND` | `local` (data dir) or `s3` (MinIO/S3) |
| `REPOSITORY_PROVIDER` | `fixture` (offline) or `github` (needs `GITHUB_TOKEN`) |
| `LLM_PROVIDER` | `fake` or `openai` (any OpenAI-compatible endpoint via `LLM_BASE_URL` + `LLM_API_KEY`) |
| `SANDBOX_MODE` | `docker` for real isolation, `fake` for the container stack |
| `BUILD_STAGE_MAX_ATTEMPTS` / `BUILD_MAX_REPAIR_ATTEMPTS` | bounded retries and repair attempts |
| `DATA_DIR` / `WORKSPACE_DIR` | artifact storage and generated workspaces |
| `API_ORIGIN` | web only: where `/api/*` is rewritten (compose: `http://api:8000`) |

Compose publishes `${REFORGE_DB_PORT:-5432}`, `${REFORGE_REDIS_PORT:-6379}`,
`${REFORGE_API_PORT:-8000}` and `${REFORGE_WEB_PORT:-3000}`. MinIO lives behind
the `storage` profile and is only needed with `STORAGE_BACKEND=s3`.

## 8. Operating a project

- **Approvals** — Build Mode is refused with `409 approval_required` until a
  granted `blueprint` approval exists for the *current* blueprint version. Any
  material edit creates a new version and requires a fresh approval. Approval
  rows are immutable once decided.
- **Discovery** — read-only research: query budgets, eligibility filters,
  weighted ranking with stored evidence. Nothing is cloned in Planning Mode.
- **Build** — 16 durable stages; every stage writes artifacts and can be paused,
  resumed or cancelled. A resumed run replays the idempotent stages, so it never
  continues from half-reconstructed memory. Per-workspace locks prevent
  concurrent builds.
- **Diagnostics** — `/health/live`, `/health/ready` (`/ready` and `/api/ready`
  aliases), `/health/metrics` (per-process counters/timings). Every log line
  carries a correlation id, `project_id`, `workflow_id` and `build_id`.
- **Exports** — `application-archive` (zip), `build-manifest` (pinned sources,
  digests, validation), `source-listing` (assembled text files) and
  `THIRD_PARTY_NOTICES.md` inside the archive. All downloadable through
  `GET /api/artifacts/{id}/content`.

## 9. Security checklist (docs §16)

| Control | Where it is enforced |
| --- | --- |
| Planning Mode cannot clone/install/execute | `security/policies.py` context mode + `assert_operation_allowed`, checked in snapshot, extraction, git and sandbox code; tested in `tests/unit/test_planning_guard.py` |
| Only the sandbox executes code | `execution/sandbox.py`; the API process never runs generated code; tests use `FakeSandbox` |
| Sandbox hardening | `docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 1000:1000 --pids-limit --cpus --memory`, tmpfs `/tmp`, command allowlist, denied-path patterns |
| No Docker socket in the API container | `docker-compose.yml` deliberately omits the socket and pins `SANDBOX_MODE=fake`; real builds need a host-run API or a dedicated sandbox manager |
| Immutable approvals and provenance | approval rows are append-only; `provenance` records original/result digests per file and refuses unlicensed extraction without a granted `license_exception` |
| Secret handling | `reforge_observability.redaction` on logs, secret scan in validation, no secrets in artifacts or `.env.example` |
| Prompt injection | repository content is data: only the import closure is extracted, READMEs/models are never executed, and the sandbox has no network by default |
| Owned data only | every project route resolves ownership through `api/deps.py`; cross-user access returns 403 |
| Sessions | Argon2 hashes, httpOnly `SameSite=Lax` cookie, `COOKIE_SECURE=true` in production |

## 10. Troubleshooting

- **api container unhealthy** — `docker compose logs api`. The entrypoint runs
  `alembic upgrade head` first; a database that is not accepting connections
  fails there. `depends_on: service_healthy` should prevent it.
- **web returns 502/500 from `/api/*`** — it cannot reach the API. Inside the
  container the origin must be `http://api:8000`, not localhost; rewrites are
  baked at build time, so rebuild the web image after changing `API_ORIGIN`.
- **Port already allocated (5432/6379/8000/3000)** — a native service owns the
  port. Use the `REFORGE_*_PORT` variables; do not change the in-container ports.
- **MinIO image cannot be pulled** — the registry may require authentication on
  your network. Object storage is optional: keep `STORAGE_BACKEND=local`.
- **`docker run` fails with permission or mount errors** — for host-run builds,
  ensure Docker Desktop is running and the workspace directory is shared; the
  sandbox mounts the workspace at `/workspace` and runs as uid 1000.
- **`validation failed` during a build** — download the `validation-failure`
  artifact for the failing command output; the repair loop records each
  `repair-attempt` with the proposed patch.
