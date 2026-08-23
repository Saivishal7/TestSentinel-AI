/**
 * Quarantine Review queue.
 *
 * The documented quarantine-review UI (docs/11_FRONTEND_UI.md section 32),
 * as a working queue. Each recommendation expands into the full decision
 * panel, so a reviewer can see why it was recommended and decide without
 * leaving the screen.
 *
 * The banner is not decoration. Accepting a recommendation records a human
 * decision; it does not disable, skip or mute the test anywhere. That has to
 * be unmissable, so it is stated once at the top and again inside every
 * decision confirmation.
 */

import { useState } from 'react';
import { Link } from 'react-router-dom';

import { QuarantinePanel } from '../features/quarantine/QuarantinePanel';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Card,
  DemoBadge,
  LinkButton,
  Note,
  Select,
} from '../components/ui/primitives';
import {
  EmptyState,
  ErrorState,
  TableSkeleton,
} from '../components/ui/states';
import { Pagination } from '../components/ui/DataTable';
import { RefreshButton } from '../features/system/SystemStatus';
import { listQuarantineRecommendations } from '../services/api';
import {
  ALL_FLAKINESS_LEVELS,
  ALL_QUARANTINE_STATUSES,
  flakinessLevelLabel,
  formatDateTime,
  formatDecimal,
  quarantineStatusLabel,
  quarantineStatusTone,
} from '../services/display';
import { useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';

const PAGE_SIZE = 10;

export function QuarantinePage() {
  const filters = useUrlFilters();
  const [expanded, setExpanded] = useState<string | null>(null);

  // Default to the open queue: an empty status filter would list decided
  // recommendations alongside the ones still waiting on someone.
  const status = filters.get('status') || 'RECOMMENDED';
  const flakinessLevel = filters.get('flakiness_level');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listQuarantineRecommendations(
        {
          page,
          page_size: PAGE_SIZE,
          status,
          flakiness_level: flakinessLevel || undefined,
        },
        { signal },
      ),
    [page, status, flakinessLevel],
  );

  const rows = query.data?.data ?? [];

  return (
    <div className="stack">
      <PageIntro
        description="Tests the flakiness engine has flagged for quarantine or review. A person decides on each one."
        actions={<RefreshButton onClick={query.refetch} loading={query.isFetching} />}
      />

      <Note tone="warn" icon="shield">
        <strong>These are recommendations, not actions taken.</strong> Accepting one
        records the team's decision inside TestSentinel AI. It does not disable,
        skip, mute or quarantine the test in your test framework — that remains a
        separate change in your own repository.
      </Note>

      <div className="filter-bar">
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="quarantine-status">
            Decision status
          </label>
          <Select
            id="quarantine-status"
            value={status}
            onChange={(event) => filters.set('status', event.target.value)}
            options={ALL_QUARANTINE_STATUSES.map((value) => ({
              value,
              label: quarantineStatusLabel(value),
            }))}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="quarantine-flakiness">
            Flakiness level
          </label>
          <Select
            id="quarantine-flakiness"
            placeholder="Any flakiness level"
            value={flakinessLevel}
            onChange={(event) => filters.set('flakiness_level', event.target.value)}
            options={ALL_FLAKINESS_LEVELS.map((value) => ({
              value,
              label: flakinessLevelLabel(value),
            }))}
          />
        </div>
        <div className="filter-bar__end">
          <span className="text-sm muted">
            {query.data ? `${query.data.pagination.total} recommendation(s)` : ''}
          </span>
        </div>
      </div>

      {query.isLoading ? (
        <Card flush>
          <TableSkeleton rows={3} columns={4} label="Loading quarantine recommendations" />
        </Card>
      ) : query.error && rows.length === 0 ? (
        <ErrorState error={query.error} onRetry={query.refetch} />
      ) : rows.length === 0 ? (
        <Card>
          <EmptyState
            icon="shield"
            title={
              status === 'RECOMMENDED'
                ? 'No open quarantine recommendations'
                : `No ${quarantineStatusLabel(status as never).toLowerCase()} recommendations`
            }
            message={
              status === 'RECOMMENDED'
                ? 'No test currently meets the configured flakiness threshold for a quarantine recommendation.'
                : 'Change the status filter to see recommendations in another state.'
            }
            action={
              <LinkButton to="/flaky-tests" icon="flaky">
                View flaky tests
              </LinkButton>
            }
          />
        </Card>
      ) : (
        <div className="stack stack--tight">
          {rows.map((review) => {
            const isExpanded = expanded === review.id;
            return (
              <Card key={review.id} accent={review.status === 'RECOMMENDED' ? 'warn' : undefined}>
                <div className="stack stack--tight">
                  <div className="row row--between">
                    <div className="row">
                      <Badge tone={quarantineStatusTone(review.status)} icon="shield">
                        {quarantineStatusLabel(review.status)}
                      </Badge>
                      {review.test_case ? (
                        <Link
                          to={`/test-cases/${review.test_case.id}`}
                          className="table__primary"
                        >
                          {review.test_case.name}
                        </Link>
                      ) : (
                        <span className="muted">Unknown test</span>
                      )}
                      {review.is_demo_data ? <DemoBadge /> : null}
                    </div>
                    <div className="row row--tight">
                      <span className="text-sm faint nowrap">
                        Flakiness {formatDecimal(review.flakiness_value)} ·{' '}
                        {formatDateTime(review.created_at)}
                      </span>
                      <button
                        type="button"
                        className="btn btn--sm"
                        aria-expanded={isExpanded}
                        onClick={() => setExpanded(isExpanded ? null : review.id)}
                      >
                        {isExpanded ? 'Hide' : review.status === 'RECOMMENDED' ? 'Review' : 'Details'}
                      </button>
                    </div>
                  </div>

                  {review.reason ? (
                    <p className="text-sm muted">{review.reason}</p>
                  ) : null}

                  {isExpanded ? (
                    <>
                      <hr className="divider" />
                      <QuarantinePanel
                        bare
                        review={review}
                        onChanged={() => {
                          setExpanded(null);
                          query.refetch();
                        }}
                      />
                      {review.triggering_failure_id ? (
                        <LinkButton
                          to={`/failures/${review.triggering_failure_id}`}
                          size="sm"
                          icon="failures"
                        >
                          Open the failure that triggered this
                        </LinkButton>
                      ) : null}
                    </>
                  ) : null}
                </div>
              </Card>
            );
          })}

          {query.data && query.data.pagination.total > PAGE_SIZE ? (
            <Card flush>
              <Pagination meta={query.data.pagination} onPageChange={filters.setPage} />
            </Card>
          ) : null}
        </div>
      )}
    </div>
  );
}
