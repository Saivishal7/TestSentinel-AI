/**
 * Public frontend configuration.
 *
 * Everything here is embedded into the browser bundle and is publicly
 * readable. Secrets (AI keys, Jira credentials, database passwords) must
 * never appear in this file or in any VITE_ variable.
 *
 * Reference: docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 6, 32
 */

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';

function readApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL?.trim();
  if (!configured) {
    // A missing value is a configuration problem, not a reason to guess a
    // production URL. The local default keeps development working and is
    // surfaced in the console.
    console.warn(
      `VITE_API_BASE_URL is not set; falling back to ${DEFAULT_API_BASE_URL}. ` +
        'Copy frontend/.env.example to frontend/.env to configure it.',
    );
    return DEFAULT_API_BASE_URL;
  }
  return configured.replace(/\/+$/, '');
}

export const config = {
  apiBaseUrl: readApiBaseUrl(),
  appName: 'TestSentinel AI',
} as const;
