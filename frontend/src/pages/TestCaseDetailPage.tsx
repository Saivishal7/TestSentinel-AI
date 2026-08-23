/**
 * Test Case Detail — the longitudinal view of one automated test.
 *
 * Contents follow docs/11_FRONTEND_UI.md section 35. Four reads compose it:
 *
 *     GET /test-cases/{id}            identity and execution counts
 *     GET /test-cases/{id}/history    canonical execution history
 *     GET /test-cases/{id}/flakiness  the persisted flakiness assessment
 *     GET /failures?test_case_id=     this test's failure record
 *
 * The execution sequence is rendered in the order the history service
 * returned it. "Recent" is the backend's definition of recent, and this page
 * does not re-sort it (Phase 11 brief section 11).
 */

import { useMemo } from 'react';
import { Link, useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import {
  FlakinessBadge,
  FlakinessSummary,
  TrendBadge,
} from '../components/domain/indicators';
import { ExecutionStrip } from '../components/domain/timeline';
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
  SectionHeader,
} from '../components/ui/primitives';
import {
  DetailSkeleton,
  EmptyState,
  ErrorState,
  InlineError,
  LoadingState,
} from '../components/ui/states';
import {
  getTestCase,
  getTestCaseFlakiness,
  getTestCaseHistory,
  listFailures,
} from '../services/api';
import {
  formatDateTime,
  formatPercent,
  formatRelative,
  humanize,
} from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { FailureListItem } from '../services/types';

