/**
 * Human review and feedback.
 *
 * The authority hierarchy is the point of this panel and is made visible:
 *
 *     Original evidence  →  AI assessment (advisory)  →  Human decision
 *                                                         (authoritative)
 *
 * The AI conclusion and the human decision sit side by side, differently
 * marked, and the human decision never replaces or edits the AI analysis —
 * it is recorded alongside it (docs/11_FRONTEND_UI.md sections 41, 53).
 *
 * Overriding a classification is a meaningful decision, so it is confirmed
 * before it is sent (docs/11 section 66).
 */

import { useState } from 'react';

import {
  ClassificationBadge,
  ReviewStateIndicator,
} from '../../components/domain/indicators';
import { EventTimeline } from '../../components/domain/timeline';
import type { TimelineEvent } from '../../components/domain/timeline';
import { ConfirmationDialog, Dialog } from '../../components/ui/Dialog';
import {
  Badge,
  Button,
  Card,
  Field,
  Note,
  Select,
  TextArea,
  TextInput,
} from '../../components/ui/primitives';
import { InlineError } from '../../components/ui/states';
import { useToast } from '../../components/ui/Toast';
import { submitFeedback, submitReview } from '../../services/api';
import {
  ALL_CLASSIFICATIONS,
  ALL_FEEDBACK_TYPES,
  FEEDBACK_MEANING,
  classificationLabel,
  feedbackLabel,
  feedbackTone,
  formatDateTime,
  reviewDecisionHelp,
  reviewDecisionLabel,
  reviewDecisionShort,
  reviewDecisionTone,
} from '../../services/display';
import { useMutation } from '../../hooks/useQuery';
import type {
  FailureClassification,
  FailureReviewState,
  HumanFeedbackType,
  HumanReviewDecision,
} from '../../services/types';

const MAX_NOTES = 5000;
const MAX_REVIEWER = 255;

interface ReviewPanelProps {
  failureId: string;
  state: FailureReviewState;
  onChanged: () => void;
}

