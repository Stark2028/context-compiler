import type { NextConfig } from "next";

const backend = process.env.CC_BACKEND_URL ?? "http://127.0.0.1:8000";
const config: NextConfig = {
  output: process.env.CC_STANDALONE === "1" ? "standalone" : undefined,
  poweredByHeader: false,
  images: { unoptimized: true },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default config;
