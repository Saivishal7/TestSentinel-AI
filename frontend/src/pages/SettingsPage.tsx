/**
 * Settings.
 *
 * docs/11_FRONTEND_UI.md section 45 lists AI provider, analysis, flakiness,
 * integration and application configuration — and requires that sensitive
 * credentials are never displayed in plain text.
 *
 * TestSentinel AI is configured through backend environment variables
 * (docs/14), and there is no settings-write endpoint. So this screen is
 * deliberately a READ-ONLY view of the configuration the backend is willing
 * to report, with an honest statement of where each value is actually
 * changed. Editable-looking controls that silently do nothing would be worse
 * than none at all.
 *
 * Every value shown comes from /health/ready or /integrations. No credential
 * is requested, received or rendered.
 */

import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Button,
  Card,
  LinkButton,
  Meta,
  MetaList,
  Note,
} from '../components/ui/primitives';
import { ErrorState, TableSkeleton } from '../components/ui/states';
import { fetchReadiness, listIntegrations } from '../services/api';
import { humanize } from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { DependencyReport } from '../services/types';

function dependencyTone(report: DependencyReport): 'ok' | 'warn' | 'error' | 'neutral' {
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

function dependencyLabel(report: DependencyReport): string {
  if (report.status === 'CONFIGURED') return 'Configured, not verified';
  return humanize(report.status);
}

export function SettingsPage() {
  const readinessQuery = useQuery((signal) => fetchReadiness({ signal }), []);
  const integrationsQuery = useQuery((signal) => listIntegrations({ signal }), []);

  const readiness = readinessQuery.data ?? null;

  return (
    <div className="stack">
      <PageIntro
        description="How this TestSentinel AI instance is configured. Values are set in the backend environment and are shown here read-only."
        actions={
          <Button
            icon="refresh"
            onClick={() => {
              readinessQuery.refetch();
              integrationsQuery.refetch();
            }}
            loading={readinessQuery.isFetching}
          >
            Refresh
          </Button>
        }
      />

      <Note icon="shield">
        Credentials — the AI provider key, the Jira API token, the database
        password — are held by the backend and never sent to the browser. They
        cannot be displayed or changed here by design.
      </Note>

      {readinessQuery.isLoading ? (
        <Card>
          <TableSkeleton rows={3} columns={2} label="Loading configuration" />
        </Card>
      ) : !readiness ? (
        <ErrorState
          title="Configuration could not be read"
          error={readinessQuery.error}
          onRetry={readinessQuery.refetch}
        />
      ) : (
        <div className="grid grid--halves">
          <Card title="Application" icon="settings">
            <MetaList narrow>
              <Meta label="Environment" mono>
                {readiness.app_env}
              </Meta>
              <Meta label="Demo mode">
                {readiness.demo_mode ? (
                  <span className="row row--tight">
                    <Badge tone="accent" size="sm">
                      On
                    </Badge>
                    <span className="text-sm muted">
                      Seeded demonstration records are marked throughout the UI.
                    </span>
                  </span>
                ) : (
                  <Badge tone="neutral" size="sm">
                    Off
                  </Badge>
                )}
              </Meta>
              <Meta label="Overall readiness">
                <Badge tone={readiness.status === 'ready' ? 'ok' : 'error'} size="sm">
                  {readiness.status === 'ready' ? 'Ready' : 'Not ready'}
                </Badge>
              </Meta>
            </MetaList>
            <p className="text-sm faint" style={{ marginTop: 'var(--space-3)' }}>
              Set with <span className="mono">APP_ENV</span> and{' '}
              <span className="mono">DEMO_MODE</span> in the backend environment.
            </p>
          </Card>

          <Card title="Dependencies" icon="integrations">
            <ul className="stack stack--tight">
              {Object.entries(readiness.dependencies).map(([name, dependency]) => (
                <li key={name} className="stack stack--tight">
                  <span className="row row--between">
                    <span className="row row--tight">
                      <span>{humanize(name)}</span>
                      {dependency.required ? (
                        <span className="faint text-xs">required</span>
                      ) : (
                        <span className="faint text-xs">optional</span>
                      )}
                    </span>
                    <Badge tone={dependencyTone(dependency)} size="sm">
                      {dependencyLabel(dependency)}
                    </Badge>
                  </span>
                  {/* The backend's own explanation: which variable is missing,
                      or what happened the last time the provider was called.
                      Never a secret value. */}
                  {dependency.detail ? (
                    <span className="text-sm muted">{dependency.detail}</span>
                  ) : null}
                </li>
              ))}
            </ul>
            <p className="text-sm faint" style={{ marginTop: 'var(--space-3)' }}>
              A dependency reported as "Configured, not verified" has settings but
              has not been contacted successfully.
            </p>
          </Card>
        </div>
      )}

      <Card
        title="Integrations"
        icon="integrations"
        subtitle="Non-secret settings, and whether the connection has been verified."
        actions={
          <LinkButton to="/integrations" size="sm" iconAfter="arrow-right">
            Manage
          </LinkButton>
        }
      >
        {integrationsQuery.isLoading ? (
          <TableSkeleton rows={2} columns={2} label="Loading integrations" />
        ) : (integrationsQuery.data?.data.length ?? 0) === 0 ? (
          <p className="muted text-sm">No integrations are registered.</p>
        ) : (
          <ul className="stack stack--tight">
            {integrationsQuery.data!.data.map((integration) => (
              <li key={integration.id} className="row row--between">
                <span className="row row--tight">
                  <span>{integration.name}</span>
                  {integration.configuration.project_key ? (
                    <span className="tech-id">
                      {integration.configuration.project_key}
                    </span>
                  ) : null}
                </span>
                <span className="row row--tight">
                  <Badge tone={integration.is_configured ? 'info' : 'neutral'} size="sm">
                    {integration.is_configured ? 'Configured' : 'Not configured'}
                  </Badge>
                  <Badge tone={integration.is_verified ? 'ok' : 'warn'} size="sm">
                    {integration.is_verified ? 'Verified' : 'Not verified'}
                  </Badge>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Analysis and flakiness settings" icon="sparkles">
        <p className="prose">
          Analysis behaviour, the confidence rubric and the flakiness thresholds
          are backend configuration and are applied when a result is computed.
          The API exposes no endpoint for reading or changing them, so nothing is
          shown here rather than a guess at their values.
        </p>
        <p className="prose" style={{ marginTop: 'var(--space-2)' }}>
          The engine version and rubric version that produced any given result
          are recorded on that result and are visible where it is displayed — on
          a failure's AI assessment and on a test's flakiness card.
        </p>
      </Card>
    </div>
  );
}
