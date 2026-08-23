/**
 * Domain indicators: classification, confidence, flakiness, review state.
 *
 * These carry the product's meaning, so each one is defined exactly once and
 * reused. Three rules hold throughout:
 *
 *  1. Nothing here computes. Every number and level comes from the backend
 *     (docs/11_FRONTEND_UI.md section 59).
 *  2. Confidence is evidence strength, never a probability of correctness.
 *  3. A missing value renders as unavailable, never as zero.
 */

import type { ReactNode } from 'react';

import { Icon } from '../ui/Icon';
import { Badge } from '../ui/primitives';
import {
  CONFIDENCE_MEANING,
  FLAKINESS_MEANING,
  LOW_CONFIDENCE_NOTE,
  NOT_AVAILABLE,
  classificationLabel,
  classificationTone,
  confidenceTone,
  executionGlyph,
  executionTone,
  failureStatusLabel,
  failureStatusTone,
  flakinessLevelLabel,
  flakinessLevelTone,
  formatDecimal,
  formatPercent,
  reviewDecisionShort,
  reviewDecisionTone,
  trendGlyph,
  trendTone,
} from '../../services/display';
import type {
  ConfidenceLevel,
  ExecutionStatus,
  FailureClassification,
  FailureStatus,
  FailureType,
  FlakinessLevel,
  FlakinessTrend,
  HumanReviewDecision,
} from '../../services/types';

/* ================================================================== */
/* Classification                                                      */
/* ================================================================== */

/**
 * A classification badge.
 *
 * The `origin` prop is not decoration: an AI classification and a human
 * classification must never look identical
 * (docs/11_FRONTEND_UI.md sections 24, 53).
 */
export function ClassificationBadge({
  value,
  origin,
  size = 'md',
}: {
  value: FailureType | FailureClassification | null | undefined;
  origin?: 'ai' | 'human';
  size?: 'sm' | 'md';
}) {
  return (
    <Badge
      tone={classificationTone(value ?? null)}
      size={size}
      icon={origin === 'ai' ? 'sparkles' : origin === 'human' ? 'user-check' : undefined}
      title={
        origin === 'ai'
          ? 'AI assessment — an interpretation of the evidence.'
          : origin === 'human'
            ? 'Human decision — authoritative.'
            : undefined
      }
    >
      {classificationLabel(value ?? null)}
    </Badge>
  );
}

/* ================================================================== */
/* Confidence                                                          */
/* ================================================================== */

interface ConfidenceProps {
  score: number | null | undefined;
  level: ConfidenceLevel | null | undefined;
  /** `full` shows the meter and caption; `compact` is for tables. */
  variant?: 'full' | 'compact';
}

/**
 * Confidence, shown as both a score and a level.
 *
 * The caption states what the number means, so a high score cannot be read as
 * a guarantee of correctness (docs/11_FRONTEND_UI.md section 51; Phase 11
 * brief section 21). When confidence is LOW a note suggests further review —
 * as a suggestion, because low confidence alone does not make human review
 * mandatory.
 */
export function ConfidenceIndicator({ score, level, variant = 'full' }: ConfidenceProps) {
  const tone = confidenceTone(level);
  const hasScore = typeof score === 'number' && Number.isFinite(score);

  if (variant === 'compact') {
    if (!hasScore && !level) return <span className="faint">{NOT_AVAILABLE}</span>;
    return (
      <span className="row row--tight nowrap" title={CONFIDENCE_MEANING}>
        <span className="mono">{hasScore ? score : NOT_AVAILABLE}</span>
        {level ? (
          <Badge tone={tone} size="sm">
            {level}
          </Badge>
        ) : null}
      </span>
    );
  }

  return (
    <div className="confidence">
      <div className="confidence__head">
        <span className="confidence__score">{hasScore ? score : NOT_AVAILABLE}</span>
        <span className="confidence__denominator">/ 100</span>
        {level ? <Badge tone={tone}>{level}</Badge> : null}
      </div>
      <div
        className="confidence__track"
        role="img"
        aria-label={
          hasScore
            ? `Evidence strength ${score} out of 100${level ? `, ${level}` : ''}`
            : 'Evidence strength not available'
        }
      >
        <div
          className={`confidence__fill confidence__fill--${hasScore ? tone : 'neutral'}`}
          style={{ width: hasScore ? `${Math.max(0, Math.min(100, score))}%` : '0%' }}
        />
      </div>
      <p className="confidence__caption">{CONFIDENCE_MEANING}</p>
      {level === 'LOW' ? (
        <p className="confidence__caption" style={{ color: 'var(--warn)' }}>
          {LOW_CONFIDENCE_NOTE}
        </p>
      ) : null}
    </div>
  );
}

/* ================================================================== */
/* Flakiness                                                           */
/* ================================================================== */

export function FlakinessBadge({
  level,
  score,
  size = 'md',
}: {
  level: FlakinessLevel;
  score?: string | null;
  size?: 'sm' | 'md';
}) {
  return (
    <Badge tone={flakinessLevelTone(level)} size={size} title={FLAKINESS_MEANING}>
      {flakinessLevelLabel(level)}
      {score ? ` · ${formatDecimal(score)}` : ''}
    </Badge>
  );
}

