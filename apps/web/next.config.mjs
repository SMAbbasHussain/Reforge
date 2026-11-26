import path from "node:path";
import { fileURLToPath } from "node:url";

const apiOrigin = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";
const workspaceRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

/** @type {import('next').NextConfig} */
const nextConfig = {
  outputFileTracingRoot: workspaceRoot,
  // Planning and discovery endpoints can wait on upstream LLM calls for >30s;
  // raise Next.js's dev/rewrite proxy timeout so long-running API requests don't 500.
  experimental: {
    proxyTimeout: 180_000,
  },
  // The API sets an httpOnly session cookie. Serving /api from the same origin
  // keeps that cookie first-party and avoids cross-origin credential rules.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default nextConfig;
