import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Locally, share the agent's keys so they live in one file.
// When deployed, set the same variables in the host's settings.
const shared = path.join(__dirname, "../agent/.env");
if (existsSync(shared)) process.loadEnvFile(shared);

const config: NextConfig = {
  turbopack: { root: __dirname },
  headers: async () => [{
    source: "/:path*",
    headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "strict-origin" }, // call links are private
      { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=()" },
    ],
  }],
};
export default config;
