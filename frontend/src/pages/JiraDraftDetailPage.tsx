/**
 * Jira Draft Review — the defect workflow.
 *
 * Implements docs/11_FRONTEND_UI.md sections 38-40 end to end:
 *
 *     draft → edit → preview → approve → submit → confirmed issue
 *
 * The rules this screen exists to enforce visually:
 *
 *  - Only fields the backend lists in `editable_fields` are editable. The
 *    provenance block — failure, analysis, evidence, classification — is
 *    read-only, because a defect report that can be edited into disagreeing
 *    with its own evidence is worse than no report.
 *  - Editing clears an approval, so what gets submitted is always text a
 *    person approved. The backend does this; the UI says so before it happens.
 *  - Submission is confirmed first, and its result is reported as the backend
 *    reported it — confirmed, failed, or genuinely unknown.
 *
 * The frontend cannot bypass approval: the backend re-reads it from stored
 * state on submit. The controls here mirror that, they do not implement it.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import { ClassificationBadge, ConfidenceIndicator } from '../components/domain/indicators';
import { CodeBlock, evidenceLabel } from '../components/domain/evidence';
import {
  JiraConnectionNote,
  JiraLifecycle,
  SubmissionPreview,
  SubmissionOutcomeView,
} from '../features/jira/JiraLifecycle';
import type { PreviewField, SubmissionOutcome } from '../features/jira/JiraLifecycle';
import { ConfirmationDialog, Dialog } from '../components/ui/Dialog';
import { PageIntro } from '../components/ui/PageIntro';
import { Icon } from '../components/ui/Icon';
import {
  Badge,
  Button,
  Card,
  DemoBadge,
  Field,
  LinkButton,
  Meta,
  MetaList,
  Note,
  TechId,
  TextArea,
  TextInput,
} from '../components/ui/primitives';
import {
  DetailSkeleton,
  ErrorState,
  InlineError,
} from '../components/ui/states';
import { useToast } from '../components/ui/Toast';
import {
  approveJiraDraft,
  editJiraDraft,
  getJiraDraft,
  listIntegrations,
  rejectJiraDraft,
  submitJiraDraft,
} from '../services/api';
import { ApiError, describeError, errorCode } from '../services/apiClient';
import {
  JIRA_FIELD_LABELS,
  formatDateTime,
  jiraDraftLabel,
} from '../services/display';
import { useMutation, useQuery } from '../hooks/useQuery';
import type { JiraDraftEditRequest } from '../services/types';

/** The seven fields the backend permits editing, in the order shown. */
const EDITABLE_ORDER = [
  'title',
  'summary',
  'environment',
  'expected_result',
  'actual_result',
  'steps_to_reproduce',
  'description',
] as const;

type EditableField = (typeof EDITABLE_ORDER)[number];

/** Fields rendered as a multi-line textarea rather than a single line. */
const LONG_FIELDS: ReadonlySet<string> = new Set([
  'description',
  'expected_result',
  'actual_result',
  'steps_to_reproduce',
]);

