import type { NextConfig } from "next";

const api = process.env.QP_API_ORIGIN; // set on Vercel, where the engine is a separate project
const nextConfig: NextConfig = {
  devIndicators: false,
  ...(api && { rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }] }),
};

export default nextConfig;
