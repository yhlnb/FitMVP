import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, devices } from '@playwright/test';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '../..');

function resolvePythonExecutable(): string {
  if (process.env.PYTHON) {
    return process.env.PYTHON;
  }
  const candidates =
    process.platform === 'win32'
      ? [
          path.join(repoRoot, 'build/server-venv/Scripts/python.exe'),
          path.join(process.env.LOCALAPPDATA || '', 'Python/bin/python.exe'),
        ]
      : [path.join(repoRoot, 'build/server-venv/bin/python')];

  for (const candidate of candidates) {
    if (candidate && fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

const apiPort = Number(process.env.E2E_API_PORT || 8018);
const clientPort = Number(process.env.E2E_CLIENT_PORT || 4173);
const apiUrl = `http://127.0.0.1:${apiPort}`;
const clientUrl = `http://127.0.0.1:${clientPort}`;
const pythonBin = resolvePythonExecutable();

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: clientUrl,
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
      },
    },
  ],
  webServer: [
    {
      command: `"${pythonBin}" e2e/fake_server.py --host 127.0.0.1 --port ${apiPort}`,
      url: `${apiUrl}/api/health`,
      timeout: 60_000,
      reuseExistingServer: !process.env.CI,
    },
    {
      command: `node ./node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port ${clientPort} --strictPort`,
      url: clientUrl,
      env: {
        ...process.env,
        API_TARGET: apiUrl,
      },
      timeout: 60_000,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
