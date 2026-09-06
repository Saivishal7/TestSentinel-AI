/**
 * Dashboard — the QA command centre.
 *
 * Answers the three questions docs/11_FRONTEND_UI.md section 7.1 asks:
 * what happened, why it matters, and what needs attention.
 *
 * WHAT CHANGED IN PHASE 12
 * ------------------------
 * Phase 11 assembled this screen from eight separate `page_size=1` probes,
 * because no aggregate endpoint existed. It now uses the one documented
 * dashboard endpoint (docs/10 section 44), which replaces those eight round
 * trips with a single query and — crucially — supplies the two figures the
 * probes could not produce at all: the classification distribution and the
 * execution totals across the whole population rather than a sampled page.
 *
 * The recent-runs and latest-failures tables remain separate reads, because
 * they are lists rather than aggregates and they fail independently.
 *
 * WHERE THE NUMBERS COME FROM
 * ---------------------------
 * Every figure is an aggregate the backend computed over stored rows. A rate
 * with no valid execution behind it arrives as null and is shown as "not
 * measurable" — never as 0%.
 */

import { useMemo } from 'react';
import { Link } from 'react-router-dom';

import { ClassificationChart, TrendChart } from '../components/domain/charts';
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
import { EmptyState, InlineError, TableSkeleton } from '../components/ui/states';
import {
  getDashboard,
  getTrends,
  listFailures,
  listTestRuns,
} from '../services/api';
import {
  analysisStatusTone,
  classificationLabel,
  formatDateTime,
  formatPercent,
  formatRelative,
  humanize,
} from '../services/display';
import { useQuery } from '../hooks/useQuery';
import type { FailureListItem, TestRunListItem } from '../services/types';

/** How many recent rows the two tables show. */
const RECENT_ROWS = 8;

