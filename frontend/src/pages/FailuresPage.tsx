/**
 * Failures — the central triage screen.
 *
 * Columns follow docs/11_FRONTEND_UI.md section 17, with one honest
 * departure. Section 17 also asks for classification, confidence, flakiness
 * and recommended action in the list, but the list endpoint returns none of
 * them: `GET /api/v1/failures` carries lifecycle state, analysis state,
 * severity and exception type only, and the effective classification lives on
 * the AI analysis, one request per failure away.
 *
 * Rather than fire a request per row, or print `failure_type` (a column no
 * phase writes) as though it were the AI's conclusion, the list shows what it
 * genuinely knows and the detail page shows the assessment. The gap is
 * recorded in the Phase 11 report rather than papered over.
 *
 * Every filter offered here is one the backend accepts.
 */

import { useMemo, useState } from 'react';

import { FailureStatusBadge } from '../components/domain/indicators';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Card,
  DemoBadge,
  LinkButton,
  SearchInput,
  Select,
} from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listFailures } from '../services/api';
import {
  ALL_ANALYSIS_STATUSES,
  analysisStatusTone,
  formatDateTime,
  formatRelative,
  humanize,
} from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { FailureListItem, PriorityLevel } from '../services/types';

const PAGE_SIZE = 25;
const FILTER_KEYS = ['analysis_status', 'framework', 'test_run_id', 'suite_id', 'test_case_id'];

const SEVERITY_TONE: Record<PriorityLevel, 'error' | 'warn' | 'info' | 'neutral'> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warn',
  LOW: 'neutral',
};

export function FailuresPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const analysisStatus = filters.get('analysis_status');
  const framework = filters.get('framework');
  const testRunId = filters.get('test_run_id');
  const suiteId = filters.get('suite_id');
  const testCaseId = filters.get('test_case_id');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listFailures(
        {
          page,
          page_size: PAGE_SIZE,
          analysis_status: analysisStatus || undefined,
          framework: framework || undefined,
          test_run_id: testRunId || undefined,
          suite_id: suiteId || undefined,
          test_case_id: testCaseId || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [page, analysisStatus, framework, testRunId, suiteId, testCaseId, search],
  );

  const activeFilters = filters.activeCount(FILTER_KEYS);
  const hasFiltersApplied = activeFilters > 0 || search !== '';

  const columns = useMemo<Column<FailureListItem>[]>(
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
            <span className="table__secondary row row--tight">
              {failure.test_run?.name ?? 'Unnamed run'}
              {failure.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'exception',
        header: 'Exception',
        hideBelow: 'md',
        render: (failure) =>
          failure.exception_type ? (
            <span className="table__mono truncate" title={failure.exception_type}>
              {failure.exception_type}
            </span>
          ) : (
            <span className="faint">Not captured</span>
          ),
      },
      {
        key: 'severity',
        header: 'Severity',
        hideBelow: 'lg',
        render: (failure) =>
          failure.severity ? (
            <Badge tone={SEVERITY_TONE[failure.severity]} size="sm">
              {failure.severity}
            </Badge>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'analysis',
        header: 'AI Analysis',
        render: (failure) => (
          <Badge tone={analysisStatusTone(failure.analysis_status)} size="sm">
            {humanize(failure.analysis_status)}
          </Badge>
        ),
      },
      {
        key: 'triage',
        header: 'Triage State',
        render: (failure) => (
          <FailureStatusBadge status={failure.failure_status} size="sm" />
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

  const rows = query.data?.data ?? [];

  return (
    <div className="stack">
      <PageIntro
        description="Every recorded test failure. Open one to see the evidence, the AI assessment, its history, and the actions available to you."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search failures"
            placeholder="Search error message or exception type…"
            value={searchDraft}
            onChange={(value) => {
              setSearchDraft(value);
              filters.set('search', value);
            }}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="failure-analysis-status">
            AI analysis status
          </label>
          <Select
            id="failure-analysis-status"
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

      {/* A scoped view is stated plainly, so the count on screen is never
          mistaken for the whole dataset. */}
      {testRunId || suiteId || testCaseId ? (
        <div className="note note--info">
          <span className="note__icon">·</span>
          <div>
            Showing failures scoped to{' '}
            {testRunId ? 'one test run' : suiteId ? 'one suite' : 'one test case'}.{' '}
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              onClick={() => {
                setSearchDraft('');
                filters.clear();
              }}
            >
              Show all failures
            </button>
          </div>
        </div>
      ) : null}

      <Card flush>
        <DataTable
          caption="Failures"
          columns={columns}
          rows={rows}
          rowKey={(failure) => failure.id}
          rowHref={(failure) => `/failures/${failure.id}`}
          rowLabel={(failure) =>
            `Investigate failure in ${failure.test_case?.name ?? failure.id}`
          }
          // Attention means the failure still needs a person: nothing has
          // been analysed, or a human review is open.
          rowAttention={(failure) =>
            failure.analysis_status === 'NOT_ANALYZED' ||
            failure.analysis_status === 'FAILED' ||
            failure.failure_status === 'HUMAN_REVIEW'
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
                title="No failures match this selection"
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
                title="No failures recorded"
                message="Failures appear here once a test-result report containing failed tests has been ingested."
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
