/**
 * Failure Signature Detail.
 *
 * Fields follow docs/11_FRONTEND_UI.md section 33, plus the member failures
 * so the documented path Signature → Failure works.
 *
 * The backend supplies its own `similarity_note`; it is rendered rather than
 * paraphrased, so the product's careful wording about similarity versus root
 * cause cannot drift between the two layers.
 */

import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import { CodeBlock } from '../components/domain/evidence';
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
import { getSignature, listSignatureFailures } from '../services/api';
import { formatDateTime, formatRelative } from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { PatternFailureListItem } from '../services/types';

const PAGE_SIZE = 20;

export function SignatureDetailPage() {
  const { signatureId = '' } = useParams();
  const [page, setPage] = useState(1);

  const signatureQuery = useQuery(
    (signal) => getSignature(signatureId, { signal }),
    [signatureId],
  );
  const failuresQuery = useQuery(
    (signal) =>
      listSignatureFailures(signatureId, { page, page_size: PAGE_SIZE }, { signal }),
    [signatureId, page],
  );

  const signature = signatureQuery.data?.data ?? null;

  usePageMeta(signature?.exception_type ?? 'Failure signature', [
    { label: 'Failure Signatures', to: '/failure-signatures' },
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
              {failure.test_run?.name ?? 'Unnamed run'}
            </span>
          </div>
        ),
      },
      {
        key: 'message',
        header: 'Error',
        hideBelow: 'md',
        render: (failure) =>
          failure.error_message_excerpt ? (
            <span
              className="table__mono truncate"
              title={failure.error_message_excerpt}
              style={{ maxWidth: 320, display: 'inline-block' }}
            >
              {failure.error_message_excerpt}
            </span>
          ) : (
            <span className="faint">Not captured</span>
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

  if (signatureQuery.isLoading) return <DetailSkeleton label="Loading signature" />;

  if (!signature) {
    return (
      <ErrorState
        error={signatureQuery.error}
        onRetry={signatureQuery.refetch}
        action={
          <LinkButton to="/failure-signatures" icon="chevron-left">
            Back to Failure Signatures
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
            <Badge tone="info" icon="signature">
              {signature.counts.occurrence_count} occurrence
              {signature.counts.occurrence_count === 1 ? '' : 's'}
            </Badge>
            {signature.exception_type ? (
              <Badge tone="error">{signature.exception_type}</Badge>
            ) : null}
            {signature.is_demo_data ? <DemoBadge size="md" /> : null}
          </>
        }
        description="Failures whose errors normalise to the same shape."
        actions={
          <>
            <Button
              icon="refresh"
              onClick={() => {
                signatureQuery.refetch();
                failuresQuery.refetch();
              }}
              loading={signatureQuery.isFetching}
            >
              Refresh
            </Button>
            {signature.cluster_id ? (
              <LinkButton
                to={`/failure-clusters/${signature.cluster_id}`}
                variant="primary"
                icon="cluster"
              >
                View cluster
              </LinkButton>
            ) : null}
          </>
        }
      />

      <Note icon="info">{signature.similarity_note}</Note>

      <div className="grid grid--stats">
        <div className="stat">
          <span className="stat__label">Occurrences</span>
          <span className="stat__value">{signature.counts.occurrence_count}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Affected Tests</span>
          <span className="stat__value">{signature.counts.affected_test_count}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Affected Suites</span>
          <span className="stat__value">{signature.counts.affected_suite_count}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Environments</span>
          <span className="stat__value">
            {signature.counts.affected_environment_count}
          </span>
        </div>
        <div className="stat">
          <span className="stat__label">Last Seen</span>
          <span className="stat__value" style={{ fontSize: 'var(--text-lg)' }}>
            {signature.counts.last_seen_at
              ? formatRelative(signature.counts.last_seen_at)
              : '—'}
          </span>
        </div>
      </div>

      <div className="grid grid--investigate">
        <div className="stack">
          <Card title="Normalized pattern" icon="signature">
            <div className="stack stack--tight">
              <CodeBlock
                label="Normalized error pattern"
                content={signature.normalized_error_pattern}
                emptyMessage="No normalized pattern was derived for this signature."
                wrap
              />
              <p className="text-sm faint">
                Variable parts of the original error — ids, timestamps, numbers —
                are replaced during normalisation so that recurrences of the same
                problem group together. The original message on each failure is
                unchanged.
              </p>
            </div>
          </Card>

          <Card
            title="Failures with this signature"
            icon="failures"
            flush
            subtitle="Open any of them to investigate on its own evidence."
          >
            <DataTable
              caption="Failures with this signature"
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
                  message="No failure records are currently associated with this signature."
                />
              }
            />
          </Card>
        </div>

        <div className="stack">
          <Card title="Signature attributes" icon="file">
            <MetaList narrow>
              <Meta label="Exception type" mono>
                {signature.exception_type ?? (
                  <span className="faint">Not captured</span>
                )}
              </Meta>
              <Meta label="HTTP status" mono>
                {signature.http_status ?? <span className="faint">Not applicable</span>}
              </Meta>
              <Meta label="Endpoint" mono>
                {signature.endpoint ?? <span className="faint">Not captured</span>}
              </Meta>
              <Meta label="Application component">
                {signature.application_component ?? (
                  <span className="faint">Not captured</span>
                )}
              </Meta>
              <Meta label="Locator" mono>
                {signature.locator ?? <span className="faint">Not captured</span>}
              </Meta>
              <Meta label="Assertion pattern" mono>
                {signature.assertion_pattern ?? (
                  <span className="faint">Not captured</span>
                )}
              </Meta>
              <Meta label="Timeout pattern" mono>
                {signature.timeout_pattern ?? (
                  <span className="faint">Not captured</span>
                )}
              </Meta>
              <Meta label="First seen">
                {formatDateTime(signature.counts.first_seen_at)}
              </Meta>
              <Meta label="Signature key" mono>
                {signature.signature_key}
              </Meta>
            </MetaList>
          </Card>

          {signature.affected_tests.length > 0 ? (
            <Card title="Affected tests" icon="file">
              <ul className="stack stack--tight">
                {signature.affected_tests.map((entry) => (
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

          {signature.affected_environments.length > 0 ? (
            <Card title="Affected environments" icon="integrations">
              <ul className="stack stack--tight">
                {signature.affected_environments.map((entry, index) => (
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
              <p className="text-sm faint" style={{ marginTop: 'var(--space-2)' }}>
                A pattern confined to one environment often points somewhere
                different from one that appears everywhere.
              </p>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
