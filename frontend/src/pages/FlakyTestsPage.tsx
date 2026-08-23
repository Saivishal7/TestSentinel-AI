/**
 * Flaky Tests.
 *
 * Columns follow docs/11_FRONTEND_UI.md section 30. Every value shown is the
 * persisted Phase 6 result — nothing on this screen recomputes a score, a
 * level, a rate or a trend (docs/11 section 59).
 *
 * The screen's real job is to keep two things apart that look alike in a
 * naive table: a test that ALTERNATES between pass and fail (flaky) and one
 * that fails EVERY time (broken). Transitions are shown as a first-class
 * column beside the failure rate, and a consistently failing test is called
 * out explicitly, because a high failure rate on its own says nothing about
 * instability (docs/08; Phase 11 brief section 22).
 */

import { useMemo, useState } from 'react';

import {
  FlakinessBadge,
  TrendBadge,
} from '../components/domain/indicators';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Card,
  DemoBadge,
  LinkButton,
  Note,
  SearchInput,
  Select,
} from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listFlakyTests } from '../services/api';
import {
  ALL_FLAKINESS_LEVELS,
  ALL_FLAKINESS_TRENDS,
  FLAKINESS_MEANING,
  flakinessLevelLabel,
  formatDateTime,
  formatDecimal,
  formatPercent,
  humanize,
} from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { FlakyTestListItem } from '../services/types';

const PAGE_SIZE = 25;
const FILTER_KEYS = ['level', 'trend', 'framework'];

