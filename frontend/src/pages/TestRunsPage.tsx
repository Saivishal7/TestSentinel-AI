/**
 * Test Runs — the list of ingested executions.
 *
 * Columns and filters follow docs/11_FRONTEND_UI.md sections 12 and 33.
 * Every filter maps to a query parameter the backend actually accepts, and
 * filter state lives in the URL so a filtered view is linkable.
 *
 * "Health" (docs/11 section 12) is derived from counts the backend returns on
 * the row itself — passed/failed/total — not from an analytics endpoint that
 * does not exist yet.
 */

import { useMemo, useState } from 'react';

import { Card, LinkButton } from '../components/ui/primitives';
import { Badge, SearchInput, Select } from '../components/ui/primitives';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { EmptyState } from '../components/ui/states';
import { PageIntro } from '../components/ui/PageIntro';
import { DemoBadge } from '../components/ui/primitives';
import { RefreshButton } from '../features/system/SystemStatus';
import { listTestRuns } from '../services/api';
import {
  ALL_ANALYSIS_STATUSES,
  ALL_RUN_STATUSES,
  analysisStatusTone,
  formatDateTime,
  formatRelative,
  humanize,
  runStatusTone,
} from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { TestRunListItem } from '../services/types';

const PAGE_SIZE = 20;
const FILTER_KEYS = ['status', 'analysis_status', 'framework'];

export function TestRunsPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const status = filters.get('status');
  const analysisStatus = filters.get('analysis_status');
  const framework = filters.get('framework');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listTestRuns(
        {
          page,
          page_size: PAGE_SIZE,
          status: status || undefined,
          analysis_status: analysisStatus || undefined,
          framework: framework || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [page, status, analysisStatus, framework, search],
  );

  const activeFilters = filters.activeCount(FILTER_KEYS);

  const columns = useMemo<Column<TestRunListItem>[]>(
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
              {run.suite ? run.suite.name : 'No suite'}
              {run.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'framework',
        header: 'Framework',
        hideBelow: 'md',
        render: (run) => (
          <div className="table__cell-stack">
            <span>{run.framework}</span>
            <span className="table__secondary">{run.source_format}</span>
          </div>
        ),
      },
      {
        key: 'when',
        header: 'Executed',
        render: (run) => (
          <span title={formatDateTime(run.started_at ?? run.created_at)}>
            {formatRelative(run.started_at ?? run.created_at)}
          </span>
        ),
      },
      {
        key: 'total',
        header: 'Tests',
        numeric: true,
        hideBelow: 'sm',
        render: (run) => run.total_tests.toLocaleString(),
      },
      {
        key: 'passed',
        header: 'Passed',
        numeric: true,
        hideBelow: 'sm',
        render: (run) => (
          <span style={{ color: run.passed_tests > 0 ? 'var(--ok)' : undefined }}>
            {run.passed_tests.toLocaleString()}
          </span>
        ),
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
        key: 'skipped',
        header: 'Skipped',
        numeric: true,
        hideBelow: 'lg',
        render: (run) => (
          <span className="faint">{run.skipped_tests.toLocaleString()}</span>
        ),
      },
      {
        key: 'health',
        header: 'Health',
        hideBelow: 'md',
        render: (run) => <RunHealth run={run} />,
      },
      {
        key: 'status',
        header: 'Run Status',
        hideBelow: 'lg',
        render: (run) => (
          <Badge tone={runStatusTone(run.status)} size="sm">
            {humanize(run.status)}
          </Badge>
        ),
      },
      {
        key: 'analysis',
        header: 'Analysis',
        render: (run) => (
          <Badge tone={analysisStatusTone(run.analysis_status)} size="sm">
            {humanize(run.analysis_status)}
          </Badge>
        ),
      },
    ],
    [],
  );

  const rows = query.data?.data ?? [];
  const hasFiltersApplied = activeFilters > 0 || search !== '';

  return (
    <div className="stack">
      <PageIntro
        description="Every test-result report that has been ingested. Open a run to see its executions and drill into individual failures."
        actions={
          <>
            <RefreshButton onClick={query.refetch} loading={query.isFetching} />
            <LinkButton to="/test-runs/ingest" variant="primary" icon="upload">
              Upload Results
            </LinkButton>
          </>
        }
      />

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search test runs"
            placeholder="Search run name or suite…"
            value={searchDraft}
            onChange={(value) => {
              setSearchDraft(value);
              filters.set('search', value);
            }}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="filter-run-status">
            Run status
          </label>
          <Select
            id="filter-run-status"
            placeholder="Any run status"
            value={status}
            onChange={(event) => filters.set('status', event.target.value)}
            options={ALL_RUN_STATUSES.map((value) => ({
              value,
              label: humanize(value),
            }))}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="filter-analysis-status">
            Analysis status
          </label>
          <Select
            id="filter-analysis-status"
            placeholder="Any analysis status"
            value={analysisStatus}
            onChange={(event) => filters.set('analysis_status', event.target.value)}
            options={ALL_ANALYSIS_STATUSES.map((value) => ({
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

      <Card flush>
        <DataTable
          caption="Test runs"
          columns={columns}
          rows={rows}
          rowKey={(run) => run.id}
          rowHref={(run) => `/test-runs/${run.id}`}
          rowLabel={(run) => `Open run ${run.name ?? run.id}`}
          rowAttention={(run) => run.failed_tests > 0}
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          pagination={query.data?.pagination}
          onPageChange={filters.setPage}
          empty={
            hasFiltersApplied ? (
              <EmptyState
                title="No test runs match this selection"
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
                title="No test runs yet"
                message="Upload a supported test-result report to begin. TestSentinel AI parses it, records every execution, and prepares the failures for triage."
                icon="upload"
                action={
                  <LinkButton to="/test-runs/ingest" variant="primary" icon="upload">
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
 * A run's pass proportion, computed from the counts on the row.
 *
 * This is arithmetic over two numbers the backend returned, not an
 * independent quality metric — the product's authoritative measures
 * (flakiness, classification) are never re-derived in the browser.
 */
function RunHealth({ run }: { run: TestRunListItem }) {
  const counted = run.passed_tests + run.failed_tests;
  if (counted === 0) {
    return <span className="faint">—</span>;
  }
  const passRate = (run.passed_tests / counted) * 100;
  const tone = passRate === 100 ? 'ok' : passRate >= 90 ? 'warn' : 'error';

  return (
    <span className="row row--tight nowrap" title={`${run.passed_tests} of ${counted} passed`}>
      <span
        className="distribution"
        style={{ width: 46, height: 6 }}
        aria-hidden="true"
      >
        <span
          className="distribution__part distribution__part--ok"
          style={{ width: `${passRate}%` }}
        />
        <span
          className="distribution__part distribution__part--error"
          style={{ width: `${100 - passRate}%` }}
        />
      </span>
      <span className={`text-sm`} style={{ color: `var(--${tone})` }}>
        {passRate.toFixed(0)}%
      </span>
    </span>
  );
}
