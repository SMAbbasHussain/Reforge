# Reforge API: FastAPI + LangGraph on Python 3.13.
#
# Compiler-native TypeScript analysis (ADR 0006) runs in this process, so the
# runtime image also carries Node and a global TypeScript install. Untrusted
# build commands still execute only in the separate sandbox image.
FROM node:22-bookworm-slim AS node-runtime

RUN npm install --global typescript@5.9.3 && npm cache clean --force

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    NODE_PATH=/usr/local/lib/node_modules

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /usr/local/lib/node_modules/typescript /usr/local/lib/node_modules/typescript

# Build Mode initialises and commits workspaces with git, so the API image
# needs the binary (python:3.13-slim does not ship it).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# The uv workspace installs its members from source, so the sources must be
# present before `uv sync`; copying only the pyprojects makes uv try to build
# members that have no files yet.
COPY pyproject.toml uv.lock .python-version ./
COPY apps/api apps/api
COPY packages packages

RUN uv sync --frozen --no-dev

# The fixture repository provider is the offline default for this image.
COPY tests/fixtures tests/fixtures

ENV PATH="/app/.venv/bin:$PATH" \
    FIXTURE_REPOS_DIR=/app/tests/fixtures/repos \
    DATA_DIR=/app/data \
    WORKSPACE_DIR=/app/workspaces

RUN mkdir -p /app/data /app/workspaces

EXPOSE 8000

# Migrate before serving: the schema is part of the deployable unit.
CMD ["sh", "-c", "alembic -c apps/api/alembic.ini upgrade head && exec uvicorn reforge_api.main:app --host 0.0.0.0 --port 8000"]
