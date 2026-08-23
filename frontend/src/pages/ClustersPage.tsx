/**
 * Failure Clusters — groups of related failure signatures.
 *
 * Fields follow docs/11_FRONTEND_UI.md section 34. As with signatures, the
 * language is careful: a cluster is a potential common failure pattern. The
 * product never labels one a confirmed root cause.
 */

import { useMemo, useState } from 'react';

import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Card,
  DemoBadge,
  Note,
  SearchInput,
  Select,
} from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listClusters } from '../services/api';
import { formatDecimal, formatRelative, humanize } from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { FailureClusterListItem } from '../services/types';

const PAGE_SIZE = 25;

export function ClustersPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const status = filters.get('status');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listClusters(
        {
          page,
          page_size: PAGE_SIZE,
          status: status || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [page, status, search],
  );

  const hasFiltersApplied = search !== '' || status !== '';

  const columns = useMemo<Column<FailureClusterListItem>[]>(
    () => [
      {
        key: 'name',
        header: 'Cluster',
        render: (cluster) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate" title={cluster.name}>
              {cluster.name}
            </span>
            <span className="table__secondary row row--tight truncate">
              {cluster.description ?? 'No description'}
              {cluster.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'status',
        header: 'Status',
        render: (cluster) => (
          <Badge tone={cluster.status === 'ACTIVE' ? 'info' : 'neutral'} size="sm">
            {humanize(cluster.status)}
          </Badge>
        ),
      },
      {
        key: 'occurrences',
        header: 'Occurrences',
        numeric: true,
        render: (cluster) => (
          <span className="mono">{cluster.counts.occurrence_count}</span>
        ),
      },
      {
        key: 'tests',
        header: 'Tests',
        numeric: true,
        render: (cluster) => (
          <span className="mono">{cluster.counts.affected_test_count}</span>
        ),
      },
      {
        key: 'suites',
        header: 'Suites',
        numeric: true,
        hideBelow: 'md',
        render: (cluster) => (
          <span className="mono">{cluster.counts.affected_suite_count}</span>
        ),
      },
      {
        key: 'similarity',
        header: 'Similarity',
        numeric: true,
        hideBelow: 'lg',
        render: (cluster) => (
          <span className="mono" title="How alike the members are — not a measure of shared cause.">
            {formatDecimal(cluster.similarity_score)}
          </span>
        ),
      },
      {
        key: 'last_seen',
        header: 'Last Seen',
        hideBelow: 'sm',
        render: (cluster) => (
          <span className="table__secondary nowrap">
            {cluster.counts.last_seen_at
              ? formatRelative(cluster.counts.last_seen_at)
              : '—'}
          </span>
        ),
      },
    ],
    [],
  );

  return (
    <div className="stack">
      <PageIntro
        description="Groups of failures that share observable characteristics across tests, suites and environments."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <Note icon="info">
        A cluster is a <strong>potential common failure pattern</strong>. Membership
        means the failures look alike — it does not establish that they share a
        cause, and it must not decide a triage outcome on its own.
      </Note>

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search failure clusters"
            placeholder="Search cluster name or description…"
            value={searchDraft}
            onChange={(value) => {
              setSearchDraft(value);
              filters.set('search', value);
            }}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="cluster-status">
            Cluster status
          </label>
          <Select
            id="cluster-status"
            placeholder="Any status"
            value={status}
            onChange={(event) => filters.set('status', event.target.value)}
            options={[
              { value: 'ACTIVE', label: 'Active' },
              { value: 'ARCHIVED', label: 'Archived' },
            ]}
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
          caption="Failure clusters"
          columns={columns}
          rows={query.data?.data ?? []}
          rowKey={(cluster) => cluster.id}
          rowHref={(cluster) => `/failure-clusters/${cluster.id}`}
          rowLabel={(cluster) => `Open cluster ${cluster.name}`}
          rowAttention={(cluster) => cluster.counts.affected_suite_count > 1}
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          pagination={query.data?.pagination}
          onPageChange={filters.setPage}
          empty={
            hasFiltersApplied ? (
              <EmptyState
                title="No clusters match this selection"
                message="Try clearing the search or the status filter."
                icon="search"
              />
            ) : (
              <EmptyState
                title="No failure clusters yet"
                message="Clusters form as similar failure signatures accumulate across runs."
                icon="cluster"
              />
            )
          }
        />
      </Card>
    </div>
  );
}
