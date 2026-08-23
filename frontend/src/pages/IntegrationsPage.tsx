/**
 * Integrations.
 *
 * Follows docs/11_FRONTEND_UI.md section 44. Its single most important
 * property: the UI must never display a false connected state.
 *
 * "Connected" appears only when the backend has verified the connection with
 * a real request. Configured-but-unverified is shown as exactly that, and
 * testing a connection reports the true outcome — including failure, which is
 * an answer to the question asked, not an error in asking it.
 *
 * No credential is displayed, because none is sent: the backend returns base
 * URL, project key and issue type only.
 */

import { useState } from 'react';

import { IntegrationStatusBadge } from '../features/jira/JiraLifecycle';
import { PageIntro } from '../components/ui/PageIntro';
import { Icon } from '../components/ui/Icon';
import {
  Badge,
  Button,
  Card,
  Meta,
  MetaList,
  Note,
} from '../components/ui/primitives';
import {
  EmptyState,
  ErrorState,
  TableSkeleton,
} from '../components/ui/states';
import { useToast } from '../components/ui/Toast';
import { listIntegrations, testIntegration } from '../services/api';
import { describeError } from '../services/apiClient';
import { formatDateTime, humanize } from '../services/display';
import { useMutation, useQuery } from '../hooks/useQuery';
import type { IntegrationResponse } from '../services/types';

/** Configuration keys the backend returns, in a sensible reading order. */
const CONFIG_LABELS: Record<string, string> = {
  base_url: 'Base URL',
  project_key: 'Project key',
  issue_type: 'Issue type',
};

export function IntegrationsPage() {
  const query = useQuery((signal) => listIntegrations({ signal }), []);

  return (
    <div className="stack">
      <PageIntro
        description="External systems TestSentinel AI can reach, and whether that has actually been verified."
        actions={
          <Button icon="refresh" onClick={query.refetch} loading={query.isFetching}>
            Refresh
          </Button>
        }
      />

      <Note icon="shield">
        Credentials are held by the backend and are never sent to the browser.
        Only non-secret settings are shown here.
      </Note>

      {query.isLoading ? (
        <Card>
          <TableSkeleton rows={3} columns={3} label="Loading integrations" />
        </Card>
      ) : query.error && !query.data ? (
        <ErrorState error={query.error} onRetry={query.refetch} />
      ) : (query.data?.data.length ?? 0) === 0 ? (
        <Card>
          <EmptyState
            icon="integrations"
            title="No integrations registered"
            message="Integrations appear here once they are configured in the backend."
          />
        </Card>
      ) : (
        <div className="grid grid--halves">
          {query.data!.data.map((integration) => (
            <IntegrationCard
              key={integration.id}
              integration={integration}
              onChanged={query.refetch}
            />
          ))}
        </div>
      )}

      <Card title="Not yet supported" icon="info">
        <p className="prose">
          Jenkins and Azure DevOps appear in the product plan (docs/11 section
          44) but no backend integration exists for them yet, so they are not
          listed above. They will appear when the backend supports them — showing
          them now as "Not configured" would suggest configuring them is
          possible.
        </p>
      </Card>
    </div>
  );
}

function IntegrationCard({
  integration,
  onChanged,
}: {
  integration: IntegrationResponse;
  onChanged: () => void;
}) {
  const toast = useToast();
  const mutation = useMutation(testIntegration);
  const [lastResult, setLastResult] = useState<'ok' | 'failed' | null>(null);

  /**
   * Run a real connection test.
   *
   * The endpoint answers 200 whether or not the check succeeded — the stored
   * outcome is the answer. So a resolved response is inspected rather than
   * assumed to mean success.
   */
  const test = async () => {
    try {
      const response = await mutation.run(integration.id);
      const verified = response.data.is_verified;
      setLastResult(verified ? 'ok' : 'failed');
      if (verified) {
        toast.success(
          `${integration.name} connection verified`,
          'The backend reached the external system successfully.',
        );
      } else {
        toast.push({
          tone: 'warning',
          title: `${integration.name} could not be verified`,
          message:
            response.data.last_connection_error ??
            'The connection test did not succeed. The recorded status has been updated.',
          durationMs: 0,
        });
      }
      onChanged();
    } catch (cause) {
      setLastResult('failed');
      toast.error(`${integration.name} connection test failed`, describeError(cause));
    }
  };

  const configEntries = Object.entries(integration.configuration ?? {});

  return (
    <Card
      title={integration.name}
      icon={integration.integration_type === 'JIRA' ? 'jira' : 'integrations'}
      accent={
        integration.status === 'CONNECTED'
          ? 'ok'
          : integration.status === 'ERROR'
            ? 'error'
            : undefined
      }
      actions={<IntegrationStatusBadge integration={integration} />}
    >
      <div className="stack stack--tight">
        {/* The two facts kept deliberately separate. */}
        <div className="row">
          <Badge tone={integration.is_configured ? 'info' : 'neutral'} size="sm">
            {integration.is_configured ? 'Configured' : 'Not configured'}
          </Badge>
          {/*
            Amber only when verification is actually outstanding. For an
            integration that is not configured at all, verification does not
            apply yet, and warning about it competes with the state that
            matters.
          */}
          <Badge
            tone={
              integration.is_verified
                ? 'ok'
                : integration.is_configured
                  ? 'warn'
                  : 'neutral'
            }
            size="sm"
          >
            {integration.is_verified ? 'Verified' : 'Not verified'}
          </Badge>
        </div>

        {!integration.is_configured ? (
          <Note icon="info">
            This integration is not configured. Set its values in the backend
            environment — they are deliberately not editable from the browser,
            because they include credentials.
          </Note>
        ) : !integration.is_verified ? (
          <Note tone="warn" icon="alert">
            Configuration exists but has not been verified. Configuration alone
            does not prove the system can be reached — run a connection test.
          </Note>
        ) : null}

        {configEntries.length > 0 ? (
          <MetaList narrow>
            {configEntries.map(([key, value]) => (
              <Meta key={key} label={CONFIG_LABELS[key] ?? humanize(key)} mono>
                {value}
              </Meta>
            ))}
          </MetaList>
        ) : null}

        <MetaList narrow>
          <Meta label="Recorded status">{humanize(integration.status)}</Meta>
          <Meta label="Last connection test">
            {integration.last_connection_test_at ? (
              formatDateTime(integration.last_connection_test_at)
            ) : (
              <span className="faint">Never tested</span>
            )}
          </Meta>
        </MetaList>

        {integration.last_connection_error ? (
          <div className="inline-error">
            <span className="inline-error__icon">
              <Icon name="alert" size={15} />
            </span>
            <div className="inline-error__body">
              <div>{integration.last_connection_error}</div>
              <div className="inline-error__code">
                Recorded at the last connection test
              </div>
            </div>
          </div>
        ) : null}

        <div className="btn-group">
          <Button
            icon="refresh"
            onClick={() => void test()}
            loading={mutation.isPending}
            disabled={!integration.is_configured}
          >
            Test connection
          </Button>
          {lastResult === 'ok' ? (
            <span className="row row--tight text-sm" style={{ color: 'var(--ok)' }}>
              <Icon name="check" size={13} />
              Verified just now
            </span>
          ) : null}
        </div>

        {!integration.is_configured ? (
          <p className="text-sm faint">
            A connection cannot be tested until the integration is configured.
          </p>
        ) : null}
      </div>
    </Card>
  );
}
