# Reforge runbook

How to run, verify and operate Reforge. The product contract lives in
`docs/PRD.md`; technical architecture, schemas and ADRs live in
`docs/Reforge_Architecture.md` (v2.0) and `docs/adr/`.

## 1. Prerequisites

- Docker Desktop (daemon running) — the whole stack, the sandbox and Postgres/Redis.
- Python 3.13 and [uv](https://docs.astral.sh/uv/) 0.11+ for host-side development and tests.
- Node 22+ and npm 11+ for host-side web development.

No model key and no GitHub token are needed: the `fake` LLM provider and the
fixture repository provider are deterministic.

## 1.1 Milestone 0 spike (start here)

Prove the composition path before starting the stack or a database:

```bash
uv run python scripts/run_spike.py              # fake sandbox, offline
uv run python scripts/run_spike.py --keep       # keep the generated workspace
uv run python scripts/run_spike.py --sandbox docker   # real container policy
```

The spike runs the deterministic path against the controlled fixtures:
SPDX policy → TypeScript compiler closure → extraction with alias rewriting →
canonical models/ports/adapters → TypeScript build and adapter contract tests →
structured `data/spike/BUILD_MANIFEST.json`. It exits non-zero unless the
unlicensed fixture is blocked, the prompt-injection fixture is flagged, both
licensed fixtures extract, and the generated application builds.

The host needs Node 22+ and a TypeScript install (`npm install` at the repo root);
the API container carries its own copy for compiler analysis.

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
# Phase 1 joins the internal Compose network. Its only route out is the Squid
# proxy, which allows only registry.npmjs.org; start both when the API runs on
# the host instead of in Compose.
docker compose up -d egress-proxy
docker network inspect reforge-egress --format '{{.Internal}}'   # must print true

DATABASE_URL=postgresql+asyncpg://reforge:reforge@127.0.0.1:5432/reforge \
REDIS_URL=redis://127.0.0.1:6379/0 SANDBOX_MODE=docker \
SANDBOX_EGRESS_PROXY=http://egress-proxy:3128 \
LLM_PROVIDER=fake REPOSITORY_PROVIDER=fixture STORAGE_BACKEND=local \
uv run uvicorn reforge_api.main:app --host 127.0.0.1 --port 8001

REFORGE_GATE_URL=http://127.0.0.1:8001 uv run python scripts/docker_gate.py
```

`scripts/docker_gate.py` prints every stage outcome, the manifest validation
summary, the pinned source commits and the export size; it exits non-zero unless
the build completes. The spike records the phase-1 network, `--ignore-scripts`,
phase-2 network/read-only flags, and live registry/non-registry proxy probes in
`data/spike/BUILD_MANIFEST.json`.

## 5. Verification

```bash
bash scripts/check.sh      # ruff, mypy, assertion audit, pytest, web ESLint, web typecheck

# Run the assertion audit directly. It prints machine-readable removed/added
# pairs and exits non-zero on a weakened or deleted assertion, a deleted test
# file, an added skip/xfail marker, or a modified .gitignore.
uv run python scripts/audit_test_strength.py

# Delete and regenerate the spike artifact, assert every evidence field, and
# attack the egress claim with raw Docker probes.
uv run python scripts/verify_architecture_upgrades.py --regenerate
```

The audit compares the test tree against `HEAD` by default. In CI, set the
comparison base explicitly so it still sees the branch's changes after the work
is committed:

```bash
REFORGE_AUDIT_BASE=origin/main uv run python scripts/audit_test_strength.py
# or: uv run python scripts/audit_test_strength.py --base origin/main
```

The verifier proves these four egress outcomes with raw Docker probes:

| Probe | Expected result |
| --- | --- |
| Direct TCP dial to the resolved `registry.npmjs.org` IP, bypassing the proxy | `error:ENETUNREACH` |
| Registry `CONNECT` through Squid | `HTTP/1.1 200 Connection established` |
| `example.com` `CONNECT` through the same Squid proxy | `HTTP/1.1 403 Forbidden` |
| Real npm registry ping through the proxy | `registry_ping: PONG` |

It also compares generated TypeScript against a fresh codegen and audits the
test diff for deletions/skips.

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
| `SANDBOX_EGRESS_NETWORK` | Phase 1 dependency-fetch network (default `reforge-egress`; internal in Compose) |
| `SANDBOX_EGRESS_PROXY` | Phase 1 proxy URL (default `http://egress-proxy:3128`); Squid allows only `registry.npmjs.org` |
| `DISCOVERY_MAX_QUERIES_PER_MODULE` / `DISCOVERY_MAX_API_INSPECTIONS_PER_MODULE` / `DISCOVERY_MAX_CLONES_PER_MODULE` | progressive discovery budgets (clones are hard-capped at 2) |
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
- **Discovery** — read-only research through the five-tier funnel (cache →
  metadata → manifest/tree → entry points → clone finalists), with persisted
  query/API/targeted/clone budgets and evidence. Nothing is cloned in Planning
  Mode or before Tier 4 approves a finalist.
- **Composition** — each approved module runs exactly one strategy: `package`
  installs a library with generated glue, `extract` copies a compiler-resolved
  source closure, `adapt_pattern` writes native code from a reference, and
  `generate` is the no-candidate fallback. Chassis conflicts are rejected before
  clone or require an architecture exception.
- **Licensing** — the deterministic SPDX matrix decides compatibility from the
  target license, candidate licenses and composition strategy. Missing/unknown
  licenses and incompatible copyleft pause the build for a recorded approval.
- **Build** — durable stages; every stage writes artifacts and can be paused,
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
| Two-phase sandbox | Phase 1: internal `reforge-egress` network, proxy-only egress to `registry.npmjs.org`, `--ignore-scripts`, only package-manager install commands accepted. Phase 2: `--network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 1000:1000 --pids-limit --cpus --memory`, tmpfs, command allowlist, denied-path patterns |
| License policy | `packages/provenance/policy.py` deterministic matrix; missing/unknown/copyleft conflicts pause for a version-bound approval |
| No Docker socket in the API container | `docker-compose.yml` deliberately omits the socket and pins `SANDBOX_MODE=fake`; real builds need a host-run API or a dedicated sandbox manager |
| Immutable approvals and provenance | approval rows are append-only; `provenance` records original/result digests per file and refuses unlicensed extraction without a granted `license_exception` |
| Secret handling | `reforge_observability.redaction` on logs, secret scan in validation, no secrets in artifacts or `.env.example` |
| Prompt injection | repository content is data: only the import closure is extracted, READMEs/models are never executed, and the sandbox has no network by default |
| Owned data only | every project route resolves ownership through `api/deps.py`; cross-user access returns 403 |
| Sessions | Argon2 hashes, httpOnly `SameSite=Lax` cookie, `COOKIE_SECURE=true` in production |

## 10. Known limitations

This section is the tracked operational copy; `docs/` is intentionally ignored
by git and must not be the only place these limitations live. `RUNBOOK.md`
itself is tracked in git, so this section is not dependent on the ignored
`docs/` tree.

- **npm-only egress allowlist.** Phase 1 permits exactly
  `registry.npmjs.org`. A dependency that fetches Git tarballs, GitHub release
  assets, native binaries or any other host fails closed. Add an exact reviewed
  host to `infrastructure/docker/squid.conf`; do not use a wildcard.
- **No live GitHub or LLM verification.** The gates use
  `FixtureRepositoryProvider` and the fake LLM because no GitHub token or model
  key is present. The live provider paths remain unverified against real
  accounts, rate limits and model output.
- **Compose API uses the fake sandbox.** The `api` container has no Docker
  socket, so `docker-compose.yml` pins `SANDBOX_MODE=fake`. Real container
  isolation is exercised only by the host-run API and
  `scripts/docker_gate.py`.
- **Vanilla Docker is not a microVM boundary.** Docker namespaces, dropped
  capabilities, read-only filesystems and the internal egress network are the
  MVP isolation. Production hardening still requires gVisor, Kata, Firecracker
  or a dedicated sandbox service.
- **Proxy availability is fail-closed.** If `egress-proxy` is not running,
  phase 1 dependency fetch fails rather than falling back to open egress; the
  spike reports `sandbox_egress.enforced=false` and exits non-zero.
- **The diff-based assertion audit is base-relative and tracked-file-scoped.**
  With the default `REFORGE_AUDIT_BASE=HEAD`, an empty diff (for example, a
  clean checkout after the work has been committed) exits 0 and cannot detect a
  weakening that is already in the base. Set `REFORGE_AUDIT_BASE` to the merge
  base (normally `origin/main`) in CI; the report records `base_ref`,
  `diff_empty` and this blind spot explicitly. Untracked test files are not in
  `git diff`, so a skip/xfail marker in a brand-new untracked file is outside
  this audit until the file is added; the audit does not use an allowlist or
  exclude files.

## 11. Troubleshooting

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
