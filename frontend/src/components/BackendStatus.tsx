/**
 * Live backend dependency status.
 *
 * Shows exactly what the backend reports and nothing more. In particular, an
 * integration is only ever labelled "Connected" when the backend verified it;
 * configured-but-unverified integrations are labelled as such
 * (docs/11_FRONTEND_UI.md sections 44, 59; docs/06_DATA_MODEL.md section 31).
 */

import { useCallback, useEffect, useState } from 'react';

import { ErrorState, LoadingState } from './states';
import { ApiError, NetworkError } from '../services/apiClient';
import { fetchReadiness } from '../services/health';
import type { DependencyReport, ReadinessReport } from '../services/health';

type Load =
  | { kind: 'loading' }
  | { kind: 'loaded'; report: ReadinessReport }
  | { kind: 'error'; message: string };

const DEPENDENCY_LABELS: Record<string, string> = {
  database: 'PostgreSQL',
  ai_provider: 'AI provider',
  jira: 'Jira',
};

function badgeClass(status: DependencyReport['status']): string {
  switch (status) {
    case 'CONNECTED':
      return 'badge badge--ok';
    case 'UNAVAILABLE':
      return 'badge badge--error';
    case 'CONFIGURED':
      return 'badge badge--warn';
    default:
      return 'badge badge--neutral';
  }
}

function statusLabel(report: DependencyReport): string {
  switch (report.status) {
    case 'CONNECTED':
      return 'Connected';
    case 'UNAVAILABLE':
      return 'Unavailable';
    // Configuration is present but nothing was verified, so this must not
    // read as "Connected".
    case 'CONFIGURED':
      return 'Configured (not verified)';
    default:
      return 'Not configured';
  }
}

export function BackendStatus() {
  const [state, setState] = useState<Load>({ kind: 'loading' });

  const load = useCallback((signal?: AbortSignal) => {
    setState({ kind: 'loading' });
    fetchReadiness(signal)
      .then((report) => setState({ kind: 'loaded', report }))
      .catch((error: unknown) => {
        if (signal?.aborted) return;
        if (error instanceof NetworkError) {
          setState({
            kind: 'error',
            message:
              'The TestSentinel AI backend is unreachable. Start the backend, ' +
              'then retry.',
          });
          return;
        }
        if (error instanceof ApiError) {
          setState({ kind: 'error', message: `${error.code}: ${error.message}` });
          return;
        }
        setState({ kind: 'error', message: 'The status check could not be completed.' });
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  if (state.kind === 'loading') {
    return <LoadingState label="Checking backend status" />;
  }

  if (state.kind === 'error') {
    return (
      <ErrorState
        title="Backend status unavailable"
        message={state.message}
        onRetry={() => load()}
      />
    );
  }

  const { report } = state;
  return (
    <div>
      <p style={{ marginTop: 0 }}>
        <span
          className={
            report.status === 'ready' ? 'badge badge--ok' : 'badge badge--error'
          }
        >
          {report.status === 'ready' ? 'Ready' : 'Not ready'}
        </span>{' '}
        <span style={{ color: 'var(--color-text-muted)' }}>
          environment: {report.app_env}
        </span>
      </p>
      <ul className="dependency-list">
        {Object.entries(report.dependencies).map(([name, dependency]) => (
          <li key={name} className="dependency-list__item">
            <span className="dependency-list__name">
              {DEPENDENCY_LABELS[name] ?? name}
            </span>
            <span className={badgeClass(dependency.status)}>
              {statusLabel(dependency)}
            </span>
            {dependency.detail ? (
              <span className="dependency-list__detail">{dependency.detail}</span>
            ) : null}
          </li>
        ))}
      </ul>
      <button
        type="button"
        className="button"
        style={{ marginTop: 16 }}
        onClick={() => load()}
      >
        Refresh
      </button>
    </div>
  );
}
