# Reforge

Reforge finds reusable open-source components, adapts their incompatible
interfaces and assembles them into a working application — from a natural
language idea to an approved blueprint, a sandboxed build, validation reports and
an exportable project.

Planning is research-only and Build Mode cannot start without a granted approval
bound to the exact blueprint version. Every extracted file keeps its origin
repository, commit SHA and digests, and generated code only ever executes inside
a hardened container.

## Stack

Next.js/React + Tailwind · FastAPI + LangGraph · Postgres + pgvector · Redis ·
tree-sitter · Docker sandbox · Docker Compose.

## Quick start

```bash
cp .env.example .env
uv sync
npm install

docker compose up -d db redis
uv run alembic -c apps/api/alembic.ini upgrade head

uv run uvicorn reforge_api.main:app --host 127.0.0.1 --port 8000
npm --workspace apps/web run dev
```

Open http://127.0.0.1:3000, register, create a project and describe the idea.
The web app proxies `/api/*` to the API so the session cookie stays first-party.

No model key or GitHub token is required for the offline path: `LLM_PROVIDER=fake`
and `REPOSITORY_PROVIDER=fixture` are deterministic. Set `LLM_API_KEY` (any
OpenAI-compatible endpoint) and `GITHUB_TOKEN` to use live providers.

## Verification

```bash
bash scripts/check.sh                      # ruff, mypy, pytest, web lint/typecheck
uv run python scripts/docker_gate.py       # real Docker sandbox acceptance run
```

See [RUNBOOK.md](RUNBOOK.md) for operations, configuration, the security
checklist and troubleshooting. Architecture decisions live in `docs/adr/`; the
product specification is `docs/PRD.md` and `docs/Reforge_Architecture.md`.
