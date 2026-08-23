/**
 * AI assessment presentation.
 *
 * The most trust-sensitive surface in the product. Three rules shape it:
 *
 *  1. Evidence and inference never appear as one block. Supporting evidence
 *     is labelled as evidence; the summary and explanation are labelled as AI
 *     inference (docs/11_FRONTEND_UI.md section 24).
 *  2. What the AI could NOT see is shown as prominently as what it could.
 *     Missing evidence and contradictions are part of the assessment, not
 *     footnotes (docs/11 sections 20, 50).
 *  3. Confidence is evidence strength, stated as such, never a probability
 *     that the classification is right.
 *
 * Nothing here recomputes a classification, a score or a level.
 */

import { useState } from 'react';
import { Link } from 'react-router-dom';

import {
  ClassificationBadge,
  ConfidenceIndicator,
  EvidenceBlock,
  InferenceBlock,
} from '../../components/domain/indicators';
import { evidenceLabel } from '../../components/domain/evidence';
import { Icon } from '../../components/ui/Icon';
import {
  Badge,
  Button,
  Card,
  Meta,
  MetaList,
  Note,
  SectionHeader,
} from '../../components/ui/primitives';
import { EmptyState } from '../../components/ui/states';
import {
  classificationMeaning,
  formatDateTime,
  humanize,
  recommendationLabel,
} from '../../services/display';
import type {
  AIDecisionSummary,
  AnalysisStatus,
  ConfidenceBreakdown,
} from '../../services/types';

interface AiAssessmentProps {
  ai: AIDecisionSummary | null;
  analysisStatus: AnalysisStatus;
  /** Runs a fresh analysis. Undefined hides the control. */
  onAnalyze?: () => void;
  analyzing?: boolean;
  analyzeLabel?: string;
}

/**
 * The classification card.
 *
 * Visually prominent because it is the answer the user came for
 * (docs/11 section 21), but framed so it cannot read as certainty.
 */