export function ReviewPanel({ failureId, state, onChanged }: ReviewPanelProps) {
  const toast = useToast();
  const [decisionOpen, setDecisionOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);

  const human = state.human;

  return (
    <Card
      title="Human review"
      icon="user-check"
      accent={human ? 'ok' : 'warn'}
      subtitle="The human decision is authoritative. It is recorded alongside the AI analysis and never replaces it."
      actions={
        <Button
          variant={human ? 'default' : 'primary'}
          size="sm"
          icon="user-check"
          onClick={() => setDecisionOpen(true)}
          disabled={state.available_decisions.length === 0}
        >
          {human ? 'Record a new decision' : 'Review this failure'}
        </Button>
      }
    >
      <div className="stack">
        <div className="decision-pair">
          <div className="decision decision--ai">
            <div className="decision__role">AI assessment · advisory</div>
            {state.ai ? (
              <>
                <div className="decision__value">
                  <ClassificationBadge value={state.ai.classification} origin="ai" />
                </div>
                <div className="decision__meta">
                  {state.ai.confidence_score !== null
                    ? `Evidence strength ${state.ai.confidence_score} / 100${
                        state.ai.confidence_level ? ` · ${state.ai.confidence_level}` : ''
                      }`
                    : 'No confidence recorded'}
                  {' · '}v{state.ai.analysis_version}
                </div>
              </>
            ) : (
              <>
                <div className="decision__value muted">Not analysed</div>
                <div className="decision__meta">
                  No AI analysis has been recorded for this failure.
                </div>
              </>
            )}
          </div>

          <div className={`decision ${human ? 'decision--human' : 'decision--pending'}`}>
            <div className="decision__role">Human decision · authoritative</div>
            {human ? (
              <>
                <div className="decision__value row row--tight">
                  <Badge tone={reviewDecisionTone(human.decision)} icon="user-check">
                    {reviewDecisionShort(human.decision)}
                  </Badge>
                  {human.final_classification ? (
                    <ClassificationBadge
                      value={human.final_classification}
                      origin="human"
                    />
                  ) : null}
                </div>
                <div className="decision__meta">
                  {human.reviewer_id ? `${human.reviewer_id} · ` : ''}
                  {formatDateTime(human.created_at)}
                </div>
              </>
            ) : (
              <>
                <div className="decision__value muted">Pending</div>
                <div className="decision__meta">
                  No human review has been recorded yet.
                </div>
              </>
            )}
          </div>
        </div>

        {/* Agreement is the backend's own comparison, not one made here. */}
        {human && state.human_agrees_with_ai !== null ? (
          <Note tone={state.human_agrees_with_ai ? 'neutral' : 'accent'} icon="info">
            {state.human_agrees_with_ai
              ? 'The human decision agrees with the AI assessment.'
              : 'The final classification changed through human review. The original AI analysis is unchanged and remains on record.'}
          </Note>
        ) : null}

        {state.reviewed_analysis_is_current === false ? (
          <Note tone="warn" icon="alert">
            This review was recorded against an earlier analysis version. A newer
            AI analysis exists.
          </Note>
        ) : null}

        <div className="row">
          <span className="meta__label">Current state</span>
          <ReviewStateIndicator
            hasBeenReviewed={state.has_been_reviewed}
            decision={human?.decision ?? null}
          />
          {state.final_classification ? (
            <>
              <span className="meta__label">Effective classification</span>
              <ClassificationBadge
                value={state.final_classification}
                origin={human?.final_classification ? 'human' : 'ai'}
                size="sm"
              />
            </>
          ) : null}
        </div>

        {state.action_note ? (
          <p className="text-sm faint">{state.action_note}</p>
        ) : null}

        {state.history.length > 0 ? (
          <details>
            <summary className="btn btn--ghost btn--sm" style={{ width: 'fit-content' }}>
              Decision history ({state.history.length})
            </summary>
            <div style={{ marginTop: 'var(--space-3)' }}>
              <EventTimeline events={reviewEvents(state)} />
              <p className="text-sm faint" style={{ marginTop: 'var(--space-2)' }}>
                Reviews are append-only. Recording a new decision never erases an
                earlier one.
              </p>
            </div>
          </details>
        ) : null}

        {state.ai ? (
          <>
            <hr className="divider" />
            <div className="row row--between">
              <div>
                <div className="meta__label">Feedback on the AI analysis</div>
                <p className="text-sm muted" style={{ maxWidth: '52ch' }}>
                  {FEEDBACK_MEANING}
                </p>
              </div>
              <Button size="sm" icon="edit" onClick={() => setFeedbackOpen(true)}>
                Give feedback
              </Button>
            </div>
            {state.feedback.length > 0 ? (
              <ul className="stack stack--tight">
                {state.feedback.map((item) => (
                  <li key={item.id} className="row row--tight text-sm">
                    <Badge tone={feedbackTone(item.feedback_type)} size="sm">
                      {feedbackLabel(item.feedback_type)}
                    </Badge>
                    {item.correct_classification ? (
                      <ClassificationBadge
                        value={item.correct_classification}
                        size="sm"
                      />
                    ) : null}
                    <span className="faint">{formatDateTime(item.created_at)}</span>
                    {item.comment ? <span className="muted">— {item.comment}</span> : null}
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : null}
      </div>

      <ReviewDecisionDialog
        open={decisionOpen}
        onClose={() => setDecisionOpen(false)}
        failureId={failureId}
        state={state}
        onSaved={() => {
          setDecisionOpen(false);
          toast.success(
            'Human review recorded',
            'The decision is stored alongside the AI analysis, which is unchanged.',
          );
          onChanged();
        }}
      />

      {state.ai ? (
        <FeedbackDialog
          open={feedbackOpen}
          onClose={() => setFeedbackOpen(false)}
          analysisId={state.ai.analysis_id}
          onSaved={() => {
            setFeedbackOpen(false);
            toast.success(
              'Feedback recorded',
              'The original AI analysis was not modified.',
            );
            onChanged();
          }}
        />
      ) : null}
    </Card>
  );
}

/** The append-only decision trail, newest first. */
function reviewEvents(state: FailureReviewState): TimelineEvent[] {
  return state.history.map((review) => ({
    id: review.id,
    tone:
      review.decision === 'ACCEPT'
        ? 'ok'
        : review.decision === 'OVERRIDE'
          ? 'accent'
          : review.decision === 'REJECT'
            ? 'error'
            : 'warn',
    title: (
      <span className="row row--tight">
        {reviewDecisionLabel(review.decision)}
        {review.final_classification ? (
          <ClassificationBadge value={review.final_classification} size="sm" />
        ) : null}
      </span>
    ),
    timestamp: review.created_at,
    meta: (
      <>
        {review.reviewer_id ?? 'Reviewer not identified'}
        {review.analysis_version !== null ? ` · against analysis v${review.analysis_version}` : ''}
        {review.notes ? ` · ${review.notes}` : ''}
      </>
    ),
  }));
}

/* ================================================================== */
/* Decision dialog                                                     */
/* ================================================================== */

function ReviewDecisionDialog({
  open,
  onClose,
  failureId,
  state,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  failureId: string;
  state: FailureReviewState;
  onSaved: () => void;
}) {
  const [decision, setDecision] = useState<HumanReviewDecision | ''>('');
  const [classification, setClassification] = useState<FailureClassification | ''>('');
  const [notes, setNotes] = useState('');
  const [reviewer, setReviewer] = useState('');
  const [confirming, setConfirming] = useState(false);

  const mutation = useMutation(submitReview);

  // OVERRIDE is the only decision that asserts a different classification, so
  // it is the only one that requires one. Nothing is forced elsewhere.
  const needsClassification = decision === 'OVERRIDE';
  const canSubmit = decision !== '' && (!needsClassification || classification !== '');

  const reset = () => {
    setDecision('');
    setClassification('');
    setNotes('');
    setReviewer('');
    setConfirming(false);
    mutation.reset();
  };

  const send = async () => {
    if (decision === '') return;
    try {
      await mutation.run(failureId, {
        decision,
        final_classification: needsClassification ? (classification as FailureClassification) : null,
        notes: notes.trim() || null,
        reviewer_id: reviewer.trim() || null,
        analysis_id: state.ai?.analysis_id ?? null,
      });
      reset();
      onSaved();
    } catch {
      // The error is rendered inline from mutation.error; the dialog stays
      // open so the reviewer does not lose what they typed.
      setConfirming(false);
    }
  };

  const submitOrConfirm = () => {
    // Overriding the AI, or rejecting its assessment, changes the record's
    // authoritative classification — confirm before sending.
    if (decision === 'OVERRIDE' || decision === 'REJECT') {
      setConfirming(true);
      return;
    }
    void send();
  };

  return (
    <>
      <Dialog
        open={open && !confirming}
        onClose={() => {
          reset();
          onClose();
        }}
        title="Record a human review"
        description="Your decision is authoritative and is stored alongside the AI analysis. The original evidence and the AI analysis are never modified."
        wide
        footerNote="Nothing outside TestSentinel AI changes as a result of this decision."
        footer={
          <>
            <Button
              onClick={() => {
                reset();
                onClose();
              }}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={submitOrConfirm}
              disabled={!canSubmit}
              loading={mutation.isPending}
            >
              Record decision
            </Button>
          </>
        }
      >
        <div className="stack">
          {state.ai ? (
            <Note icon="sparkles">
              The AI assessed this as{' '}
              <strong>{classificationLabel(state.ai.classification)}</strong>
              {state.ai.confidence_score !== null
                ? ` with an evidence strength of ${state.ai.confidence_score} / 100`
                : ''}
              .
            </Note>
          ) : null}

          <fieldset style={{ border: 'none', padding: 0, margin: 0 }}>
            <legend className="field__label" style={{ marginBottom: 'var(--space-2)' }}>
              Your decision
            </legend>
            <div className="stack stack--tight">
              {state.available_decisions.map((option) => (
                <label className="choice" key={option}>
                  <input
                    type="radio"
                    name="review-decision"
                    value={option}
                    checked={decision === option}
                    onChange={() => setDecision(option)}
                  />
                  <span className="choice__body">
                    <span className="choice__label">{reviewDecisionLabel(option)}</span>
                    <span className="choice__help">{reviewDecisionHelp(option)}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {needsClassification ? (
            <Field
              label="Your classification"
              hint="This becomes the authoritative classification for this failure."
            >
              {({ id, describedBy }) => (
                <Select
                  id={id}
                  aria-describedby={describedBy}
                  placeholder="Choose a classification…"
                  value={classification}
                  onChange={(event) =>
                    setClassification(event.target.value as FailureClassification)
                  }
                  options={ALL_CLASSIFICATIONS.map((value) => ({
                    value,
                    label: classificationLabel(value),
                  }))}
                />
              )}
            </Field>
          ) : null}

          <Field
            label="Notes (optional)"
            hint={`Free text for the record. Up to ${MAX_NOTES.toLocaleString()} characters.`}
          >
            {({ id, describedBy }) => (
              <TextArea
                id={id}
                aria-describedby={describedBy}
                maxLength={MAX_NOTES}
                value={notes}
                placeholder="What did you find, and why did you decide this?"
                onChange={(event) => setNotes(event.target.value)}
              />
            )}
          </Field>

          <Field label="Reviewer (optional)" hint="Recorded with the decision.">
            {({ id, describedBy }) => (
              <TextInput
                id={id}
                aria-describedby={describedBy}
                maxLength={MAX_REVIEWER}
                value={reviewer}
                placeholder="Your name or identifier"
                onChange={(event) => setReviewer(event.target.value)}
              />
            )}
          </Field>

          {mutation.error ? <InlineError error={mutation.error} /> : null}
        </div>
      </Dialog>

      <ConfirmationDialog
        open={confirming}
        onCancel={() => setConfirming(false)}
        onConfirm={() => void send()}
        loading={mutation.isPending}
        title={
          decision === 'OVERRIDE'
            ? 'Override the AI classification?'
            : 'Reject the AI assessment?'
        }
        confirmLabel={decision === 'OVERRIDE' ? 'Override classification' : 'Reject assessment'}
        description={
          decision === 'OVERRIDE' ? (
            <>
              The effective classification for this failure becomes{' '}
              <strong>{classificationLabel(classification || null)}</strong>. The AI
              analysis, the evidence and the execution history are unchanged, and
              no test is disabled or quarantined.
            </>
          ) : (
            <>
              The AI assessment is recorded as rejected without substituting a
              classification, and the failure returns to human review. Nothing is
              deleted and no external action is taken.
            </>
          )
        }
      >
        {mutation.error ? <InlineError error={mutation.error} /> : null}
      </ConfirmationDialog>
    </>
  );
}

/* ================================================================== */
/* Feedback dialog                                                     */
/* ================================================================== */

function FeedbackDialog({
  open,
  onClose,
  analysisId,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  analysisId: string;
  onSaved: () => void;
}) {
  const [type, setType] = useState<HumanFeedbackType | ''>('');
  const [correct, setCorrect] = useState<FailureClassification | ''>('');
  const [comment, setComment] = useState('');
  const [reviewer, setReviewer] = useState('');

  const mutation = useMutation(submitFeedback);

  const reset = () => {
    setType('');
    setCorrect('');
    setComment('');
    setReviewer('');
    mutation.reset();
  };

  const send = async () => {
    if (type === '') return;
    try {
      await mutation.run(analysisId, {
        feedback_type: type,
        correct_classification: type === 'INCORRECT' && correct ? correct : null,
        comment: comment.trim() || null,
        reviewer_id: reviewer.trim() || null,
      });
      reset();
      onSaved();
    } catch {
      // Kept open with the error shown inline.
    }
  };

  return (
    <Dialog
      open={open}
      onClose={() => {
        reset();
        onClose();
      }}
      title="Feedback on this AI analysis"
      description={FEEDBACK_MEANING}
      footer={
        <>
          <Button
            onClick={() => {
              reset();
              onClose();
            }}
          >
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={() => void send()}
            disabled={type === ''}
            loading={mutation.isPending}
          >
            Record feedback
          </Button>
        </>
      }
    >
      <div className="stack">
        <fieldset style={{ border: 'none', padding: 0, margin: 0 }}>
          <legend className="field__label" style={{ marginBottom: 'var(--space-2)' }}>
            Was this analysis correct?
          </legend>
          <div className="stack stack--tight">
            {ALL_FEEDBACK_TYPES.map((option) => (
              <label className="choice" key={option}>
                <input
                  type="radio"
                  name="feedback-type"
                  value={option}
                  checked={type === option}
                  onChange={() => setType(option)}
                />
                <span className="choice__body">
                  <span className="choice__label">{feedbackLabel(option)}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        {type === 'INCORRECT' ? (
          <Field
            label="What should it have been? (optional)"
            hint="Recorded as feedback. It does not change the stored analysis or the failure's classification."
          >
            {({ id, describedBy }) => (
              <Select
                id={id}
                aria-describedby={describedBy}
                placeholder="No correction offered"
                value={correct}
                onChange={(event) =>
                  setCorrect(event.target.value as FailureClassification)
                }
                options={ALL_CLASSIFICATIONS.map((value) => ({
                  value,
                  label: classificationLabel(value),
                }))}
              />
            )}
          </Field>
        ) : null}

        <Field label="Comment (optional)">
          {({ id }) => (
            <TextArea
              id={id}
              value={comment}
              maxLength={MAX_NOTES}
              onChange={(event) => setComment(event.target.value)}
            />
          )}
        </Field>

        <Field label="Reviewer (optional)">
          {({ id }) => (
            <TextInput
              id={id}
              value={reviewer}
              maxLength={MAX_REVIEWER}
              onChange={(event) => setReviewer(event.target.value)}
            />
          )}
        </Field>

        {mutation.error ? (
          <InlineError error={mutation.error} />
        ) : null}
      </div>
    </Dialog>
  );
}
