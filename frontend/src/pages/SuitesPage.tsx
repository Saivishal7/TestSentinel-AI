/**
 * Suites — suite-level health (docs/02 FR-038, docs/10 section 45).
 *
 * Phase 11 shipped this as an honest placeholder because no suite endpoint
 * existed. It does now, so the list is real and each row opens the documented
 * health components.
 *
 * NO COMPOSITE SCORE
 * ------------------
 * docs/03 section 17.3, docs/00 section 13 and docs/10 section 45 each permit
 * a suite health score ONLY where the scoring formula is documented. No
 * document defines one, so none is shown. The components QA leads were
 * promised — pass rate, failure rate, flakiness, classification counts, tests
 * requiring review, trend — are all here; the weighting is not invented.
 */

import { useMemo, useState } from 'react';

import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import { Card, LinkButton, Note, SearchInput } from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listSuites } from '../services/api';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { SuiteListItem } from '../services/types';

export function SuitesPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const query = useQuery(
    (signal) => listSuites({ search: search || undefined }, { signal }),
    [search],
  );

  const columns = useMemo<Column<SuiteListItem>[]>(
    () => [
      {
        key: 'name',
        header: 'Suite',
        render: (row) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate" title={row.suite.name}>
              {row.suite.name}
            </span>
            <span className="table__secondary">{row.suite.framework}</span>
          </div>
        ),
      },
      {
        key: 'tests',
        header: 'Tests',
        numeric: true,
        render: (row) => row.test_count.toLocaleString(),
      },
      {
        key: 'health',
        header: 'Health',
        render: () => (
          <span className="text-sm muted">
            Open for pass rate, flakiness and classifications
          </span>
        ),
        hideBelow: 'md',
      },
    ],
    [],
  );

  return (
    <div className="stack">
      <PageIntro
        description="Test suites and their health. Open a suite for its pass rate, flakiness, classification breakdown and trend."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <Note icon="info">
        No single suite “health score” is published. The product specification
        permits one only where its formula is documented, and none is — so the
        components are reported and the judgement stays with you.
      </Note>

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search suites"
            placeholder="Search suite name…"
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
            disabled={searchDraft === ''}
          >
            Clear
          </button>
        </div>
      </div>

      <Card flush>
        <DataTable
          caption="Test suites"
          columns={columns}
          rows={query.data?.data ?? []}
          rowKey={(row) => row.suite.id}
          rowHref={(row) => `/suites/${row.suite.id}`}
          rowLabel={(row) => `Open suite health for ${row.suite.name}`}
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          empty={
            searchDraft ? (
              <EmptyState
                title="No suites match this search"
                message="Try a different name."
                icon="search"
              />
            ) : (
              <EmptyState
                title="No test suites yet"
                message="Suites are created as test reports are ingested."
                icon="suite"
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
