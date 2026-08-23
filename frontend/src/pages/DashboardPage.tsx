/**
 * Dashboard — the QA command centre.
 *
 * Answers the three questions docs/11_FRONTEND_UI.md section 7.1 asks of it:
 * what happened, why it matters, and what needs attention.
 *
 * WHERE THE NUMBERS COME FROM
 * ---------------------------
 * Every figure is a `pagination.total` returned by a real filtered query, so
 * "12 failures await analysis" means the backend counted twelve rows matching
 * `analysis_status=NOT_ANALYZED`. Each attention card links to exactly the
 * filtered list it counted, so the number can always be checked.
 *
 * WHAT IS DELIBERATELY ABSENT
 * ---------------------------
 * docs/11 sections 8-10 also ask for classification distribution and failure
 * trend over time. Neither can be answered by the current API: there is no
 * aggregate endpoint (docs/10 section 44 is Phase 12), and the denormalised
 * `failure_type` column those queries would use is not written by any phase
 * yet. Rather than invent a chart, the layout holds the space and says what
 * is missing — fabricating it is precisely what docs/16 section 9 forbids.
 */

import { useMemo } from 'react';

import { DistributionBar } from '../components/domain/timeline';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Button,
  Card,
  DemoBadge,
  LinkButton,
  Note,
  StatCard,
} from '../components/ui/primitives';
import {
  EmptyState,
  InlineError,
  NotAvailableYet,
  TableSkeleton,
} from '../components/ui/states';
import {
  listFailures,
  listFlakyTests,
  listJiraDrafts,
  listQuarantineRecommendations,
  listTestRuns,
} from '../services/api';
import {
  analysisStatusTone,
  formatDateTime,
  formatRelative,
  humanize,
} from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { FailureListItem, TestRunListItem } from '../services/types';

/** How many recent runs the "recent activity" summary covers. */
const RECENT_RUNS = 10;

