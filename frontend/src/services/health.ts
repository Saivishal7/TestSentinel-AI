/**
 * Backend health/readiness queries.
 *
 * This is the only backend capability that exists in the foundation build.
 * Feature services (test runs, failures, analysis, flakiness, Jira) are added
 * in their own phases.
 */

import { apiClient } from './apiClient';

export type DependencyStatus =
  | 'CONNECTED'
  | 'UNAVAILABLE'
  | 'CONFIGURED'
  | 'NOT_CONFIGURED';

export interface DependencyReport {
  status: DependencyStatus;
  required: boolean;
  /** True only when the status was confirmed by a real check. */
  verified: boolean;
  detail: string | null;
}

export interface ReadinessReport {
  status: 'ready' | 'not_ready';
  app_env: string;
  demo_mode: boolean;
  dependencies: Record<string, DependencyReport>;
}

/**
 * Fetch the readiness report.
 *
 * The endpoint answers 503 when a required dependency is down but still
 * returns a complete report. That is a meaningful answer, not a transport
 * failure, so 503 is accepted and parsed.
 */
export function fetchReadiness(signal?: AbortSignal): Promise<ReadinessReport> {
  return apiClient.get<ReadinessReport>('/health/ready', {
    signal,
    acceptStatuses: [503],
  });
}
