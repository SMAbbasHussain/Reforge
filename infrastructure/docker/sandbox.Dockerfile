# Sandbox image for untrusted build commands (docs 16.2).
# It contains only the toolchains the runner invokes, no shells beyond bash and
# no package manager credentials. Containers run as uid 1000, read-only root.
FROM node:22-bookworm-slim

ENV NODE_ENV=development \
    npm_config_fund=false \
    npm_config_audit=false

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --global typescript@5.7.3 \
    && npm cache clean --force

WORKDIR /workspace
USER 1000:1000
