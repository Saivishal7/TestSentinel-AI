/**
 * Settings: configuration status must say what is actually wrong.
 *
 * A "Configured" badge alone hid a provider key that was being rejected on
 * every call, and gave no hint which variable was missing when AI was not
 * configured. The backend now explains each dependency; this page must show
 * that explanation, and must never show a secret.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';

import { SettingsPage } from '../pages/SettingsPage';
import * as api from '../services/api';
import { paginated, renderWithProviders } from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);

beforeEach(() => {
  vi.resetAllMocks();
  mocked.listIntegrations.mockResolvedValue(paginated([]));
});

describe('settings dependency status', () => {
  it('shows why AI analysis is unavailable, naming the variable', async () => {
    mocked.fetchReadiness.mockResolvedValue({
      status: 'ready',
      app_env: 'development',
      demo_mode: false,
      dependencies: {
        database: { status: 'CONNECTED', required: true, verified: true, detail: null },
        ai_provider: {
          status: 'NOT_CONFIGURED',
          required: false,
          verified: false,
          detail:
            'AI analysis is unavailable. AI_PROVIDER is anthropic but ANTHROPIC_API_KEY is not set.',
        },
        jira: {
          status: 'NOT_CONFIGURED',
          required: false,
          verified: false,
          detail: 'Jira submission is unavailable. Not set: JIRA_USER_EMAIL, JIRA_API_TOKEN.',
        },
      },
    });

    renderWithProviders(<SettingsPage />);

    expect(
      await screen.findByText(/ANTHROPIC_API_KEY is not set/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Not set: JIRA_USER_EMAIL, JIRA_API_TOKEN/)).toBeInTheDocument();
  });

  it('shows the last real provider outcome beside a configured badge', async () => {
    mocked.fetchReadiness.mockResolvedValue({
      status: 'ready',
      app_env: 'development',
      demo_mode: false,
      dependencies: {
        database: { status: 'CONNECTED', required: true, verified: true, detail: null },
        ai_provider: {
          status: 'CONFIGURED',
          required: false,
          verified: false,
          detail:
            'Provider anthropic, model claude-opus-5-5. Configuration presence only - readiness does not call the provider. Last analysis attempt (2026-11-29T10:00:00+00:00): FAILED, AI_PROVIDER_AUTH_FAILED.',
        },
      },
    });

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText(/FAILED, AI_PROVIDER_AUTH_FAILED/)).toBeInTheDocument();
    // Configured is never presented as verified.
    expect(screen.getByText('Configured, not verified')).toBeInTheDocument();
  });
});