export function TrendBadge({ trend }: { trend: FlakinessTrend }) {
  return (
    <Badge tone={trendTone(trend)} size="sm">
      {/* Spaced for the same reason as the execution badge: both sit inside
          the badge's single text span, so the badge's gap does not apply. */}
      <span aria-hidden="true" style={{ marginRight: 4 }}>
        {trendGlyph(trend)}
      </span>
      {trend === 'INSUFFICIENT_DATA' ? 'Insufficient data' : trend.toLowerCase()}
    </Badge>
  );
}

/**
 * The flakiness figures, laid out so instability is distinguishable from
 * consistent failure.
 *
 * Transitions are shown beside the failure rate on purpose: a test that fails
 * every time has a high failure rate and near-zero transitions, and the two
 * numbers side by side make that visible (Phase 11 brief section 22).
 */
export function FlakinessSummary({
  data,
}: {
  data: {
    total_valid_executions: number;
    passed_executions: number;
    failed_executions: number;
    transition_count: number;
    possible_transitions: number;
    failure_rate: string | null;
    flakiness_score: string | null;
    flakiness_level: FlakinessLevel;
    recent_flakiness_score: string | null;
    trend: FlakinessTrend;
  };
}) {
  return (
    <div className="grid grid--stats">
      <div className="stat">
        <span className="stat__label">Flakiness Score</span>
        <span className="stat__value">{formatDecimal(data.flakiness_score)}</span>
        <span className="stat__meta">
          <FlakinessBadge level={data.flakiness_level} size="sm" />
        </span>
      </div>
      <div className="stat">
        <span className="stat__label">Failure Rate</span>
        <span className="stat__value">{formatPercent(data.failure_rate)}</span>
        <span className="stat__meta">
          {data.failed_executions} failed of {data.total_valid_executions} valid
        </span>
      </div>
      <div className="stat">
        <span className="stat__label">Transitions</span>
        <span className="stat__value">{data.transition_count}</span>
        <span className="stat__meta">
          of {data.possible_transitions} possible PASS/FAIL changes
        </span>
      </div>
      <div className="stat">
        <span className="stat__label">Recent Score</span>
        <span className="stat__value">{formatDecimal(data.recent_flakiness_score)}</span>
        <span className="stat__meta">
          <TrendBadge trend={data.trend} />
        </span>
      </div>
    </div>
  );
}

/* ================================================================== */
/* Execution status                                                    */
/* ================================================================== */

export function ExecutionBadge({
  status,
  size = 'md',
}: {
  status: ExecutionStatus;
  size?: 'sm' | 'md';
}) {
  return (
    <Badge tone={executionTone(status)} size={size} square>
      {/*
        The glyph and the word both sit inside the badge's text span, so the
        badge's own gap does not separate them — without this the badge reads
        as "✕FAIL". The glyph carries the non-colour signal, the word carries
        the meaning, and they need to be legible as two things.
      */}
      <span aria-hidden="true" style={{ marginRight: 4 }}>
        {executionGlyph(status)}
      </span>
      {status}
    </Badge>
  );
}

/* ================================================================== */
/* Review state                                                        */
/* ================================================================== */

/**
 * Where a failure stands in human review.
 *
 * Derived from the backend's own `has_been_reviewed` flag and recorded
 * decision — the frontend does not infer a review state from anything else.
 */
export function ReviewStateIndicator({
  hasBeenReviewed,
  decision,
  size = 'md',
}: {
  hasBeenReviewed: boolean;
  decision?: HumanReviewDecision | null;
  size?: 'sm' | 'md';
}) {
  if (!hasBeenReviewed || !decision) {
    return (
      <Badge tone="neutral" size={size} icon="clock">
        Not reviewed
      </Badge>
    );
  }
  return (
    <Badge tone={reviewDecisionTone(decision)} size={size} icon="user-check">
      {reviewDecisionShort(decision)}
    </Badge>
  );
}

export function FailureStatusBadge({
  status,
  size = 'md',
}: {
  status: FailureStatus;
  size?: 'sm' | 'md';
}) {
  return (
    <Badge tone={failureStatusTone(status)} size={size}>
      {failureStatusLabel(status)}
    </Badge>
  );
}

/* ================================================================== */
/* Evidence versus inference                                           */
/* ================================================================== */

/**
 * Direct evidence: something the test run actually produced.
 *
 * Visually distinct from inference by rail style, tint and label — three
 * signals, so the distinction survives a monochrome screen
 * (docs/11_FRONTEND_UI.md section 24).
 */
export function EvidenceBlock({
  label = 'Direct evidence',
  children,
}: {
  label?: string;
  children: ReactNode;
}) {
  return (
    <div className="evidence-block">
      <div className="provenance-label provenance-label--evidence">
        <Icon name="file" size={11} />
        {label}
      </div>
      {children}
    </div>
  );
}

/** AI reasoning: an interpretation of the evidence, not evidence itself. */
export function InferenceBlock({
  label = 'AI inference',
  children,
}: {
  label?: string;
  children: ReactNode;
}) {
  return (
    <div className="inference-block">
      <div className="provenance-label provenance-label--inference">
        <Icon name="sparkles" size={11} />
        {label}
      </div>
      {children}
    </div>
  );
}
