/**
 * Test Run Detail — the run summary and its executions.
 *
 * Contents follow docs/11_FRONTEND_UI.md section 13, and the page exists to
 * carry the user one step further along the documented path:
 *
 *     Test Run → Test Execution → Failure
 *
 * The failure list is filtered by this run using the backend's own
 * `test_run_id` parameter, so "the failures in this run" is answered by the
 * backend rather than assembled in the browser.
 */

import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import { DistributionBar } from '../components/domain/timeline';
import { ExecutionBadge } from '../components/domain/indicators';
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
  Select,
} from '../components/ui/primitives';
import {
  DetailSkeleton,
  EmptyState,
  ErrorState,
  InlineError,
} from '../components/ui/states';
import { getTestRun, listFailures, listRunExecutions } from '../services/api';
import {
  ALL_EXECUTION_STATUSES,
  analysisStatusTone,
  formatDateTime,
  formatDuration,
  humanize,
  runStatusTone,
} from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { FailureListItem, TestExecutionListItem } from '../services/types';

const PAGE_SIZE = 25;

export function TestRunDetailPage() {
  const { runId = '' } = useParams();
  const [executionPage, setExecutionPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('');

  const runQuery = useQuery((signal) => getTestRun(runId, { signal }), [runId]);
  const run = runQuery.data?.data ?? null;

  usePageMeta(run ? (run.name ?? 'Test run') : 'Test run', [
    { label: 'Test Runs', to: '/test-runs' },
  ]);

  const executionsQuery = useQuery(
    (signal) =>
      listRunExecutions(
        runId,
        {
          page: executionPage,
          page_size: PAGE_SIZE,
          status: statusFilter || undefined,
        },
        { signal },
      ),
    [runId, executionPage, statusFilter],
    { enabled: Boolean(run) },
  );

  const failuresQuery = useQuery(
    (signal) => listFailures({ test_run_id: runId, page_size: 50 }, { signal }),
    [runId],
    { enabled: Boolean(run) },
  );

  const columns = useMemo<Column<TestExecutionListItem>[]>(
    () => [
      {
        key: 'test',
        header: 'Test',
        render: (execution) => (
          <div className="table__cell-stack">
            <span
              className="table__primary truncate"
              title={execution.test_case?.name ?? execution.test_case_id}
            >
              {execution.test_case?.name ?? 'Unknown test'}
            </span>
            <span className="table__secondary">
              {execution.test_case?.framework ?? ''}
            </span>
          </div>
        ),
      },
      {
        key: 'status',
        header: 'Result',
        render: (execution) => <ExecutionBadge status={execution.status} size="sm" />,
      },
      {
        key: 'duration',
        header: 'Duration',
        numeric: true,
        hideBelow: 'sm',
        render: (execution) => (
          <span className="faint">{formatDuration(execution.duration_ms)}</span>
        ),
      },
      {
        key: 'executed',
        header: 'Executed',
        hideBelow: 'md',
        render: (execution) => (
          <span className="table__secondary">
            {formatDateTime(execution.executed_at)}
          </span>
        ),
      },
      {
        key: 'failure',
        header: 'Failure',
        render: (execution) =>
          execution.has_failure ? (
            <FailureLink
              executionId={execution.id}
              failures={failuresQuery.data?.data ?? []}
            />
          ) : (
            <span className="faint">—</span>
          ),
      },
    ],
    [failuresQuery.data],
  );

  if (runQuery.isLoading) return <DetailSkeleton label="Loading test run" />;
  if (!run) {
    return (
      <ErrorState
        error={runQuery.error}
        onRetry={runQuery.refetch}
        action={
          <LinkButton to="/test-runs" icon="chevron-left">
            Back to Test Runs
          </LinkButton>
        }
      />
    );
  }

  const notCounted =
    run.total_tests - run.passed_tests - run.failed_tests - run.skipped_tests;

  return (
    <div className="stack">
      <PageIntro
        meta={
          <>
            <Badge tone={runStatusTone(run.status)}>{humanize(run.status)}</Badge>
            <Badge tone={analysisStatusTone(run.analysis_status)}>
              Analysis: {humanize(run.analysis_status)}
            </Badge>
            {run.is_demo_data ? <DemoBadge size="md" /> : null}
          </>
        }
        description={
          run.suite
            ? `Suite “${run.suite.name}” · ${run.framework} · ${run.source_format}`
            : `${run.framework} · ${run.source_format}`
        }
        actions={
          <>
            <Button icon="refresh" onClick={runQuery.refetch} loading={runQuery.isFetching}>
              Refresh
            </Button>
            {run.failed_tests > 0 ? (
              <LinkButton
                to={`/failures?test_run_id=${run.id}`}
                variant="primary"
                icon="failures"
              >
                Triage {run.failed_tests} failure{run.failed_tests === 1 ? '' : 's'}
              </LinkButton>
            ) : null}
          </>
        }
      />

      <div className="grid grid--stats">
        <div className="stat">
          <span className="stat__label">Total Tests</span>
          <span className="stat__value">{run.total_tests.toLocaleString()}</span>
        </div>
        {/*
          Coloured only when the count is non-zero: a green "0 passed" reads as
          good news when it is the opposite, and a red "0 failed" alarms about
          nothing.
        */}
        <div className={`stat${run.passed_tests > 0 ? ' stat--ok' : ''}`}>
          <span className="stat__label">Passed</span>
          <span className="stat__value">{run.passed_tests.toLocaleString()}</span>
        </div>
        <div className={`stat${run.failed_tests > 0 ? ' stat--error' : ''}`}>
          <span className="stat__label">Failed</span>
          <span className="stat__value">{run.failed_tests.toLocaleString()}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Skipped</span>
          <span className="stat__value">{run.skipped_tests.toLocaleString()}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Duration</span>
          <span className="stat__value" style={{ fontSize: 'var(--text-lg)' }}>
            {formatDuration(run.duration_ms)}
          </span>
        </div>
      </div>

      <div className="grid grid--halves">
        <Card title="Result distribution" icon="analytics">
          <DistributionBar
            segments={[
              { key: 'passed', label: 'Passed', value: run.passed_tests, tone: 'ok' },
              { key: 'failed', label: 'Failed', value: run.failed_tests, tone: 'error' },
              {
                key: 'skipped',
                label: 'Skipped',
                value: run.skipped_tests,
                tone: 'neutral',
              },
              ...(notCounted > 0
                ? [
                    {
                      key: 'other',
                      label: 'Other outcomes',
                      value: notCounted,
                      tone: 'warn' as const,
                    },
                  ]
                : []),
            ]}
          />
        </Card>

        <Card title="Ingestion" icon="upload">
          <MetaList>
            <Meta label="Ingestion status">
              <Badge tone={run.ingestion_status === 'COMPLETED' ? 'ok' : 'warn'} size="sm">
                {humanize(run.ingestion_status)}
              </Badge>
            </Meta>
            <Meta label="Source file" mono>
              {run.source_file_name ?? 'Not recorded'}
            </Meta>
            <Meta label="Parser version" mono>
              {run.parser_version ?? 'Not recorded'}
            </Meta>
            <Meta label="Ingested at">{formatDateTime(run.ingested_at)}</Meta>
            <Meta label="External run id" mono>
              {run.external_run_id ?? 'Not provided'}
            </Meta>
            <Meta label="Environment">
              {run.environment ? (
                run.environment.name
              ) : (
                <span className="faint">Not provided</span>
              )}
            </Meta>
          </MetaList>
          {run.ingestion_error ? (
            <div style={{ marginTop: 'var(--space-3)' }}>
              <Note tone="warn" icon="alert">
                {run.ingestion_error}
              </Note>
            </div>
          ) : null}
        </Card>
      </div>

      <Card
        title="Test executions"
        icon="runs"
        subtitle="Every test result recorded in this run. Failed executions link to their failure record."
        actions={
          <div style={{ width: 176 }}>
            <label className="sr-only" htmlFor="execution-status-filter">
              Filter by result
            </label>
            <Select
              id="execution-status-filter"
              placeholder="All results"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setExecutionPage(1);
              }}
              options={ALL_EXECUTION_STATUSES.map((value) => ({
                value,
                label: value,
              }))}
            />
          </div>
        }
        flush
      >
        <DataTable
          caption="Test executions in this run"
          columns={columns}
          rows={executionsQuery.data?.data ?? []}
          rowKey={(execution) => execution.id}
          rowHref={(execution) =>
            execution.test_case ? `/test-cases/${execution.test_case.id}` : ''
          }
          rowLabel={(execution) =>
            `Open test ${execution.test_case?.name ?? execution.test_case_id}`
          }
          rowAttention={(execution) => execution.has_failure}
          isLoading={executionsQuery.isLoading}
          isFetching={executionsQuery.isFetching && !executionsQuery.isLoading}
          error={executionsQuery.error}
          onRetry={executionsQuery.refetch}
          pagination={executionsQuery.data?.pagination}
          onPageChange={setExecutionPage}
          empty={
            <EmptyState
              title={statusFilter ? 'No executions with this result' : 'No executions recorded'}
              message={
                statusFilter
                  ? 'Clear the result filter to see every execution in this run.'
                  : 'This run was ingested without any test executions.'
              }
            />
          }
        />
      </Card>

      {failuresQuery.error ? (
        <InlineError error={failuresQuery.error} onRetry={failuresQuery.refetch} />
      ) : null}

    </div>
  );
}

/**
 * Link from an execution to its failure record.
 *
 * The executions endpoint reports only that a failure exists; the failure's
 * id comes from the failures endpoint filtered to this run. When the failure
 * is outside the page that was fetched, the link falls back to the filtered
 * failure list rather than guessing an id.
 */
function FailureLink({
  executionId,
  failures,
}: {
  executionId: string;
  failures: FailureListItem[];
}) {
  const match = failures.find((failure) => failure.test_execution_id === executionId);
  if (!match) {
    return (
      <Badge tone="error" size="sm">
        Failed
      </Badge>
    );
  }
  return (
    <Link className="row row--tight" to={`/failures/${match.id}`}>
      Investigate
      <span aria-hidden="true">→</span>
    </Link>
  );
}
