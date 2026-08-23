/**
 * Quarantine review.
 *
 * The single most important thing this panel communicates: a quarantine
 * recommendation is a recommendation. Accepting it records a human decision —
 * it does not disable, skip, mute or quarantine the test in any test
 * framework, and nothing outside TestSentinel AI changes
 * (docs/11_FRONTEND_UI.md sections 32, 52).
 *
 * The flakiness figures shown are the persisted Phase 6 values. Nothing here
 * recalculates them.
 */

import { useState } from 'react';
import { Link } from 'react-router-dom';

import { FlakinessBadge, FlakinessSummary } from '../../components/domain/indicators';
import { ConfirmationDialog } from '../../components/ui/Dialog';
import {
  Badge,
  Button,
  Card,
  Field,
  Meta,
  MetaList,
  Note,
  TextArea,
  TextInput,
} from '../../components/ui/primitives';
import { InlineError } from '../../components/ui/states';
import { useToast } from '../../components/ui/Toast';
import { decideQuarantine } from '../../services/api';
import {
  formatDateTime,
  formatDecimal,
  quarantineStatusLabel,
  quarantineStatusTone,
  recommendationLabel,
} from '../../services/display';
import { useMutation } from '../../hooks/useQuery';
import type {
  QuarantineDecision,
  QuarantineReviewResponse,
  ReviewFlakinessContext,
} from '../../services/types';

const DECISION_COPY: Record<
  QuarantineDecision,
  { label: string; title: string; description: string; destructive: boolean }
> = {
  ACCEPT: {
    label: 'Accept recommendation',
    title: 'Accept the quarantine recommendation?',
    description:
      'This records that the team agrees the test should be quarantined or reviewed. It does NOT disable, skip or mute the test in your test framework — that remains a separate, manual change in your own repository.',
    destructive: false,
  },
  REJECT: {
    label: 'Reject recommendation',
    title: 'Reject the quarantine recommendation?',
    description:
      'This records that the team does not consider quarantine appropriate. The flakiness measurement and the execution history are unchanged.',
    destructive: true,
  },
  MARK_REVIEWED: {
    label: 'Mark as reviewed',
    title: 'Mark this recommendation as reviewed?',
    description:
      'This records that a person has looked at the recommendation without accepting or rejecting it.',
    destructive: false,
  },
};

interface QuarantinePanelProps {
  review: QuarantineReviewResponse;
  /** Persisted flakiness for the test, when the caller already has it. */
  flakiness?: ReviewFlakinessContext | null;
  onChanged: () => void;
  /** Renders without the surrounding card, for use inside a list row. */
  bare?: boolean;
}

