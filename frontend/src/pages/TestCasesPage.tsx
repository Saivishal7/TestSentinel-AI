/**
 * Test Cases — the catalogue of automated tests.
 *
 * The entry point to the longitudinal view of one test
 * (docs/11_FRONTEND_UI.md sections 35, 62). Filters are the three the backend
 * accepts on this endpoint: suite, framework and search.
 */

import { useMemo, useState } from 'react';

import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Card,
  DemoBadge,
  LinkButton,
  SearchInput,
} from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listTestCases } from '../services/api';
import { formatDate } from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { TestCaseListItem } from '../services/types';

const PAGE_SIZE = 25;

export function TestCasesPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const suiteId = filters.get('suite_id');
  const framework = filters.get('framework');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listTestCases(
        {
          page,
          page_size: PAGE_SIZE,
          suite_id: suiteId || undefined,
          framework: framework || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [page, suiteId, framework, search],
  );

  const hasFiltersApplied = search !== '' || suiteId !== '' || framework !== '';

  const columns = useMemo<Column<TestCaseListItem>[]>(
    () => [
      {
        key: 'name',
        header: 'Test',
        render: (testCase) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate" title={testCase.name}>
              {testCase.name}
            </span>
            <span className="table__secondary row row--tight">
              {testCase.suite?.name ?? 'No suite'}
              {testCase.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'framework',
        header: 'Framework',
        render: (testCase) => (
          <Badge tone="neutral" size="sm">
            {testCase.framework}
          </Badge>
        ),
      },
      {
        key: 'automation',
        header: 'Type',
        hideBelow: 'md',
        render: (testCase) =>
          testCase.automation_type ? (
            <span className="text-sm">{testCase.automation_type}</span>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'identifier',
        header: 'Stable Identifier',
        hideBelow: 'lg',
        render: (testCase) => (
          <span
            className="table__mono truncate"
            title={testCase.stable_test_identifier}
            style={{ maxWidth: 280, display: 'inline-block' }}
          >
            {testCase.stable_test_identifier}
          </span>
        ),
      },
      {
        key: 'first_seen',
        header: 'First Seen',
        hideBelow: 'sm',
        render: (testCase) => (
          <span className="table__secondary nowrap">
            {formatDate(testCase.created_at)}
          </span>
        ),
      },
    ],
    [],
  );

  return (
    <div className="stack">
      <PageIntro
        description="Every automated test TestSentinel AI has seen. Open one for its execution history, flakiness and failure record."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search test cases"
            placeholder="Search test name or identifier…"
            value={searchDraft}
            onChange={(value) => {
              setSearchDraft(value);
              filters.set('search', value);
            }}
          />
        </div>
        <div className="filter-bar__end">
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
          caption="Test cases"
          columns={columns}
          rows={query.data?.data ?? []}
          rowKey={(testCase) => testCase.id}
          rowHref={(testCase) => `/test-cases/${testCase.id}`}
          rowLabel={(testCase) => `Open test ${testCase.name}`}
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          pagination={query.data?.pagination}
          onPageChange={filters.setPage}
          empty={
            hasFiltersApplied ? (
              <EmptyState
                title="No test cases match this selection"
                message="Try clearing the filters or widening the search."
                icon="search"
              />
            ) : (
              <EmptyState
                title="No test cases yet"
                message="Test cases are created as reports are ingested."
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
