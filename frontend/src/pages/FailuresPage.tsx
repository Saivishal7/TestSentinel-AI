/**
 * Failures — the central triage screen.
 *
 * Columns follow docs/11_FRONTEND_UI.md section 17.
 *
 * CLASSIFICATION IN THE LIST
 * --------------------------
 * Phase 11 left this column out on purpose: `failure_type` was a column no
 * phase wrote, so printing it would have labelled every failure "Not
 * classified" regardless of what the AI had concluded. Phase 13 made the
 * column a maintained cache of the effective classification - the human
 * decision where one exists, otherwise the current AI analysis - so it can
 * now be shown, and shown as what it is.
 *
 * Confidence and recommended action still are not in the list response, and
 * are still one request per row away, so they remain on the detail page.
 *
 * Every filter offered here is one the backend actually applies. The set is
 * the documented one (docs/10 section 16.1, docs/11 section 18); a control is
 * never rendered for a parameter the API would ignore.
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
  ALL_CLASSIFICATIONS,
  ALL_FLAKINESS_LEVELS,
  ALL_JIRA_STATUS_FILTERS,
  ALL_REVIEW_STATUS_FILTERS,
  analysisStatusTone,
  classificationLabel,
  classificationTone,
  formatDateTime,
  formatRelative,
  humanize,
  jiraStatusFilterLabel,
  reviewStatusFilterLabel,
} from '../services/display';
import { useDebounced, useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { FailureListItem, PriorityLevel } from '../services/types';

const PAGE_SIZE = 25;
const FILTER_KEYS = [
  'classification',
  'analysis_status',
  'review_status',
  'jira_status',
  'flakiness_level',
  'confidence_min',
  'confidence_max',
  'framework',
  'test_run_id',
  'suite_id',
  'test_case_id',
  'failure_signature_id',
  'cluster_id',
];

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

  const classification = filters.get('classification');
  const analysisStatus = filters.get('analysis_status');
  const reviewStatus = filters.get('review_status');
  const jiraStatus = filters.get('jira_status');
  const flakinessLevel = filters.get('flakiness_level');
  const confidenceMin = filters.get('confidence_min');
  const framework = filters.get('framework');
  const testRunId = filters.get('test_run_id');
  const suiteId = filters.get('suite_id');
  const testCaseId = filters.get('test_case_id');
  const signatureId = filters.get('failure_signature_id');
  const clusterId = filters.get('cluster_id');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listFailures(
        {
          page,
          page_size: PAGE_SIZE,
          classification: classification || undefined,
          analysis_status: analysisStatus || undefined,
          review_status: reviewStatus || undefined,
          jira_status: jiraStatus || undefined,
          flakiness_level: flakinessLevel || undefined,
          // Sent only when it parses as a number: an unparseable value would
          // be rejected by the API as a 422 rather than quietly widening the
          // list, so it is dropped here instead.
          confidence_min: Number.isFinite(Number(confidenceMin)) && confidenceMin
            ? Number(confidenceMin)
            : undefined,
          framework: framework || undefined,
          test_run_id: testRunId || undefined,
          suite_id: suiteId || undefined,
          test_case_id: testCaseId || undefined,
          failure_signature_id: signatureId || undefined,
          cluster_id: clusterId || undefined,
          search: search || undefined,
        },
        { signal },
      ),
    [
      page,
      classification,
      analysisStatus,
      reviewStatus,
      jiraStatus,
      flakinessLevel,
      confidenceMin,
      framework,
      testRunId,
      suiteId,
      testCaseId,
      signatureId,
      clusterId,
      search,
    ],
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
        key: 'classification',
        header: 'Classification',
        render: (failure) =>
          failure.failure_type === 'UNCLASSIFIED' ? (
            <span className="faint text-sm">Not classified</span>
          ) : (
            <Badge tone={classificationTone(failure.failure_type)} size="sm">
              {classificationLabel(failure.failure_type)}
            </Badge>
          ),
      },
      {
        key: 'analysis',
        header: 'AI Analysis',
        hideBelow: 'md',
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
          <label className="sr-only" htmlFor="failure-classification">
            Classification
          </label>
          <Select
            id="failure-classification"
            placeholder="Any classification"
            value={classification}
            onChange={(event) => filters.set('classification', event.target.value)}
            options={[
              { value: 'UNCLASSIFIED', label: 'Not classified' },
              ...ALL_CLASSIFICATIONS.map((value) => ({
                value,
                label: classificationLabel(value),
              })),
            ]}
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
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="failure-review-status">
            Review status
          </label>
          <Select
            id="failure-review-status"
            placeholder="Any review status"
            value={reviewStatus}
            onChange={(event) => filters.set('review_status', event.target.value)}
            options={ALL_REVIEW_STATUS_FILTERS.map((value) => ({
              value,
              label: reviewStatusFilterLabel(value),
            }))}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="failure-jira-status">
            Jira status
          </label>
          <Select
            id="failure-jira-status"
            placeholder="Any Jira status"
            value={jiraStatus}
            onChange={(event) => filters.set('jira_status', event.target.value)}
            options={ALL_JIRA_STATUS_FILTERS.map((value) => ({
              value,
              label: jiraStatusFilterLabel(value),
            }))}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="failure-flakiness-level">
            Flakiness level
          </label>
          <Select
            id="failure-flakiness-level"
            placeholder="Any flakiness"
            value={flakinessLevel}
            onChange={(event) => filters.set('flakiness_level', event.target.value)}
            options={ALL_FLAKINESS_LEVELS.map((value) => ({
              value,
              label: humanize(value),
            }))}
          />
        </div>
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="failure-confidence-min">
            Minimum AI confidence
          </label>
          {/*
            A lower bound only. The documented pair is min/max, but a range
            control that can express "80 to 20" invites a silently empty list;
            "at least this confident" is the question a triager actually asks,
            and the API still accepts both bounds for a caller that needs them.
          */}
          <Select
            id="failure-confidence-min"
            placeholder="Any confidence"
            value={confidenceMin}
            onChange={(event) => filters.set('confidence_min', event.target.value)}
            options={[
              { value: '80', label: 'Confidence 80+' },
              { value: '60', label: 'Confidence 60+' },
              { value: '40', label: 'Confidence 40+' },
              { value: '1', label: 'Any measured confidence' },
            ]}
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
