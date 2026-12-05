import path from "node:path";
import { defineConfig } from "@playwright/test";

const python = process.env.PYTHON
  ?? (process.platform === "win32" ? `"${path.join(__dirname, "..", ".venv", "Scripts", "python.exe")}"` : "python");

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  use: { baseURL: "http://localhost:3000", channel: process.env.PW_CHANNEL || undefined },
  webServer: [
    { command: `${python} -m uvicorn api.server:app --port 8000`, cwd: "..", port: 8000, reuseExistingServer: !process.env.CI },
    { command: "npm run start -- --port 3000", port: 3000, reuseExistingServer: !process.env.CI, timeout: 120_000 },
  ],
});