export function TestCaseDetailPage() {
  const { testCaseId = '' } = useParams();

  const testCaseQuery = useQuery(
    (signal) => getTestCase(testCaseId, { signal }),
    [testCaseId],
  );
  const historyQuery = useQuery(
    (signal) => getTestCaseHistory(testCaseId, {}, { signal }),
    [testCaseId],
  );
  const flakinessQuery = useQuery(
    (signal) => getTestCaseFlakiness(testCaseId, { signal }),
    [testCaseId],
  );
  const failuresQuery = useQuery(
    (signal) => listFailures({ test_case_id: testCaseId, page_size: 10 }, { signal }),
    [testCaseId],
  );

  const testCase = testCaseQuery.data?.data ?? null;
  const history = historyQuery.data?.data ?? null;
  const flakiness = flakinessQuery.data?.data ?? null;

  usePageMeta(testCase?.name ?? 'Test case', [
    { label: 'Test Cases', to: '/test-cases' },
  ]);

  const failureColumns = useMemo<Column<FailureListItem>[]>(
    () => [
      {
        key: 'exception',
        header: 'Failure',
        render: (failure) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate">
              {failure.exception_type ?? 'Failure'}
            </span>
            <span className="table__secondary truncate">
              {failure.test_run?.name ?? 'Unnamed run'}
            </span>
          </div>
        ),
      },
      {
        key: 'analysis',
        header: 'Analysis',
        render: (failure) => (
          <Badge tone="neutral" size="sm">
            {humanize(failure.analysis_status)}
          </Badge>
        ),
      },
      {
        key: 'when',
        header: 'Failed',
        render: (failure) => (
          <span
            className="table__secondary nowrap"
            title={formatDateTime(failure.failure_timestamp ?? failure.created_at)}
          >
            {formatRelative(failure.failure_timestamp ?? failure.created_at)}
          </span>
        ),
      },
    ],
    [],
  );

  if (testCaseQuery.isLoading) return <DetailSkeleton label="Loading test case" />;

  if (!testCase) {
    return (
      <ErrorState
        error={testCaseQuery.error}
        onRetry={testCaseQuery.refetch}
        action={
          <LinkButton to="/test-cases" icon="chevron-left">
            Back to Test Cases
          </LinkButton>
        }
      />
    );
  }

  const counts = testCase.execution_counts;

  return (
    <div className="stack">
      <PageIntro
        meta={
          <>
            <Badge tone="neutral">{testCase.framework}</Badge>
            {testCase.suite ? (
              <Badge tone="neutral">{testCase.suite.name}</Badge>
            ) : null}
            {flakiness ? (
              <FlakinessBadge
                level={flakiness.flakiness_level}
                score={flakiness.flakiness_score}
              />
            ) : null}
            {testCase.is_demo_data ? <DemoBadge size="md" /> : null}
          </>
        }
        description={testCase.description ?? testCase.stable_test_identifier}
        actions={
          <>
            <Button
              icon="refresh"
              onClick={() => {
                testCaseQuery.refetch();
                historyQuery.refetch();
                flakinessQuery.refetch();
                failuresQuery.refetch();
              }}
              loading={testCaseQuery.isFetching}
            >
              Refresh
            </Button>
            <LinkButton
              to={`/failures?test_case_id=${testCase.id}`}
              icon="failures"
            >
              All failures
            </LinkButton>
          </>
        }
      />

      <div className="grid grid--stats">
        <div className="stat">
          <span className="stat__label">Executions</span>
          <span className="stat__value">{counts.total_executions}</span>
          <span className="stat__meta">{counts.total_valid_executions} counted as valid</span>
        </div>
        {/* Coloured only when non-zero: a green 0% or a red 0 mis-signals. */}
        <div className={`stat${counts.passed > 0 ? ' stat--ok' : ''}`}>
          <span className="stat__label">Pass Rate</span>
          <span className="stat__value">{formatPercent(counts.pass_rate)}</span>
          <span className="stat__meta">{counts.passed} passed</span>
        </div>
        <div className={`stat${counts.failed > 0 ? ' stat--error' : ''}`}>
          <span className="stat__label">Failure Rate</span>
          <span className="stat__value">{formatPercent(counts.failure_rate)}</span>
          <span className="stat__meta">{counts.failed} failed</span>
        </div>
        <div className="stat">
          <span className="stat__label">Skipped</span>
          <span className="stat__value">{counts.skipped}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Other Outcomes</span>
          <span className="stat__value">
            {counts.blocked + counts.errored + counts.unknown}
          </span>
          <span className="stat__meta">Blocked, errored or unknown</span>
        </div>
      </div>

      <div className="grid grid--investigate">
        <div className="stack">
          <Card
            title="Execution history"
            icon="history"
            subtitle="In the order the history service returned it — oldest to newest."
          >
            {historyQuery.isLoading ? (
              <LoadingState label="Retrieving execution history" />
            ) : !history ? (
              <InlineError error={historyQuery.error} onRetry={historyQuery.refetch} />
            ) : (
              <div className="stack">
                <ExecutionStrip executions={history.timeline.recent_valid} />

                <div className="grid grid--stats">
                  <div className="stat">
                    <span className="stat__label">Consecutive Failures</span>
                    <span className="stat__value">
                      {history.milestones.consecutive_failures}
                    </span>
                  </div>
                  <div className="stat">
                    <span className="stat__label">Consecutive Passes</span>
                    <span className="stat__value">
                      {history.milestones.consecutive_passes}
                    </span>
                  </div>
                  <div className="stat">
                    <span className="stat__label">Last Pass</span>
                    <span className="stat__value" style={{ fontSize: 'var(--text-lg)' }}>
                      {history.milestones.most_recent_pass
                        ? formatRelative(history.milestones.most_recent_pass.executed_at)
                        : 'Never'}
                    </span>
                  </div>
                  <div className="stat">
                    <span className="stat__label">Last Failure</span>
                    <span className="stat__value" style={{ fontSize: 'var(--text-lg)' }}>
                      {history.milestones.most_recent_failure
                        ? formatRelative(
                            history.milestones.most_recent_failure.executed_at,
                          )
                        : 'Never'}
                    </span>
                  </div>
                </div>

                {!history.statistics.meets_minimum_history ? (
                  <Note tone="warn" icon="clock">
                    This test has {history.statistics.total_valid_executions} valid
                    execution
                    {history.statistics.total_valid_executions === 1 ? '' : 's'},
                    below the minimum of {history.statistics.minimum_valid_executions}{' '}
                    needed for a stability assessment.
                  </Note>
                ) : null}

                {history.environments.length > 0 ? (
                  <div>
                    <SectionHeader
                      title="Behaviour by environment"
                      note="Where this test has run, and how it behaved there."
                    />
                    <ul className="stack stack--tight">
                      {history.environments.map((environment, index) => (
                        <li
                          key={environment.environment?.id ?? `env-${index}`}
                          className="row row--between"
                        >
                          <span className="row row--tight">
                            <Badge tone="neutral" size="sm">
                              {environment.environment?.name ?? 'Unspecified environment'}
                            </Badge>
                            {environment.has_passed ? (
                              <span className="text-sm" style={{ color: 'var(--ok)' }}>
                                has passed
                              </span>
                            ) : null}
                            {environment.has_failed ? (
                              <span className="text-sm" style={{ color: 'var(--error)' }}>
                                has failed
                              </span>
                            ) : null}
                          </span>
                          <span className="text-sm faint nowrap">
                            {environment.statistics.passed}P /{' '}
                            {environment.statistics.failed}F · last run{' '}
                            {formatRelative(environment.last_executed_at)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            )}
          </Card>

          <Card
            title="Failure record"
            icon="failures"
            flush
            actions={
              <LinkButton
                to={`/failures?test_case_id=${testCase.id}`}
                size="sm"
                variant="ghost"
                iconAfter="arrow-right"
              >
                All failures
              </LinkButton>
            }
          >
            <DataTable
              caption={`Failures recorded for ${testCase.name}`}
              columns={failureColumns}
              rows={failuresQuery.data?.data ?? []}
              rowKey={(failure) => failure.id}
              rowHref={(failure) => `/failures/${failure.id}`}
              rowLabel={(failure) => `Investigate failure ${failure.id}`}
              isLoading={failuresQuery.isLoading}
              error={failuresQuery.error}
              onRetry={failuresQuery.refetch}
              empty={
                <EmptyState
                  inline
                  icon="check"
                  title="No failures recorded"
                  message="This test has not failed in any ingested run."
                />
              }
            />
          </Card>
        </div>

        <div className="stack">
          <Card
            title="Flakiness"
            icon="flaky"
            subtitle="Produced by the flakiness engine. Shown exactly as stored."
          >
            {flakinessQuery.isLoading ? (
              <LoadingState label="Loading flakiness assessment" />
            ) : !flakiness ? (
              <EmptyState
                inline
                icon="flaky"
                title="No flakiness assessment"
                message="This test does not yet have enough valid executions to be measured."
              />
            ) : (
              <div className="stack stack--tight">
                <div className="row">
                  <FlakinessBadge
                    level={flakiness.flakiness_level}
                    score={flakiness.flakiness_score}
                  />
                  <TrendBadge trend={flakiness.trend} />
                  {!flakiness.is_persisted ? (
                    <Badge tone="neutral" size="sm" title="Computed on request, not stored.">
                      Not persisted
                    </Badge>
                  ) : null}
                </div>
                <FlakinessSummary data={flakiness} />
                <MetaList narrow>
                  <Meta label="Recent window">
                    {flakiness.recent_execution_count ?? '—'} of{' '}
                    {flakiness.recent_window_size} executions
                  </Meta>
                  <Meta label="Minimum for assessment">
                    {flakiness.minimum_valid_executions} valid executions
                  </Meta>
                  <Meta label="Calculated">
                    {formatDateTime(flakiness.calculated_at)}
                  </Meta>
                  <Meta label="Engine version" mono>
                    {flakiness.calculation_version}
                  </Meta>
                </MetaList>
              </div>
            )}
          </Card>

          <Card title="Test identity" icon="file">
            <MetaList narrow>
              <Meta label="Name">{testCase.name}</Meta>
              <Meta label="Stable identifier" mono>
                {testCase.stable_test_identifier}
              </Meta>
              <Meta label="Suite">
                {testCase.suite ? (
                  testCase.suite.name
                ) : (
                  <span className="faint">Not assigned</span>
                )}
              </Meta>
              <Meta label="Framework">{testCase.framework}</Meta>
              <Meta label="Automation type">
                {testCase.automation_type ?? <span className="faint">Not recorded</span>}
              </Meta>
              <Meta label="Class" mono>
                {testCase.test_class ?? <span className="faint">Not recorded</span>}
              </Meta>
              <Meta label="Method" mono>
                {testCase.test_method ?? <span className="faint">Not recorded</span>}
              </Meta>
              <Meta label="Path" mono>
                {testCase.test_path ?? <span className="faint">Not recorded</span>}
              </Meta>
              <Meta label="First seen">{formatDateTime(testCase.created_at)}</Meta>
            </MetaList>
          </Card>

          {history && history.recent_failures.length > 0 ? (
            <Card title="Recent failure signatures" icon="signature">
              <ul className="stack stack--tight">
                {history.recent_failures
                  .filter((failure) => failure.failure_signature_id)
                  .slice(0, 5)
                  .map((failure) => (
                    <li key={failure.id}>
                      <Link
                        to={`/failure-signatures/${failure.failure_signature_id}`}
                        className="text-sm"
                      >
                        {failure.exception_type ?? 'Signature'}
                      </Link>
                      <span className="faint text-sm">
                        {' '}
                        · {formatRelative(failure.executed_at)}
                      </span>
                    </li>
                  ))}
              </ul>
              <p className="text-sm faint" style={{ marginTop: 'var(--space-2)' }}>
                Signatures group failures that look alike. Similarity is not a
                confirmed common cause.
              </p>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
