import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Locally, share the agent's keys so they live in one file.
// When deployed, set the same variables in the host's settings.
const shared = path.join(__dirname, "../agent/.env");
if (existsSync(shared)) process.loadEnvFile(shared);

const config: NextConfig = { turbopack: { root: __dirname } };
export default config;
