/**
 * Jira Drafts — the defect queue.
 *
 * Columns follow docs/11_FRONTEND_UI.md section 37, including the documented
 * statuses. The "Jira issue" column shows a key only where one exists; a
 * draft without a confirmed key reads as having no issue, never as pending
 * one (docs/12 section 61.4).
 */

import { useMemo } from 'react';

import { ClassificationBadge, ConfidenceIndicator } from '../components/domain/indicators';
import { JiraConnectionNote } from '../features/jira/JiraLifecycle';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Card,
  DemoBadge,
  LinkButton,
  Select,
} from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';
import { RefreshButton } from '../features/system/SystemStatus';
import { listIntegrations, listJiraDrafts } from '../services/api';
import {
  ALL_JIRA_DRAFT_STATUSES,
  formatRelative,
  jiraDraftLabel,
  jiraDraftTone,
} from '../services/display';
import { useUrlFilters } from '../hooks/useUrlFilters';
import { useQuery } from '../hooks/useQuery';
import type { JiraDraftListItem } from '../services/types';

const PAGE_SIZE = 25;

export function JiraDraftsPage() {
  const filters = useUrlFilters();
  const status = filters.get('status');
  const page = filters.page;

  const query = useQuery(
    (signal) =>
      listJiraDrafts(
        { page, page_size: PAGE_SIZE, status: status || undefined },
        { signal },
      ),
    [page, status],
  );
  const integrationsQuery = useQuery((signal) => listIntegrations({ signal }), []);

  const jiraIntegration =
    integrationsQuery.data?.data.find((item) => item.integration_type === 'JIRA') ??
    null;

  const columns = useMemo<Column<JiraDraftListItem>[]>(
    () => [
      {
        key: 'title',
        header: 'Draft',
        render: (draft) => (
          <div className="table__cell-stack">
            <span className="table__primary truncate" title={draft.title ?? draft.id}>
              {draft.title ?? 'Untitled draft'}
            </span>
            <span className="table__secondary row row--tight truncate">
              {draft.test_case?.name ?? 'Unknown test'}
              {draft.is_demo_data ? <DemoBadge /> : null}
            </span>
          </div>
        ),
      },
      {
        key: 'status',
        header: 'Status',
        render: (draft) => (
          <Badge tone={jiraDraftTone(draft.status)} size="sm">
            {jiraDraftLabel(draft.status)}
          </Badge>
        ),
      },
      {
        key: 'classification',
        header: 'Classification',
        hideBelow: 'md',
        render: (draft) => (
          <ClassificationBadge value={draft.classification} origin="ai" size="sm" />
        ),
      },
      {
        key: 'confidence',
        header: 'Evidence',
        numeric: true,
        hideBelow: 'lg',
        render: (draft) => (
          <ConfidenceIndicator
            score={draft.confidence_score}
            level={null}
            variant="compact"
          />
        ),
      },
      {
        key: 'approval',
        header: 'Approval',
        hideBelow: 'md',
        render: (draft) =>
          draft.approved_at ? (
            <span className="table__secondary nowrap" title={draft.approved_at}>
              {draft.approved_by ?? 'Approved'}
            </span>
          ) : (
            <span className="faint">Not approved</span>
          ),
      },
      {
        key: 'issue',
        header: 'Jira Issue',
        render: (draft) =>
          draft.jira_issue_key ? (
            <Badge tone="ok" size="sm" icon="check">
              {draft.jira_issue_key}
            </Badge>
          ) : (
            <span className="faint">None</span>
          ),
      },
      {
        key: 'created',
        header: 'Created',
        hideBelow: 'sm',
        render: (draft) => (
          <span className="table__secondary nowrap">
            {formatRelative(draft.created_at)}
          </span>
        ),
      },
    ],
    [],
  );

  return (
    <div className="stack">
      <PageIntro
        description="Defect drafts generated from analysed failures. Each one is reviewed, edited and explicitly approved by a person before anything reaches Jira."
        actions={
          <>
            <RefreshButton onClick={query.refetch} loading={query.isFetching} />
            <LinkButton to="/integrations" icon="integrations">
              Integration settings
            </LinkButton>
          </>
        }
      />

      <JiraConnectionNote
        integration={jiraIntegration}
        isLoading={integrationsQuery.isLoading}
      />

      <div className="filter-bar">
        <div className="filter-bar__control">
          <label className="sr-only" htmlFor="jira-draft-status">
            Draft status
          </label>
          <Select
            id="jira-draft-status"
            placeholder="Any status"
            value={status}
            onChange={(event) => filters.set('status', event.target.value)}
            options={ALL_JIRA_DRAFT_STATUSES.map((value) => ({
              value,
              label: jiraDraftLabel(value),
            }))}
          />
        </div>
        <div className="filter-bar__end">
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => filters.clear()}
            disabled={status === ''}
          >
            Clear
          </button>
        </div>
      </div>

      <Card flush>
        <DataTable
          caption="Jira defect drafts"
          columns={columns}
          rows={query.data?.data ?? []}
          rowKey={(draft) => draft.id}
          rowHref={(draft) => `/jira-drafts/${draft.id}`}
          rowLabel={(draft) => `Open draft ${draft.title ?? draft.id}`}
          rowAttention={(draft) =>
            draft.status === 'FAILED_SUBMISSION' || draft.status === 'DRAFT'
          }
          isLoading={query.isLoading}
          isFetching={query.isFetching && !query.isLoading}
          error={query.error}
          onRetry={query.refetch}
          pagination={query.data?.pagination}
          onPageChange={filters.setPage}
          empty={
            status ? (
              <EmptyState
                title={`No ${jiraDraftLabel(status as never).toLowerCase()} drafts`}
                message="Change the status filter to see drafts in another state."
                icon="jira"
                action={
                  <button type="button" className="btn" onClick={() => filters.clear()}>
                    Clear filter
                  </button>
                }
              />
            ) : (
              <EmptyState
                title="No Jira drafts available"
                message="A defect draft is generated from a failure assessed as a genuine functional defect. Open such a failure to prepare one."
                icon="jira"
                action={
                  <LinkButton to="/failures" icon="failures">
                    Browse failures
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
