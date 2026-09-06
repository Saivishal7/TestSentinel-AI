/**
 * The Jira entry point on the failure investigation page.
 *
 * Shows the current state of the Jira workflow for this failure and, when
 * eligible, starts a draft. It never submits: submission lives on the draft
 * page, behind an explicit approval the backend re-verifies
 * (docs/12 sections 27, 43; docs/11 sections 39, 67).
 *
 * A draft is not an issue. Until Jira confirms a key, this panel says a draft
 * exists — never that a defect has been raised.
 */

import { useNavigate } from 'react-router-dom';

import { Icon } from '../../components/ui/Icon';
import {
  Badge,
  Button,
  Card,
  LinkButton,
  Meta,
  MetaList,
  Note,
} from '../../components/ui/primitives';
import { EmptyState, InlineError, LoadingState } from '../../components/ui/states';
import { useToast } from '../../components/ui/Toast';
import { createJiraDraft } from '../../services/api';
import {
  classificationLabel,
  formatDateTime,
  jiraDraftLabel,
  jiraDraftTone,
} from '../../services/display';
import { errorCode } from '../../services/apiClient';
import { useMutation } from '../../hooks/useQuery';
import type { FailureClassification, JiraDraftListItem } from '../../services/types';

interface JiraFailurePanelProps {
  failureId: string;
  drafts: JiraDraftListItem[];
  isLoading: boolean;
  error: unknown;
  onChanged: () => void;
  /** Effective classification, used only to explain eligibility. */
  effectiveClassification: FailureClassification | null;
}

/**
 * Classifications the backend will not draft a defect for.
 *
 * Listed here to explain the backend's answer to the user, not to enforce
 * it — eligibility is decided by the backend and this panel only reports it
 * (docs/12 section 18).
 */
const NON_DEFECT_EXPLANATIONS: Partial<Record<FailureClassification, string>> = {
  FLAKY_UNSTABLE_TEST:
    'This failure is assessed as test instability rather than an application defect, so no defect is drafted. Consider the quarantine workflow instead.',
  ENVIRONMENT_DATA_ISSUE:
    'This failure is attributed to the environment or test data rather than the application, so no application defect is drafted.',
  TEST_SCRIPT_ISSUE:
    'This failure is attributed to the automation code rather than the application, so no application defect is drafted.',
  NEEDS_HUMAN_REVIEW:
    'The evidence was not sufficient to attribute this failure, so no defect is drafted yet. A human review can establish the classification first.',
};

export function JiraFailurePanel({
  failureId,
  drafts,
  isLoading,
  error,
  onChanged,
  effectiveClassification,
}: JiraFailurePanelProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const mutation = useMutation(createJiraDraft);

  const create = async () => {
    try {
      const response = await mutation.run(failureId);
      toast.success(
        'Jira draft created',
        'Review and edit it, then approve it explicitly before anything is sent to Jira.',
      );
      onChanged();
      navigate(`/jira-drafts/${response.data.id}`);
    } catch (cause) {
      // JIRA_DRAFT_ALREADY_EXISTS is not a failure worth an error toast — the
      // useful response is to open the draft that already exists.
      if (errorCode(cause) === 'JIRA_DRAFT_ALREADY_EXISTS' && drafts.length > 0) {
        navigate(`/jira-drafts/${drafts[0].id}`);
      }
    }
  };

  const explanation = effectiveClassification
    ? NON_DEFECT_EXPLANATIONS[effectiveClassification]
    : null;

  return (
    <Card
      title="Jira defect"
      icon="jira"
      accent="accent"
      subtitle="A draft is prepared here. Nothing reaches Jira without explicit human approval."
    >
      {isLoading ? (
        <LoadingState label="Checking for a Jira draft" />
      ) : error ? (
        <InlineError error={error} onRetry={onChanged} />
      ) : drafts.length > 0 ? (
        <div className="stack stack--tight">
          {drafts.map((draft) => (
            <div key={draft.id} className="stack stack--tight">
              <div className="row">
                <Badge tone={jiraDraftTone(draft.status)} icon="jira">
                  {jiraDraftLabel(draft.status)}
                </Badge>
                {draft.jira_issue_key ? (
                  <Badge tone="ok" icon="check">
                    {draft.jira_issue_key}
                  </Badge>
                ) : (
                  <span className="text-sm faint">No Jira issue exists yet</span>
                )}
              </div>
              <MetaList>
                <Meta label="Title">{draft.title ?? 'Untitled draft'}</Meta>
                <Meta label="Created">{formatDateTime(draft.created_at)}</Meta>
                <Meta label="Approved">
                  {draft.approved_at ? (
                    <>
                      {formatDateTime(draft.approved_at)}
                      {draft.approved_by ? ` by ${draft.approved_by}` : ''}
                    </>
                  ) : (
                    <span className="faint">Not approved</span>
                  )}
                </Meta>
              </MetaList>
              <LinkButton to={`/jira-drafts/${draft.id}`} icon="jira" size="sm">
                Open draft
              </LinkButton>
            </div>
          ))}
        </div>
      ) : (
        <div className="stack stack--tight">
          {explanation ? (
            <Note icon="info">{explanation}</Note>
          ) : null}
          <EmptyState
            inline
            icon="jira"
            title="No Jira draft for this failure"
            message={
              effectiveClassification === 'GENUINE_FUNCTIONAL_DEFECT'
                ? 'Generate a defect draft from the recorded evidence. The draft is composed from stored records only — nothing is invented, and nothing is sent to Jira until you approve it.'
                : 'A defect draft is generated for failures assessed as a genuine functional defect.'
            }
            action={
              <Button
                variant="primary"
                icon="jira"
                onClick={() => void create()}
                loading={mutation.isPending}
              >
                Generate Jira draft
              </Button>
            }
          />
          {mutation.error ? <InlineError error={mutation.error} /> : null}
        </div>
      )}

      <p className="text-sm faint" style={{ marginTop: 'var(--space-3)' }}>
        <Icon name="shield" size={11} /> A draft is internal to TestSentinel AI.
        No Jira issue exists until Jira confirms one.
      </p>
    </Card>
  );
}

/** Short helper used by list screens to explain a non-eligible classification. */
export function eligibilityNote(
  classification: FailureClassification | null,
): string | null {
  if (!classification) return null;
  if (classification === 'GENUINE_FUNCTIONAL_DEFECT') return null;
  return (
    NON_DEFECT_EXPLANATIONS[classification] ??
    `No defect is drafted for ${classificationLabel(classification)}.`
  );
}
