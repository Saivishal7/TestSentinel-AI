/**
 * Jira draft lifecycle, connection state, and the submission preview.
 *
 * Three ideas hold this workflow together, and each is made visible:
 *
 *  1. A DRAFT IS NOT AN ISSUE. Until Jira returns a key, the UI says a draft
 *     exists — never that a defect was raised (docs/12 section 61.4).
 *  2. CONFIGURED IS NOT CONNECTED. An integration reads "Connected" only when
 *     the backend verified it (docs/12 sections 6, 9).
 *  3. SUCCESS MEANS CONFIRMED. A success state appears only for a resolved
 *     response carrying a real key; a timeout is reported as an unknown
 *     outcome, never rounded to success or failure
 *     (docs/11 section 67; Phase 11 brief section 31).
 */

import type { ReactNode } from 'react';

import { Icon } from '../../components/ui/Icon';
import { Badge, Note } from '../../components/ui/primitives';
import {
  integrationStatusLabel,
  integrationStatusTone,
  jiraDraftLabel,
  jiraDraftTone,
} from '../../services/display';
import type { IntegrationResponse, JiraDraftStatus } from '../../services/types';

/* ================================================================== */
/* Lifecycle                                                           */
/* ================================================================== */

/** The documented happy path, in order (docs/12 section 59). */
const LIFECYCLE: { status: JiraDraftStatus; label: string }[] = [
  { status: 'DRAFT', label: 'Drafted' },
  { status: 'EDITED', label: 'Reviewed & edited' },
  { status: 'APPROVED', label: 'Approved' },
  { status: 'SUBMITTED', label: 'Submitted to Jira' },
];

/**
 * How far along the workflow a draft is.
 *
 * REJECTED and FAILED_SUBMISSION are not stages on this path — they are
 * outcomes, reported by their own banner rather than by pretending the draft
 * sits at some point on the line.
 */
function stageIndex(status: JiraDraftStatus): number {
  switch (status) {
    case 'DRAFT':
    case 'UNDER_REVIEW':
      return 0;
    case 'EDITED':
      return 1;
    case 'APPROVED':
    case 'SUBMITTING':
      return 2;
    case 'SUBMITTED':
      return 3;
    default:
      return -1;
  }
}

export function JiraLifecycle({ status }: { status: JiraDraftStatus }) {
  const current = stageIndex(status);
  const offPath = current === -1;

  return (
    <div className="stack stack--tight">
      <ol className="lifecycle" aria-label="Jira draft progress">
        {LIFECYCLE.map((stage, index) => {
          const state = offPath
            ? 'idle'
            : index < current
              ? 'done'
              : index === current
                ? 'current'
                : 'idle';
          return (
            <li className={`lifecycle__step is-${state}`} key={stage.status}>
              <span className="lifecycle__marker" aria-hidden="true">
                {state === 'done' ? <Icon name="check" size={11} /> : index + 1}
              </span>
              <span className="lifecycle__label">{stage.label}</span>
              {/* The only non-visual signal of position, for screen readers. */}
              {state === 'current' ? <span className="sr-only">(current stage)</span> : null}
            </li>
          );
        })}
      </ol>
      <div className="row">
        <Badge tone={jiraDraftTone(status)} icon="jira">
          {jiraDraftLabel(status)}
        </Badge>
        {status === 'REJECTED' ? (
          <span className="text-sm muted">
            This draft was rejected and cannot be submitted.
          </span>
        ) : null}
        {status === 'FAILED_SUBMISSION' ? (
          <span className="text-sm muted">
            The last submission attempt failed. The draft and its approval are
            preserved.
          </span>
        ) : null}
      </div>
    </div>
  );
}

/* ================================================================== */
/* Connection state                                                    */
/* ================================================================== */

/**
 * The Jira integration's real state.
 *
 * `is_configured` and `is_verified` are shown as separate facts, because a
 * base URL and a project key do not prove anything can be reached.
 */
export function JiraConnectionNote({
  integration,
  isLoading,
}: {
  integration: IntegrationResponse | null;
  isLoading: boolean;
}) {
  if (isLoading) {
    return (
      <Note icon="clock">
        <span className="muted">Checking the Jira integration…</span>
      </Note>
    );
  }

  if (!integration || !integration.is_configured) {
    return (
      <Note tone="warn" icon="alert">
        <strong>Jira is not configured.</strong> A draft can still be prepared,
        reviewed and approved — it simply cannot be submitted until Jira is
        configured in the backend and the connection is verified.
      </Note>
    );
  }

  if (!integration.is_verified) {
    return (
      <Note tone="warn" icon="alert">
        <strong>Jira is configured but the connection has not been verified.</strong>{' '}
        Configuration alone does not prove Jira can be reached. Verify it from the
        Integrations screen before relying on submission.
      </Note>
    );
  }

  return (
    <Note tone="info" icon="check">
      Jira connection verified
      {integration.configuration.project_key
        ? ` for project ${integration.configuration.project_key}`
        : ''}
      {integration.last_connection_test_at ? ' at the last connection test' : ''}.
    </Note>
  );
}

