import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  outputFileTracingRoot: process.cwd(),
  eslint: {
    // Linting is run separately; do not fail production builds on lint.
    ignoreDuringBuilds: true,
  },
};

export default nextConfig;
