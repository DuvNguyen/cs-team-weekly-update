import type { NextConfig } from "next";

const API = process.env.WUT_API ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  // Locally /api is proxied to FastAPI; generating one client can take a minute (on Vercel, routing skips this proxy).
  experimental: { proxyTimeout: 300_000 },
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser only talks to Next; /api/* is proxied to the Python (FastAPI) backend.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default nextConfig;