export function IntegrationStatusBadge({
  integration,
}: {
  integration: IntegrationResponse;
}) {
  return (
    <span className="row row--tight">
      <Badge tone={integrationStatusTone(integration.status)}>
        {integrationStatusLabel(integration.status)}
      </Badge>
      {integration.is_configured && !integration.is_verified ? (
        <span className="text-xs faint">not verified</span>
      ) : null}
    </span>
  );
}

/* ================================================================== */
/* Submission preview                                                  */
/* ================================================================== */

export interface PreviewField {
  label: string;
  value: string | null;
  /** Rendered monospace and preformatted (the description body). */
  preformatted?: boolean;
}

/**
 * Exactly what will be sent to Jira.
 *
 * Nothing is hidden behind a summary, and a field with no value is shown as
 * empty rather than omitted — an approver must be able to see that the
 * expected result is missing, not merely fail to notice it
 * (Phase 11 brief section 30; docs/12 sections 15, 18).
 */
export function SubmissionPreview({
  fields,
  projectKey,
  issueType,
}: {
  fields: PreviewField[];
  projectKey: string | null;
  issueType: string | null;
}) {
  return (
    <div className="stack stack--tight">
      <Note icon="send">
        This is the information that will be sent to Jira
        {projectKey ? (
          <>
            {' '}
            as a new <strong>{issueType ?? 'issue'}</strong> in project{' '}
            <strong>{projectKey}</strong>
          </>
        ) : null}
        . Nothing is sent until you approve and submit.
      </Note>

      <dl className="preview">
        {fields.map((field) => (
          <div className="preview__row" key={field.label}>
            <dt className="preview__label">{field.label}</dt>
            <dd className="preview__value">
              {field.value ? (
                field.preformatted ? (
                  <pre className="preview__pre">{field.value}</pre>
                ) : (
                  field.value
                )
              ) : (
                <span className="faint">Not provided</span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/* ================================================================== */
/* Submission outcome                                                  */
/* ================================================================== */

export type SubmissionOutcome =
  | { kind: 'confirmed'; key: string; url: string | null; alreadySubmitted: boolean }
  | { kind: 'indeterminate'; message: string }
  | { kind: 'failed'; message: string; code: string | null; retryable: boolean };

/**
 * What actually happened.
 *
 * Each of the three outcomes reads differently on purpose. In particular the
 * indeterminate case never says "failed" — the issue may exist, and telling
 * the user it does not could produce a duplicate.
 */
export function SubmissionOutcomeView({
  outcome,
  action,
}: {
  outcome: SubmissionOutcome;
  action?: ReactNode;
}) {
  if (outcome.kind === 'confirmed') {
    return (
      <div className="outcome outcome--ok" role="status">
        <span className="outcome__icon">
          <Icon name="check" size={18} />
        </span>
        <div className="outcome__body">
          <p className="outcome__title">
            {outcome.alreadySubmitted
              ? 'This draft was already submitted'
              : 'Jira issue created'}
          </p>
          <p className="outcome__message">
            Jira confirmed issue <strong className="mono">{outcome.key}</strong>.
            {outcome.alreadySubmitted
              ? ' No new issue was created by this request.'
              : ''}
          </p>
          <div className="row" style={{ marginTop: 'var(--space-2)' }}>
            {outcome.url ? (
              <a
                className="btn btn--primary btn--sm"
                href={outcome.url}
                target="_blank"
                rel="noreferrer noopener"
              >
                Open in Jira
                <Icon name="external" size={12} />
              </a>
            ) : null}
            {action}
          </div>
        </div>
      </div>
    );
  }

  if (outcome.kind === 'indeterminate') {
    return (
      <div className="outcome outcome--warn" role="alert">
        <span className="outcome__icon">
          <Icon name="alert" size={18} />
        </span>
        <div className="outcome__body">
          <p className="outcome__title">Jira did not confirm the outcome</p>
          <p className="outcome__message">
            {outcome.message} The issue may or may not have been created.{' '}
            <strong>Check Jira before retrying</strong>, otherwise a retry could
            create a duplicate.
          </p>
          {action ? <div className="row" style={{ marginTop: 'var(--space-2)' }}>{action}</div> : null}
        </div>
      </div>
    );
  }

  return (
    <div className="outcome outcome--error" role="alert">
      <span className="outcome__icon">
        <Icon name="alert" size={18} />
      </span>
      <div className="outcome__body">
        <p className="outcome__title">Jira submission failed</p>
        <p className="outcome__message">
          {outcome.message} The draft, its edits and its approval are preserved —
          nothing was lost.
        </p>
        {!outcome.retryable ? (
          <p className="outcome__message text-sm">
            This is not a temporary condition, so retrying will not help until the
            underlying problem is fixed.
          </p>
        ) : null}
        {outcome.code ? <p className="text-xs faint mono">{outcome.code}</p> : null}
        {action ? <div className="row" style={{ marginTop: 'var(--space-2)' }}>{action}</div> : null}
      </div>
    </div>
  );
}
