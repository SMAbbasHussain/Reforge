# Reforge web: Next.js App Router, built from the npm workspace root.
FROM node:22-bookworm-slim AS deps

WORKDIR /app
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
RUN npm ci

FROM node:22-bookworm-slim AS builder

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
# Rewrites are compiled into the build, so the API origin has to be the
# compose service name here (not localhost, which inside the web container
# points at the web server itself).
ARG API_ORIGIN=http://api:8000
ENV API_ORIGIN=${API_ORIGIN}
COPY --from=deps /app/node_modules ./node_modules
COPY package.json package-lock.json ./
COPY apps/web ./apps/web
RUN npm --workspace apps/web run build

FROM node:22-bookworm-slim AS runner

WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    API_ORIGIN=http://api:8000

COPY --from=deps /app/node_modules ./node_modules
COPY --from=builder /app/apps/web/.next ./apps/web/.next
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
COPY apps/web/next.config.mjs apps/web/next.config.mjs

EXPOSE 3000

CMD ["npm", "--workspace", "apps/web", "run", "start"]