export function QuarantinePanel({
  review,
  flakiness,
  onChanged,
  bare = false,
}: QuarantinePanelProps) {
  const toast = useToast();
  const [pending, setPending] = useState<QuarantineDecision | null>(null);
  const [notes, setNotes] = useState('');
  const [reviewer, setReviewer] = useState('');

  const mutation = useMutation(decideQuarantine);
  const isOpen = review.status === 'RECOMMENDED';

  const decide = async (decision: QuarantineDecision) => {
    try {
      await mutation.run(review.id, {
        decision,
        notes: notes.trim() || null,
        reviewer_id: reviewer.trim() || null,
      });
      setPending(null);
      setNotes('');
      setReviewer('');
      toast.success(
        `Quarantine recommendation ${decision === 'MARK_REVIEWED' ? 'marked reviewed' : decision.toLowerCase() + 'ed'}`,
        'The decision is recorded. No test was disabled and no external system was changed.',
      );
      onChanged();
    } catch {
      setPending(null);
    }
  };

  const body = (
    <div className="stack">
      <div className="row">
        <Badge tone={quarantineStatusTone(review.status)} icon="shield">
          {quarantineStatusLabel(review.status)}
        </Badge>
        {review.recommendation_type ? (
          <Badge tone="accent" size="sm">
            {recommendationLabel(review.recommendation_type)}
          </Badge>
        ) : null}
        {review.test_case ? (
          <Link to={`/test-cases/${review.test_case.id}`} className="text-sm">
            {review.test_case.name}
          </Link>
        ) : null}
      </div>

      {/*
        The plain-language statement of what has and has not happened. Backed
        by the backend's own action_note so the two never diverge.
      */}
      <Note tone="warn" icon="alert">
        <strong>This is a recommendation, not an action taken.</strong>
        <div style={{ marginTop: 2 }}>
          {review.action_note ||
            'Accepting it records a human decision. It does not disable, skip or quarantine the test in your test framework.'}
        </div>
      </Note>

      <MetaList>
        <Meta label="Reason">{review.reason ?? 'Not recorded'}</Meta>
        <Meta label="Flakiness at recommendation" mono>
          {formatDecimal(review.flakiness_value)}
        </Meta>
        <Meta label="Recommended at">{formatDateTime(review.created_at)}</Meta>
        {review.reviewed_at ? (
          <Meta label="Reviewed at">{formatDateTime(review.reviewed_at)}</Meta>
        ) : null}
        {review.reviewer_id ? (
          <Meta label="Reviewer">{review.reviewer_id}</Meta>
        ) : null}
      </MetaList>

      {review.review_notes ? (
        <div>
          <span className="meta__label">Review notes</span>
          <p className="prose">{review.review_notes}</p>
        </div>
      ) : null}

      {flakiness ? (
        <>
          <hr className="divider" />
          <div className="row">
            <span className="meta__label">Authoritative flakiness</span>
            <FlakinessBadge
              level={flakiness.flakiness_level}
              score={flakiness.flakiness_score}
              size="sm"
            />
            <span className="faint text-xs">
              calculated {formatDateTime(flakiness.calculated_at)} ·{' '}
              {flakiness.calculation_version}
            </span>
          </div>
          <FlakinessSummary data={flakiness} />
        </>
      ) : null}

      {isOpen ? (
        <>
          <hr className="divider" />
          <div className="grid grid--halves">
            <Field label="Notes (optional)">
              {({ id }) => (
                <TextArea
                  id={id}
                  value={notes}
                  placeholder="Why is this the right decision?"
                  onChange={(event) => setNotes(event.target.value)}
                />
              )}
            </Field>
            <Field label="Reviewer (optional)">
              {({ id }) => (
                <TextInput
                  id={id}
                  value={reviewer}
                  placeholder="Your name or identifier"
                  onChange={(event) => setReviewer(event.target.value)}
                />
              )}
            </Field>
          </div>

          <div className="btn-group">
            <Button
              variant="primary"
              icon="check"
              onClick={() => setPending('ACCEPT')}
              disabled={mutation.isPending}
            >
              Accept
            </Button>
            <Button
              variant="danger"
              icon="cross"
              onClick={() => setPending('REJECT')}
              disabled={mutation.isPending}
            >
              Reject
            </Button>
            <Button
              icon="user-check"
              onClick={() => setPending('MARK_REVIEWED')}
              disabled={mutation.isPending}
            >
              Mark reviewed
            </Button>
          </div>
        </>
      ) : (
        <p className="text-sm faint">
          This recommendation has already been decided and is kept on record.
        </p>
      )}

      {mutation.error ? <InlineError error={mutation.error} /> : null}

      {pending ? (
        <ConfirmationDialog
          open
          onCancel={() => setPending(null)}
          onConfirm={() => void decide(pending)}
          loading={mutation.isPending}
          destructive={DECISION_COPY[pending].destructive}
          title={DECISION_COPY[pending].title}
          confirmLabel={DECISION_COPY[pending].label}
          description={DECISION_COPY[pending].description}
        />
      ) : null}
    </div>
  );

  if (bare) return body;

  return (
    <Card
      title="Quarantine review"
      icon="shield"
      accent={isOpen ? 'warn' : undefined}
      subtitle="Recommended by the flakiness engine. A human decides; nothing is disabled automatically."
    >
      {body}
    </Card>
  );
}
