/**
 * Analytics — the deeper views docs/11_FRONTEND_UI.md section 42 describes.
 *
 * Phase 11 shipped this screen as an honest "not available yet" placeholder
 * because the aggregate endpoints did not exist. They do now, so the
 * placeholder is replaced by the real thing.
 *
 * INDEPENDENT SECTIONS
 * --------------------
 * The overview and the trend are two separate reads. Either can fail without
 * taking the other down: a failed section shows its own error and retry while
 * the rest of the page stays usable (Phase 11 principle, Phase 12 brief
 * "partial failure").
 *
 * WHAT IS STILL ABSENT
 * --------------------
 * The window and granularity live in the URL, so a view can be linked and
 * survives a refresh. Nothing on this page is zero-filled: a period with no
 * executions is omitted, and a rate with no denominator renders as
 * unavailable rather than as 0%.
 */

import { useMemo } from 'react';
import { Link } from 'react-router-dom';

import {
  ClassificationChart,
  TrendChart,
} from '../components/domain/charts';
import { FlakinessBadge } from '../components/domain/indicators';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Button,
  Card,
  LinkButton,
  Meta,
  MetaList,
  Note,
  Select,
  StatCard,
} from '../components/ui/primitives';
import { InlineError, TableSkeleton } from '../components/ui/states';
import { getDashboard, getTrends } from '../services/api';
import {
  NOT_AVAILABLE,
  classificationLabel,
  flakinessLevelLabel,
  formatDateTime,
  formatPercent,
} from '../services/display';
import { useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';

/** Windows offered for the trend. Each is a real bounded query. */
const WINDOWS = [
  { value: '', label: 'All recorded history' },
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
];

function windowStart(days: string): string | undefined {
  if (!days) return undefined;
  const start = new Date();
  start.setDate(start.getDate() - Number.parseInt(days, 10));
  return start.toISOString();
}

export function AnalyticsPage() {
  const filters = useUrlFilters();
  const granularity = (filters.get('granularity') || 'day') as 'day' | 'week';
  const windowDays = filters.get('window');
  const dateFrom = useMemo(() => windowStart(windowDays), [windowDays]);

  const overview = useQuery(
    (signal) => getDashboard({ date_from: dateFrom }, { signal }),
    [dateFrom],
  );
  const trend = useQuery(
    (signal) => getTrends({ granularity, date_from: dateFrom }, { signal }),
    [granularity, dateFrom],
  );

  const data = overview.data?.data ?? null;
  const trendData = trend.data?.data ?? null;

  return (
    <div className="stack">
      <PageIntro
        description="Aggregate views across runs, failures and tests. Every figure is a live count from the backend; nothing here is estimated."
        actions={
          <Button
            icon="refresh"
            onClick={() => {
              overview.refetch();
              trend.refetch();
            }}
            loading={overview.isFetching || trend.isFetching}
          >
            Refresh
          </Button>
        }
      />

      <div className="filter-bar">
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="analytics-window">
            Time window
          </label>
          <Select
            id="analytics-window"
            value={windowDays}
            onChange={(event) => filters.set('window', event.target.value)}
            options={WINDOWS.filter((option) => option.value !== '')}
            placeholder="All recorded history"
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="analytics-granularity">
            Granularity
          </label>
          <Select
            id="analytics-granularity"
            value={granularity}
            onChange={(event) => filters.set('granularity', event.target.value)}
            options={[
              { value: 'day', label: 'By day' },
              { value: 'week', label: 'By week' },
            ]}
          />
        </div>
        <div className="filter-bar__end">
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => filters.clear()}
            disabled={windowDays === '' && filters.get('granularity') === ''}
          >
            Reset
          </button>
        </div>
      </div>

      {/* ---- Quality state -------------------------------------- */}
      <section className="stack stack--tight">
        <h2 className="section-header__title">Quality state</h2>
        {overview.isLoading ? (
          <Card>
            <TableSkeleton rows={2} columns={4} label="Loading quality metrics" />
          </Card>
        ) : !data ? (
          <InlineError error={overview.error} onRetry={overview.refetch} />
        ) : (
          <div className="grid grid--stats">
            <StatCard
              label="Pass Rate"
              value={
                data.executions.pass_rate === null
                  ? null
                  : formatPercent(data.executions.pass_rate)
              }
              unavailableLabel="Not measurable"
              tone={data.executions.pass_rate === null ? undefined : 'ok'}
              meta={`${data.executions.valid_executions} valid executions`}
            />
            <StatCard
              label="Failure Rate"
              value={
                data.executions.failure_rate === null
                  ? null
                  : formatPercent(data.executions.failure_rate)
              }
              unavailableLabel="Not measurable"
              tone={data.executions.failure_rate === null ? undefined : 'error'}
              meta={`${data.executions.failed} failed`}
            />
            <StatCard
              label="Test Runs"
              value={data.total_runs.toLocaleString()}
              to="/test-runs"
            />
            <StatCard
              label="Failures"
              value={data.total_failures.toLocaleString()}
              to="/failures"
            />
            <StatCard
              label="AI Coverage"
              value={
                data.coverage.analysis_coverage_rate === null
                  ? null
                  : formatPercent(data.coverage.analysis_coverage_rate)
              }
              unavailableLabel="No failures yet"
              meta={`${data.coverage.failures_analysed} of ${data.coverage.failures_total} analysed`}
            />
          </div>
        )}
      </section>

      {/* ---- Trends and distribution ---------------------------- */}
      <div className="grid grid--halves">
        <Card
          title="Failure and execution trend"
          icon="analytics"
          subtitle={
            trendData
              ? `${trendData.points.length} recorded ${granularity === 'day' ? 'day' : 'week'}${trendData.points.length === 1 ? '' : 's'}`
              : undefined
          }
        >
          {trend.isLoading ? (
            <TableSkeleton rows={3} columns={4} label="Loading trend" />
          ) : !trendData ? (
            // The whole point of independent sections: this fails alone.
            <InlineError error={trend.error} onRetry={trend.refetch} />
          ) : (
            <TrendChart points={trendData.points} granularity={granularity} />
          )}
        </Card>

        <Card
          title="Classification distribution"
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
                  <Link
                    to="/failures"
                    title={`Browse failures classified as ${classificationLabel(count.classification)}`}
                  >
                    {classificationLabel(count.classification)}
                  </Link>
                )}
              />
              <p className="text-sm faint">{data.classifications.source_note}</p>
            </div>
          )}
        </Card>
      </div>

      {/* ---- Flakiness and patterns ----------------------------- */}
      <div className="grid grid--halves">
        <Card
          title="Flakiness"
          icon="flaky"
          subtitle="Persisted results from the flakiness engine"
          actions={
            <LinkButton to="/flaky-tests" size="sm" variant="ghost" iconAfter="arrow-right">
              Flaky tests
            </LinkButton>
          }
        >
          {overview.isLoading ? (
            <TableSkeleton rows={3} columns={2} label="Loading flakiness" />
          ) : !data ? (
            <InlineError error={overview.error} onRetry={overview.refetch} />
          ) : data.flakiness.assessed_tests === 0 ? (
            <p className="muted text-sm">
              No test has enough valid executions to be measured yet.
            </p>
          ) : (
            <div className="stack stack--tight">
              <div className="row row--between">
                <span className="meta__label">Tests assessed</span>
                <span className="legend__value">{data.flakiness.assessed_tests}</span>
              </div>
              <ul className="stack stack--tight">
                {data.flakiness.by_level.map((entry) => (
                  <li className="row row--between" key={entry.level}>
                    <Link
                      to={`/flaky-tests?level=${entry.level}`}
                      className="row row--tight"
                    >
                      <FlakinessBadge level={entry.level} size="sm" />
                      <span className="sr-only">
                        {flakinessLevelLabel(entry.level)}
                      </span>
                    </Link>
                    <span className="legend__value">{entry.total}</span>
                  </li>
                ))}
              </ul>
              <p className="text-sm faint">{data.flakiness.source_note}</p>
            </div>
          )}
        </Card>

        <Card
          title="Recurring failure patterns"
          icon="signature"
          actions={
            <LinkButton
              to="/failure-signatures"
              size="sm"
              variant="ghost"
              iconAfter="arrow-right"
            >
              Signatures
            </LinkButton>
          }
        >
          {overview.isLoading ? (
            <TableSkeleton rows={2} columns={2} label="Loading patterns" />
          ) : !data ? (
            <InlineError error={overview.error} onRetry={overview.refetch} />
          ) : (
            <div className="stack stack--tight">
              <div className="grid grid--stats">
                <StatCard
                  label="Signatures"
                  value={data.patterns.signature_count}
                  to="/failure-signatures"
                />
                <StatCard
                  label="Recurring"
                  value={data.patterns.recurring_signature_count}
                  meta="Seen more than once"
                  to="/failure-signatures"
                />
                <StatCard
                  label="Clusters"
                  value={data.patterns.cluster_count}
                  to="/failure-clusters"
                />
              </div>
              <Note icon="info">{data.patterns.similarity_note}</Note>
            </div>
          )}
        </Card>
      </div>

      {/* ---- Backlog and agreement ------------------------------ */}
      <div className="grid grid--halves">
        <Card title="Waiting on a person" icon="user-check">
          {overview.isLoading ? (
            <TableSkeleton rows={3} columns={2} label="Loading backlog" />
          ) : !data ? (
            <InlineError error={overview.error} onRetry={overview.refetch} />
          ) : (
            <div className="grid grid--stats">
              <StatCard
                label="Awaiting Analysis"
                value={data.backlog.failures_awaiting_analysis}
                tone={data.backlog.failures_awaiting_analysis > 0 ? 'warn' : undefined}
                to="/failures"
              />
              <StatCard
                label="Awaiting Review"
                value={data.backlog.failures_awaiting_review}
                tone={data.backlog.failures_awaiting_review > 0 ? 'warn' : undefined}
                to="/failures"
              />
              <StatCard
                label="Quarantine"
                value={data.backlog.quarantine_open}
                tone={data.backlog.quarantine_open > 0 ? 'warn' : undefined}
                to="/quarantine"
              />
              <StatCard
                label="Jira Drafts"
                value={data.backlog.jira_drafts_open}
                tone={data.backlog.jira_drafts_open > 0 ? 'accent' : undefined}
                to="/jira-drafts"
              />
            </div>
          )}
        </Card>

        <Card
          title="AI and human agreement"
          icon="sparkles"
          subtitle="Recorded review decisions, not an inferred comparison"
        >
          {overview.isLoading ? (
            <TableSkeleton rows={2} columns={2} label="Loading agreement" />
          ) : !data ? (
            <InlineError error={overview.error} onRetry={overview.refetch} />
          ) : data.coverage.reviews_recorded === 0 ? (
            <p className="muted text-sm">
              No human review has been recorded yet, so there is no agreement rate
              to report.
            </p>
          ) : (
            <MetaList>
              <Meta label="Reviews recorded">{data.coverage.reviews_recorded}</Meta>
              <Meta label="Agreed with AI">{data.coverage.human_agreed}</Meta>
              <Meta label="Overrode AI">{data.coverage.human_overrode}</Meta>
              <Meta label="Agreement rate">
                {data.coverage.agreement_rate === null ? (
                  <span className="metric-unavailable">{NOT_AVAILABLE}</span>
                ) : (
                  formatPercent(data.coverage.agreement_rate)
                )}
              </Meta>
            </MetaList>
          )}
        </Card>
      </div>

      {data ? (
        <p className="text-sm faint">
          Generated {formatDateTime(data.generated_at)} ·{' '}
          {data.scope.is_demo_data
            ? 'covering seeded demonstration data'
            : 'covering real test results'}
          {data.scope.date_from
            ? ` · from ${formatDateTime(data.scope.date_from)}`
            : ' · all recorded history'}
          {trendData ? ` · ${trendData.gap_note}` : ''}
        </p>
      ) : null}
    </div>
  );
}