export function FlakyTestsPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const level = filters.get('level');
  const trend = filters.get('trend');
  const framework = filters.get('framework');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listFlakyTests(
        {
          page,
          page_size: PAGE_SIZE,
          level: level || undefined,
          trend: trend || undefined,
          framework: framework || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [page, level, trend, framework, search],
  );

  const activeFilters = filters.activeCount(FILTER_KEYS);
  const hasFiltersApplied = activeFilters > 0 || search !== '';

  const columns = useMemo<Column<FlakyTestListItem>[]>(
    () => [
      {
        key: 'test',
        header: 'Test',
        render: (row) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate" title={row.test_case.name}>
              {row.test_case.name}
            </span>
            <span className="table__secondary row row--tight">
              {row.test_case.framework}
              {row.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'level',
        header: 'Level',
        render: (row) => <FlakinessBadge level={row.flakiness_level} size="sm" />,
      },
      {
        key: 'score',
        header: 'Flakiness',
        numeric: true,
        render: (row) => (
          <span className="mono">{formatDecimal(row.flakiness_score)}</span>
        ),
      },
      {
        key: 'transitions',
        header: 'Transitions',
        numeric: true,
        render: (row) => (
          <span
            className="mono"
            title={`${row.transition_count} of ${row.possible_transitions} possible PASS/FAIL changes`}
          >
            {row.transition_count}
            <span className="faint">/{row.possible_transitions}</span>
          </span>
        ),
      },
      {
        key: 'failure_rate',
        header: 'Failure Rate',
        numeric: true,
        hideBelow: 'sm',
        render: (row) => <span className="mono">{formatPercent(row.failure_rate)}</span>,
      },
      {
        key: 'results',
        header: 'Pass / Fail',
        numeric: true,
        hideBelow: 'md',
        render: (row) => (
          <span className="nowrap">
            <span style={{ color: 'var(--ok)' }}>{row.passed_executions}</span>
            <span className="faint"> / </span>
            <span style={{ color: 'var(--error)' }}>{row.failed_executions}</span>
          </span>
        ),
      },
      {
        key: 'recent',
        header: 'Recent',
        numeric: true,
        hideBelow: 'lg',
        render: (row) => (
          <span className="mono">{formatDecimal(row.recent_flakiness_score)}</span>
        ),
      },
      {
        key: 'trend',
        header: 'Trend',
        render: (row) => <TrendBadge trend={row.trend} />,
      },
      {
        key: 'shape',
        header: 'Behaviour',
        hideBelow: 'md',
        render: (row) => <BehaviourNote row={row} />,
      },
    ],
    [],
  );

  const rows = query.data?.data ?? [];

  return (
    <div className="stack">
      <PageIntro
        description="Tests whose historical results have been measured for instability. All values are produced by the flakiness engine and are shown exactly as stored."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <Note icon="info">{FLAKINESS_MEANING}</Note>

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search flaky tests"
            placeholder="Search test name…"
            value={searchDraft}
            onChange={(value) => {
              setSearchDraft(value);
              filters.set('search', value);
            }}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="flaky-level">
            Flakiness level
          </label>
          <Select
            id="flaky-level"
            placeholder="Any level"
            value={level}
            onChange={(event) => filters.set('level', event.target.value)}
            options={ALL_FLAKINESS_LEVELS.map((value) => ({
              value,
              label: flakinessLevelLabel(value),
            }))}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="flaky-trend">
            Trend
          </label>
          <Select
            id="flaky-trend"
            placeholder="Any trend"
            value={trend}
            onChange={(event) => filters.set('trend', event.target.value)}
            options={ALL_FLAKINESS_TRENDS.map((value) => ({
              value,
              label: humanize(value),
            }))}
          />
        </div>
        <div className="filter-bar__end">
          {activeFilters > 0 ? (
            <Badge tone="accent" size="sm">
              {activeFilters} filter{activeFilters === 1 ? '' : 's'}
            </Badge>
          ) : null}
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => {
              setSearchDraft('');
              filters.clear();
            }}
            disabled={!hasFiltersApplied}
          >
            Clear
          </button>
        </div>
      </div>

      <Card
        flush
        footer={
          rows.length > 0 ? (
            <p className="text-sm faint">
              Calculated by the flakiness engine ({rows[0].calculation_version}), most
              recently at {formatDateTime(rows[0].calculated_at)}. Open a test to see
              its full execution sequence.
            </p>
          ) : undefined
        }
      >
        <DataTable
          caption="Flaky tests"
          columns={columns}
          rows={rows}
          rowKey={(row) => row.test_case.id}
          rowHref={(row) => `/test-cases/${row.test_case.id}`}
          rowLabel={(row) => `Open test ${row.test_case.name}`}
          rowAttention={(row) =>
            row.flakiness_level === 'HIGH' || row.flakiness_level === 'CRITICAL'
          }
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          pagination={query.data?.pagination}
          onPageChange={filters.setPage}
          empty={
            hasFiltersApplied ? (
              <EmptyState
                title="No tests match this selection"
                message="Try clearing the filters or widening the search."
                icon="search"
                action={
                  <button
                    type="button"
                    className="btn"
                    onClick={() => {
                      setSearchDraft('');
                      filters.clear();
                    }}
                  >
                    Clear filters
                  </button>
                }
              />
            ) : (
              <EmptyState
                title="No flakiness assessments yet"
                message="A test needs a minimum number of valid executions before its stability can be measured. Ingest more runs to build that history."
                icon="flaky"
                action={
                  <LinkButton to="/test-runs/ingest" icon="upload">
                    Upload Test Results
                  </LinkButton>
                }
              />
            )
          }
        />
      </Card>
    </div>
  );
}

/**
 * A one-word reading of the shape of this test's history.
 *
 * This is a description of two numbers the backend already returned, not a
 * new measurement: a test with many failures and no transitions is failing
 * consistently, which is a different problem from instability and must not
 * look like it on this screen.
 */
function BehaviourNote({ row }: { row: FlakyTestListItem }) {
  if (row.flakiness_level === 'INSUFFICIENT_HISTORY') {
    return <span className="faint text-sm">Not enough history</span>;
  }
  if (row.failed_executions === 0) {
    return <span className="text-sm" style={{ color: 'var(--ok)' }}>Always passing</span>;
  }
  if (row.passed_executions === 0) {
    return (
      <Badge tone="error" size="sm" title="Fails every time — broken, not unstable.">
        Consistently failing
      </Badge>
    );
  }
  if (row.transition_count === 0) {
    return (
      <span className="text-sm muted" title="No PASS/FAIL alternation recorded.">
        Stable within window
      </span>
    );
  }
  return (
    <Badge tone="warn" size="sm" title="Alternates between PASS and FAIL.">
      Unstable
    </Badge>
  );
}