export function DashboardPage() {
  // One aggregate read for every figure...
  const overview = useQuery((signal) => getDashboard({}, { signal }), []);
  // ...and independent reads for the two lists and the trend, so a slow or
  // failing section never blanks the rest of the page.
  const trend = useQuery(
    (signal) => getTrends({ granularity: 'day' }, { signal }),
    [],
  );
  const runsQuery = useQuery(
    (signal) => listTestRuns({ page_size: RECENT_ROWS }, { signal }),
    [],
  );
  const failuresQuery = useQuery(
    (signal) => listFailures({ page_size: RECENT_ROWS }, { signal }),
    [],
  );

  const data = overview.data?.data ?? null;
  const trendData = trend.data?.data ?? null;

  /**
   * Colour an attention counter only when it has something in it. A zero here
   * is good news, and painting it red trains the reader to ignore the colour
   * that matters.
   */
  const attention = <T extends 'warn' | 'error' | 'accent'>(
    count: number | null | undefined,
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

  return (
    <div className="stack">
      <PageIntro
        description="What ran, what failed, and what is waiting on a person. Every figure below is a live aggregate from the backend."
        actions={
          <>
            <Button
              icon="refresh"
              onClick={() => {
                overview.refetch();
                trend.refetch();
                runsQuery.refetch();
                failuresQuery.refetch();
              }}
              loading={overview.isFetching}
            >
              Refresh
            </Button>
            <LinkButton to="/test-runs/ingest" variant="primary" icon="upload">
              Upload Results
            </LinkButton>
          </>
        }
      />

      {/*
        ---- What needs a person. The most important block. -------

        Each card links to the list that contains exactly the records it
        counted. Phase 12 could not do this: analysis_status was a column no
        phase wrote, so every filtered link would have led to the wrong list.
        Phase 13 made it a maintained cache, so the links are now real.

        "Awaiting AI analysis" is the exception and stays unfiltered on
        purpose. Its count is every failure WITHOUT a completed analysis,
        which spans NOT_ANALYZED and FAILED; no single filter value expresses
        that, and pointing it at one of the two would show a smaller list than
        the number on the card. An honest wide list beats a precise wrong one.
      */}
      <section className="stack stack--tight">
        <h2 className="section-header__title">Requires attention</h2>
        {overview.isLoading ? (
          <Card>
            <TableSkeleton rows={2} columns={5} label="Loading attention metrics" />
          </Card>
        ) : !data ? (
          <InlineError error={overview.error} onRetry={overview.refetch} />
        ) : (
          <div className="grid grid--stats">
            <StatCard
              label="Awaiting AI analysis"
              value={data.backlog.failures_awaiting_analysis}
              tone={attention(data.backlog.failures_awaiting_analysis, 'warn')}
              to="/failures"
              meta="No completed analysis yet"
            />
            <StatCard
              label="Analyses failed"
              value={data.backlog.analyses_failed}
              tone={attention(data.backlog.analyses_failed, 'error')}
              to="/failures?analysis_status=FAILED"
              meta="Evidence preserved — can be retried"
            />
            <StatCard
              label="Quarantine recommendations"
              value={data.backlog.quarantine_open}
              tone={attention(data.backlog.quarantine_open, 'warn')}
              to="/quarantine"
              meta="Open, awaiting a human decision"
            />
            <StatCard
              label="Jira drafts to review"
              value={data.backlog.jira_drafts_open}
              tone={attention(data.backlog.jira_drafts_open, 'accent')}
              to="/jira-drafts"
              meta="Not approved, not submitted"
            />
            <StatCard
              label="High / critical flakiness"
              value={data.flakiness.attention_tests}
              tone={attention(data.flakiness.attention_tests, 'error')}
              to="/flaky-tests?level=CRITICAL"
              meta="Tests measured as unstable"
            />
          </div>
        )}
      </section>

      {/* ---- Scale and quality ----------------------------------- */}
      {overview.isLoading ? null : data ? (
        <div className="grid grid--stats">
          <StatCard
            label="Test runs"
            value={data.total_runs.toLocaleString()}
            to="/test-runs"
          />
          <StatCard
            label="Executions"
            value={data.executions.total_executions.toLocaleString()}
            meta={`${data.executions.valid_executions} valid`}
          />
          <StatCard
            label="Pass rate"
            value={
              data.executions.pass_rate === null
                ? null
                : formatPercent(data.executions.pass_rate)
            }
            unavailableLabel="Not measurable"
            tone={data.executions.pass_rate === null ? undefined : 'ok'}
          />
          <StatCard
            label="Failures"
            value={data.total_failures.toLocaleString()}
            to="/failures"
          />
          <StatCard
            label="Awaiting review"
            value={data.backlog.failures_awaiting_review}
            tone={attention(data.backlog.failures_awaiting_review, 'warn')}
            // Exactly the backlog definition: analysed, and no human
            // decision recorded against it.
            to="/failures?analysis_status=COMPLETED&review_status=NOT_REVIEWED"
            meta="Analysed, no human decision"
          />
        </div>
      ) : null}

      {/* ---- Trend and distribution ------------------------------ */}
      <div className="grid grid--halves">
        <Card
          title="Recent activity"
          icon="analytics"
          subtitle="Executions and failures per day"
          actions={
            <LinkButton to="/analytics" size="sm" variant="ghost" iconAfter="arrow-right">
              Analytics
            </LinkButton>
          }
        >
          {trend.isLoading ? (
            <TableSkeleton rows={3} columns={4} label="Loading trend" />
          ) : !trendData ? (
            <InlineError error={trend.error} onRetry={trend.refetch} />
          ) : (
            <TrendChart points={trendData.points} granularity="day" />
          )}
        </Card>

        <Card
          title="Failure distribution"
          icon="failures"
          subtitle="Where each failure currently stands"
        >
          {overview.isLoading ? (
            <TableSkeleton rows={4} columns={2} label="Loading distribution" />
          ) : !data ? (
            <InlineError error={overview.error} onRetry={overview.refetch} />
          ) : (
            <div className="stack stack--tight">
              <ClassificationChart
                counts={data.classifications.counts}
                unclassified={data.classifications.unclassified}
                total={data.classifications.total_failures}
                renderLink={(count) => (
                  <Link to="/failures">
                    {classificationLabel(count.classification)}
                  </Link>
                )}
              />
              <p className="text-sm faint">{data.classifications.source_note}</p>
            </div>
          )}
        </Card>
      </div>

      {/* ---- Recent records -------------------------------------- */}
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
            rows={runsQuery.data?.data ?? []}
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

      {data ? (
        <Note icon="info">
          Every figure above is an aggregate the backend computed over stored
          records. Opening a card runs the query behind it, so any number here
          can be checked against the list it links to. Generated{' '}
          {formatDateTime(data.generated_at)}.
        </Note>
      ) : null}
    </div>
  );
}
