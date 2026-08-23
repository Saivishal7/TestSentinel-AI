/**
 * Failure Signatures — recurring failure patterns.
 *
 * Fields follow docs/11_FRONTEND_UI.md section 33. The wording throughout is
 * deliberate: a signature groups failures that LOOK alike. It is a potential
 * common failure pattern, never a confirmed root cause (docs/11 section 34).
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
} from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listSignatures } from '../services/api';
import { formatRelative } from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { FailureSignatureListItem } from '../services/types';

const PAGE_SIZE = 25;

export function SignaturesPage() {
  const filters = useUrlFilters();
  const [searchDraft, setSearchDraft] = useState(filters.get('search'));
  const search = useDebounced(searchDraft, 350);

  const exceptionType = filters.get('exception_type');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listSignatures(
        {
          page,
          page_size: PAGE_SIZE,
          exception_type: exceptionType || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [page, exceptionType, search],
  );

  const hasFiltersApplied = search !== '' || exceptionType !== '';

  const columns = useMemo<Column<FailureSignatureListItem>[]>(
    () => [
      {
        key: 'pattern',
        header: 'Normalized Pattern',
        render: (signature) => (
          <div className="table__cell-stack">
            <span
              className="table__primary table__mono truncate"
              title={signature.normalized_error_pattern ?? signature.signature_key}
              style={{ maxWidth: 380, display: 'inline-block' }}
            >
              {signature.normalized_error_pattern ?? signature.signature_key}
            </span>
            <span className="table__secondary row row--tight">
              {signature.exception_type ?? 'No exception type'}
              {signature.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'http',
        header: 'HTTP',
        numeric: true,
        hideBelow: 'lg',
        render: (signature) =>
          signature.http_status !== null ? (
            <Badge
              tone={signature.http_status >= 500 ? 'error' : 'warn'}
              size="sm"
            >
              {signature.http_status}
            </Badge>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'endpoint',
        header: 'Endpoint',
        hideBelow: 'md',
        render: (signature) =>
          signature.endpoint ? (
            <span
              className="table__mono truncate"
              title={signature.endpoint}
              style={{ maxWidth: 200, display: 'inline-block' }}
            >
              {signature.endpoint}
            </span>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'component',
        header: 'Component',
        hideBelow: 'lg',
        render: (signature) =>
          signature.application_component ? (
            <span className="text-sm">{signature.application_component}</span>
          ) : (
            <span className="faint">—</span>
          ),
      },
      {
        key: 'occurrences',
        header: 'Occurrences',
        numeric: true,
        render: (signature) => (
          <span className="mono">{signature.counts.occurrence_count}</span>
        ),
      },
      {
        key: 'tests',
        header: 'Tests',
        numeric: true,
        render: (signature) => (
          <span className="mono">{signature.counts.affected_test_count}</span>
        ),
      },
      {
        key: 'envs',
        header: 'Envs',
        numeric: true,
        hideBelow: 'md',
        render: (signature) => (
          <span className="mono">{signature.counts.affected_environment_count}</span>
        ),
      },
      {
        key: 'last_seen',
        header: 'Last Seen',
        hideBelow: 'sm',
        render: (signature) => (
          <span className="table__secondary nowrap">
            {signature.counts.last_seen_at
              ? formatRelative(signature.counts.last_seen_at)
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
        description="Failures grouped by the normalized shape of their error. Each signature is a candidate common failure pattern."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <Note icon="info">
        A signature groups failures whose errors look alike after normalisation.
        That is a <strong>potential common failure pattern</strong>, not a confirmed
        common cause — the failures still need to be investigated on their merits.
      </Note>

      <div className="filter-bar">
        <div className="filter-bar__search">
          <SearchInput
            label="Search failure signatures"
            placeholder="Search pattern, exception or endpoint…"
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
          caption="Failure signatures"
          columns={columns}
          rows={query.data?.data ?? []}
          rowKey={(signature) => signature.id}
          rowHref={(signature) => `/failure-signatures/${signature.id}`}
          rowLabel={(signature) =>
            `Open signature ${signature.exception_type ?? signature.signature_key}`
          }
          rowAttention={(signature) => signature.counts.affected_test_count > 1}
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          pagination={query.data?.pagination}
          onPageChange={filters.setPage}
          empty={
            hasFiltersApplied ? (
              <EmptyState
                title="No signatures match this selection"
                message="Try clearing the search."
                icon="search"
              />
            ) : (
              <EmptyState
                title="No failure signatures yet"
                message="Signatures are derived as failures are ingested and normalised."
                icon="signature"
              />
            )
          }
        />
      </Card>
    </div>
  );
}
