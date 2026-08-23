/**
 * Failure Cluster Detail.
 *
 * Fields follow docs/11_FRONTEND_UI.md section 34 and complete the documented
 * navigation Cluster → Signature → Failure.
 *
 * The similarity score is presented as what it is: a measure of how alike the
 * members look. The backend's own `similarity_note` carries the caveat.
 */

import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Button,
  Card,
  DemoBadge,
  LinkButton,
  Meta,
  MetaList,
  Note,
} from '../components/ui/primitives';
import {
  DetailSkeleton,
  EmptyState,
  ErrorState,
} from '../components/ui/states';
import { getCluster, listClusterFailures } from '../services/api';
import {
  formatDateTime,
  formatDecimal,
  formatRelative,
  humanize,
} from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { PatternFailureListItem } from '../services/types';

const PAGE_SIZE = 20;

export function ClusterDetailPage() {
  const { clusterId = '' } = useParams();
  const [page, setPage] = useState(1);

  const clusterQuery = useQuery(
    (signal) => getCluster(clusterId, { signal }),
    [clusterId],
  );
  const failuresQuery = useQuery(
    (signal) =>
      listClusterFailures(clusterId, { page, page_size: PAGE_SIZE }, { signal }),
    [clusterId, page],
  );

  const cluster = clusterQuery.data?.data ?? null;

  usePageMeta(cluster?.name ?? 'Failure cluster', [
    { label: 'Failure Clusters', to: '/failure-clusters' },
  ]);

  const columns = useMemo<Column<PatternFailureListItem>[]>(
    () => [
      {
        key: 'test',
        header: 'Test',
        render: (failure) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate">
              {failure.test_case?.name ?? 'Unknown test'}
            </span>
            <span className="table__secondary truncate">
              {failure.exception_type ?? 'No exception type'}
            </span>
          </div>
        ),
      },
      {
        key: 'run',
        header: 'Run',
        hideBelow: 'md',
        render: (failure) =>
          failure.test_run ? (
            <Link
              to={`/test-runs/${failure.test_run.id}`}
              className="table__secondary truncate"
            >
              {failure.test_run.name ?? failure.test_run.id.slice(0, 8)}
            </Link>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'environment',
        header: 'Environment',
        hideBelow: 'lg',
        render: (failure) =>
          failure.environment ? (
            <Badge tone="neutral" size="sm">
              {failure.environment.name}
            </Badge>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'when',
        header: 'Failed',
        render: (failure) => (
          <span
            className="table__secondary nowrap"
            title={formatDateTime(failure.executed_at)}
          >
            {formatRelative(failure.executed_at)}
          </span>
        ),
      },
    ],
    [],
  );

  if (clusterQuery.isLoading) return <DetailSkeleton label="Loading cluster" />;

  if (!cluster) {
    return (
      <ErrorState
        error={clusterQuery.error}
        onRetry={clusterQuery.refetch}
        action={
          <LinkButton to="/failure-clusters" icon="chevron-left">
            Back to Failure Clusters
          </LinkButton>
        }
      />
    );
  }

  return (
    <div className="stack">
      <PageIntro
        meta={
          <>
            <Badge tone={cluster.status === 'ACTIVE' ? 'info' : 'neutral'} icon="cluster">
              {humanize(cluster.status)}
            </Badge>
            <Badge tone="neutral">
              {cluster.counts.occurrence_count} occurrence
              {cluster.counts.occurrence_count === 1 ? '' : 's'}
            </Badge>
            {cluster.is_demo_data ? <DemoBadge size="md" /> : null}
          </>
        }
        description={cluster.description ?? 'Failures grouped by observable similarity.'}
        actions={
          <>
            <Button
              icon="refresh"
              onClick={() => {
                clusterQuery.refetch();
                failuresQuery.refetch();
              }}
              loading={clusterQuery.isFetching}
            >
              Refresh
            </Button>
            {cluster.representative_signature_id ? (
              <LinkButton
                to={`/failure-signatures/${cluster.representative_signature_id}`}
                variant="primary"
                icon="signature"
              >
                Representative signature
              </LinkButton>
            ) : null}
          </>
        }
      />

      <Note icon="info">{cluster.similarity_note}</Note>

      <div className="grid grid--stats">
        <div className="stat">
          <span className="stat__label">Occurrences</span>
          <span className="stat__value">{cluster.counts.occurrence_count}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Affected Tests</span>
          <span className="stat__value">{cluster.counts.affected_test_count}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Affected Suites</span>
          <span className="stat__value">{cluster.counts.affected_suite_count}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Environments</span>
          <span className="stat__value">
            {cluster.counts.affected_environment_count}
          </span>
        </div>
        <div className="stat">
          <span className="stat__label">Similarity</span>
          <span className="stat__value">{formatDecimal(cluster.similarity_score)}</span>
          <span className="stat__meta">How alike the members look</span>
        </div>
      </div>

      <div className="grid grid--investigate">
        <div className="stack">
          {cluster.representative_signature ? (
            <Card
              title="Representative signature"
              icon="signature"
              subtitle="The pattern that best characterises this cluster."
            >
              <div className="stack stack--tight">
                <p
                  className="prose mono"
                  style={{ background: 'var(--surface-inset)', padding: 'var(--space-3)', borderRadius: 'var(--radius)' }}
                >
                  {cluster.representative_signature.normalized_error_pattern ??
                    cluster.representative_signature.signature_key}
                </p>
                <MetaList>
                  <Meta label="Exception" mono>
                    {cluster.representative_signature.exception_type ?? (
                      <span className="faint">Not captured</span>
                    )}
                  </Meta>
                  <Meta label="HTTP status" mono>
                    {cluster.representative_signature.http_status ?? (
                      <span className="faint">Not applicable</span>
                    )}
                  </Meta>
                  <Meta label="Endpoint" mono>
                    {cluster.representative_signature.endpoint ?? (
                      <span className="faint">Not captured</span>
                    )}
                  </Meta>
                  <Meta label="Component">
                    {cluster.representative_signature.application_component ?? (
                      <span className="faint">Not captured</span>
                    )}
                  </Meta>
                </MetaList>
                <LinkButton
                  to={`/failure-signatures/${cluster.representative_signature.id}`}
                  size="sm"
                  icon="signature"
                >
                  Open signature
                </LinkButton>
              </div>
            </Card>
          ) : null}

          <Card
            title="Failures in this cluster"
            icon="failures"
            flush
            subtitle="Each is investigated on its own evidence. Cluster membership does not decide a triage outcome."
          >
            <DataTable
              caption="Failures in this cluster"
              columns={columns}
              rows={failuresQuery.data?.data ?? []}
              rowKey={(failure) => failure.id}
              rowHref={(failure) => `/failures/${failure.id}`}
              rowLabel={(failure) =>
                `Investigate failure in ${failure.test_case?.name ?? failure.id}`
              }
              isLoading={failuresQuery.isLoading}
              error={failuresQuery.error}
              onRetry={failuresQuery.refetch}
              pagination={failuresQuery.data?.pagination}
              onPageChange={setPage}
              empty={
                <EmptyState
                  inline
                  icon="failures"
                  title="No failures listed"
                  message="No failure records are currently associated with this cluster."
                />
              }
            />
          </Card>
        </div>

        <div className="stack">
          <Card title="Cluster identity" icon="cluster">
            <MetaList narrow>
              <Meta label="Name">{cluster.name}</Meta>
              <Meta label="Status">{humanize(cluster.status)}</Meta>
              <Meta label="First seen">
                {formatDateTime(cluster.counts.first_seen_at)}
              </Meta>
              <Meta label="Last seen">
                {formatDateTime(cluster.counts.last_seen_at)}
              </Meta>
              <Meta label="Cluster id" mono>
                {cluster.id}
              </Meta>
            </MetaList>
          </Card>

          {cluster.affected_tests.length > 0 ? (
            <Card title="Affected tests" icon="file">
              <ul className="stack stack--tight">
                {cluster.affected_tests.map((entry) => (
                  <li key={entry.test_case.id} className="row row--between">
                    <Link to={`/test-cases/${entry.test_case.id}`} className="truncate">
                      {entry.test_case.name}
                    </Link>
                    <Badge tone="neutral" size="sm">
                      {entry.occurrence_count}
                    </Badge>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          {cluster.affected_environments.length > 0 ? (
            <Card title="Affected environments" icon="integrations">
              <ul className="stack stack--tight">
                {cluster.affected_environments.map((entry, index) => (
                  <li
                    key={entry.environment?.id ?? `env-${index}`}
                    className="row row--between"
                  >
                    <span className="truncate">
                      {entry.environment?.name ?? 'Unspecified environment'}
                    </span>
                    <Badge tone="neutral" size="sm">
                      {entry.occurrence_count}
                    </Badge>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