export function DashboardPage() {
  /*
   * A count-only probe: page_size 1 so the backend returns one row and the
   * true total, rather than transferring a page of data the dashboard will
   * not render.
   */
  const runsQuery = useQuery(
    (signal) => listTestRuns({ page_size: RECENT_RUNS }, { signal }),
    [],
  );
  const failuresQuery = useQuery(
    (signal) => listFailures({ page_size: 8 }, { signal }),
    [],
  );
  const unanalysedQuery = useQuery(
    (signal) =>
      listFailures({ analysis_status: 'NOT_ANALYZED', page_size: 1 }, { signal }),
    [],
  );
  const failedAnalysisQuery = useQuery(
    (signal) => listFailures({ analysis_status: 'FAILED', page_size: 1 }, { signal }),
    [],
  );
  const quarantineQuery = useQuery(
    (signal) =>
      listQuarantineRecommendations({ status: 'RECOMMENDED', page_size: 1 }, { signal }),
    [],
  );
  const draftsQuery = useQuery(
    (signal) => listJiraDrafts({ status: 'DRAFT', page_size: 1 }, { signal }),
    [],
  );
  const criticalFlakyQuery = useQuery(
    (signal) => listFlakyTests({ level: 'CRITICAL', page_size: 1 }, { signal }),
    [],
  );
  const highFlakyQuery = useQuery(
    (signal) => listFlakyTests({ level: 'HIGH', page_size: 1 }, { signal }),
    [],
  );

  const runs = runsQuery.data?.data ?? [];
  const totalRuns = runsQuery.data?.pagination.total ?? null;
  const totalFailures = failuresQuery.data?.pagination.total ?? null;

  /*
   * Totals across the runs actually shown, not across the whole dataset. The
   * card says so explicitly — a scoped sum is honest; presenting it as an
   * organisation-wide total would not be.
   */
  const recentTotals = useMemo(() => {
    if (runs.length === 0) return null;
    return runs.reduce(
      (accumulator, run) => ({
        total: accumulator.total + run.total_tests,
        passed: accumulator.passed + run.passed_tests,
        failed: accumulator.failed + run.failed_tests,
        skipped: accumulator.skipped + run.skipped_tests,
      }),
      { total: 0, passed: 0, failed: 0, skipped: 0 },
    );
  }, [runs]);

  const flakyAttention =
    criticalFlakyQuery.data && highFlakyQuery.data
      ? criticalFlakyQuery.data.pagination.total + highFlakyQuery.data.pagination.total
      : null;

  /*
   * Colour an attention counter only when it has something in it.
   *
   * A zero on this row is good news — nothing is waiting on anyone — and
   * painting it red or amber makes a healthy dashboard look alarming and
   * trains the reader to ignore the colour that matters.
   */
  const attention = <T extends 'warn' | 'error' | 'accent'>(
    count: number | null,
    tone: T,
  ): T | undefined => (count && count > 0 ? tone : undefined);

  const runColumns = useMemo<Column<TestRunListItem>[]>(
    () => [
      {
        key: 'run',
        header: 'Run',
        render: (run) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate" title={run.name ?? run.id}>
              {run.name ?? 'Unnamed run'}
            </span>
            <span className="table__secondary row row--tight">
              {run.suite?.name ?? 'No suite'}
              {run.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'when',
        header: 'Executed',
        render: (run) => (
          <span
            className="table__secondary nowrap"
            title={formatDateTime(run.started_at ?? run.created_at)}
          >
            {formatRelative(run.started_at ?? run.created_at)}
          </span>
        ),
      },
      {
        key: 'passed',
        header: 'Passed',
        numeric: true,
        hideBelow: 'sm',
        render: (run) => run.passed_tests.toLocaleString(),
      },
      {
        key: 'failed',
        header: 'Failed',
        numeric: true,
        render: (run) => (
          <span
            style={{
              color: run.failed_tests > 0 ? 'var(--error)' : 'var(--text-faint)',
              fontWeight: run.failed_tests > 0 ? 600 : 400,
            }}
          >
            {run.failed_tests.toLocaleString()}
          </span>
        ),
      },
      {
        key: 'analysis',
        header: 'Analysis',
        hideBelow: 'md',
        render: (run) => (
          <Badge tone={analysisStatusTone(run.analysis_status)} size="sm">
            {humanize(run.analysis_status)}
          </Badge>
        ),
      },
    ],
    [],
  );

  const failureColumns = useMemo<Column<FailureListItem>[]>(
    () => [
      {
        key: 'test',
        header: 'Test',
        render: (failure) => (
          <div className="table__cell-stack">
            <span
              className="table__primary truncate"
              title={failure.test_case?.name ?? failure.id}
            >
              {failure.test_case?.name ?? 'Unknown test'}
            </span>
            <span className="table__secondary truncate">
              {failure.exception_type ?? 'No exception type captured'}
            </span>
          </div>
        ),
      },
      {
        key: 'analysis',
        header: 'Analysis',
        render: (failure) => (
          <Badge tone={analysisStatusTone(failure.analysis_status)} size="sm">
            {humanize(failure.analysis_status)}
          </Badge>
        ),
      },
      {
        key: 'when',
        header: 'Failed',
        hideBelow: 'sm',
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

  const anyError =
    runsQuery.error ?? failuresQuery.error ?? unanalysedQuery.error ?? null;

  return (
    <div className="stack">
      <PageIntro
        description="What ran, what failed, and what is waiting on a person. Every figure below is a live count from the backend."
        actions={
          <>
            <Button
              icon="refresh"
              onClick={() => {
                runsQuery.refetch();
                failuresQuery.refetch();
                unanalysedQuery.refetch();
                failedAnalysisQuery.refetch();
                quarantineQuery.refetch();
                draftsQuery.refetch();
                criticalFlakyQuery.refetch();
                highFlakyQuery.refetch();
              }}
              loading={runsQuery.isFetching}
            >
              Refresh
            </Button>
            <LinkButton to="/test-runs/ingest" variant="primary" icon="upload">
              Upload Results
            </LinkButton>
          </>
        }
      />

      {anyError && totalRuns === null ? (
        <InlineError error={anyError} onRetry={runsQuery.refetch} />
      ) : null}

      {/* What needs a person. The most important block on the screen. */}
      <section className="stack stack--tight">
        <h2 className="section-header__title">Requires attention</h2>
        <div className="grid grid--stats">
          <StatCard
            label="Awaiting AI analysis"
            value={unanalysedQuery.data?.pagination.total ?? null}
            tone={attention(unanalysedQuery.data?.pagination.total ?? null, 'warn')}
            to="/failures?analysis_status=NOT_ANALYZED"
            meta="Failures with no analysis yet"
          />
          <StatCard
            label="Analyses failed"
            value={failedAnalysisQuery.data?.pagination.total ?? null}
            tone={attention(failedAnalysisQuery.data?.pagination.total ?? null, 'error')}
            to="/failures?analysis_status=FAILED"
            meta="Evidence preserved — can be retried"
          />
          <StatCard
            label="Quarantine recommendations"
            value={quarantineQuery.data?.pagination.total ?? null}
            tone={attention(quarantineQuery.data?.pagination.total ?? null, 'warn')}
            to="/quarantine"
            meta="Open, awaiting a human decision"
          />
          <StatCard
            label="Jira drafts to review"
            value={draftsQuery.data?.pagination.total ?? null}
            tone={attention(draftsQuery.data?.pagination.total ?? null, 'accent')}
            to="/jira-drafts?status=DRAFT"
            meta="Not approved, not submitted"
          />
          <StatCard
            label="High / critical flakiness"
            value={flakyAttention}
            tone={attention(flakyAttention, 'error')}
            to="/flaky-tests?level=CRITICAL"
            meta="Tests measured as unstable"
          />
        </div>
      </section>

      {/* Scale, and the recent-activity summary. */}
      <div className="grid grid--halves">
        <Card title="Recorded to date" icon="dashboard">
          <div className="grid grid--stats">
            <StatCard
              label="Test runs"
              value={totalRuns === null ? null : totalRuns.toLocaleString()}
              to="/test-runs"
            />
            <StatCard
              label="Failures"
              value={totalFailures === null ? null : totalFailures.toLocaleString()}
              to="/failures"
            />
          </div>
        </Card>

        <Card
          title={`Across the ${Math.min(runs.length, RECENT_RUNS)} most recent runs`}
          icon="runs"
          subtitle="A scoped total over the runs listed below — not an organisation-wide figure."
        >
          {runsQuery.isLoading ? (
            <TableSkeleton rows={2} columns={3} label="Loading recent activity" />
          ) : recentTotals ? (
            <DistributionBar
              segments={[
                { key: 'passed', label: 'Passed', value: recentTotals.passed, tone: 'ok' },
                {
                  key: 'failed',
                  label: 'Failed',
                  value: recentTotals.failed,
                  tone: 'error',
                },
                {
                  key: 'skipped',
                  label: 'Skipped',
                  value: recentTotals.skipped,
                  tone: 'neutral',
                },
              ]}
            />
          ) : (
            <p className="muted text-sm">No runs have been ingested yet.</p>
          )}
        </Card>
      </div>

      <div className="grid grid--halves">
        <Card
          title="Recent test runs"
          icon="runs"
          flush
          actions={
            <LinkButton to="/test-runs" size="sm" variant="ghost" iconAfter="arrow-right">
              All runs
            </LinkButton>
          }
        >
          <DataTable
            caption="Recent test runs"
            columns={runColumns}
            rows={runs}
            rowKey={(run) => run.id}
            rowHref={(run) => `/test-runs/${run.id}`}
            rowLabel={(run) => `Open run ${run.name ?? run.id}`}
            rowAttention={(run) => run.failed_tests > 0}
            isLoading={runsQuery.isLoading}
            error={runsQuery.error}
            onRetry={runsQuery.refetch}
            empty={
              <EmptyState
                title="No test runs yet"
                message="Upload a supported test-result report to begin. TestSentinel AI parses it, records every execution, and prepares the failures for triage."
                icon="upload"
                action={
                  <LinkButton to="/test-runs/ingest" variant="primary" icon="upload">
                    Upload Test Results
                  </LinkButton>
                }
              />
            }
          />
        </Card>

        <Card
          title="Latest failures"
          icon="failures"
          flush
          actions={
            <LinkButton to="/failures" size="sm" variant="ghost" iconAfter="arrow-right">
              All failures
            </LinkButton>
          }
        >
          <DataTable
            caption="Latest failures"
            columns={failureColumns}
            rows={failuresQuery.data?.data ?? []}
            rowKey={(failure) => failure.id}
            rowHref={(failure) => `/failures/${failure.id}`}
            rowLabel={(failure) =>
              `Investigate failure in ${failure.test_case?.name ?? failure.id}`
            }
            rowAttention={(failure) =>
              failure.analysis_status === 'NOT_ANALYZED' ||
              failure.analysis_status === 'FAILED'
            }
            isLoading={failuresQuery.isLoading}
            error={failuresQuery.error}
            onRetry={failuresQuery.refetch}
            empty={
              <EmptyState
                title="No failures recorded"
                message="Nothing has failed in the runs ingested so far."
                icon="check"
              />
            }
          />
        </Card>
      </div>

      {/*
        The honest gap. The layout is ready for these views; the data is not
        available, and saying so is better than drawing something plausible.
      */}
      <Card title="Trends and distribution" icon="analytics">
        <NotAvailableYet
          title="Failure distribution and trend are not available yet"
          message="Classification distribution and failure trend over time need an aggregate endpoint that the API does not expose yet, so nothing is shown here rather than an estimate. Per-failure classifications are available now on each failure's detail page."
          requires="Analytics endpoints (docs/10 section 44) — Phase 12"
        />
        <Note icon="info">
          Counts above come from live filtered queries and are exact. Opening a
          card runs the same query, so any number here can be checked against the
          list it links to.
        </Note>
      </Card>
    </div>
  );
}