export function AiAssessmentCard({
  ai,
  analysisStatus,
  onAnalyze,
  analyzing = false,
  analyzeLabel = 'Run AI analysis',
}: AiAssessmentProps) {
  const [showBreakdown, setShowBreakdown] = useState(false);

  if (!ai) {
    return (
      <Card
        title="AI assessment"
        icon="sparkles"
        accent="violet"
        actions={
          onAnalyze ? (
            <Button
              variant="primary"
              size="sm"
              icon="sparkles"
              onClick={onAnalyze}
              loading={analyzing}
            >
              {analyzeLabel}
            </Button>
          ) : undefined
        }
      >
        <EmptyState
          inline
          icon="sparkles"
          title={
            analysisStatus === 'FAILED'
              ? 'The last analysis attempt did not complete'
              : 'This failure has not been analysed yet'
          }
          message={
            analysisStatus === 'FAILED'
              ? 'The failure and all of its evidence are preserved. You can run the analysis again.'
              : 'Run an AI analysis to get an evidence-backed assessment of what most likely caused this failure. The original evidence is never modified.'
          }
        />
      </Card>
    );
  }

  const failed = ai.status === 'FAILED' || ai.status === 'INVALID_OUTPUT';

  return (
    <Card
      title="AI assessment"
      icon="sparkles"
      accent="violet"
      subtitle={
        <>
          Analysis v{ai.analysis_version}
          {!ai.is_current ? ' · superseded by a newer analysis' : ''} ·{' '}
          {formatDateTime(ai.created_at)}
        </>
      }
      actions={
        onAnalyze ? (
          <Button size="sm" icon="refresh" onClick={onAnalyze} loading={analyzing}>
            Re-analyse
          </Button>
        ) : undefined
      }
    >
      {failed ? (
        <Note tone="warn" icon="alert">
          <strong>The analysis did not produce a classification.</strong>
          <div style={{ marginTop: 2 }}>
            {ai.error_reason ??
              'The provider response could not be validated. No classification was recorded.'}{' '}
            The failure and its evidence are preserved.
          </div>
        </Note>
      ) : (
        <div className="stack">
          {!ai.is_current ? (
            <Note tone="warn" icon="clock">
              This is not the current analysis for this failure. A newer version
              exists.
            </Note>
          ) : null}

          <div className="grid grid--halves" style={{ alignItems: 'start' }}>
            <div className="stack stack--tight">
              <span className="meta__label">Classification</span>
              <div>
                <ClassificationBadge value={ai.classification} origin="ai" />
              </div>
              {classificationMeaning(ai.classification) ? (
                <p className="text-sm muted">
                  {classificationMeaning(ai.classification)}
                </p>
              ) : null}
            </div>

            <div className="stack stack--tight">
              <span className="meta__label">Evidence strength</span>
              <ConfidenceIndicator
                score={ai.confidence_score}
                level={ai.confidence_level}
              />
            </div>
          </div>

          {ai.confidence_breakdown ? (
            <div>
              <Button
                size="sm"
                variant="ghost"
                icon={showBreakdown ? 'chevron-down' : 'chevron-right'}
                onClick={() => setShowBreakdown((open) => !open)}
                aria-expanded={showBreakdown}
              >
                {showBreakdown ? 'Hide' : 'Show'} how this score was derived
              </Button>
              {showBreakdown ? (
                <div style={{ marginTop: 'var(--space-2)' }}>
                  <ConfidenceBreakdownView
                    breakdown={ai.confidence_breakdown}
                    total={ai.confidence_score}
                    rubricVersion={ai.confidence_rubric_version}
                  />
                </div>
              ) : null}
            </div>
          ) : null}

          <hr className="divider" />

          {ai.summary ? (
            <InferenceBlock label="AI inference · what likely happened">
              <p className="prose prose--lead">{ai.summary}</p>
            </InferenceBlock>
          ) : null}

          {ai.explanation ? (
            <div className="stack stack--tight">
              <SectionHeader
                title="Why this classification?"
                note="The AI's reasoning over the evidence below."
              />
              <InferenceBlock label="AI inference · reasoning">
                <p className="prose">{ai.explanation}</p>
              </InferenceBlock>
            </div>
          ) : null}

          {ai.supporting_evidence.length > 0 ? (
            <div className="stack stack--tight">
              <SectionHeader
                // Named distinctly from the page's own "Supporting evidence"
                // card: this is the subset the assessment cited, not the full
                // evidence inventory.
                title="Evidence cited by the AI"
                note="The recorded output this assessment relies on."
              />
              <EvidenceBlock>
                <ul className="stack stack--tight">
                  {ai.supporting_evidence.map((item) => (
                    <li key={`${item.evidence_id}-${item.reason}`} className="text-sm">
                      <span className="row row--tight">
                        <Badge tone="info" size="sm">
                          {evidenceLabel(item.evidence_type)}
                        </Badge>
                        <span className="faint text-xs">tier {item.tier}</span>
                      </span>
                      <div style={{ marginTop: 2 }}>{item.reason}</div>
                    </li>
                  ))}
                </ul>
              </EvidenceBlock>
            </div>
          ) : null}

          {ai.missing_evidence.length > 0 || ai.contradictions.length > 0 ? (
            <div className="grid grid--halves">
              {ai.missing_evidence.length > 0 ? (
                <div className="stack stack--tight">
                  <SectionHeader
                    title="Evidence not available"
                    note="Considered and absent — not overlooked."
                  />
                  <ul className="stack stack--tight text-sm">
                    {ai.missing_evidence.map((item) => (
                      <li key={item.kind} className="row row--tight">
                        <Icon name="cross" size={12} />
                        <span>
                          <strong>{evidenceLabel(item.kind)}</strong> — {item.reason}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {ai.contradictions.length > 0 ? (
                <div className="stack stack--tight">
                  <SectionHeader
                    title="Contradicting signals"
                    note="Evidence pointing away from this classification."
                  />
                  <ul className="stack stack--tight text-sm">
                    {ai.contradictions.map((item) => (
                      <li key={item.description} className="row row--tight">
                        <Icon name="alert" size={12} />
                        <span>{item.description}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}

          <hr className="divider" />

          <MetaList>
            <Meta label="Recommended action">
              {ai.recommended_action ? (
                <Badge tone="accent" size="sm">
                  {recommendationLabel(ai.recommended_action)}
                </Badge>
              ) : (
                <span className="faint">None recorded</span>
              )}
            </Meta>
            <Meta label="Analysis status">
              <Badge tone="ok" size="sm">
                {humanize(ai.status)}
              </Badge>
            </Meta>
            <Meta label="Analysis id" mono>
              <Link to={`/failures?search=${encodeURIComponent(ai.analysis_id)}`}>
                {ai.analysis_id.slice(0, 8)}…
              </Link>
            </Meta>
            <Meta label="Rubric version" mono>
              {ai.confidence_rubric_version ?? 'Not recorded'}
            </Meta>
          </MetaList>

          <p className="text-sm faint">
            A recommendation is a suggested next step, not a completed action.
            Nothing outside TestSentinel AI changes until a person approves it.
          </p>
        </div>
      )}
    </Card>
  );
}

/**
 * How the score was arrived at.
 *
 * Rendered straight from the backend's own breakdown so the number is
 * auditable rather than opaque. No term is recomputed here.
 */
function ConfidenceBreakdownView({
  breakdown,
  total,
  rubricVersion,
}: {
  breakdown: ConfidenceBreakdown;
  total: number | null;
  rubricVersion: string | null;
}) {
  const rows: [string, string][] = [
    ['Base', String(breakdown.base)],
    [
      'Evidence points',
      breakdown.evidence_points === breakdown.evidence_points_capped
        ? `+${breakdown.evidence_points}`
        : `+${breakdown.evidence_points_capped} (capped from ${breakdown.evidence_points})`,
    ],
    [
      `Missing evidence (${breakdown.missing_evidence_count})`,
      `−${breakdown.missing_evidence_penalty}`,
    ],
    [
      `Contradictions (${breakdown.contradiction_count})`,
      `−${breakdown.contradiction_penalty}`,
    ],
  ];

  return (
    <div className="card card--flush">
      <div className="card__body">
        <div className="breakdown">
          {rows.map(([label, value]) => (
            <div key={label} style={{ display: 'contents' }}>
              <span className="breakdown__label">{label}</span>
              <span className="breakdown__value">{value}</span>
            </div>
          ))}
          <span className="breakdown__label breakdown__total">Score</span>
          <span className="breakdown__value breakdown__total">{total ?? '—'}</span>
        </div>
        {breakdown.historical_only_ceiling_applied ? (
          <p className="text-sm muted" style={{ marginTop: 'var(--space-2)' }}>
            A ceiling was applied because the assessment rests on historical
            behaviour rather than direct evidence from this run.
          </p>
        ) : null}
        {rubricVersion ? (
          <p className="text-xs faint" style={{ marginTop: 'var(--space-2)' }}>
            Rubric {rubricVersion} — a deterministic scoring of evidence strength,
            not a probability.
          </p>
        ) : null}
      </div>
    </div>
  );
}