export function JiraDraftDetailPage() {
  const { draftId = '' } = useParams();
  const toast = useToast();

  const draftQuery = useQuery((signal) => getJiraDraft(draftId, { signal }), [draftId]);
  const integrationsQuery = useQuery((signal) => listIntegrations({ signal }), []);

  const draft = draftQuery.data?.data ?? null;
  const jiraIntegration =
    integrationsQuery.data?.data.find((item) => item.integration_type === 'JIRA') ??
    null;

  usePageMeta(draft?.title ?? 'Jira draft', [
    { label: 'Jira Drafts', to: '/jira-drafts' },
  ]);

  const [editing, setEditing] = useState(false);
  const [draftValues, setDraftValues] = useState<JiraDraftEditRequest>({});
  const [previewOpen, setPreviewOpen] = useState(false);
  const [approveOpen, setApproveOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [approver, setApprover] = useState('');
  const [rejectReason, setRejectReason] = useState('');
  const [outcome, setOutcome] = useState<SubmissionOutcome | null>(null);
  // After an attempt Jira never confirmed, the reviewer must state they
  // checked Jira before a retry is sent - the backend refuses one without it.
  const [checkedJira, setCheckedJira] = useState(false);

  const editMutation = useMutation(editJiraDraft);
  const approveMutation = useMutation(approveJiraDraft);
  const rejectMutation = useMutation(rejectJiraDraft);
  const submitMutation = useMutation(submitJiraDraft);

  // Seed the editor from the server copy whenever a fresh draft arrives, so
  // the form always starts from what is actually stored.
  useEffect(() => {
    if (!draft) return;
    setDraftValues({
      title: draft.title,
      summary: draft.summary,
      description: draft.description,
      environment: draft.environment,
      expected_result: draft.expected_result,
      actual_result: draft.actual_result,
      steps_to_reproduce: draft.steps_to_reproduce,
    });
  }, [draft]);

  const editableFields = useMemo(
    () =>
      EDITABLE_ORDER.filter((field) =>
        (draft?.editable_fields ?? []).includes(field),
      ),
    [draft],
  );

  const previewFields = useMemo<PreviewField[]>(() => {
    if (!draft) return [];
    return [
      // The backend prefers `summary` over `title` when building the issue,
      // so the preview names which one Jira will actually receive.
      { label: 'Summary (Jira issue title)', value: draft.summary ?? draft.title },
      { label: 'Description', value: draft.description, preformatted: true },
      { label: 'Environment', value: draft.environment },
      { label: 'Expected result', value: draft.expected_result },
      { label: 'Actual result', value: draft.actual_result },
      { label: 'Steps to reproduce', value: draft.steps_to_reproduce },
    ];
  }, [draft]);

  const saveEdits = useCallback(async () => {
    if (!draft) return;
    // Send only fields the backend declared editable — anything else would be
    // rejected, and sending it would misrepresent what this screen can change.
    const payload: JiraDraftEditRequest = {};
    for (const field of editableFields) {
      payload[field] = draftValues[field] ?? null;
    }
    try {
      await editMutation.run(draft.id, payload);
      setEditing(false);
      toast.success(
        'Draft updated',
        draft.approved_at
          ? 'The previous approval was cleared, because the approved text has changed.'
          : 'Approve the draft when you are satisfied with it.',
      );
      draftQuery.refetch();
    } catch {
      // Shown inline; the editor stays open with the user's text intact.
    }
  }, [draft, draftValues, editableFields, editMutation, draftQuery, toast]);

  const approve = useCallback(async () => {
    if (!draft) return;
    try {
      await approveMutation.run(draft.id, approver.trim() || null);
      setApproveOpen(false);
      toast.success(
        'Draft approved',
        'It can now be submitted to Jira. Nothing has been sent yet.',
      );
      draftQuery.refetch();
    } catch {
      setApproveOpen(false);
    }
  }, [draft, approver, approveMutation, draftQuery, toast]);

  const reject = useCallback(async () => {
    if (!draft) return;
    try {
      await rejectMutation.run(draft.id, {
        reason: rejectReason.trim() || null,
        rejected_by: approver.trim() || null,
      });
      setRejectOpen(false);
      toast.push({
        tone: 'info',
        title: 'Draft rejected',
        message: 'The draft is kept on record. No Jira issue was created.',
      });
      draftQuery.refetch();
    } catch {
      setRejectOpen(false);
    }
  }, [draft, rejectReason, approver, rejectMutation, draftQuery, toast]);

  /**
   * Submit, and report exactly what came back.
   *
   * Three distinct outcomes, never collapsed into two: confirmed, unknown
   * (timeout), and failed.
   */
  const submit = useCallback(async () => {
    if (!draft) return;
    const unconfirmed =
      draft.outcome_unconfirmed || outcome?.kind === 'indeterminate';
    setOutcome(null);
    try {
      const response = await submitMutation.run(draft.id, {
        confirmNoExistingIssue: unconfirmed && checkedJira,
      });
      const data = response.data;
      setOutcome({
        kind: 'confirmed',
        key: data.jira_issue_key,
        url: data.jira_url_reference,
        alreadySubmitted: data.already_submitted,
      });
      setSubmitOpen(false);
      toast.success(
        data.already_submitted ? 'Already submitted' : 'Jira issue created',
        `Jira confirmed ${data.jira_issue_key}.`,
      );
      draftQuery.refetch();
    } catch (cause) {
      setSubmitOpen(false);
      const code = errorCode(cause);
      setCheckedJira(false);
      if (
        code === 'JIRA_SUBMISSION_INDETERMINATE' ||
        code === 'JIRA_SUBMISSION_OUTCOME_UNCONFIRMED'
      ) {
        setOutcome({ kind: 'indeterminate', message: describeError(cause) });
        toast.push({
          tone: 'warning',
          title: 'Jira did not confirm the outcome',
          message: 'Check Jira before retrying, to avoid creating a duplicate.',
          durationMs: 0,
        });
      } else {
        // 503 and 429 are transient; the rest are not (docs/12 section 52).
        const status = cause instanceof ApiError ? cause.status : 0;
        setOutcome({
          kind: 'failed',
          message: describeError(cause),
          code,
          retryable: status === 503 || status === 429,
        });
        toast.error('Jira submission failed', describeError(cause));
      }
      draftQuery.refetch();
    }
  }, [draft, outcome, checkedJira, submitMutation, draftQuery, toast]);

  if (draftQuery.isLoading) return <DetailSkeleton label="Loading Jira draft" />;

  if (!draft) {
    return (
      <ErrorState
        error={draftQuery.error}
        onRetry={draftQuery.refetch}
        action={
          <LinkButton to="/jira-drafts" icon="chevron-left">
            Back to Jira Drafts
          </LinkButton>
        }
      />
    );
  }

  const isApproved = draft.approved_at !== null;
  const isTerminal = draft.status === 'REJECTED' || draft.status === 'SUBMITTED';
  const canEdit = editableFields.length > 0 && !isTerminal;
  const canApprove = !isApproved && !isTerminal;

  // Retry after an unknown outcome: deliberately two steps. The reviewer
  // confirms they looked in Jira, and only then can a retry be started.
  const unconfirmedRetry = (
    <div className="stack stack--tight">
      <label className="row row--tight text-sm">
        <input
          type="checkbox"
          checked={checkedJira}
          onChange={(event) => setCheckedJira(event.target.checked)}
        />
        <span>
          I checked the Jira project and no issue was created by the earlier
          attempt.
        </span>
      </label>
      <div className="row">
        <Button
          variant="primary"
          icon="send"
          onClick={() => setSubmitOpen(true)}
          disabled={!checkedJira}
          loading={submitMutation.isPending}
        >
          Retry submission
        </Button>
      </div>
    </div>
  );

  return (
    <div className="stack">
      <PageIntro
        meta={
          <>
            {draft.classification ? (
              <ClassificationBadge value={draft.classification} origin="ai" />
            ) : null}
            {draft.jira_issue ? (
              <Badge tone="ok" icon="check">
                {draft.jira_issue.external_issue_key}
              </Badge>
            ) : (
              <Badge tone="neutral">No Jira issue yet</Badge>
            )}
            {draft.is_demo_data ? <DemoBadge size="md" /> : null}
          </>
        }
        description={draft.draft_note}
        actions={
          <Button
            icon="refresh"
            onClick={() => {
              draftQuery.refetch();
              integrationsQuery.refetch();
            }}
            loading={draftQuery.isFetching}
          >
            Refresh
          </Button>
        }
      />

      <Card>
        <JiraLifecycle status={draft.status} />
      </Card>

      {outcome ? (
        <SubmissionOutcomeView
          outcome={outcome}
          action={
            outcome.kind === 'indeterminate' && draft.can_submit ? (
              unconfirmedRetry
            ) : outcome.kind === 'failed' && draft.can_submit ? (
              <Button
                variant="primary"
                icon="send"
                onClick={() => setSubmitOpen(true)}
                loading={submitMutation.isPending}
              >
                Retry submission
              </Button>
            ) : outcome.kind === 'confirmed' ? (
              <LinkButton to={`/failures/${draft.failure_id}`} icon="failures" size="sm">
                Back to the failure
              </LinkButton>
            ) : null
          }
        />
      ) : null}

      {/* A stored failure from an earlier attempt, when no attempt was made
          in this session. */}
      {!outcome && draft.submission_error && draft.outcome_unconfirmed ? (
        <SubmissionOutcomeView
          outcome={{ kind: 'indeterminate', message: draft.submission_error }}
          action={draft.can_submit ? unconfirmedRetry : null}
        />
      ) : null}

      {!outcome && draft.submission_error && !draft.outcome_unconfirmed ? (
        <SubmissionOutcomeView
          outcome={{
            kind: 'failed',
            message: draft.submission_error,
            code: null,
            retryable: draft.is_retryable === true,
          }}
          action={
            draft.can_submit ? (
              <Button variant="primary" icon="send" onClick={() => setSubmitOpen(true)}>
                Retry submission
              </Button>
            ) : null
          }
        />
      ) : null}

      {draft.status === 'REJECTED' ? (
        <Note tone="warn" icon="cross">
          <strong>This draft was rejected</strong>
          {draft.rejected_reason ? `: ${draft.rejected_reason}` : '.'} It is kept on
          record and cannot be submitted.
        </Note>
      ) : null}

      <div className="grid grid--investigate">
        <div className="stack">
          <Card
            title="Defect content"
            icon="edit"
            subtitle={
              canEdit
                ? 'Only these fields can be changed. Evidence and provenance are read-only.'
                : 'This draft is no longer editable.'
            }
            actions={
              canEdit ? (
                editing ? (
                  <>
                    <Button
                      size="sm"
                      onClick={() => {
                        setEditing(false);
                        editMutation.reset();
                      }}
                      disabled={editMutation.isPending}
                    >
                      Cancel
                    </Button>
                    <Button
                      size="sm"
                      variant="primary"
                      icon="check"
                      onClick={() => void saveEdits()}
                      loading={editMutation.isPending}
                    >
                      Save changes
                    </Button>
                  </>
                ) : (
                  <Button size="sm" icon="edit" onClick={() => setEditing(true)}>
                    Edit
                  </Button>
                )
              ) : undefined
            }
          >
            {editing ? (
              <div className="stack">
                {isApproved ? (
                  <Note tone="warn" icon="alert">
                    This draft is approved. Saving a change clears that approval,
                    so the text that reaches Jira is always text someone approved.
                  </Note>
                ) : null}

                {editableFields.map((field) => (
                  <Field
                    key={field}
                    label={JIRA_FIELD_LABELS[field] ?? field}
                    hint={fieldHint(field)}
                  >
                    {({ id, describedBy }) =>
                      LONG_FIELDS.has(field) ? (
                        <TextArea
                          id={id}
                          aria-describedby={describedBy}
                          mono={field === 'description'}
                          rows={field === 'description' ? 18 : 4}
                          value={draftValues[field] ?? ''}
                          onChange={(event) =>
                            setDraftValues((current) => ({
                              ...current,
                              [field]: event.target.value,
                            }))
                          }
                        />
                      ) : (
                        <TextInput
                          id={id}
                          aria-describedby={describedBy}
                          maxLength={field === 'summary' ? 255 : undefined}
                          value={draftValues[field] ?? ''}
                          onChange={(event) =>
                            setDraftValues((current) => ({
                              ...current,
                              [field]: event.target.value,
                            }))
                          }
                        />
                      )
                    }
                  </Field>
                ))}

                {editMutation.error ? <InlineError error={editMutation.error} /> : null}
              </div>
            ) : (
              <div className="stack stack--tight">
                <MetaList narrow>
                  <Meta label="Summary (Jira issue title)">
                    {draft.summary ?? draft.title ?? (
                      <span className="faint">Not provided</span>
                    )}
                  </Meta>
                  <Meta label="Environment">
                    {draft.environment ?? <span className="faint">Not provided</span>}
                  </Meta>
                  <Meta label="Expected result">
                    {draft.expected_result ?? (
                      <span className="faint">
                        Not derivable from the captured evidence
                      </span>
                    )}
                  </Meta>
                  <Meta label="Actual result">
                    {draft.actual_result ?? <span className="faint">Not provided</span>}
                  </Meta>
                  <Meta label="Steps to reproduce">
                    {draft.steps_to_reproduce ?? (
                      <span className="faint">
                        Not captured — reproduction steps are never invented
                      </span>
                    )}
                  </Meta>
                </MetaList>

                <CodeBlock
                  label="Description"
                  content={draft.description}
                  emptyMessage="No description was composed for this draft."
                  wrap
                  tall
                />
              </div>
            )}
          </Card>

          <Card
            title="Evidence carried into the defect"
            icon="file"
            subtitle="Read-only. Taken from the failure record — never edited here."
          >
            <div className="stack stack--tight">
              <CodeBlock
                label="Error message"
                content={draft.error_message}
                emptyMessage="No error message was captured for this failure."
                wrap
              />
              <CodeBlock
                label="Stack trace"
                content={draft.stack_trace}
                emptyMessage="No stack trace was captured for this failure."
              />

              {draft.historical_context ? (
                <div>
                  <span className="meta__label">Historical context</span>
                  <p className="prose">{draft.historical_context}</p>
                </div>
              ) : null}

              <div>
                <span className="meta__label">Referenced evidence</span>
                {draft.evidence_references.length > 0 ? (
                  <ul className="stack stack--tight" style={{ marginTop: 4 }}>
                    {draft.evidence_references.map((reference) => (
                      <li key={reference.evidence_id} className="row row--tight text-sm">
                        <Icon
                          name={reference.is_available ? 'check' : 'cross'}
                          size={12}
                        />
                        <span>{evidenceLabel(reference.evidence_type)}</span>
                        {reference.source ? (
                          <span className="faint">· {reference.source}</span>
                        ) : null}
                        {!reference.is_available ? (
                          <Badge tone="neutral" size="sm">
                            Unavailable
                          </Badge>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm muted">
                    No evidence records are referenced by this draft.
                  </p>
                )}
              </div>

              {draft.screenshot_references.length > 0 ? (
                <Note icon="info">
                  {draft.screenshot_references.length} screenshot reference
                  {draft.screenshot_references.length === 1 ? '' : 's'} are recorded
                  on this failure. Screenshot files are not attached to the Jira
                  issue — the defect references them rather than carrying them.
                </Note>
              ) : null}
            </div>
          </Card>
        </div>

        <div className="stack">
          <Card title="Approval and submission" icon="shield" accent={isApproved ? 'ok' : 'warn'}>
            <div className="stack stack--tight">
              <JiraConnectionNote
                integration={jiraIntegration}
                isLoading={integrationsQuery.isLoading}
              />

              <MetaList narrow>
                <Meta label="Approval">
                  {isApproved ? (
                    <span className="row row--tight">
                      <Badge tone="ok" icon="user-check">
                        Approved
                      </Badge>
                      <span className="text-sm faint">
                        {draft.approved_by ? `${draft.approved_by} · ` : ''}
                        {formatDateTime(draft.approved_at)}
                      </span>
                    </span>
                  ) : (
                    <Badge tone="warn" icon="clock">
                      Not approved
                    </Badge>
                  )}
                </Meta>
                <Meta label="Submission">
                  {draft.jira_issue ? (
                    <span className="row row--tight">
                      <Badge tone="ok">Confirmed</Badge>
                      <span className="mono">
                        {draft.jira_issue.external_issue_key}
                      </span>
                    </span>
                  ) : (
                    <span className="faint">Nothing has been sent to Jira</span>
                  )}
                </Meta>
              </MetaList>

              <div className="btn-group">
                <Button icon="file" onClick={() => setPreviewOpen(true)}>
                  Preview what will be sent
                </Button>
              </div>

              <hr className="divider" />

              {draft.jira_issue ? (
                <div className="stack stack--tight">
                  <p className="text-sm">
                    This draft has been submitted and Jira confirmed the issue.
                  </p>
                  {draft.jira_issue.jira_url_reference ? (
                    <a
                      className="btn btn--primary"
                      href={draft.jira_issue.jira_url_reference}
                      target="_blank"
                      rel="noreferrer noopener"
                    >
                      Open {draft.jira_issue.external_issue_key} in Jira
                      <Icon name="external" size={12} />
                    </a>
                  ) : null}
                </div>
              ) : (
                <div className="stack stack--tight">
                  {canApprove ? (
                    <Button
                      variant="primary"
                      icon="user-check"
                      block
                      onClick={() => setApproveOpen(true)}
                      loading={approveMutation.isPending}
                    >
                      Approve draft
                    </Button>
                  ) : null}

                  <Button
                    variant="primary"
                    icon="send"
                    block
                    disabled={
                      !draft.can_submit ||
                      (draft.outcome_unconfirmed && !checkedJira)
                    }
                    onClick={() => setSubmitOpen(true)}
                    loading={submitMutation.isPending}
                  >
                    Submit to Jira
                  </Button>

                  {draft.can_submit && draft.outcome_unconfirmed && !checkedJira ? (
                    <p className="text-sm faint">
                      The previous attempt was not confirmed by Jira. Confirm
                      above that you checked Jira before submitting again.
                    </p>
                  ) : null}

                  {!draft.can_submit && !isTerminal ? (
                    <p className="text-sm faint">
                      {isApproved
                        ? 'Submission is not available for this draft in its current state.'
                        : 'The draft must be approved before it can be submitted. Approval is verified by the backend, not by this screen.'}
                    </p>
                  ) : null}

                  {!isTerminal ? (
                    <Button
                      variant="danger"
                      icon="cross"
                      block
                      onClick={() => setRejectOpen(true)}
                      loading={rejectMutation.isPending}
                    >
                      Reject draft
                    </Button>
                  ) : null}
                </div>
              )}

              {approveMutation.error ? <InlineError error={approveMutation.error} /> : null}
              {rejectMutation.error ? <InlineError error={rejectMutation.error} /> : null}
            </div>
          </Card>

          <Card
            title="Provenance"
            icon="link"
            subtitle="The records this defect was composed from. Read-only."
          >
            <MetaList narrow>
              {/*
                Named for its destination rather than repeating the test name:
                the row below links to the test case with that same name, and
                two links sharing an accessible name but leading to different
                records is ambiguous to anyone navigating by link list.
              */}
              <Meta label="Failure">
                <Link to={`/failures/${draft.failure_id}`}>
                  Open failure record
                </Link>
              </Meta>
              <Meta label="Test case">
                {draft.test_case ? (
                  <Link to={`/test-cases/${draft.test_case.id}`}>
                    {draft.test_case.name}
                  </Link>
                ) : (
                  <span className="faint">Not linked</span>
                )}
              </Meta>
              <Meta label="Test run">
                {draft.test_run_id ? (
                  <Link to={`/test-runs/${draft.test_run_id}`}>Open run</Link>
                ) : (
                  <span className="faint">Not linked</span>
                )}
              </Meta>
              <Meta label="AI analysis">
                <TechId value={draft.analysis_id} />
              </Meta>
              <Meta label="Recommendation">
                <TechId value={draft.recommendation_id} />
              </Meta>
              <Meta label="Human review">
                <TechId value={draft.human_review_id} />
              </Meta>
              <Meta label="Draft created">{formatDateTime(draft.created_at)}</Meta>
              <Meta label="Last updated">{formatDateTime(draft.updated_at)}</Meta>
            </MetaList>

            <hr className="divider" style={{ margin: 'var(--space-3) 0' }} />

            <div className="stack stack--tight">
              <span className="meta__label">AI assessment at drafting</span>
              {draft.classification ? (
                <ClassificationBadge value={draft.classification} origin="ai" />
              ) : (
                <span className="faint text-sm">No classification recorded</span>
              )}
              {draft.confidence_score !== null ? (
                <ConfidenceIndicator score={draft.confidence_score} level={null} />
              ) : null}
              <p className="text-sm faint">
                Carried from the AI analysis. It is not recalculated for the
                defect, and editing the draft does not change it.
              </p>
            </div>
          </Card>
        </div>
      </div>

      {/* ---------------- Preview ---------------- */}
      <Dialog
        open={previewOpen}
        onClose={() => setPreviewOpen(false)}
        title="Submission preview"
        description="Exactly what would be sent to Jira if this draft were submitted now."
        wide
        footer={
          <>
            <Button onClick={() => setPreviewOpen(false)}>
              {canEdit ? 'Back to edit' : 'Close'}
            </Button>
            {draft.can_submit ? (
              <Button
                variant="primary"
                icon="send"
                onClick={() => {
                  setPreviewOpen(false);
                  setSubmitOpen(true);
                }}
              >
                Submit to Jira
              </Button>
            ) : canApprove ? (
              <Button
                variant="primary"
                icon="user-check"
                onClick={() => {
                  setPreviewOpen(false);
                  setApproveOpen(true);
                }}
              >
                Approve draft
              </Button>
            ) : null}
          </>
        }
      >
        <SubmissionPreview
          fields={previewFields}
          projectKey={jiraIntegration?.configuration.project_key ?? null}
          issueType={jiraIntegration?.configuration.issue_type ?? null}
        />
      </Dialog>

      {/* ---------------- Approve ---------------- */}
      <Dialog
        open={approveOpen}
        onClose={() => setApproveOpen(false)}
        title="Approve this defect draft"
        description="Approval records that a person reviewed this content and accepts it being raised in Jira. It does not submit it."
        footer={
          <>
            <Button onClick={() => setApproveOpen(false)}>Cancel</Button>
            <Button
              variant="primary"
              icon="user-check"
              onClick={() => void approve()}
              loading={approveMutation.isPending}
            >
              Approve
            </Button>
          </>
        }
        footerNote="Nothing is sent to Jira by approving."
      >
        <div className="stack">
          <Note icon="info">
            After approval you can still submit, reject, or edit. Editing an
            approved draft clears the approval and it must be approved again.
          </Note>
          <Field label="Approved by (optional)" hint="Recorded with the approval.">
            {({ id, describedBy }) => (
              <TextInput
                id={id}
                aria-describedby={describedBy}
                maxLength={255}
                value={approver}
                placeholder="Your name or identifier"
                onChange={(event) => setApprover(event.target.value)}
              />
            )}
          </Field>
        </div>
      </Dialog>

      {/* ---------------- Reject ---------------- */}
      <Dialog
        open={rejectOpen}
        onClose={() => setRejectOpen(false)}
        title="Reject this defect draft"
        description="The draft is kept on record and can no longer be submitted. No Jira issue is created."
        footer={
          <>
            <Button onClick={() => setRejectOpen(false)}>Cancel</Button>
            <Button
              variant="danger"
              icon="cross"
              onClick={() => void reject()}
              loading={rejectMutation.isPending}
            >
              Reject draft
            </Button>
          </>
        }
      >
        <div className="stack">
          <Field
            label="Reason (optional)"
            hint="Why this failure should not be raised as a defect."
          >
            {({ id, describedBy }) => (
              <TextArea
                id={id}
                aria-describedby={describedBy}
                value={rejectReason}
                onChange={(event) => setRejectReason(event.target.value)}
              />
            )}
          </Field>
        </div>
      </Dialog>

      {/* ---------------- Submit ---------------- */}
      <ConfirmationDialog
        open={submitOpen}
        onCancel={() => setSubmitOpen(false)}
        onConfirm={() => void submit()}
        loading={submitMutation.isPending}
        title="Submit this defect to Jira?"
        confirmLabel="Submit to Jira"
        description={
          <>
            This creates a real issue in your Jira project and is visible to
            everyone with access to it. TestSentinel AI cannot undo it.
          </>
        }
      >
        <div className="stack stack--tight">
          <MetaList narrow>
            <Meta label="Summary">
              {draft.summary ?? draft.title ?? 'Not provided'}
            </Meta>
            <Meta label="Project">
              {jiraIntegration?.configuration.project_key ?? (
                <span className="faint">Not configured</span>
              )}
            </Meta>
            <Meta label="Issue type">
              {jiraIntegration?.configuration.issue_type ?? (
                <span className="faint">Not configured</span>
              )}
            </Meta>
            <Meta label="Draft state">{jiraDraftLabel(draft.status)}</Meta>
          </MetaList>
          <Note icon="info">
            If Jira does not respond in time, the outcome is unknown — the issue
            may still have been created. You will be told, and asked to check Jira
            before retrying.
          </Note>
        </div>
      </ConfirmationDialog>
    </div>
  );
}

/** Short guidance for a field, where the guidance is worth the space. */
function fieldHint(field: EditableField): string | undefined {
  switch (field) {
    case 'summary':
      return 'This becomes the Jira issue title. Maximum 255 characters.';
    case 'description':
      return 'The full defect body sent to Jira. Composed from stored records — check it before approving.';
    case 'steps_to_reproduce':
      return 'Empty by default: reproduction steps are never invented from a test report. Add them if you know them.';
    case 'expected_result':
      return 'Left empty when it could not be derived from the captured evidence.';
    default:
      return undefined;
  }
}
