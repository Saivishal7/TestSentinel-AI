/**
 * Live system status in the application header.
 *
 * Answers, at a glance, the two questions that make everything else on screen
 * trustworthy or not: is the backend reachable, and is this real data or
 * seeded demonstration data
 * (docs/11_FRONTEND_UI.md sections 6, 44, 46, 60).
 *
 * It reports exactly what /health/ready says. An integration is labelled
 * "Connected" only when the backend verified it; configured-but-unverified is
 * labelled as such, because configuration is not connection
 * (docs/12 sections 6, 9).
 */

import { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';

import { Icon } from '../../components/ui/Icon';
import { Badge, Button, IconButton } from '../../components/ui/primitives';
import { Dialog } from '../../components/ui/Dialog';
import { InlineError } from '../../components/ui/states';
import { fetchReadiness } from '../../services/api';
import { humanize } from '../../services/display';
import { useQuery } from '../../hooks/useQuery';
import type { DependencyReport } from '../../services/types';

const DEPENDENCY_LABELS: Record<string, string> = {
  database: 'PostgreSQL',
  ai_provider: 'AI provider',
  jira: 'Jira',
};

/** How a dependency status reads to a person, without overstating it. */
function statusLabel(report: DependencyReport): string {
  switch (report.status) {
    case 'CONNECTED':
      return 'Connected';
    case 'UNAVAILABLE':
      return 'Unavailable';
    case 'CONFIGURED':
      // Configuration exists and nothing has been verified. This must never
      // read as "Connected".
      return 'Configured, not verified';
    case 'NOT_CONFIGURED':
      return 'Not configured';
    default:
      return humanize(report.status);
  }
}

function statusTone(report: DependencyReport): 'ok' | 'warn' | 'error' | 'neutral' {
  switch (report.status) {
    case 'CONNECTED':
      return 'ok';
    case 'UNAVAILABLE':
      return report.required ? 'error' : 'warn';
    case 'CONFIGURED':
      return 'warn';
    default:
      return 'neutral';
  }
}

export function SystemStatus() {
  const [open, setOpen] = useState(false);

  const query = useQuery(
    (signal) => fetchReadiness({ signal }),
    [],
  );

  const refresh = useCallback(() => query.refetch(), [query]);

  const report = query.data;
  const ready = report?.status === 'ready';
  const unreachable = Boolean(query.error) && report === null;

  return (
    <>
      {report?.demo_mode ? (
        <span
          className="badge badge--demo"
          title="The backend is running in demo mode. Displayed records may be seeded demonstration data."
        >
          <span className="badge__text">Demo mode</span>
        </span>
      ) : null}

      <button
        type="button"
        className="btn btn--ghost btn--sm"
        onClick={() => setOpen(true)}
        aria-label="System status"
      >
        <Badge
          tone={query.isLoading ? 'neutral' : unreachable ? 'error' : ready ? 'ok' : 'warn'}
          size="sm"
        >
          {query.isLoading
            ? 'Checking…'
            : unreachable
              ? 'Backend unreachable'
              : ready
                ? 'System ready'
                : 'Degraded'}
        </Badge>
      </button>

      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="System status"
        description="Reported by the backend readiness check. Nothing here is inferred by the browser."
        footer={
          <>
            <Button icon="refresh" onClick={refresh} loading={query.isFetching}>
              Re-check
            </Button>
            <Link className="btn btn--primary" to="/integrations" onClick={() => setOpen(false)}>
              Open Integrations
            </Link>
          </>
        }
      >
        {unreachable ? (
          <InlineError error={query.error} onRetry={refresh} />
        ) : report ? (
          <div className="stack stack--tight">
            <div className="row row--between">
              <span className="meta__label">Environment</span>
              <span className="mono">{report.app_env}</span>
            </div>
            <div className="row row--between">
              <span className="meta__label">Demo mode</span>
              <span>{report.demo_mode ? 'On' : 'Off'}</span>
            </div>
            <hr className="divider" />
            <ul className="stack stack--tight">
              {Object.entries(report.dependencies).map(([name, dependency]) => (
                <li key={name} className="row row--between">
                  <span className="row row--tight">
                    <span>{DEPENDENCY_LABELS[name] ?? humanize(name)}</span>
                    {dependency.required ? (
                      <span className="faint text-xs">required</span>
                    ) : null}
                  </span>
                  <span className="row row--tight">
                    {/* Reported without a real check — stated, not implied. */}
                    {!dependency.verified && dependency.status === 'CONFIGURED' ? (
                      <span className="faint text-xs">unverified</span>
                    ) : null}
                    <Badge tone={statusTone(dependency)} size="sm">
                      {statusLabel(dependency)}
                    </Badge>
                  </span>
                </li>
              ))}
            </ul>
            {Object.values(report.dependencies).some(
              (dependency) => dependency.detail,
            ) ? (
              <ul className="stack stack--tight text-sm muted">
                {Object.entries(report.dependencies)
                  .filter(([, dependency]) => dependency.detail)
                  .map(([name, dependency]) => (
                    <li key={name}>
                      <strong>{DEPENDENCY_LABELS[name] ?? humanize(name)}:</strong>{' '}
                      {dependency.detail}
                    </li>
                  ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <p className="muted">Checking backend status…</p>
        )}
      </Dialog>
    </>
  );
}

/** A compact refresh control, reused by list screens. */
export function RefreshButton({
  onClick,
  loading,
}: {
  onClick: () => void;
  loading?: boolean;
}) {
  return (
    <IconButton
      icon="refresh"
      label="Refresh"
      onClick={onClick}
      disabled={loading}
    />
  );
}

/** Marks a screen whose data is entirely seeded demonstration data. */
export function DemoScopeNote() {
  return (
    <div className="note note--accent">
      <span className="note__icon">
        <Icon name="info" size={14} />
      </span>
      <div>
        Some records shown here are seeded demonstration data and are marked
        <span className="badge badge--demo badge--sm" style={{ margin: '0 4px' }}>
          <span className="badge__text">Demo</span>
        </span>
        . They are kept separate from real test results throughout the product.
      </div>
    </div>
  );
}
